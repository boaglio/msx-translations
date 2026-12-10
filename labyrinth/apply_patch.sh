#!/usr/bin/env bash
# Labyrinth (MSX2, Pack-In-Video 1987) - English translation patcher for Linux/macOS
#
# usage: ./apply_patch.sh <original Japanese ROM (.rom or .zip)> [output.rom]
#
# Checks that the input is the expected Japanese ROM, applies patch/Labyrinth_EN.ips
# and verifies the result. Requires python3 (preinstalled on most distributions).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PATCH="$HERE/patch/Labyrinth_EN.ips"

ORIG_SIZE=262144
ORIG_MD5="6258d916a2e8a44dcc571fa3dd26bd3c"
ORIG_SHA1="13c59dd8f7320856b15c834038af3c846db33e4e"
NEW_SIZE=524288
NEW_MD5="57a127addef9efd5411139f6dc2c1bf2"
NEW_SHA1="59a41c1a35f4e3e8a8e3d101d1850203cac73594"

die() { echo "ERROR: $*" >&2; exit 1; }

[ $# -ge 1 ] || { sed -n '4p' "$0" | sed 's/^# //'; exit 1; }
IN="$1"
OUT="${2:-$(dirname "$IN")/Labyrinth (1987)(Pack-In-Video)(en).rom}"

command -v python3 >/dev/null || die "python3 is required (install it with your package manager)"
[ -f "$IN" ] || die "file not found: $IN"
[ -f "$PATCH" ] || die "patch not found: $PATCH"
[ "$(cd "$(dirname "$IN")" && pwd)/$(basename "$IN")" != "$(cd "$(dirname "$OUT")" 2>/dev/null && pwd)/$(basename "$OUT")" ] \
  || die "output would overwrite the input; choose another output name"

python3 -I - "$IN" "$OUT" "$PATCH" "$ORIG_SIZE" "$ORIG_MD5" "$ORIG_SHA1" "$NEW_SIZE" "$NEW_MD5" "$NEW_SHA1" <<'PY'
import sys, hashlib, zipfile

inp, out, patch = sys.argv[1:4]
orig_size, orig_md5, orig_sha1 = int(sys.argv[4]), sys.argv[5], sys.argv[6]
new_size, new_md5, new_sha1 = int(sys.argv[7]), sys.argv[8], sys.argv[9]

def fail(msg):
    print('ERROR: ' + msg, file=sys.stderr); sys.exit(1)

# read the ROM, from a .zip if needed
if zipfile.is_zipfile(inp):
    with zipfile.ZipFile(inp) as z:
        roms = [n for n in z.namelist() if n.lower().endswith(('.rom', '.mx2', '.bin'))]
        if len(roms) != 1:
            fail('the zip must contain exactly one ROM file, found: %s' % (roms or 'none'))
        print('Reading %s from %s' % (roms[0], inp))
        rom = z.read(roms[0])
else:
    rom = open(inp, 'rb').read()

md5 = hashlib.md5(rom).hexdigest()
sha1 = hashlib.sha1(rom).hexdigest()

if md5 == new_md5:
    fail('this ROM is already the English version, nothing to do')
if len(rom) != orig_size or md5 != orig_md5 or sha1 != orig_sha1:
    fail('this is not the expected ROM.\n'
         '  expected: Labyrinth, The (1987)(Pack In Video)(ja).rom\n'
         '            %d bytes, MD5 %s, SHA-1 %s\n'
         '  got:      %d bytes, MD5 %s, SHA-1 %s\n'
         '  (a headered, trimmed or already modified dump will not work)'
         % (orig_size, orig_md5, orig_sha1, len(rom), md5, sha1))
print('Original ROM OK (MD5 %s)' % md5)

# apply the IPS patch
p = open(patch, 'rb').read()
if p[:5] != b'PATCH':
    fail('invalid IPS file: ' + patch)
data = bytearray(rom)
i = 5
while p[i:i + 3] != b'EOF':
    if i + 5 > len(p):
        fail('truncated IPS file')
    off = int.from_bytes(p[i:i + 3], 'big')
    n = int.from_bytes(p[i + 3:i + 5], 'big')
    i += 5
    if n == 0:  # RLE record
        n = int.from_bytes(p[i:i + 2], 'big')
        chunk = p[i + 2:i + 3] * n
        i += 3
    else:
        chunk = p[i:i + n]
        i += n
    if len(data) < off + n:
        data += bytes(off + n - len(data))
    data[off:off + n] = chunk

if (len(data) != new_size or hashlib.md5(data).hexdigest() != new_md5
        or hashlib.sha1(data).hexdigest() != new_sha1):
    fail('the patched ROM does not have the expected checksum; nothing was written')

with open(out, 'wb') as f:
    f.write(data)
print('Written: %s (%d bytes, MD5 %s)' % (out, len(data), new_md5))
print('Load it with the Konami mapper (without SCC), e.g.:')
print('  openmsx -machine <MSX2 machine> -carta "%s" -romtype Konami' % out)
PY
