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


def apply_mia_image(img, patch, name):
    title, entries = read_mia(patch, name)
    fs = Fat12(img)
    print(f"MIA archive: {title}")
    for kind, a, b in entries:
        hits = fs.find(dos_name(a))
        if not hits:
            raise PatchError(f"{show(a)} is not on this disk: check that it is the disk the readme asks for")
        if len(hits) > 1:
            raise PatchError(f"{show(a)} is on this disk more than once; can't tell which one to patch")
        if kind == "rename":
            fs.img[hits[0]:hits[0] + 11] = dos_name(b)
            print(f"  renamed {show(a)} -> {show(b)}")
        else:
            old = fs.read(hits[0])
            new = apply_ips(old, b, show(a))
            fs.write(hits[0], new)
            print(f"  patched {show(a)} ({len(old)} -> {len(new)} bytes)")
    return bytes(fs.img)


def apply_mia_folder(src, dst, patch, name):
    title, entries = read_mia(patch, name)
    print(f"MIA archive: {title}")
    shutil.copytree(src, dst)
    files = {p.name.upper(): p for p in dst.rglob("*") if p.is_file()}
    for kind, a, b in entries:
        key = show(a).upper()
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
        m = re.search(r"(?:disk|disc)\s*(\d+)", f.stem, re.I) or re.search(r"(\d+)(?!.*\d)", f.stem)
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


def describe(f):
    """What a patch file applies to, e.g. 'DSK: disk 2' or 'ROM'."""
    global _MANIFEST
    if _MANIFEST is None:
        m = ROOT / "patch_inputs.json"
        _MANIFEST = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    try:
        key = f.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        key = None
    if key in _MANIFEST:
        return _MANIFEST[key]
    s = f.suffix.lower()
    if s == ".mia":
        return "DSK: patches the files inside the disk (or a folder of its files)"
    if s == ".bps":
        p = f.read_bytes()
        pos, vals = 4, []
        for _ in range(1):
            data, shift = 0, 1
            while True:
                x = p[pos]
                pos += 1
                data += (x & 0x7F) * shift
                if x & 0x80:
                    break
                shift <<= 7
                data += shift
            vals.append(data)
        size = vals[0]
        crc = struct.unpack("<I", p[-12:-8])[0]
        return f"{'DSK' if size in DISK_SIZES else 'ROM'} ({size} bytes, CRC32 {crc:08x})"
    kind, names = input_kind(f.parent)
    if kind:
        target = target_dump(f)
        if target and target[0] != "(unnamed dump)":
            return f"{kind}: {target[0]}"
        n = len(names)
        return kind + (f": {names[0]}" if n == 1 else f" ({n} dumps listed in romhacking_info.txt)" if n else "")
    return "unknown: see the readme"


def check_hashes(data, patch_path, force):
    ds = dumps(patch_path.parent)
    if not any(h for _, h in ds):
        return
    mine = {("md5", hashlib.md5(data).hexdigest()), ("sha1", hashlib.sha1(data).hexdigest()),
            ("crc32", f"{zlib.crc32(data):08x}")}
    target = target_dump(patch_path)
    if target and target[1]:
        if mine & target[1]:
            print(f"The input matches the expected dump: {target[0]}")
            return
        msg = f"the input isn't the dump this patch expects:\n    {target[0]}"
    else:
        hit = [n for n, h in ds if mine & h]
        if hit:
            print(f"The input matches a dump listed for this patch: {hit[0]}")
            return
        print("NOTE: the input doesn't match any dump listed in romhacking_info.txt, which may not list"
              " every disk.\n  Check the patch readme if the result doesn't work.")
        return
    msg += (f"\n  input MD5 {hashlib.md5(data).hexdigest()}, SHA-1 {hashlib.sha1(data).hexdigest()}"
            "\n  (hashes in romhacking_info.txt)")
    if force:
        print("WARNING: " + msg + "\n  going on anyway (--force)")
    else:
        raise PatchError(msg + "\n  use --force to apply it anyway")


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
        result = apply_mia_image(data, patch, patch_path.name)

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
