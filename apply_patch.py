#!/usr/bin/env python3
"""Apply any translation patch in this repository to your own ROM or disk image.

Formats:
  .ips  IPS patch (also with the truncation extension), for ROMs and disk images
  .bps  BPS patch, with its CRC32 checks
  .mia  Multi IPS Archive: patches files inside an MSX disk image (.dsk, FAT12),
        or inside a folder holding the files copied off the disk

Usage:
  apply_patch.py list                        list the games
  apply_patch.py list <game>                 list a game's patch files and what each applies
                                             to: [ROM], [DSK] disk image, [CAS] or [file]
  apply_patch.py <patch> <input> [output]    apply one patch file
  apply_patch.py translate <collection> [out] find every game in a ROM/disk collection that has
                                             a translation here and write the translated copies
                                             to out (default: translated/), with a REPORT.md;
                                             --dry-run only shows what it would do

  <patch> is a patch file, or a patch folder (or game folder) that holds just one.
  <input> is your original ROM or disk image, or a .zip that holds one; for .mia
  patches it can also be a folder of files. The output defaults to a new file next
  to the input; the input is never modified.

Options:
  --force    apply even when the input doesn't match the hashes listed for the patch

Several patches come in parts (one per disk, or a main patch plus optional extras).
Read the readme in the patch folder to see which file goes with which disk, and in
which order. Needs Python 3.8 or later, no other packages.
"""
import hashlib
import json
import re
import shutil
import struct
import sys
import time
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCH_EXTS = (".ips", ".bps", ".mia")
IMAGE_EXTS = (".rom", ".mx1", ".mx2", ".bin", ".dsk", ".di1", ".di2", ".cas", ".col")


class PatchError(Exception):
    pass


# --------------------------------------------------------------------------- IPS
def apply_ips(data, patch, name="patch"):
    if patch[:5] != b"PATCH":
        raise PatchError(f"{name}: not an IPS patch")
    out = bytearray(data)
    i = 5
    while True:
        if i + 3 > len(patch):
            raise PatchError(f"{name}: IPS patch is truncated (no EOF marker)")
        if patch[i:i + 3] == b"EOF" and (i + 3 == len(patch) or i + 6 == len(patch)):
            break
        off = int.from_bytes(patch[i:i + 3], "big")
        size = int.from_bytes(patch[i + 3:i + 5], "big")
        i += 5
        if size:
            chunk = patch[i:i + size]
            i += size
        else:
            rle = int.from_bytes(patch[i:i + 2], "big")
            chunk = patch[i + 2:i + 3] * rle
            i += 3
        if len(chunk) != (size or len(chunk)):
            raise PatchError(f"{name}: IPS patch is truncated")
        end = off + len(chunk)
        if end > len(out):
            out.extend(b"\0" * (end - len(out)))
        out[off:end] = chunk
    if i + 6 == len(patch):  # truncation extension
        out = out[:int.from_bytes(patch[i + 3:i + 6], "big")]
    return bytes(out)


# --------------------------------------------------------------------------- BPS
def apply_bps(source, patch, name="patch"):
    if patch[:4] != b"BPS1":
        raise PatchError(f"{name}: not a BPS patch")
    if zlib.crc32(patch[:-4]) != struct.unpack("<I", patch[-4:])[0]:
        raise PatchError(f"{name}: the patch file is damaged (CRC mismatch)")
    src_crc, dst_crc = struct.unpack("<II", patch[-12:-4])
    pos = 4

    def num():
        nonlocal pos
        data, shift = 0, 1
        while True:
            x = patch[pos]
            pos += 1
            data += (x & 0x7F) * shift
            if x & 0x80:
                return data
            shift <<= 7
            data += shift

    src_size, dst_size, meta = num(), num(), num()
    pos += meta
    if len(source) != src_size or zlib.crc32(source) != src_crc:
        raise PatchError(f"{name}: this is not the input the patch expects "
                         f"(needs {src_size} bytes, CRC32 {src_crc:08x}; "
                         f"got {len(source)} bytes, CRC32 {zlib.crc32(source):08x})")
    out = bytearray(dst_size)
    o = src_rel = dst_rel = 0
    end = len(patch) - 12
    while pos < end:
        d = num()
        cmd, length = d & 3, (d >> 2) + 1
        if cmd == 0:
            out[o:o + length] = source[o:o + length]
            o += length
        elif cmd == 1:
            out[o:o + length] = patch[pos:pos + length]
            pos += length
            o += length
        else:
            d = num()
            delta = -(d >> 1) if d & 1 else d >> 1
            if cmd == 2:
                src_rel += delta
                out[o:o + length] = source[src_rel:src_rel + length]
                src_rel += length
                o += length
            else:
                dst_rel += delta
                for _ in range(length):  # may overlap: copy byte by byte
                    out[o] = out[dst_rel]
                    o += 1
                    dst_rel += 1
    if zlib.crc32(out) != dst_crc:
        raise PatchError(f"{name}: the patched result fails its CRC check")
    return bytes(out)


