# debot: our replacement for medusa

[debot/](../debot/) runs on the robot in place of `medusa` and serves a web app at
`http://<robot>/`. Python 2.7 standard library only, no Ecovacs server. How it talks to
`deebot`: [medusa.md](medusa.md).

**No login:** everyone in the home network can control the robot. Do not forward the port.

## Use

| Command on the Mac | Effect |
|---|---|
| `debot/deploy.sh try` | copies it and replaces `medusa` until the next reboot; goes back by itself after 15 min |
| `debot/deploy.sh on` | replaces `medusa` permanently (writes `/data/autostart/medusa.sh`) |
| `debot/deploy.sh off` | brings `medusa` back |
| `debot/deploy.sh status` | what is running |

**Since 2026-12-23 22:46 `on` is active:** `medusa` stays off, also after a reboot, until `deploy.sh off`.
`/etc/rc.d/medusa.sh start` starts nothing (tested by hand); a real reboot was not tested. `try` no
longer brings `medusa` back when `on` is active. No other script starts `medusa` in normal operation
(`ft.sh`, a factory test, does); `autoOTA.sh` stops without it, so there are no Ecovacs updates.

To keep a trial running longer: `ssh deebot touch /tmp/debot.keep`. Without the Mac:
delete `/data/autostart/medusa.sh` on the robot and reboot. Log: `/tmp/log/debot.log`.
Schedules are stored in `/data/debot/data/`.

## Rooms

Tap a room in the map: name, suction, water, passes, split. Tap several: merge. Only while
the robot is idle. The values are stored in `deebot` and apply only with the switch "Eigene
Werte je Raum verwenden". Splitting and merging renumber the rooms: schedule entries
follow, and are switched off when one of their rooms no longer exists.

Not reachable? Type `http://` in front: the robot has no https, and some browsers try that first.

## Live picture

Button "Live-Bild an". The camera films only while someone watches; several viewers share
one stream (`GET /api/camera` with header `X-Debot: 1`: `u32` big endian length + JPEG, repeated).
Tested on the robot: first picture after 1.5 s, 13 pictures/s, 15 KB each, nothing left
running afterwards. Not at the same time as the WASD app's camera. **No login: everyone in
the home network can watch.**

## Manual control

Button "Manuell steuern" (only while idle). Drive, brushes, suction, mop. Differences from the WASD app:

- **Lidar and wheels are switched on together** (`ControlLds` 0) and off again on leaving, only
  while `deebot` is idle. The WASD app drives with the lidar off, `deebot` may lose its position.
- When `deebot` starts a task itself (app, button on the robot), manual control ends and leaves
  the power on. Never cut it during a task, see "Stop does not stop the wheels".
- Stops: key released, 0.6 s without a command, server gone, drive process dead (guard process),
  bumper/lifted/cliff. Closes itself after 60 s without the app. One device at a time.
- Publisher names are fixed (`/debot`, `/debot_guard`), so no dead entries pile up at the master.

Tested on the robot, standing in the station: open 1 s, commands answered in about 10 ms, lidar on,
wheels still, closing leaves nothing behind, `deebot` keeps position and charging. **Not tested on the
robot: driving, brushes, sensors, whether the position stays right while driving** (simulated only).

## Starts, but does not drive

Seen 2026-12-23. Not the motors: brushes, lidar and wheels work.

1. After being carried or restarted the robot does not know its position. At a start it
   searches for 10 to 15 s with brushes and fan running and **stands still meanwhile**.
2. If it does not find itself, `deebot` drops the chosen room and starts a complete
   cleaning **with a new map** (`/task/WorkState` changes from type 1 to 0).
3. When that was stopped, `deebot` stayed on the unfinished map: every start and docking was
   accepted (`WorkState` working, answer 0) but no `/subtasks/*` began. Way out, tested
   once: with the robot idle, end `deebot` with `kill -9`; `deebot.sh` starts it again within
   seconds and it loads the stored map. debot reconnects by itself. The next start found the
   position after about 9 s and the robot drove from the hall to the kitchen.

Why it did not find itself the first time is not known.

The stored map was untouched in this case. A copy from before is in `/data/debot/karten-*`.

## Does not find the station

Seen 2026-12-23 after cleaning the kitchen (logs `/tmp/log/erg_log.txt`, `/tmp/log/docking.txt`,
1 unit = 25 mm). Cause only partly known, no fix tested.

