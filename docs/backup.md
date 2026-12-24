# Backup

Create a full backup before changing anything. `backup/` is ignored by git: the files contain
device identity, SSH host keys and Wi-Fi credentials. **Never publish them.**

## Contents

| Image | Start sector | Content |
|---|---|---|
| `p0-head.img` | 0 (8 MiB) | partition table (GPT), first boot loader |
| `p1-uboot.img`, `p2-trust.img` | 16384, 24576 | U-Boot, trust |
| `p3-mx.img`, `p4-my.img` | 32768, 40960 | lidar/camera calibration, **valid only for this robot** |
| `p5-sys.img` | 49152 | device data, slot flag, boot counter, **valid only for this robot** |
| `p6-boot1.img`, `p7-rootfs1.img` | 53248, 65536 | slot 1: kernel and system |
| `p8-boot2.img`, `p9-rootfs2.img` | 208896, 221184 | slot 2: kernel and system |
| `data.tar.gz` | p10 | files of `/data` |

`/data` is mounted and changes during operation, so it is saved as files, not as an image. Which
slot is running can differ between robots: see `ssh deebot mount`.

## Creating it

All commands only read from the robot. They reproduce our backup, but were not run in exactly this form.

```sh
mkdir -p backup/partitions && cd backup/partitions
ssh deebot 'dd if=/dev/rkflash0 bs=1M count=8' > p0-head.img
i=1
for name in uboot trust mx my sys boot1 rootfs1 boot2 rootfs2; do
  ssh deebot "dd if=/dev/rkflash0p$i bs=1M" > p$i-$name.img
  i=$((i + 1))
done
shasum -a 256 *.img > SHA256SUMS
ssh deebot 'tar cf - -C / data' | gzip > ../data.tar.gz
```

## Checking it

Compare the checksums with those of the flash:

```sh
ssh deebot 'for i in 1 2 3 4 5 6 7 8 9; do sha256sum /dev/rkflash0p$i; done'
```

p5 changes at every boot; a difference there after a reboot is normal.

## Restoring

**Untested.** On a running system an image could be written back with `dd` to the same partition,
but never to the root partition in use. If U-Boot no longer starts, only the Rockchip USB loader
mode remains.
