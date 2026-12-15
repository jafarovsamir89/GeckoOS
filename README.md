# GeckoOS — experimental A33 Gecko LCD fix

Target: GA36-MB Allwinner A33 Gecko, based on goodluckOS 0.1.0.
This public repository contains patch/assembly code only, not the owner's original SD dump or a full proprietary firmware image.

## Status (2026-12-15)

- R1: stock JD9366 LCD register sequence, kernel built successfully; owner reported screen failure.
- R2: preserves the R1 command table and changes only the DSI clock flag for panel 2. [Successful build](https://github.com/jafarovsamir89/GeckoOS/actions/runs/48456121902). Hardware testing still pending.
- The R2 build artifact is an Android boot image, **not a full microSD image**.
- A complete 1 GiB test image was assembled privately from the owner's exact R1 SD image and verified R2 boot payload. The bootloader and every byte outside the kernel replacement range stayed identical; its SHA-256 is `916a496da65843efb2d433a1985d022f0edb61e7b5c057779694da954bb70511`. This is a byte-level validation, not proof that the display works.

## Reproduce local assembly

Download the [R2 kernel artifact](https://github.com/jafarovsamir89/GeckoOS/actions/runs/48456121902/artifacts/16359931295) and extract it. Given the exact previously assembled owner R1 image, run:

```
python assemble_r2.py goodluckOS-Gecko-R1.img android_boot_a33_panel2.img goodluckOS-Gecko-R2.img
```

The helper requires the original 1 GiB R1 file and checks both input SHA-256 hashes, Android boot format, kernel version, patch markers, exact Panel 2 DTB, and byte-for-byte preservation outside the boot region. It rejects wrong images and existing output paths. It does not write to devices.

Flash only the resulting full IMG to a **spare** microSD and keep the original card/dump. Do not expand HOME until the screen is verified. Test with the battery connected. Allow up to two minutes to boot. If the screen is blank, check USB OTG serial enumeration and capture:

```sh
dmesg | grep -Ei 'Gecko|jd9366|dsi|drm|panel|regulator|error'
```

USB console credentials for goodluckOS: root/root. See [upstream instructions](https://github.com/CodeZombie/goodluckOS#usb-tty).

## Upstream investigation

- [Issue #104](https://github.com/CodeZombie/goodluckOS/issues/104): a V1.1 A33 owner reported 0.0.1 Variant A worked, 0.1.0 panel 1 black, and panel 2 striped; a commenter resolved similar symptoms by using Firmware Builder with the correct stock dump. This is not evidence R2 works.
- [Issue #105](https://github.com/CodeZombie/goodluckOS/issues/105) reports v0.0.1 working on an identified A33 Gecko.
- [Issue #10](https://github.com/CodeZombie/goodluckOS/issues/10): upstream observed intermittent DCS probe timeouts under USB-only power; using the battery stopped their intermittent failures.
- The upstream JD9366 driver (0.1.0 and main) and checked forks alvesmaicon/goodluckOS, Eeman1113/FakeR36S-OS, gabs-1198/boasorteOS and Negal75/goodluckOS had the same driver blob at inspection time. No Gecko-specific new LCD fix found in those revisions.
- [Debianator](https://github.com/Bepok/Debianator/releases/tag/v1.1.1) is an independent full-image alternative with a tested V1.0 and owner-reported V1.1 boot; it has a different panel driver. Exact Gecko hardware compatibility is unconfirmed.
- [Prugo](https://github.com/prucho2/Prugo-R36S-Firmware) targets Gaminja Batocera and SC3051, not this JD9366 Gecko. Do not treat it as a compatible image.

Upstream: https://github.com/CodeZombie/goodluckOS
