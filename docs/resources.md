# System resources

Measured while the robot was idle, firmware 1.4.9.

## Flash

NAND, 476 MiB. Only `/data` is writable in normal operation.

| Partition | Name | Size | Use |
|---|---|---|---|
| p1, p2 | uboot, trust | 4 MiB each | boot loader, do not touch |
| p3, p4 | mx, my | 4 MiB each | lidar/camera calibration of this robot, do not touch |
| p5 | sys | 2 MiB | device data and slot flag, do not touch |
| p6, p8 | boot1, boot2 | 6 MiB each | kernel, slots 1 and 2 |
| p7, p9 | rootfs1, rootfs2 | 70 MiB each | squashfs, slots 1 and 2 |
| p10 | data | 298 MiB | ext4, `/data`, about 260 MiB free |

- `/` is always shown as 100 % full. This is normal for squashfs.
- The system takes 51.9 MiB of its 70 MiB slot. An image of our own could grow by about 18 MiB.
- `/root` and `/etc/shells` are bind mounts of `/data`; writing there is writing to flash.
- Write logs and temporary files to `/tmp`: NAND wears out, and the wear level cannot be read.
- Keep at least 50 MiB of `/data` free (own rule of thumb). A full partition also affects maps and
  configuration of the stock firmware.

## RAM

500 MB, no swap.

| Process | Memory (PSS) |
|---|---|
| `deebot` | 92 MB |
| roscore and rosmaster | 38 MB |
| `medusa`, omitted after the conversion | 52 MB |
| `connectivity` | 14 MB |

About 260 MB were available with `medusa` running. The need during a cleaning was not measured. `/tmp`,
`/run` and `/dev/shm` use RAM; `/tmp` may grow to 244 MB and would then exhaust the memory.

## CPU

4 cores, about 80 % idle with the WASD tool connected. `connectivity` uses about 4 %.

## Firmware updates

- `crond` runs `/usr/bin/autoOTA.sh` hourly. It installs only between 0 and 6 h, and only if
  `autoSwitch` is 1 *(from code)*.
- An update writes the **inactive** slot and changes the slot flag in `sys` *(from code)*. Own changes to
  that slot are lost. A new system may lack the hook `/data/autostart`, and with it SSH access.
- Therefore leave automatic updates off and do not start any from the app.
- After the conversion, updates no longer run, because `autoOTA.sh` needs `medusa`.

A **factory reset** deletes nearly all of `/data`, including autostart scripts and SSH keys
*(from code)*. The robot then has to be rooted again.