# --------------------------------------------------------------------------- MIA
def read_mia(patch, name="patch"):
    """Return (title, [("patch", filename, ips) | ("rename", old, new)])."""
    if patch[:3] != b"MIA" or b"\x1a" not in patch:
        raise PatchError(f"{name}: not a MIA archive")
    h = patch.index(b"\x1a")
    title = patch[7:h].decode("ascii", "replace").strip()
    nl = int.from_bytes(patch[h + 1:h + 3], "big")
    total = int.from_bytes(patch[h + 3:h + 7], "big")
    if total != len(patch):
        raise PatchError(f"{name}: the MIA file is damaged (size {len(patch)}, expected {total})")
    i, entries = h + 7, []
    while i < len(patch):
        if patch[i:i + 1] == b">":
            entries.append(("rename", patch[i + 1:i + 1 + nl], patch[i + 1 + nl:i + 1 + 2 * nl]))
            i += 1 + 2 * nl
            continue
        fname = patch[i:i + nl]
        size = int.from_bytes(patch[i + nl:i + nl + 4], "big")
        i += nl + 4
        ips = patch[i:i + size]
        if ips[:5] != b"PATCH" or len(ips) != size:
            raise PatchError(f"{name}: the MIA file is damaged near {fname!r}")
        entries.append(("patch", fname, ips))
        i += size
    return title, entries


def dos_name(raw):
    """b'MEIRO   .BAS' -> 11-byte directory name b'MEIRO   BAS'."""
    base, _, ext = raw.partition(b".")
    return base.ljust(8)[:8] + ext.ljust(3)[:3]


def show(raw):
    s = dos_name(raw)
    base, ext = s[:8].rstrip(), s[8:].rstrip()
    t = base + (b"." + ext if ext else b"")
    return t.decode("cp932", "replace")


