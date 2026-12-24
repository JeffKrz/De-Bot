# Rooting the Ecovacs Deebot T9 AIVI

The robot ships with no SSH server and an unknown serial login password. Root is obtained
over the serial port by interrupting U-Boot, then made wireless and persistent through the
`/data/autostart` hook, and finally secured with key-based SSH. The end state is
`ssh root@<robot-ip>` with a public key; the serial port stays as a way back.

This was carried out on one robot with firmware 1.4.9. Another unit or firmware version may
differ. Marks follow the [conventions](README.md#conventions-in-the-documentation):
*(recorded)*, *(from code)*, *(untested)*; everything else is verified on the robot.

> **During rooting the robot runs passwordless telnet, open to the whole network** (step 3).
> It is an open root shell. Remove it as soon as SSH works (step 5). Do this only on a network
> you trust, and see [Network](docs/network.md) for the open ports afterward.

## Device facts

| Item | Value |
|---|---|
| Device | Ecovacs Deebot T9 AIVI, board self-identifies as `t9like` |
| SoC | Rockchip PX30 / RK3326 |
| Bootloader | U-Boot 2017.09, `bootdelay=0` |
| Kernel | Linux 4.4.185 aarch64 |
| Hostname | `deboot` |
| rootfs | `/dev/rkflash0p9`, squashfs, read-only |
| data | `/dev/rkflash0p10`, ext4, read-write, mounted at `/data` |
| Console | `console=ttyFIQ0`, 115200 baud |
| SSH server | none. busybox provides `telnetd`, `telnet`, `nc` |

Partition layout and free space: [System resources](docs/resources.md#flash).

## What you need

- A 3.3 V USB-UART adapter (for example FTDI TTL232R-3V3). **Do not connect the 5 V line**;
  the logic is 3.3 V.
- A computer for the serial console and for the one-time cross build of dropbear.
- Physical access to the robot's debug header.

## 1. Connect the serial console

Wire the adapter to the debug header: cross TX/RX, common ground, 5 V left unconnected.
Settings are **115200 baud, 8N1, no flow control**. A wrong baud rate produces garbage
characters, not silence; if nothing arrives at all, check for a loose contact.

```sh
tmux new-session -d -s uart -x 160 -y 50 "socat -,rawer,escape=0x1d /dev/ttyUSB0,clocal=1"
stty -F /dev/ttyUSB0 115200 raw -echo cs8 -parenb -cstopb -crtscts -ixon -ixoff clocal
tmux pipe-pane -t uart "cat >> uart-console.log"   # log everything
tmux attach -t uart                                # detach with Ctrl-B then D
```

A normal boot ends at a login prompt. The serial root password is derived from the serial
number, but the generator that computes it does not cover the T9 (see
[below](#why-not-the-serial-password)), so root is taken through U-Boot instead.

## 2. Get a root shell through U-Boot

U-Boot polls the serial line for a key press at boot. Despite `bootdelay=0` it can still be
interrupted by streaming `0x03` (Ctrl+C) continuously across power-on, so a byte is already
waiting when it polls.

Detect the real boot by its **content** (`U-Boot`, `DRAM:`, `Hit key to stop`), not by
counting bytes: the getty echoes the `^C` characters and fools a counter. On the banner, send
a tight continuous burst of `0x03` for about 2.5 s to hit the autoboot check.

At the `=>` prompt, append `init=/bin/sh` to the kernel arguments and boot. This build has no
`boot` command, so use `run bootcmd`:

```text
=> printenv bootargs
bootargs=storagemedia=nand androidboot.storagemedia=nand androidboot.mode=normal
=> setenv bootargs "${bootargs} init=/bin/sh rw"
=> run bootcmd
```

The kernel then boots straight into a passwordless root shell (`/ #`, `uid=0`). `rw` does not
make the rootfs writable; it is squashfs.

**Watchdog:** in `init=/bin/sh` nothing feeds the hardware watchdog, so the board resets after
a few minutes. Disable it first, then work without time pressure:

```sh
echo V > /dev/watchdog 2>/dev/null
echo V > /dev/watchdog0 2>/dev/null
```

`init=/bin/sh` was never stored with `saveenv`, so the next normal power cycle boots the stock
system again.

## 3. Make root access wireless and persistent

At boot `/etc/rc.sysinit` runs the daemons from `/etc/rc.conf`; one of them,
`/etc/rc.d/autostart.sh`, executes every `/data/autostart/*.sh` *(from code)*:

```sh
APPS=`ls /data/autostart/*.sh`
for apps in ${APPS}; do ${apps} start; done
```

`/data` is writable and the rootfs is not, so this is the place for persistent changes. From
the U-Boot root shell (watchdog disabled), mount `/data` and install a telnet hook:

```sh
mount -t ext4 /dev/rkflash0p10 /data
mkdir -p /data/autostart
cat > /data/autostart/telnet.sh <<'EOF'
#!/bin/sh
case "$1" in
  start) telnetd -l /bin/sh -p 23 & ;;
  stop)  killall telnetd 2>/dev/null ;;
esac
EOF
chmod +x /data/autostart/telnet.sh
sync
```

`telnetd -l /bin/sh` runs a shell directly instead of `/bin/login`, so it needs no password
and sidesteps the unknown root password. Power-cycle for a normal boot. Once Wi-Fi is up,
`autostart.sh` starts `telnetd`.

Find the robot on the network and connect. Give it a fixed address in the router first:

```sh
for i in $(seq 1 254); do
  (nc -z -w1 192.168.1.$i 23 2>/dev/null && echo "open 192.168.1.$i") &
done; wait

telnet <robot-ip>      # immediate root shell, no login
```

## 4. Replace telnet with key-based SSH

Build a static dropbear, install it on `/data`, and run it from the autostart hook.

### Build

Cross-compile on a Linux machine (for example in a Debian container with
`gcc-aarch64-linux-gnu` and `libc6-dev-arm64-cross`), using dropbear 2026.95 or newer from the
official site. The binary **must be classic static, not static-PIE**: a static-PIE binary,
which is Debian's default even with `-static`, segfaults on the robot's glibc 2.23 and kernel
4.4. Force non-PIE at link time:

```sh
printf '#define DROPBEAR_SVR_PASSWORD_AUTH 0\n#define DROPBEAR_CLI_PASSWORD_AUTH 0\n' > localoptions.h
./configure --host=aarch64-linux-gnu CC=aarch64-linux-gnu-gcc --disable-zlib
make MULTI=1 PROGRAMS="dropbear dropbearkey dbclient dropbearconvert" \
     LDFLAGS="-static -no-pie" dropbearmulti
```

Verify the result: `file` must report "statically linked", and `readelf -l` must show no
`INTERP` segment. Password authentication is compiled out: `crypt()` is absent from the cross
sysroot, and the read-only `/etc/shadow` password is unknown, so only public keys are used.

### Deploy

Transfer `dropbearmulti` to the robot over `nc` (telnet from step 3) into `/data/dropbear/`,
then generate a host key and place your public key:

```sh
/data/dropbear/dropbearmulti dropbearkey -t ed25519 -f /data/dropbear/hk_ed25519
mkdir -p /data/root/.ssh /data/etc
# paste your SSH public key:
cat > /data/root/.ssh/authorized_keys
chmod 700 /data/root/.ssh && chmod 600 /data/root/.ssh/authorized_keys
echo /bin/sh > /data/etc/shells
```

Two bind mounts work around the read-only rootfs, and are set up at every boot by the hook
below:

- **authorized_keys:** `/root` is read-only, so the keys live in `/data/root` and it is bind
  mounted over `/root`, where dropbear looks (`pw_dir=/root`).
- **shell:** dropbear rejects root because `/etc/shells` lists only `/bin/bash` ("User 'root'
  has invalid shell, rejected"). A `/data/etc/shells` containing `/bin/sh` is bind mounted over
  it.

### Persistence

```sh
cat > /data/autostart/dropbear.sh <<'EOF'
#!/bin/sh
DB=/data/dropbear
case "$1" in
  start)
    mount | grep -q " on /root "        || mount -o bind /data/root /root
    mount | grep -q " on /etc/shells "  || mount -o bind /data/etc/shells /etc/shells
    "$DB/dropbearmulti" dropbear -r "$DB/hk_ed25519" -p 22 ;;
  stop)
    killall dropbearmulti 2>/dev/null ;;
esac
EOF
chmod +x /data/autostart/dropbear.sh
sync
```

Reboot and confirm `ssh root@<robot-ip>` logs in with the key. The running process is
`dropbearmulti` (its `argv[0]`), so stop it with `killall dropbearmulti`, not `killall
dropbear`.

## 5. Remove telnet

With SSH working, open a **new** SSH session to confirm it, then remove the passwordless
telnet:

```sh
rm /data/autostart/telnet.sh
killall telnetd
sync
```

The ways in are now SSH and the serial console. Closing the remaining vendor port is part of
the [setup guide](docs/setup.md#4-block-the-internet-and-close-ports); open ports are listed in
[Network](docs/network.md#open-ports).

## Why not the serial password

Background, not needed for rooting. The Ecovacs serial root password is derived from the serial
number. Dennis Giese's generator at `builder.dontvacuum.me/ecopassword.php` computes it: it
POSTs a device `type` plus the serial number (under the dust bin) and returns
`base64("<sha256hex>  -\n")`, the base64 of the text output of `sha256sum`, not of the raw
digest.

The generator offers `goat, x1, x2, t20, t30, ac, 900` but **no T9**. None of those seven
passwords works on this device, and the password cannot be reconstructed from the hashes
without the server-side token. The serial login therefore stays unusable, which is why root is
taken through U-Boot.
