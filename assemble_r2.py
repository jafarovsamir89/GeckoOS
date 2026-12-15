#!/usr/bin/env python3
"""Assemble the tested-input Gecko R1 image with the verified R2 boot payload.
No raw disks, no changes to partitions or original file. Not hardware tested.
"""
import argparse
import hashlib
import pathlib
import shutil
import stat
import struct
import sys
import zlib

BASE_SIZE = 1073741824
BASE_SHA = "c76f2ac700156619e26ecba41b6cacd4463c5ec51623803f2bf39b10a6f8f0e5"
R1_SHA = "bf59073779c34ca127b646fbc6d7403ffb72b076b4ea9852ab16899fb2b02eda"
R2_SHA = "755b136883f95fbf2ee75ab7b436446c0c3ba7142e3609b7c839f8932c563d1a"
DTB_SHA = "58c9d6514a5071fc3f2a7343ab2591628b7220547f1b4ebe37b92a9f0289e9bc"
OFF = 0x5400000
LIMIT = 0x8000000
CHUNK = 4 * 1024 * 1024

def fail(msg):
    raise ValueError(msg)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def file_digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
        return h.hexdigest()

def boot_info(data, expect_r2):
    if data[:8] != b"ANDROID!":
        fail("Android boot signature missing")
    k, ka, r, ra, s, sa, t, page, ver, os = struct.unpack_from("<10I", data, 8)
    if (ka, r, s, page, ver) != (0x40008000, 0, 0, 2048, 0) or k < 1024:
        fail("Unexpected boot header")
    size = page + ((k + page - 1) // page) * page
    if size > len(data):
        fail("Truncated boot image")
    payload = data[page:page+k]
    dtb = payload[-24746:]
    if dtb[:4] != b"\xd0\x0d\xfe\xed" or digest(dtb) != DTB_SHA:
        fail("Panel 2 DTB hash mismatch")
    pos = payload.find(b"\x1f\x8b\x08")
    if pos < 0:
        fail("Missing compressed kernel")
    raw = zlib.decompress(payload[pos:-len(dtb)], 31)
    if b"Linux version 7.2.9" not in raw or b"Gecko R1: stock LCD sequence completed" not in raw:
        fail("Unexpected kernel version or missing R1 marker")
    if (b"Gecko R2: continuous DSI clock" in raw) != expect_r2:
        fail("Unexpected R2 marker")
    return size

def compare_range(a, b, start, end):
    a.seek(start)
    b.seek(start)
    while start < end:
        n = min(CHUNK, end-start)
        if a.read(n) != b.read(n):
            fail("Unexpected modification outside kernel slot")
        start += n

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r1", type=pathlib.Path)
    parser.add_argument("r2_boot", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    args = parser.parse_args()
    for path in (args.r1, args.r2_boot):
        if not stat.S_ISREG(path.stat().st_mode):
            fail("Use regular image files, not storage devices")
    if args.output.exists() or args.output.is_symlink():
        fail("Output already exists")
    if args.r1.stat().st_size != BASE_SIZE or file_digest(args.r1) != BASE_SHA:
        fail("R1 full image differs from the exact saved Gecko R1 image")
    boot = args.r2_boot.read_bytes()
    if digest(boot) != R2_SHA or boot_info(boot, True) != len(boot):
        fail("R2 boot checksum or size mismatch")
    with args.r1.open("rb") as f:
        f.seek(OFF)
        slot = f.read(LIMIT-OFF)
    old = boot_info(slot, False)
    if digest(slot[:old]) != R1_SHA:
        fail("Unexpected R1 boot checksum")
    end = OFF + max(old, len(boot))
    if end > LIMIT or any(slot[old:len(boot)]):
        fail("R2 would overwrite non-empty space")
    try:
        with args.r1.open("rb") as a, args.output.open("xb") as b:
            shutil.copyfileobj(a, b, CHUNK)
        with args.output.open("r+b") as b:
            b.seek(OFF)
            b.write(boot)
            b.write(b"\0" * (end-OFF-len(boot)))
        with args.r1.open("rb") as a, args.output.open("rb") as b:
            compare_range(a, b, 0, OFF)
            compare_range(a, b, end, BASE_SIZE)
            b.seek(OFF)
            if b.read(len(boot)) != boot or any(b.read(end-OFF-len(boot))):
                fail("Output boot verification failed")
        if args.output.stat().st_size != BASE_SIZE:
            fail("Output size changed")
    except Exception:
        args.output.unlink(missing_ok=True)
        raise
    print(f"Verified: only {OFF:#x}..{end:#x} (exclusive) may differ")
    print(f"SHA256: {file_digest(args.output)}")

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, zlib.error, struct.error) as exc:
        sys.exit(str(exc))