- The stored station is there: `chargerdock.json` has `x` 750, `y` 4650 (living room). The
  cleaning module knew it too (`DOCK 30 186`).
- The return did not go there but to the map origin: `naviToDesFindPath 0 0`, in the kitchen.
- The docking code then started without a station (`ChargeInit dock 0 0 500`,
  `NonePoseHandler`, `rbotDockExplore`) and searched around the kitchen for its infrared signal.
  It saw only short flickers and restarted the search several times.
- Why the target was 0, 0 is not known. `fx`, `fy`, `ftheta` (point in front of the station) are
  0 in the file, but `deebot` also writes 0 there when it saves the station normally, so this
  proves nothing.
- Put on the station by hand after a restart of `deebot`: contact and charging at once, position
  found a few seconds later, station saved again at 1100, 4800, about 0.4 m from and turned 70 degrees
  against the old entry. **Not tested:** whether it now drives back by itself.

`/map/ManipulateCharger` can change the stored station; its request format is unknown. Do not guess.

## Stop does not stop the wheels

Seen once, 2026-12-23: "Stopp" during the station search ended the task (`WorkState` 07 00,
app shows "Bereit", brushes and mop off), but `deebot` kept sending about 100
`/wheel/SetWheelSpeed` per second and the robot kept driving, out of the kitchen. Four more
stops (`WorkManage` 1/7, 1/5, 2/7, 1/7) were accepted and changed nothing.

The logs show why it drove: the station search inside `deebot` was still running
(`rbotDockingToChargeInit`, `NonePoseHandler`, `rbotDockExplore` again after the stop). Still
without a known station, so it explored; that way it got to 1.3 m from the station.

What worked: `/lds/ControlLds` type 1 cuts the power of lidar and wheels (alert 20 appeared
afterwards). An emergency measure only: `deebot` hung afterwards. `deebot` went on sending drive commands at first, so **check
`/wheel/SetWheelSpeed` before turning the power back on**. After the next docking command they had
stopped. Power back on (`ControlLds` type 0): lidar ran again, but the docking code hung. Two docking
commands were accepted and gave no drive command at all; `docking.txt` got no new lines. Restarting `deebot`
(`kill -9` while idle) cleared it: no drive commands, map files unchanged. Logs of the failure:
`/data/debot/*.station.txt`. Do not only kill `deebot`: the wheels keep their last speed.

## Files

| File | Job |
|---|---|
| `ros.py` | minimal ROS client; only its `Publisher` (manual control) registers at the master |
| `manual.py` | manual control: part in the server, and the drive process it starts |
| `robot.py` | state and commands |
| `quiet.py` | brushes, fan and mop plate off on the way to the room and back, see [cleaning.md](cleaning.md) |
| `schedule.py` | own schedule, does not use the one in `deebot` |
| `mds.py` | answers `mdsctl`, so `dog.sh` stays calm |
| `server.py`, `index.html` | web server and app |
| `video.py` | live picture; starts `camera.py`, which `deploy.sh` copies from `wasd/` |
| `run.sh`, `deploy.sh` | switching, on the robot and from the Mac |

Tests without a robot: `python3 -m unittest discover debot/tests` (against a simulated `deebot`).

## Tested on the robot, 2026-12-23

15 minutes in place of `medusa`, robot idle and not in the station:

- `deebot` kept running through the switch and back (same process); after 15 min
  `medusa` returned by itself and reconnected to the cloud. No cloud connection seen in between.
- App with map, rooms, battery and wear parts; clock set over the network.
- Suction, water level and "resume after charging" changed, read back, set back.
- `dog.sh` got its answer and restarted nothing. 14 MB RAM, about 4 % CPU.

Room editing, tested later the same day: suction and passes of a room changed, found in
`showspotareas.json`, set back; switch "own values per room" on and off.

Naming, splitting and merging rooms: used by the owner on the robot.

**Not tested on the robot:** the quiet drive to a room up to the arrival (`quiet.py`; motors stay off was recorded),
whether a cleaning run really uses the values per room, cleaning all or a zone, a run to its end, pause, resume,
charging, voice prompts, a schedule firing, reboot. Starting one room and
a restart of `deebot` while debot runs: tested. The start commands match what `medusa` sends, byte for byte in length and
content, checked only against recordings.

## Not included

Editing no-go zones (existing ones stay active in `deebot`), room order, several maps,
obstacle detection by camera, login.
