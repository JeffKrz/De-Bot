# connectivity

`connectivity` runs on the robot in place of the stock process `medusa` and serves a web app at
`http://<robot-ip>/`. It needs only the Python 2.7 standard library that is on the robot.
Installation: [Setup guide](setup.md). Interface to the firmware:
[Firmware interface](medusa.md).

**There is no login.** Everyone in the home network can control the robot and watch the camera.

## Commands

| Command on the Mac | Effect |
|---|---|
| `connectivity/deploy.sh` | copies the files only |
| `connectivity/deploy.sh try` | copies and replaces `medusa` until the next reboot; returns to `medusa` after 15 minutes |
| `connectivity/deploy.sh on` | copies and replaces `medusa` permanently |
| `connectivity/deploy.sh off` | restores `medusa` |
| `connectivity/deploy.sh status` | shows what is running |

- `ssh deebot touch /tmp/connectivity.keep` extends a trial beyond 15 minutes.
- `on` creates `/data/autostart/medusa.sh`. While this file exists, the stock scripts do not
  start `medusa`, and `try` does not return to it.
- Log: `/tmp/log/connectivity.log`. Schedules: `/data/connectivity/data/`.

## Functions

**Cleaning:** everything, selected rooms or a drawn zone; pause, resume, stop, return to the
station; suction, water level, passes; wear parts; schedule.

**Rooms:** name, split and merge rooms, set suction, water and passes per room. Possible only
while the robot is idle. The values per room apply only when "Eigene Werte je Raum
verwenden" is on. Splitting and merging renumber the rooms; schedule entries are adapted, and
switched off when one of their rooms no longer exists.

**Live picture:** the camera runs only while someone is watching. Several viewers share one
stream. About 13 pictures per second of 15 KB each, first picture after 1.5 s. It cannot run
at the same time as the camera in the WASD tool.

**Manual control:** driving, brushes, suction and mop, only while the robot is idle, from one
device at a time. The robot stops when

- the key is released, or no command arrives for 0.6 s,
- the server or the drive process ends (a separate guard process takes over),
- bumper, lift or cliff sensor report; after a bumper or cliff report backing up stays possible.

Manual control ends after 60 s without contact to the app, or when the robot starts a task
itself. In that case the wheel power stays on, because `deebot` hangs if it is cut during a task.

**Quiet drive:** brushes, fan and mop plate stay off on the way to the chosen room or zone and
back to the station, see [Cleaning motors](cleaning.md#quiet-drive).

**Not included:** editing no-go zones, room order, several maps, obstacle detection by camera,
login.

## Test status

| Function | State |
|---|---|
| Replacing `medusa`, return after 15 minutes | verified |
| Web app: map, rooms, battery, wear parts | verified |
| Changing suction, water level and "resume after charging" | verified |
| Rooms: name, split, merge, values per room | verified; whether a cleaning uses the values per room is untested |
| Starting one room | verified |
| Live picture | verified |
| Restart of `deebot` while `connectivity` runs | verified, reconnects by itself |
| Stop, return to the station | failures seen, see [Known issues](known-issues.md) |
| Manual control | opening, closing and response verified in the station; driving, brushes and sensors only simulated |
| Quiet drive | motors stay off: verified; switching on at arrival: untested |
| Clean everything, zone, pause, resume, resetting wear parts, voice prompts, schedule | untested |
| Permanent operation across a reboot | untested |

With `connectivity` running and the robot idle: 14 MB RAM, about 4 % CPU.

## Files

| File | Job |
|---|---|
| `server.py`, `index.html` | web server and web app |
| `robot.py` | state and commands |
| `ros.py` | minimal ROS client |
| `manual.py` | manual control: server part and drive process |
| `quiet.py` | quiet drive |
| `schedule.py` | schedule; the one in `deebot` is not used |
| `mds.py` | answers `mdsctl`, required by the stock script `dog.sh` |
| `video.py` | live picture; starts `camera.py`, which `deploy.sh` copies from `wasd/` |
| `deploy.sh`, `run.sh` | installation and switching, on the Mac and on the robot |

Tests without a robot, against a simulated `deebot`:

```sh
python3 -m unittest discover connectivity/tests
```

## Camera stream

`GET /api/camera` with the header `X-Debot: 1` returns an endless sequence of pictures, each as
`u32` length (big endian) followed by the JPEG data.