class Fat12:
    """Minimal FAT12 file system on an MSX disk image (in memory)."""

    GEOM = {  # media byte -> sectors/cluster, reserved, FATs, root entries, sectors/FAT
        0xF8: (2, 1, 2, 112, 2), 0xF9: (2, 1, 2, 112, 3), 0xFA: (1, 1, 2, 112, 1),
        0xFB: (2, 1, 2, 112, 2), 0xFC: (1, 1, 2, 64, 2), 0xFD: (2, 1, 2, 112, 2),
        0xFE: (1, 1, 2, 64, 1), 0xFF: (2, 1, 2, 112, 1),
    }

    def __init__(self, img):
        self.img = bytearray(img)
        bps, spc, res, nfat, nroot, total, media, spf = struct.unpack_from("<HBHBHHBH", img, 11)
        if not (bps == 512 and spc in (1, 2, 4, 8) and 1 <= nfat <= 2 and nroot and spf and res):
            media = img[512] if len(img) > 512 else 0
            if media not in self.GEOM:
                raise PatchError("the input is not an MSX disk image (no FAT12 file system found)")
            spc, res, nfat, nroot, spf = self.GEOM[media]
            bps, total = 512, len(img) // 512
        self.bps, self.spc, self.nfat, self.spf = bps, spc, nfat, spf
        self.fat_off = res * bps
        self.root_off = self.fat_off + nfat * spf * bps
        self.root_n = nroot
        self.data_off = self.root_off + ((nroot * 32 + bps - 1) // bps) * bps
        self.csize = spc * bps
        self.nclusters = (min(total or len(img) // bps, len(img) // bps) * bps - self.data_off) // self.csize + 2
        fat = self.img[self.fat_off:self.fat_off + spf * bps]
        self.fat = [self._get(fat, n) for n in range(self.nclusters)]

    @staticmethod
    def _get(fat, n):
        v = fat[n * 3 // 2] | fat[n * 3 // 2 + 1] << 8
        return v >> 4 if n & 1 else v & 0xFFF

    def _flush_fat(self):
        fat = bytearray(self.img[self.fat_off:self.fat_off + self.spf * self.bps])
        for n, v in enumerate(self.fat):
            if n < 2:
                continue
            j = n * 3 // 2
            if n & 1:
                fat[j] = (fat[j] & 0x0F) | ((v << 4) & 0xF0)
                fat[j + 1] = v >> 4
            else:
                fat[j] = v & 0xFF
                fat[j + 1] = (fat[j + 1] & 0xF0) | (v >> 8)
        for k in range(self.nfat):
            o = self.fat_off + k * self.spf * self.bps
            self.img[o:o + len(fat)] = fat

    def chain(self, c):
        out, seen = [], set()
        while 2 <= c < 0xFF0 and c < self.nclusters and c not in seen:
            seen.add(c)
            out.append(c)
            c = self.fat[c]
        return out

    def _dir_entries(self, first_cluster=None):
        """Yield offsets of the 32-byte entries of a directory."""
        if first_cluster is None:
            spans = [(self.root_off, self.root_n * 32)]
        else:
            spans = [(self.data_off + (c - 2) * self.csize, self.csize) for c in self.chain(first_cluster)]
        for start, length in spans:
            for o in range(start, start + length, 32):
                if self.img[o] == 0:
                    return
                yield o

    def find(self, name11):
        hits = []

        def walk(cluster, depth):
            for o in self._dir_entries(cluster):
                e = self.img[o:o + 32]
                if e[0] == 0xE5 or e[11] & 0x08:
                    continue
                if e[11] & 0x10:
                    if e[0] != 0x2E and depth < 8:
                        walk(struct.unpack_from("<H", e, 26)[0], depth + 1)
                elif bytes(e[:11]).upper() == name11.upper():
                    hits.append(o)

        walk(None, 0)
        return hits

    def read(self, o):
        size = struct.unpack_from("<I", self.img, o + 28)[0]
        first = struct.unpack_from("<H", self.img, o + 26)[0]
        data = b"".join(bytes(self.img[self.data_off + (c - 2) * self.csize:
                                       self.data_off + (c - 1) * self.csize]) for c in self.chain(first))
        return data[:size]

    def write(self, o, data):
        first = struct.unpack_from("<H", self.img, o + 26)[0]
        old = self.chain(first) if size_ok(first) else []
        need = (len(data) + self.csize - 1) // self.csize
        clusters = old[:need]
        free = [c for c in range(2, self.nclusters) if self.fat[c] == 0]
        if need > len(clusters):
            if len(free) < need - len(clusters):
                raise PatchError("not enough free space on the disk image for the patched file")
            clusters += free[:need - len(clusters)]
        for c in old[need:]:
            self.fat[c] = 0
        for a, b in zip(clusters, clusters[1:]):
            self.fat[a] = b
        if clusters:
            self.fat[clusters[-1]] = 0xFFF
        for k, c in enumerate(clusters):
            chunk = data[k * self.csize:(k + 1) * self.csize].ljust(self.csize, b"\0")
            p = self.data_off + (c - 2) * self.csize
            self.img[p:p + self.csize] = chunk
        struct.pack_into("<H", self.img, o + 26, clusters[0] if clusters else 0)
        struct.pack_into("<I", self.img, o + 28, len(data))
        self._flush_fat()


def size_ok(first):
    return first >= 2


def name11(n):
    """'MOUSE.LAY' -> b'MOUSE   LAY' (a directory entry name)."""
    stem, _, ext = n.upper().partition(".")
    return stem.encode("latin-1").ljust(8)[:8] + ext.encode("latin-1").ljust(3)[:3]


def apply_mia_image(img, patch, name, quiet=False, aliases=None):
    """aliases: {new name: [other names the file may have on this dump]} for rename entries."""
    title, entries = read_mia(patch, name)
    fs = Fat12(img)
    say = (lambda *a: None) if quiet else print
    say(f"MIA archive: {title}")
    for kind, a, b in entries:
        hits = fs.find(dos_name(a))
        if not hits and kind == "rename":
            if fs.find(dos_name(b)):
                say(f"  {show(b)} is already there (no {show(a)} to rename)")
                continue
            for alt in (aliases or {}).get(show(b).upper(), []):
                hits = fs.find(name11(alt))
                if hits:
                    say(f"  {show(a)} is called {alt} on this disk")
                    break
        if not hits:
            raise PatchError(f"{show(a)} is not on this disk: check that it is the disk the readme asks for")
        if len(hits) > 1:
            raise PatchError(f"{show(a)} is on this disk more than once; can't tell which one to patch")
        if kind == "rename":
            fs.img[hits[0]:hits[0] + 11] = dos_name(b)
            say(f"  renamed {show(a)} -> {show(b)}")
        else:
            old = fs.read(hits[0])
            new = apply_ips(old, b, show(a))
            fs.write(hits[0], new)
            say(f"  patched {show(a)} ({len(old)} -> {len(new)} bytes)")
    return bytes(fs.img)


def apply_mia_folder(src, dst, patch, name):
    title, entries = read_mia(patch, name)
    print(f"MIA archive: {title}")
    shutil.copytree(src, dst)
    files = {p.name.upper(): p for p in dst.rglob("*") if p.is_file()}
    for kind, a, b in entries:
        key = show(a).upper()
        if kind == "rename" and key not in files:
            if show(b).upper() in files:
                continue
            key = next((x.upper() for x in mia_aliases(name).get(show(b).upper(), []) if x.upper() in files), key)
        if key not in files:
            raise PatchError(f"{show(a)} is not in {src}: copy every file from the disk into the folder")
        p = files.pop(key)
        if kind == "rename":
            q = p.with_name(show(b))
            p.rename(q)
            files[q.name.upper()] = q
            print(f"  renamed {p.name} -> {q.name}")
        else:
            p.write_bytes(apply_ips(p.read_bytes(), b, p.name))
            files[key] = p
            print(f"  patched {p.name}")


def mia_aliases(patch_name):
    """Other names a MIA patch's renamed files have on some dumps, from patch_inputs.json."""
    for k, v in manifest().get("mia_aliases", {}).items():
        if k != "_about" and Path(k).name == Path(patch_name).name:
            return {n.upper(): alts for n, alts in v.items()}
    return {}


# --------------------------------------------------------------------------- input / hashes
def read_input(path):
    if path.suffix.lower() == ".zip" or zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(IMAGE_EXTS)]
            if len(names) != 1:
                raise PatchError(f"the zip must hold exactly one ROM or disk image, found: {names or 'none'}")
            print(f"Reading {names[0]} from {path.name}")
            return z.read(names[0]), Path(names[0]).name
    return path.read_bytes(), path.name


def info_file(folder):
    """romhacking_info.txt of the patch folder (the patch may sit in a subfolder of it)."""
    for d in [folder, *folder.parents]:
        if (d / "romhacking_info.txt").exists():
            return d / "romhacking_info.txt"
        if d.parent.name == "patches" or d == ROOT:
            break
    return folder / "romhacking_info.txt"


HASH_RE = re.compile(r"\b(MD5|SHA-?1|CRC32)\b\s*[:\-]?\s*([0-9A-Fa-f]{8,40})\b")
SKIP_RE = re.compile(r"(SHA-256|Platform:|Size:|Database:|Note:|No database match|^\s*\*\s*\d+ bytes)")


def dumps(folder):
    """The dumps listed in romhacking_info.txt: [(name, {(algo, hex)})]."""
    info = info_file(folder)
    if not info.exists():
        return []
    sect = info.read_text(errors="replace").split("######## rom_info ########", 1)[-1]
    out = []
    for line in sect.splitlines():
        if not line.strip().startswith("*"):
            continue
        h = HASH_RE.search(line)
        if h:
            if not out:
                out.append(("(unnamed dump)", set()))
            out[-1][1].add((h.group(1).lower().replace("-", ""), h.group(2).lower()))
        elif not SKIP_RE.search(line):
            out.append((re.sub(r"^(Title|File name):\s*", "", line.strip(" \t*")), set()))
    return [d for d in out if d[1]] or out


def listed_hashes(folder):
    """All hashes from romhacking_info.txt plus the dump names."""
    ds = dumps(folder)
    return set().union(*(h for _, h in ds)) if ds else set(), [n for n, _ in ds if n != "(unnamed dump)"]


def target_dump(f):
    """The dump a patch file applies to, when it can be told: (name, hashes) or None."""
    ds = [d for d in dumps(f.parent) if d[0] != "(unnamed dump)"] or dumps(f.parent)
    if not ds:
        return None
    if len(ds) > 1:
        m = re.search(r"(?:disk|disc)\s*(\d+)", f.stem, re.I) or re.search(r"(\d+)$", f.stem)
        if m:
            n = int(m.group(1))
            for pat in (rf"\b(?:disk|disc)\s*{n}\s*of\b", rf"\b(?:disk|disc|side)\s*{n}\b"):
                hit = [d for d in ds if re.search(pat, d[0], re.I)]
                if len(hit) == 1:
                    return hit[0]
        return None
    variant = info_file(f.parent).parent
    return ds[0] if len(patch_files(variant)) == 1 else None


DISK_SIZES = {368640, 737280}


def input_kind(folder):
    """ROM / DSK / CAS, from the dumps named in romhacking_info.txt."""
    info = info_file(folder)
    if not info.exists():
        return None, []
    sect = info.read_text(errors="replace").split("######## rom_info ########", 1)[-1]
    _, names = listed_hashes(folder)
    kinds = set()
    for n in names:
        m = re.search(r"\.(dsk|di1|di2|rom|mx1|mx2|bin|cas)\b", n, re.I)
        ext = m.group(1).lower() if m else ""
        if ext in ("dsk", "di1", "di2"):
            kinds.add("DSK")
        elif ext in ("rom", "mx1", "mx2", "bin"):
            kinds.add("ROM")
        elif ext == "cas":
            kinds.add("CAS")
    for size in re.findall(r"(\d{5,8}) bytes", sect):
        kinds.add("DSK" if int(size) in DISK_SIZES else "ROM")
    return "/".join(sorted(kinds)) or None, names


_MANIFEST = None


def manifest():
    """patch_inputs.json: {"inputs": {...}, "hashes": {...}, "names": {...}}."""
    global _MANIFEST
    if _MANIFEST is None:
        m = ROOT / "patch_inputs.json"
        _MANIFEST = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
        for k in ("inputs", "hashes", "names"):
            _MANIFEST.setdefault(k, {})
    return _MANIFEST


def rel(f):
    try:
        return f.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return None


def bps_source(f):
    """(size, crc32) of the input a BPS patch expects."""
    p = f.read_bytes()
    pos, data, shift = 4, 0, 1
    while True:
        x = p[pos]
        pos += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            break
        shift <<= 7
        data += shift
    return data, struct.unpack("<I", p[-12:-8])[0]


def describe(f):
    """What a patch file applies to, e.g. 'DSK: disk 2' or 'ROM'."""
    key = rel(f)
    if key in manifest()["inputs"]:
        return manifest()["inputs"][key]
    s = f.suffix.lower()
    if s == ".mia":
        return "DSK: patches the files inside the disk (or a folder of its files)"
    if s == ".bps":
        size, crc = bps_source(f)
        return f"{'DSK' if size in DISK_SIZES else 'ROM'} ({size} bytes, CRC32 {crc:08x})"
    kind, names = input_kind(f.parent)
    if kind:
        target = target_dump(f)
        if target and target[0] != "(unnamed dump)":
            return f"{kind}: {target[0]}"
        n = len(names)
        return kind + (f": {names[0]}" if n == 1 else f" ({n} dumps listed in romhacking_info.txt)" if n else "")
    return "unknown: see the readme"


def all_hashes(data):
    return {hashlib.md5(data).hexdigest(), hashlib.sha1(data).hexdigest(),
            hashlib.sha256(data).hexdigest(), f"{zlib.crc32(data):08x}"}


def expected(f):
    """(what, {hex hashes}) the input of patch file f must match, when that is known."""
    key = rel(f)
    if key in manifest()["hashes"]:
        return "the dump named in the readme", {h.lower() for h in manifest()["hashes"][key]}
    if f.suffix.lower() == ".bps":
        return "the dump the BPS patch was made from", {f"{bps_source(f)[1]:08x}"}
    t = target_dump(f)
    tested = {h.lower() for h in manifest().get("tested", {}).get(key, [])}
    if t and t[1]:
        return t[0] + (" (or a dump tested in openMSX)" if tested else ""), {h for _, h in t[1]} | tested
    if tested:
        return "a dump tested in openMSX", tested
    return None


def check_hashes(data, patch_path, force):
    exp = expected(patch_path)
    mine = all_hashes(data)
    if exp:
        if mine & exp[1]:
            print(f"The input matches the expected dump: {exp[0]}")
            return
        msg = (f"the input isn't the dump this patch expects:\n    {exp[0]}"
               f"\n  input MD5 {hashlib.md5(data).hexdigest()}, SHA-1 {hashlib.sha1(data).hexdigest()}")
        if force:
            print("WARNING: " + msg + "\n  going on anyway (--force)")
            return
        raise PatchError(msg + "\n  use --force to apply it anyway")
    ds = dumps(patch_path.parent)
    if any(h for _, h in ds):
        hit = [n for n, h in ds if mine & {x for _, x in h}]
        if hit:
            print(f"The input matches a dump listed for this patch: {hit[0]}")
        else:
            print("NOTE: the input doesn't match any dump listed in romhacking_info.txt, which may not list"
                  " every disk.\n  Check the patch readme if the result doesn't work.")


# --------------------------------------------------------------------------- translate a collection
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8"}
SKIP_WORDS = re.compile(r"\b(optional|after|before|instead of|only|check)\b", re.I)
KIND_EXTS = {"ROM": (".rom", ".mx1", ".mx2", ".bin"), "DSK": (".dsk", ".di1", ".di2"), "CAS": (".cas",)}


def tokens(s):
    return [ROMAN.get(w, w) for w in re.findall(r"[a-z0-9]+", s.lower().replace("'", ""))]


def game_names(game):
    names = list(manifest()["names"].get(game.name, []))
    title = (game / "README.md").read_text(errors="replace").splitlines()[0].lstrip("# ").strip()
    for part in re.split(r"[()]", title):
        part = part.strip(" ,;")
        if part:
            names.append(part)
    names.append(game.name.replace("-", " "))
    return names


def name_matches(fname, names):
    ft = tokens(Path(fname).stem)
    for n in names:
        nt = tokens(n)
        if nt and ft[:len(nt)] == nt:
            nxt = ft[len(nt)] if len(ft) > len(nt) else ""
            if nxt.isdigit() and len(nxt) <= 2 and not nt[-1].isdigit():
                continue  # "Ys" must not match "Ys 2"
            return True
    return False


# dumps that aren't the Japanese original: bad dumps, hacks, trainers, fixes, other translations, other countries
# (the closing ] is not required: long names get cut, as in "... (Disk 1 of 4) [tr).zip")
NOT_ORIGINAL = re.compile(r"\[(?:b|h|t|tr|f)\d*\b|\((?:es|sp|ko|en|it|fr|de|pt|ru|ar|zh|br|pl)\)", re.I)


def disk_spec_ok(fname, text):
    """When the patch is for 'disk N' (or 'game disk N'), the file name must say so."""
    low = Path(fname).stem.lower()
    m = re.search(r"\b(?:(demo|game|opening|data) )?disk (\d+)", text, re.I)
    if m:
        label, n = (m.group(1) or "").lower(), m.group(2)
        if label:
            label = "(?:demo|opening)" if label in ("demo", "opening") else label
            return re.search(rf"{label}\s*dis[ck]\s*{n}\b", low) is not None
        k = re.search(r"\bdis[ck]\s*(\d+)\s*of\s*\d+", low)  # TOSEC "(Disk 2 of 3)" wins over "(Game Disk 1)"
        if k:
            return k.group(1) == n
        return re.search(rf"\bdis[ck]\s*{n}\b", low) is not None
    if re.search(r"\bgame disk\b", text, re.I):
        return "game disk" in low
    return None  # no disk named


def same_disk(name):
    """File name without dump flags and the Japanese language tag: alternative dumps of one disk share it."""
    return re.sub(r"\s*(\[[^\]]*\]|\((?:ja|jp)\))", "", Path(name).stem).strip().lower()


def file_ok(f, fname, desc, names):
    """Could fname be the original this patch file is for, judging by its name?"""
    if NOT_ORIGINAL.search(fname):
        return False
    if "demo" in tokens(Path(fname).stem) and "demo" not in desc.lower():
        return False
    rx = manifest().get("match", {}).get(rel(f))
    if rx and not re.search(rx, Path(fname).stem, re.I):
        return False
    return name_matches(fname, names)


class Progress:
    """One status line that updates in place on a terminal (a line every 15 s when the output is a file)."""

    def __init__(self, label, total):
        self.label, self.total, self.t0, self.last = label, total, time.time(), 0.0
        self.tty = sys.stdout.isatty()
        self.width = shutil.get_terminal_size((100, 20)).columns - 1

    def tick(self, n, extra=""):
        now = time.time()
        if now - self.last < (0.2 if self.tty else 15):
            return
        self.last = now
        msg = f"  {self.label} {n}/{self.total} ({100 * n // max(self.total, 1)}%)  {extra}"
        if self.tty:
            print("\r" + msg[:self.width].ljust(self.width), end="", flush=True)
        else:
            print(msg)

    def done(self, msg):
        if self.tty:
            print("\r" + " " * self.width + "\r", end="")
        print(f"  {msg} ({time.time() - self.t0:.0f} s)")


def scan(root):
    """Every ROM/disk/tape image under root, also inside .zip files, with its hashes."""
    found, skipped = [], []
    files = sorted(p for p in root.rglob("*") if p.is_file())
    prog = Progress("reading files", len(files))
    for i, p in enumerate(files, 1):
        prog.tick(i, p.name)
        ext = p.suffix.lower()
        try:
            if ext == ".zip":
                with zipfile.ZipFile(p) as z:
                    for n in z.namelist():
                        if n.lower().endswith(IMAGE_EXTS):
                            d = z.read(n)
                            found.append({"path": p, "member": n, "name": Path(n).name,
                                          "size": len(d), "hashes": all_hashes(d)})
            elif ext in IMAGE_EXTS:
                d = p.read_bytes()
                found.append({"path": p, "member": None, "name": p.name, "size": len(d), "hashes": all_hashes(d)})
            elif ext in (".7z", ".rar", ".lzh", ".lha", ".gz"):
                skipped.append(p)
        except (zipfile.BadZipFile, OSError) as e:
            skipped.append(p)
    prog.done(f"{len(files)} files read, {len(found)} ROM/disk/tape images found" +
              (f", {len(skipped)} archives skipped (only .zip is read)" if skipped else ""))
    return found, skipped


def load(item):
    if item["member"]:
        with zipfile.ZipFile(item["path"]) as z:
            return z.read(item["member"])
    return item["path"].read_bytes()


def main_patches():
    """(game, variant folder, patch file, description) for every patch that turns a Japanese
    original into the translation; optional extras, fixes for other versions and file patches are left out."""
    out = []
    for g in games():
        variants = sorted(p for p in (g / "patches").glob("*") if p.is_dir()) or [g / "patch"]
        for v in variants:
            for f in patch_files(v):
                d = describe(f)
                kind = d.split(":")[0].split(" (")[0].strip()
                if kind not in KIND_EXTS or SKIP_WORDS.search(d):
                    continue
                out.append((g, v, f, d, kind))
    return out


STATES = ("verified", "unverified", "skipped", "failed")


def make_summary(status, all_games):
    """Markdown table: per game, how many of your files were translated (verified/unverified),
    skipped or failed; then the games of this repo that nothing in the collection matched."""
    rows = ["| Game | Verified | Unverified | Skipped | Failed |", "|---|--:|--:|--:|--:|"]
    tot = dict.fromkeys(STATES, 0)
    for g in sorted(status):
        n = {s: len(status[g].get(s, ())) for s in STATES}
        for s in STATES:
            tot[s] += n[s]
        rows.append(f"| {g} | " + " | ".join(str(n[s] or "") for s in STATES) + " |")
    rows.append("| **total** (original files) | " + " | ".join(f"**{tot[s]}**" for s in STATES) + " |")
    missing = [g for g in all_games if g not in status]
    rows += ["", f"{len(status)} games found in the collection; {len(missing)} not found: " + ", ".join(missing)]
    return rows


def cmd_translate(args, dry_run):
    if not args:
        raise PatchError("usage: apply_patch.py translate <collection folder> [output folder]")
    src = Path(args[0]).expanduser()
    if not src.is_dir():
        raise PatchError(f"not a folder: {src}")
    dst = Path(args[1]).expanduser() if len(args) > 1 else ROOT / "translated"
    t0 = time.time()
    print(f"1/3 Scanning {src} ...")
    items, skipped = scan(src)
    by_hash = {}
    for it in items:
        for h in it["hashes"]:
            by_hash.setdefault(h, []).append(it)

    jobs = []  # (game, variant, patch, item, how)
    mias = []  # MIA patches: checked below, one pass over the disks
    patches = main_patches()
    print(f"2/3 Matching {len(patches)} patches of {len({p[0] for p in patches})} games against the images ...")
    for g, v, f, d, kind in patches:
        exts = KIND_EXTS[kind]
        exp = expected(f)
        if exp:
            hits = {id(it): it for h in exp[1] for it in by_hash.get(h, [])}
            for it in hits.values():
                jobs.append((g, v, f, it, "verified: hash matches " + exp[0]))
            continue
        if f.suffix.lower() == ".mia":
            patch = f.read_bytes()
            mias.append((g, v, f, d, exts, game_names(g), patch, len(read_mia(patch)[1])))
            continue
        names = game_names(g)
        cands = [it for it in items if it["name"].lower().endswith(exts) and file_ok(f, it["name"], d, names)]
        note = ""
        if "MSX2 version" in d or "MSX1 version" in d:
            want, other = ("msx2", "msx1") if "MSX2 version" in d else ("msx1", "msx2")
            cands = [it for it in cands if other not in tokens(it["name"])]
            if any(want not in tokens(it["name"]) for it in cands):
                note = "; the file name doesn't say MSX1 or MSX2, so both patches were applied: try both"
        spec = [disk_spec_ok(it["name"], d) for it in cands]
        if any(s is not None for s in spec):
            cands = [it for it, s in zip(cands, spec) if s]
        elif kind == "DSK" and len({same_disk(it["name"]) for it in cands}) > 1:
            # several different disks of this game and nothing says which one: don't guess
            for it in cands:
                jobs.append((g, v, f, it, "SKIPPED: several disks match the name; apply by hand"))
            continue
        for it in cands:
            jobs.append((g, v, f, it, "unverified: matched by file name only (no hash known)" + note))
    print(f"  {len(jobs)} matches by hash or name")

    if mias:
        disks = [it for it in items if it["name"].lower().endswith(KIND_EXTS["DSK"])
                 and not NOT_ORIGINAL.search(it["name"])]
        prog = Progress("disks checked", len(disks))
        found = 0
        for i, it in enumerate(disks, 1):
            prog.tick(i, it["name"])
            data = None
            for g, v, f, d, exts, names, patch, n in mias:
                by_files = n >= 3 and rel(f) not in manifest().get("match", {})
                if not by_files and not file_ok(f, it["name"], d, names):
                    continue
                data = data or load(it)
                try:
                    apply_mia_image(data, patch, f.name, quiet=True, aliases=mia_aliases(f.name))
                except (PatchError, IndexError, ValueError, struct.error, ZeroDivisionError):
                    continue  # not this disk, or not a readable FAT12 disk
                jobs.append((g, v, f, it, f"verified: all {n} files the patch changes are on the disk"))
                found += 1
        prog.done(f"{len(mias)} MIA patches tried on {len(disks)} disk images: {found} matches")
    jobs.sort(key=lambda j: (j[0].name, j[2].name, str(j[3]["path"])))

    if not jobs:
        print("No file in the collection matches a patch.")
        return
    report = ["# Translated files", "",
              f"Collection: `{src}`  ", "Made by `apply_patch.py translate`. Files marked *unverified* were matched by "
              "name only: no hash for the original is known, so check them in an emulator.", "",
              "| Game | Patch | Original | Result | Check |", "|---|---|---|---|---|"]
    done = 0
    status = {}  # game -> {state: set of originals}
    print(f"3/3 {'Patch jobs found (dry run, nothing is written)' if dry_run else 'Writing translated files to ' + str(dst)}:")
    w = len(str(len(jobs)))
    for i, (g, v, f, it, how) in enumerate(jobs, 1):
        num = f"[{i:>{w}}/{len(jobs)}]"
        state = how.split(":")[0].lower()
        origin = f"{it['path'].relative_to(src)}" + (f" → {it['member']}" if it["member"] else "")
        stem = Path(it["path"]).stem if it["member"] else Path(it["name"]).stem
        ext = Path(it["name"]).suffix
        out = dst / g.name / v.name / f"{stem} [{f.stem}]{ext}"
        line = f"| {g.name} | `{f.relative_to(ROOT)}` | `{origin}`"
        if how.startswith("SKIPPED"):
            print(f"{num} {g.name}: {f.name} <- {origin}: {how}")
            report.append(line + f" | | {how} |")
            status.setdefault(g.name, {}).setdefault("skipped", set()).add(origin)
            continue
        print(f"{num} {g.name}: {f.name} <- {origin} ({how.split(':')[0]})", flush=True)
        if dry_run:
            status.setdefault(g.name, {}).setdefault(state, set()).add(origin)
            continue
        try:
            data = load(it)
            k = f.suffix.lower()
            res = (apply_ips(data, f.read_bytes(), f.name) if k == ".ips" else
                   apply_bps(data, f.read_bytes(), f.name) if k == ".bps" else
                   apply_mia_image(data, f.read_bytes(), f.name, quiet=True, aliases=mia_aliases(f.name)))
        except PatchError as e:
            print(f"    failed: {e}")
            report.append(line + f" | | FAILED: {e} |")
            status.setdefault(g.name, {}).setdefault("failed", set()).add(origin)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res)
        done += 1
        status.setdefault(g.name, {}).setdefault(state, set()).add(origin)
        report.append(line + f" | `{out.relative_to(dst)}` | {how} |")
    summary = make_summary(status, [g.name for g in games()])
    print("\n" + "\n".join(summary))
    took = f"{time.time() - t0:.0f} s"
    if dry_run:
        print(f"\n{len(jobs)} patch jobs (dry run: nothing written), {took}")
        return
    dst.mkdir(parents=True, exist_ok=True)
    report[5:5] = ["## Summary", ""] + summary + ["", "## Every patch job", ""]
    (dst / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\n{done} translated files written to {dst} in {took}; see {dst / 'REPORT.md'}")


# --------------------------------------------------------------------------- commands
def games():
    return sorted(p.parent for p in ROOT.glob("*/README.md") if (p.parent / "patches").is_dir()
                  or (p.parent / "patch").is_dir())


def patch_files(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in PATCH_EXTS)


def cmd_list(args):
    if not args:
        for g in games():
            title = (g / "README.md").read_text(errors="replace").splitlines()[0].lstrip("# ").strip()
            print(f"{g.name:45} {title}")
        return
    g = Path(args[0])
    if not g.is_dir():
        g = ROOT / args[0].strip("/")
    g = g.resolve()
    if not g.is_dir():
        raise PatchError(f"no game folder {args[0]}; run '{Path(sys.argv[0]).name} list' to see them")
    for v in sorted(p for p in (g / "patches").glob("*") if p.is_dir()) or [g / "patch"]:
        print(f"{v.relative_to(ROOT)}/")
        files = patch_files(v)
        width = max((len(str(f.relative_to(v))) for f in files), default=0)
        for f in files:
            kind, _, note = describe(f).partition(" ")
            kind = kind.rstrip(":")
            print(f"    {str(f.relative_to(v)):{width}}  [{kind}] {note.lstrip(': ')}".rstrip())
        if not files:
            others = [f.name for f in v.rglob("*") if f.suffix.lower() in (".com", ".rcd")]
            print("    (no IPS/BPS/MIA file: " + (", ".join(others) + " run on the MSX or with the included tool; "
                                                   if others else "") + "see the readme)")


def resolve_patch(arg):
    p = Path(arg)
    if not p.exists():
        p = ROOT / arg
    if not p.exists():
        raise PatchError(f"patch not found: {arg}")
    if p.is_dir():
        files = patch_files(p)
        if len(files) != 1:
            listing = "\n    ".join(str(f.relative_to(ROOT)) for f in files) or "(none)"
            raise PatchError(f"{arg} holds {len(files)} patch files; name the one to apply:\n    {listing}")
        p = files[0]
    if p.suffix.lower() not in PATCH_EXTS:
        raise PatchError(f"{p.name}: unsupported patch type (IPS, BPS and MIA are supported)")
    return p.resolve()


def cmd_apply(args, force):
    if len(args) not in (2, 3):
        raise PatchError("usage: apply_patch.py <patch> <input> [output]  (see --help)")
    patch_path = resolve_patch(args[0])
    inp = Path(args[1])
    if not inp.exists():
        raise PatchError(f"input not found: {inp}")
    kind = patch_path.suffix.lower()
    patch = patch_path.read_bytes()
    print(f"Patch: {patch_path.relative_to(ROOT) if ROOT in patch_path.parents else patch_path}")

    if inp.is_dir():
        if kind != ".mia":
            raise PatchError("a folder can only be the input of a .mia patch; give a ROM or disk image")
        out = Path(args[2]) if len(args) == 3 else inp.with_name(f"{inp.name} [{patch_path.stem}]")
        if out.exists():
            raise PatchError(f"output already exists: {out}")
        apply_mia_folder(inp, out, patch, patch_path.name)
        print(f"Done: {out}")
        return

    data, inner = read_input(inp)
    check_hashes(data, patch_path, force)
    if kind == ".ips":
        result = apply_ips(data, patch, patch_path.name)
    elif kind == ".bps":
        result = apply_bps(data, patch, patch_path.name)
    else:
        result = apply_mia_image(data, patch, patch_path.name, aliases=mia_aliases(patch_path.name))

    stem, ext = Path(inner).stem, Path(inner).suffix or ".rom"
    out = Path(args[2]) if len(args) == 3 else inp.with_name(f"{stem} [{patch_path.stem}]{ext}")
    if out.resolve() == inp.resolve():
        raise PatchError("the output would overwrite the input; choose another output name")
    if out.exists() and not force:
        raise PatchError(f"output already exists: {out} (delete it or use --force)")
    out.write_bytes(result)
    print(f"Done: {out}\n  {len(result)} bytes, MD5 {hashlib.md5(result).hexdigest()}, "
          f"SHA-1 {hashlib.sha1(result).hexdigest()}")


def main(argv):
    sys.stdout.reconfigure(line_buffering=True)
    force = "--force" in argv
    args = [a for a in argv if a != "--force"]
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    try:
        if args[0] == "list":
            cmd_list(args[1:])
        elif args[0] == "translate":
            cmd_translate([a for a in args[1:] if a != "--dry-run"], "--dry-run" in args)
        else:
            cmd_apply(args, force)
    except PatchError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        raise
    except (OSError, IndexError, struct.error) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:  # output piped into head, less...
        sys.stderr.close()
        sys.exit(0)
