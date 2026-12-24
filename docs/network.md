# Network

Goal: no connection from the robot to the internet and no access from outside, while the home
network keeps working. Installation: [Setup guide](setup.md#4-block-the-internet-and-close-ports).

## Internet block

[robot/nointernet.sh](../robot/nointernet.sh) runs at boot from `/data/autostart`. The robot has
no `iptables`, so the block works through routing:

| Measure | Reason |
|---|---|
| `ip route add unreachable default` with metric 0 | takes precedence over the DHCP route (metric 302). The home network has its own route and stays reachable |
| `disable_ipv6` = 1 for `default`, `wlan0`, `wlan1` | the robot otherwise gets a public IPv6 address on which SSH listens |

`nointernet.sh status` shows the state, `stop` lifts the block.

Limits:

- The router still answers DNS queries from the robot.
- Anyone with root access can lift the block, and a factory reset deletes it.
- Therefore also block the device in the router, and check there that no port forwardings, UPnP
  forwardings or IPv6 openings exist.

`connectivity` takes the time from the router (NTP at the default gateway).

## Open ports

| Port | Process | Login | State |
|---|---|---|---|
| 22 | dropbear | key only | open |
| 80 | `connectivity` | none | open |
| 23 | `telnetd` | none, root at once | closed by deleting `/data/autostart/telnet.sh` |
| 8888 | `goahead`, vendor web server of unknown purpose | unknown | closed by [robot/closeports.sh](../robot/closeports.sh) |

The read-only system starts `goahead` at every boot; `closeports.sh` ends it afterwards. ROS
(11311) and audio (8081) listen only on 127.0.0.1.

`netstat` on the robot does not show IPv6 sockets. Check `/proc/net/tcp6` as well.

## Stock processes with internet access

| Process | State after the conversion |
|---|---|
| `medusa`, `ecoSystem`: cloud, app, live video | not started |
| `autoOTA.sh`: updates, hourly | exits at once without `medusa` |
| `rsyslog.sh`: remote log server | disabled in `/etc/rc.conf`, not running |
| `adbd.sh`, `vsftpd.sh` | disabled in `/etc/rc.conf`, not running |

## Setup Wi-Fi

A short press on the Wi-Fi key opens a Wi-Fi `ECOVACS_xxxx` without a password *(from code)*.
Anyone in radio range could then reach the open ports. This is one more reason not to leave
telnet running.

## Test status

Block, closed ports and IPv6 are verified on the running robot. Untested: the state after a
reboot, and access from a real outside connection.
