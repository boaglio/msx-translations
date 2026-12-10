<# : batch part - cmd.exe runs this, PowerShell sees a comment
@echo off
rem Labyrinth (MSX2, Pack-In-Video 1987) - English translation patcher for Windows
rem
rem usage: drag the original Japanese ROM (.rom or .zip) onto this file,
rem        or run:  apply_patch.bat "Labyrinth, The (1987)(Pack In Video)(ja).rom" [output.rom]
rem
rem Needs only Windows PowerShell (included in Windows 7 SP1 and later).
setlocal
set "LABY_IN=%~1"
set "LABY_OUT=%~2"
set "LABY_HERE=%~dp0"
set "LABY_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText($env:LABY_BAT))" 2>&1
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
#>

# ---- PowerShell part -------------------------------------------------------
$ErrorActionPreference = 'Stop'
$OrigSize = 262144
$OrigMd5  = '6258d916a2e8a44dcc571fa3dd26bd3c'
$OrigSha1 = '13c59dd8f7320856b15c834038af3c846db33e4e'
$NewSize  = 524288
$NewMd5   = '57a127addef9efd5411139f6dc2c1bf2'
$NewSha1  = '59a41c1a35f4e3e8a8e3d101d1850203cac73594'

function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }
function HashOf($bytes, $alg) {
    $h = [Security.Cryptography.HashAlgorithm]::Create($alg)
    ([BitConverter]::ToString($h.ComputeHash($bytes)) -replace '-', '').ToLower()
}

$here  = $env:LABY_HERE
$in    = $env:LABY_IN
$out   = $env:LABY_OUT
$patch = Join-Path $here 'patch\Labyrinth_EN.ips'

if (-not $in) {
    Write-Host 'Drag the original Japanese ROM (.rom or .zip) onto apply_patch.bat,'
    Write-Host 'or run: apply_patch.bat "<rom or zip>" [output.rom]'
    exit 1
}
if (-not (Test-Path -LiteralPath $in -PathType Leaf)) { Fail "file not found: $in" }
if (-not (Test-Path -LiteralPath $patch -PathType Leaf)) { Fail "patch not found: $patch" }
$in = (Resolve-Path -LiteralPath $in).Path
if (-not $out) { $out = Join-Path (Split-Path $in) 'Labyrinth (1987)(Pack-In-Video)(en).rom' }
if ([IO.Path]::GetFullPath($out) -eq $in) { Fail 'output would overwrite the input; choose another output name' }

# read the ROM, from a .zip if needed
$raw = [IO.File]::ReadAllBytes($in)
if ($raw.Length -ge 4 -and $raw[0] -eq 0x50 -and $raw[1] -eq 0x4B -and $raw[2] -eq 3 -and $raw[3] -eq 4) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($in)
    try {
        $entries = @($zip.Entries | Where-Object { $_.Name -match '\.(rom|mx2|bin)$' })
        if ($entries.Count -ne 1) { Fail "the zip must contain exactly one ROM file (found $($entries.Count))" }
        Write-Host "Reading $($entries[0].FullName) from $in"
        $ms = New-Object IO.MemoryStream
        $s = $entries[0].Open(); $s.CopyTo($ms); $s.Close()
        $rom = $ms.ToArray()
    } finally { $zip.Dispose() }
} else {
    $rom = $raw
}

$md5 = HashOf $rom 'MD5'; $sha1 = HashOf $rom 'SHA1'
if ($md5 -eq $NewMd5) { Fail 'this ROM is already the English version, nothing to do' }
if ($rom.Length -ne $OrigSize -or $md5 -ne $OrigMd5 -or $sha1 -ne $OrigSha1) {
    Fail ("this is not the expected ROM.`n" +
          "  expected: Labyrinth, The (1987)(Pack In Video)(ja).rom`n" +
          "            $OrigSize bytes, MD5 $OrigMd5, SHA-1 $OrigSha1`n" +
          "  got:      $($rom.Length) bytes, MD5 $md5, SHA-1 $sha1`n" +
          "  (a headered, trimmed or already modified dump will not work)")
}
Write-Host "Original ROM OK (MD5 $md5)"

# apply the IPS patch
$p = [IO.File]::ReadAllBytes($patch)
if ([Text.Encoding]::ASCII.GetString($p, 0, 5) -ne 'PATCH') { Fail "invalid IPS file: $patch" }
$data = New-Object byte[] $NewSize
[Array]::Copy($rom, $data, $rom.Length)
$i = 5
while (-not ($p[$i] -eq 0x45 -and $p[$i+1] -eq 0x4F -and $p[$i+2] -eq 0x46)) {
    if ($i + 5 -gt $p.Length) { Fail 'truncated IPS file' }
    $off = ([int]$p[$i] -shl 16) -bor ([int]$p[$i+1] -shl 8) -bor $p[$i+2]
    $n   = ([int]$p[$i+3] -shl 8) -bor $p[$i+4]
    $i += 5
    if ($n -eq 0) {
        $n = ([int]$p[$i] -shl 8) -bor $p[$i+1]
        $chunk = New-Object byte[] $n
        for ($k = 0; $k -lt $n; $k++) { $chunk[$k] = $p[$i+2] }
        $i += 3
    } else {
        $chunk = New-Object byte[] $n
        [Array]::Copy($p, $i, $chunk, 0, $n)
        $i += $n
    }
    if ($off + $n -gt $data.Length) { Fail 'patch record outside the expected ROM size' }
    [Array]::Copy($chunk, 0, $data, $off, $n)
}
$result = $data

if ($result.Length -ne $NewSize -or (HashOf $result 'MD5') -ne $NewMd5 -or (HashOf $result 'SHA1') -ne $NewSha1) {
    Fail 'the patched ROM does not have the expected checksum; nothing was written'
}
[IO.File]::WriteAllBytes($out, $result)
Write-Host "Written: $out ($NewSize bytes, MD5 $NewMd5)" -ForegroundColor Green
Write-Host 'Load it with the Konami mapper (without SCC) in your emulator.'
exit 0
