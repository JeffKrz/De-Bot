# Setup guide

Converts a rooted Deebot T9 AIVI to local operation without Ecovacs servers.

This guide was derived from one converted robot. The scripts run there; the sequence as a
whole has not been repeated on a second one.

## Requirements

- Root access over SSH and the autostart hook, see [Rooting](../deebot-t9-rooting.md)
- Working serial (UART) access as a way back
- A Mac. `deploy.sh` uses options of the `tar` that ships with macOS; GNU `tar` on Linux
  does not accept them
- A router that provides the time over NTP. The built-in clock is wrong, and the schedule needs the
  correct time
- An SSH alias `deebot` in `~/.ssh/config`:

```
Host deebot
    HostName <robot-ip>
    User root
```

Give the robot a fixed address in the router. To use another alias, set `CONNECTIVITY_HOST` for
`deploy.sh` and `--host` for `wasd/drive.py`.

## 1. Prepare with the stock app

These functions are missing after the conversion, so use the Ecovacs app one last time:

- connect the robot to the Wi-Fi
- let it create a map of the home
- set up no-go zones. They stay active, but `connectivity` cannot edit them
- turn off automatic updates

Check the update setting while `medusa` is still running; `autoSwitch` must be 0:

```sh
ssh deebot "mdsctl fw '{\"todo\":\"getOta\"}'"
```

Do not install a firmware update: it can remove the autostart hook and with it SSH access.

## 2. Create a backup

Follow [Backup](backup.md). Some partitions contain calibration data that exists only on
this one robot and cannot be taken from another.

## 3. Install connectivity

Adjust these values in the code if necessary:

| Value | Default | Place |
|---|---|---|
| Time zone | Germany | `--tz` in `connectivity/server.py` |
| Voice prompts | German, `/data/music/DE/default` | `VOICE` in `connectivity/robot.py` |

Try it first. The stock software returns by itself after 15 minutes or with a reboot:

```sh
connectivity/deploy.sh try
```

Open `http://<robot-ip>/` and check that battery, map and rooms appear. Type `http://`
explicitly: there is no https, and some browsers try that first.

Then replace the stock software permanently:

```sh
connectivity/deploy.sh on
```

## 4. Block the internet and close ports

```sh
for s in nointernet closeports; do
  ssh deebot "cat > /data/autostart/$s.sh && chmod 755 /data/autostart/$s.sh && /data/autostart/$s.sh start" < robot/$s.sh
done
```

Also block internet access for the robot in the router. What the scripts do:
[Network](network.md).

## 5. Remove telnet

Open a **new** SSH connection first to make sure that it works. Then:

```sh
ssh deebot 'rm /data/autostart/telnet.sh; killall telnetd; sync'
```

## 6. Check the result

Reboot the robot. *(untested: on our robot the scripts were started by hand, not yet by a
reboot.)*

| Check | Expected |
|---|---|
| `connectivity/deploy.sh status` | `medusa: aus`, `deebot` and `connectivity` with a process number, `nach Neustart: connectivity` |
| `ssh deebot ip route` | contains `unreachable default` |
| `ssh deebot ping -c 1 1.1.1.1` | fails because there is no route |
| `nc -z -w 2 <robot-ip> 23` and the same for port 8888 | connection fails |
| Web app | battery, map and the correct time |

Then test under supervision: start one room, stop, return to the station. Read
[Known issues](known-issues.md) beforehand; stop and return are not reliable.

## Undoing the conversion

```sh
ssh deebot '/data/autostart/nointernet.sh stop; /data/autostart/closeports.sh stop; rm /data/autostart/nointernet.sh /data/autostart/closeports.sh'
```

```sh
connectivity/deploy.sh off
```

Without a computer connection to `connectivity`: delete `/data/autostart/medusa.sh` on the robot
and reboot. A factory reset deletes nearly all of `/data`, including SSH access *(from code)*.
