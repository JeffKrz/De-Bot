# Network: open ports, internet access, access from outside

Checked on the robot 2026-12-23. **T** = tested, **C** = only read from scripts.

## Result

- No internet access any more: [robot/nointernet.sh](../robot/nointernet.sh), installed as
  `/data/autostart/nointernet.sh` (**T**, but not yet over a reboot).
- `medusa`, the only process with cloud connections, is off and stays off after a reboot
  (`/data/autostart/medusa.sh`, see [debot.md](debot.md)).
- Router (Fritzbox): no UPnP port forwardings, IPv6 firewall on, no IPv6 pinholes allowed
  (asked over UPnP, **T**). Not tested from a real outside connection.

## The block

| Part | Why |
|---|---|
| `ip route add unreachable default` (metric 0) | wins over the route from `dhcpcd` (metric 302). The home network has its own route and still works |
| `disable_ipv6` = 1 for `default`, `wlan0`, `wlan1` | the robot had a public IPv6 address; SSH and port 8888 listened on it |

There is no `iptables` on the robot. Undo: `/data/autostart/nointernet.sh stop`, permanently:
delete the file and reboot.

Tested: connections to 1.1.1.1 fail with "No route to host", no IPv6 address, app, SSH and clock work.

Limits: the router still answers DNS queries for the robot. Anyone with root can undo the
block, and a factory reset probably deletes it. A second lock belongs in the router
(block internet access for the device).

The clock comes from the router (`ntpd -p <gateway>`, `clock()` in `server.py`), no longer
from `pool.ntp.org`.

## Open ports in the home network

| Port | Process | Login | |
|---|---|---|---|
| 22 | dropbear | key only | |
| 80 | debot | none | anyone at home can drive and see the camera |

Closed 2026-12-23 (**T**, but not yet over a reboot):

- 23, `telnetd` (root without login): `/data/autostart/telnet.sh` deleted. Ways in are now SSH
  and the serial port. To get it back, see [the rooting guide](../deebot-t9-rooting.md).
- 8888, `goahead` (vendor web server, purpose unknown): the read-only system starts it at every
  boot, [robot/closeports.sh](../robot/closeports.sh) in `/data/autostart` ends it again.

All others (ROS 11311, audio 8081) listen on 127.0.0.1 only. **`netstat` on the robot does not
show IPv6 sockets**: 22 (and 8888 before) appear only in `/proc/net/tcp6`.

## What could go to the internet

| | State |
|---|---|
| `medusa`, `ecoSystem` (cloud, app, live video) | off; returns with `deploy.sh off`, then stopped by the block |
| `autoOTA.sh` (cron, hourly) | runs, but exits without `medusa` (**T**, log) |
| `rsyslog.sh` (contains a log server, 120.79.101.31) | disabled in `/etc/rc.conf`, not running |
| `adbd.sh`, `vsftpd.sh` | disabled in `/etc/rc.conf`, not running |

## Setup Wi-Fi

A short press on the Wi-Fi key opens a Wi-Fi `ECOVACS_xxxx` **without a password** (**C**).
Anyone in radio range could then reach the open ports, so do not bring telnet back.
