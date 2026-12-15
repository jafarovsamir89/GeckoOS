"""Verify a Gecko R3 boot image and optionally stitch it into an exact R2 IMG."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import zlib

R2_FULL = "916a496da65843efb2d433a1985d022f0edb61e7b5c057779694da954bb70511"
R2_BOOT = "755b136883f95fbf2ee75ab7b436446c0c3ba7142e3609b7c839f8932c563d1a"
PANEL2_DTB = "58c9d6514a5071fc3f2a7343ab2591628b7220547f1b4ebe37b92a9f0289e9bc"
BOOT_OFFSET = 0x5400000
ROOT_OFFSET = 0x8000000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_boot(data, marker):
    if data[:8] != b"ANDROID!":
        raise ValueError("Missing Android boot header")
    size, address, ramdisk, _, second, _, _, page, version, _ = struct.unpack_from("<10I", data, 8)
    if (address, ramdisk, second, page, version) != (0x40008000, 0, 0, 2048, 0):
        raise ValueError("Unexpected Android v0 boot fields")
    end = page + (size + page - 1) // page * page
    if size < 1024 or end > len(data) or end > ROOT_OFFSET - BOOT_OFFSET:
        raise ValueError("Kernel would exceed boot slot")
    payload = data[page:page + size]
    dtb = payload[-24746:]
    if struct.unpack_from(">II", dtb) != (0xD00DFEED, len(dtb)) or sha(dtb) != PANEL2_DTB:
        raise ValueError("Appended DTB differs from the verified R2 Panel 2 DTB")
    gzip_offset = payload.find(b"\x1f\x8b\x08")
    if gzip_offset < 0:
        raise ValueError("Missing gzip kernel")
    kernel = zlib.decompress(payload[gzip_offset:-len(dtb)], 31)
    if b"Linux version 7.2.9" not in kernel or marker not in kernel:
        raise ValueError("Expected kernel version or patch marker missing")
    return end


def assemble(base, output, boot):
    if base.stat().st_size != 1 << 30 or file_sha(base) != R2_FULL:
        raise ValueError("Base IMG must match the exact 1 GiB R2 image")
    with base.open("rb") as stream:
        stream.seek(BOOT_OFFSET)
        slot = stream.read(ROOT_OFFSET - BOOT_OFFSET)
        stream.seek(ROOT_OFFSET + 1024 + 56)
        if stream.read(2) != b"\x53\xef":
            raise ValueError("No ext4 superblock magic at expected rootfs")
    old_size = validate_boot(slot, b"Gecko R2: continuous DSI clock")
    if sha(slot[:old_size]) != R2_BOOT or any(slot[old_size:len(boot)]):
        raise ValueError("R2 boot checksum mismatch or R3 would overwrite occupied space")
    end = max(old_size, len(boot))
    expected = boot.ljust(end, b"\0")
    created = False
    try:
        with output.open("xb") as dst, base.open("rb") as src:
            created = True
            shutil.copyfileobj(src, dst, 4 << 20)
            dst.seek(BOOT_OFFSET)
            dst.write(expected)
            dst.flush()
            os.fsync(dst.fileno())
        with output.open("rb") as dst, base.open("rb") as src:
            remaining = 1 << 30
            while remaining:
                pos = src.tell()
                n = min(4 << 20, remaining)
                actual, original = dst.read(n), src.read(n)
                start = max(BOOT_OFFSET, pos)
                stop = min(BOOT_OFFSET + end, pos + n)
                if start < stop:
                    original = (original[:start-pos]
                                + expected[start-BOOT_OFFSET:stop-BOOT_OFFSET]
                                + original[stop-pos:])
                if len(actual) != n or actual != original:
                    raise ValueError(f"Image verification failed at offset {pos:#x}")
                remaining -= n
        print(f"IMG SHA256 {file_sha(output)}")
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path)
    parser.add_argument("--assemble", nargs=2, type=Path, metavar=("R2_IMG", "R3_IMG"))
    parser.add_argument("--selected", action="store_true", help="verify the selected-table variant")
    args = parser.parse_args()
    boot = args.boot.read_bytes()
    marker = (b"Gecko R3 selected: U-Boot LCD sequence completed" if args.selected
              else b"Gecko R3 handoff: preserved boot panel")
    if validate_boot(boot, marker) != len(boot):
        raise ValueError("Unexpected trailing boot data")
    print(f"Verified Android v0, Linux 7.2.9, Panel 2 DTB, and R3 marker. Boot bytes {len(boot)}")
    print(f"Boot SHA256 {sha(boot)}")
    if args.assemble:
        assemble(*args.assemble, boot)


if __name__ == "__main__":
    main()
