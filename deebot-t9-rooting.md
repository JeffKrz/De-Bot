# Rooting the Ecovacs Deebot T9 AIVI for custom-firmware development

Goal: get **persistent wireless root access** to an Ecovacs Deebot T9 AIVI as a
development/test base for building custom firmware. This documents how root was
obtained and how wireless access was made persistent.

> ⚠️ Security note: the method below ends with a **passwordless root shell over
> telnet, open to the whole LAN**. That is acceptable for a closed dev network
> but must be replaced with key-based SSH (dropbear) before any real use. See
> [Next steps](#next-steps).

---

## 1. Hardware / device facts

| Item | Value |
|------|-------|
| Device | Ecovacs Deebot T9 AIVI (board self-identifies as `t9like`) |
| SoC | Rockchip PX30 / RK3326, "Ecovacs PX30 + RK1608 AI & CV board", `board=evb_px30` |
| Bootloader | U-Boot 2017.09, `bootdelay=0` |
| Kernel | Linux 4.4.185 aarch64 |
| rootfs | `/dev/rkflash0p9`, **squashfs, read-only** |
| data | `/dev/rkflash0p10`, **ext4, read-write**, mounted at `/data` |
| Console | `console=ttyFIQ0` (Rockchip FIQ debugger, shared/noisy) |
| Hostname | `deboot` |
| SSH server | **none** (no dropbear/openssh); busybox provides `telnetd`, `telnet`, `nc`, `adbd`, `vsftpd` |

## 2. UART wiring

A 3.3 V USB‑UART adapter (FTDI TTL232R‑3V3) is connected to the robot's debug
header and to a Linux host (referred to as `desktop`) as `/dev/ttyUSB0`.

- Settings: **115200 baud, 8N1, no flow control.**
- Cross TX/RX, common GND, do **not** connect the 5 V line (3.3 V logic).

```bash
# on the UART host, open the serial console inside a tmux session
tmux new-session -d -s uart -x 160 -y 50 "socat -,rawer,escape=0x1d /dev/ttyUSB0,clocal=1"
stty -F /dev/ttyUSB0 115200 raw -echo cs8 -parenb -cstopb -crtscts -ixon -ixoff clocal
tmux pipe-pane -t uart "cat >> ~/uart-console.log"   # log everything
tmux attach -t uart                                   # detach with Ctrl-B then D
```

First contact troubleshooting that actually mattered: the very first attempts
received 0 bytes because of a loose jumper/contact — once seated, the robot's
boot output appeared. The correct baud is **115200** (a wrong baud yields
garbage characters, not silence).

## 3. The serial login wall

The boot leaves a getty on the console:

```
deboot login:
Password:
Login incorrect
```

The Ecovacs serial root password is **serial-number-derived**. Dennis Giese's
generator computes it:

- <https://builder.dontvacuum.me/ecopassword.php> — POSTs `type` +
  `string` (serial under the dustbin), returns the password.
- Output format: `base64("<sha256hex>  -\n")` (base64 of the **text** output of
  `sha256sum` on stdin, *not* the raw digest).

**Problem:** the generator only offers `goat, x1, x2, t20, t30, ac (Airbot Z1),
900 (9x0 series)` — **no T9**. None of those 7 passwords worked for this device,
and the server-side token cannot be reverse-engineered from the hashes. So the
UART login password for the T9 is unknown. Root was obtained via U-Boot instead.

## 4. Getting root via U-Boot (`init=/bin/sh`)

U-Boot can be interrupted with **Ctrl+C** even though `bootdelay=0`, by streaming
`0x03` continuously into the serial line across power-on so a byte is waiting
when U-Boot polls.

```python
# pseudo: open /dev/ttyUSB0, then while waiting for power-on:
#   os.write(fd, b'\x03'); sleep(0.03)
# detect the real boot by CONTENT ("U-Boot"/"DRAM:"/"Hit key to stop"),
# NOT by a byte counter (getty echoes ^C and fools a counter).
# On banner -> tight continuous 0x03 blast ~2.5 s to hit the autoboot check.
```

At the `=>` prompt:

```text
=> printenv bootcmd
bootcmd=boot_android ${devtype} ${devnum};bootrkp;run distro_bootcmd;
=> printenv bootargs
bootargs=storagemedia=nand androidboot.storagemedia=nand androidboot.mode=normal

# append init=/bin/sh and boot. NOTE: this build has no `boot` command, use run bootcmd
=> setenv bootargs "${bootargs} init=/bin/sh rw"
=> run bootcmd
```

Result: kernel boots straight into a **passwordless root shell** on the serial
console (`/ #`, `uid=0`). The rootfs is squashfs (read-only) — `rw` does not make
it writable.

### Watchdog gotcha

In `init=/bin/sh` no daemon pets the **hardware watchdog**, so the board
**resets itself after a few minutes**. Either work fast, or disable it first:

```sh
echo V > /dev/watchdog 2>/dev/null
echo V > /dev/watchdog0 2>/dev/null
```

## 5. Persistent access via the `/data/autostart` hook

`/etc/rc.sysinit` runs the daemons listed in `/etc/rc.conf`; one of them,
`/etc/rc.d/autostart.sh`, executes **every `/data/autostart/*.sh`** at boot:

```sh
# /etc/rc.d/autostart.sh (excerpt)
APPS=`ls /data/autostart/*.sh`
for apps in ${APPS}; do ${apps} start; done
```

`/data` is writable (ext4). Since the rootfs is read-only, this is the clean
persistence point. From the `init=/bin/sh` root shell (watchdog disabled), mount
`/data` and drop a start script — all quickly, in one pass:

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

`telnetd -l /bin/sh` launches a shell directly instead of `/bin/login`, so it
needs **no password** — sidestepping the unknown root password entirely.

Then power-cycle for a **normal** boot (the `init=/bin/sh` bootarg was never
saved with `saveenv`, so a normal boot returns automatically). On normal boot
Wi‑Fi comes up and `autostart.sh` starts `telnetd`.

## 6. Verifying wireless root

Find the robot on the LAN (replace `192.168.1` with your network) and connect:

```bash
# scan the local network for an open telnet port
for net in 192.168.1; do
  for i in $(seq 1 254); do (nc -z -w1 $net.$i 23 2>/dev/null && echo "open $net.$i") & done
done; wait
# -> open <robot-ip>

telnet <robot-ip>        # immediate root shell, no login
```

Verified over the network:

```text
id        -> uid=0(root) gid=0(root)
uname -a  -> Linux deboot 4.4.185 ... aarch64
hostname  -> deboot
ip        -> <robot-ip> (DHCP, may change)
```

The UART console remains as a recovery fallback.

## 7. Current state

- ✅ Persistent **wireless root** over telnet (`telnet <robot-ip>`), survives reboot.
- ✅ UART 115200 fallback via `desktop:/dev/ttyUSB0`.
- ⚠️ Access is **unauthenticated and unencrypted** on the LAN.

## Next steps

1. **Install dropbear** (static aarch64) for real SSH — from a trusted binary you
   provide or built from official source; **do not** pull an untrusted binary.
   Place it on `/data`, generate host keys on `/data`.
2. Switch the autostart hook from `telnetd` to **dropbear with a public key**, then
   **disable telnet**.
3. Build the firmware dev base: own services in `/data/autostart`, incrementally
   replace the cloud daemons (`medusa`, `deebot`), all testable over SSH.

---

*Rooted via U-Boot `init=/bin/sh` because the T9 is not covered by the Ecovacs
password generator. Device: `deboot` / Rockchip PX30 / squashfs root + ext4
`/data`.*

---

## 8. SSH access via dropbear (added)

Passwordless telnet was augmented with **key-based SSH** using a statically built
dropbear. Telnet is kept as a fallback.

### Build (on `desktop`, cross-compiled in a podman container)

Debian container + `gcc-aarch64-linux-gnu` + `libc6-dev-arm64-cross`, dropbear
2026.95 from the official site. The binary **must be classic static, non-PIE** —
a static-PIE (Debian's default even with `-static`) **segfaults** on the robot's
glibc 2.23 / kernel 4.4. Force non-PIE at link time:

```sh
printf '#define DROPBEAR_SVR_PASSWORD_AUTH 0\n#define DROPBEAR_CLI_PASSWORD_AUTH 0\n' > localoptions.h
./configure --host=aarch64-linux-gnu CC=aarch64-linux-gnu-gcc --disable-zlib
make MULTI=1 PROGRAMS="dropbear dropbearkey dbclient dropbearconvert" \
     LDFLAGS="-static -no-pie" dropbearmulti
# verify: `file` must say "statically linked"; `readelf -l` must show NO INTERP segment
```

(Password auth is disabled: `crypt()` is absent from the cross sysroot, and the
read-only `/etc/shadow` password is unknown anyway → pubkey only.)

### Deploy to the robot (`/data`)

- `dropbearmulti` → `/data/dropbear/` (transferred via `nc`).
- Host key: `dropbearmulti dropbearkey -t ed25519 -f /data/dropbear/hk_ed25519`.
- Two read-only-rootfs workarounds (both done as bind-mounts at boot):
  - **authorized_keys**: root's home `/root` is read-only, so keys live in
    `/data/root/.ssh/authorized_keys` (0600, dir 0700) and `/data/root` is
    **bind-mounted over `/root`** so dropbear (pw_dir=`/root`) finds them.
  - **invalid shell**: dropbear rejects root because `/etc/shells` lists only
    `/bin/bash` ("User 'root' has invalid shell, rejected"). Fix: a custom
    `/data/etc/shells` (containing `/bin/sh`) **bind-mounted over `/etc/shells`**.
- Authorized keys installed: desktop `~/.ssh/id_ed25519`, Mac `~/.ssh/id_ed25519`
  and `~/.ssh/id_ecdsa`.

### Persistence

`/data/autostart/dropbear.sh` (run at boot by `/etc/rc.d/autostart.sh`):

```sh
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
```

Verified: `ssh root@<robot-ip>` from both desktop and Mac → `uid=0(root)`, `deboot`.

> Note: the server process is `dropbearmulti` (argv[0]), so stop it with
> `killall dropbearmulti`, not `killall dropbear`.

To close the open telnet once SSH is trusted, delete `/data/autostart/telnet.sh`.
Done on our robot 2026-12-23, see [docs/network.md](docs/network.md).
