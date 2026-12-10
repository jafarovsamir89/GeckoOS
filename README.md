# GeckoOS — Gecko R1

Experimental LCD initialization fix for GA36-MB Allwinner A33 Gecko, based on goodluckOS 0.1.0. Hardware testing pending. This public repository deliberately contains no original SD-card dumps or complete proprietary firmware images.

The GitHub Actions build compiles a replacement Android boot image for A33 Panel 2. Do not flash the boot image itself as an SD-card image. Use the included Windows image-assembly helper with the exact original Panel 2 IMG, then flash the resulting full image onto a spare card.

Upstream: https://github.com/CodeZombie/goodluckOS
