# Backups

The files are in `backup/`, which git ignores: they contain device identity, SSH host
keys and probably Wi-Fi credentials. Never commit or share them.

| File | Content |
|---|---|
| `backup/data-2026-12-23.tar.gz` | files of `/data` (p10) |
| `backup/partitions-2026-12-23/` | raw images of everything before p10, plus `SHA256SUMS` |

## Partition images (tested: checksums match the robot, read fresh from flash)

| Image | Start sector | Content |
|---|---|---|
| `p0-head.img` | 0 (8 MiB) | partition table (GPT) and first boot loader |
| `p1-uboot.img`, `p2-trust.img` | 16384, 24576 | U-Boot 2017.09 (2020-10-29), trust |
| `p3-mx.img`, `p4-my.img` | 32768, 40960 | lidar/camera tables, **only valid for this robot** |
| `p5-sys.img` | 49152 | device data, slot flag, boot counter, **only valid for this robot** |
| `p6-boot1.img`, `p7-rootfs1.img` | 53248, 65536 | slot 1: kernel and system, built 2021-07-15 |
| `p8-boot2.img`, `p9-rootfs2.img` | 208896, 221184 | slot 2: kernel and system, built 2021-07-23, **running** |

- p5 changes at every boot (`boot_cnt.sh`), so a later copy will differ there.
- `/data` was not imaged: it is mounted and changing. Restore it from the tar file.

Check the copies:

```sh
cd backup/partitions-2026-12-23 && shasum -a 256 -c SHA256SUMS
```

Make a new image (read only):

```sh
ssh deebot 'dd if=/dev/rkflash0p5 bs=1M' > p5-sys.img
```

## Restoring: not tested

With a running system an image could be written back with `dd` to the same partition,
never to the root partition that is in use. If U-Boot no longer starts, access through
the Rockchip USB loader mode would be needed. Neither way has been tried.
