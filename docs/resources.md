# Resources and limits

Measured 2026-12-23 over SSH, robot idle, WASD app connected.

## Flash

NAND, 476 MiB in total. Only `/data` is writable in normal operation.

| Partition | Name | Size | Use |
|---|---|---|---|
| p1, p2 | uboot, trust | 4 MiB each | boot loader, do not touch |
| p3, p4 | mx, my | 4 MiB each | lidar/camera map tables (per device) |
| p5 | sys | 2 MiB | device data and boot slot flag, do not touch |
| p6, p8 | boot1, boot2 | 6 MiB each | kernel, slots 1 and 2 |
| p7, p9 | rootfs1, rootfs2 | 70 MiB each | squashfs, slots 1 and 2; **p9 is running** |
| p10 | data | 298 MiB | ext4, `/data` |

**`/data`: 24 MiB of 289 MiB used, 261 MiB free.** Inodes: 536 of 65056 used.
Largest users: `log` 8.5 MiB, `mapx`/`mapy` 7 MiB, `FILES` (saved maps) 3.6 MiB,
`music` 3.1 MiB, `dropbear` 1.2 MiB.

`df` shows `/` as 100 % full. That is normal: squashfs is read-only and always full.

**Own system image:** the squashfs is 51.9 MiB in a 70 MiB slot, so an image can
grow by about 18 MiB (compressed). Larger things belong in `/data`.

### What to watch

- `/root` and `/etc/shells` are bind mounts of `/data`: writing there is writing to flash.
- NAND wears out. Write logs and temporary files to `/tmp`, not in a loop to `/data`.
  Idle, 0 KiB were written in 25 s; since boot (50 min) about 6.4 MiB.
  The wear level itself could not be read (no counter exposed).
- `/data` full would hit the stock firmware too (maps, config) and possibly SSH start.
  Keep at least 50 MiB free (own rule of thumb).
- The stock scripts rotate their main logs (a few MiB each).

## RAM

500 MB total, no swap, **about 260 MB available**.

| Process | PSS |
|---|---|
| `deebot` (navigation, hardware) | 92 MB |
| `medusa` (cloud, app commands) | 52 MB |
| roscore + rosmaster | 38 MB |
| WASD agent (2 processes, only while connected) | 33 MB |

- `/tmp`, `/run` and `/dev/shm` are tmpfs: files there use RAM. `/tmp` may grow to
  244 MB, which would exhaust memory.
- Without swap the kernel kills processes when RAM runs out. During cleaning the
  stock firmware probably needs more; **not measured yet**.

## CPU

4 cores, about 80 % idle with the WASD app connected.

## Firmware updates

- `crond` runs `/usr/bin/autoOTA.sh` hourly. It only installs between 0 and 6 h and
  only if `autoSwitch` is 1. Query: `mdsctl fw '{"todo":"getOta"}'`.
  State on 2026-12-23: version 1.4.9, `supportAuto` 1, **`autoSwitch` 0 (off)**.
- An update (`/usr/bin/fw_upgrade.sh`) writes the **inactive** slot and flips the flag
  in `sys`. Changes to that slot would be lost. `/data` is not touched by this
  script, but the package's own post-upgrade script could do anything, and a new
  rootfs might drop the `/data/autostart` hook, and with it SSH.
- So: leave auto-update off, and do not start an update from the Ecovacs app.
- A **factory reset deletes nearly all files in `/data`** (`reset_data_partition` in
  `/usr/bin/factory_fun`, read from code), including our autostart scripts and SSH keys.
  Root access would have to be set up again over UART. Keep a backup of `/data`.
