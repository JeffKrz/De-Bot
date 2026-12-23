# medusa and deebot: who does what, and how they talk

Status 2026-12-23. **T** = tested on the robot, **R** = recorded from the live system or
from `medusa`'s own requests, **C** = only read from code. The replacement is described
in [debot.md](debot.md).

## Roles

| | `deebot` (`/node`) | `medusa` (`/ROSNODE`) |
|---|---|---|
| Job | motors, sensors, lidar, SLAM, navigation, cleaning, docking, settings, maps | translator between the Ecovacs cloud (MQTT), `mdsctl` and `deebot` |
| Also | keeps running without `medusa` (**T**, idle, not while cleaning) | camera AI, voice prompts, clock, Wi-Fi LED and setup, updates, live video |
| Interface | ROS services and topics, master at `localhost:11311` | plugins listed in `/tmp/deebot_px30_ai.conf` |

An app command runs: cloud → `medusa` → ROS service of `deebot`. State runs back the
same way: ROS topic of `deebot` → `medusa` → cloud. So whoever calls the same services
can control the robot; `deebot` knows nothing of Ecovacs servers.

- **medusa → deebot (topics):** `/aiDetectRslt`, `/ai/AIFurnitures`, `/key/Key`,
  `/lds/ControlLds`, `/light/LightControls`, `/map/{AiAreas,DoorSills,ManipulateMap}`,
  `/rtc/*`, `/task/{MicState,VideoState}`, `/wheel/SetWheelSpeed`, `/wifimsg/*`
- **deebot → medusa (topics):** `/task/{WorkState,TaskResult,MapBuildState}`,
  `/alert/Alerts`, `/robot/Robot`, `/prediction/PredictPose`, `/slam/SlamMap`,
  `/map/*`, `/setting/*`, `/lifespan/Lifespan`, `/worklog/*`, `/audio/AudioPlayControl`

## Scripts that tie them together

- `/etc/rc.d/medusa.sh`: loop. When `medusa` ends it runs `killall -9 deebot` and starts
  again. **End the loop before `medusa`**, then `deebot` survives (**T**).
- `/etc/rc.d/deebot.sh`: loop. Kills `medusa` when `deebot` ends.
- `dog.sh`: every 65 s sends `get_fw_manfest` to `sys0` through `mdsctl`; without an `ok`
  in the answer it kills `medusa` and restarts the Wi-Fi. A replacement must answer (**T**).
- `autoOTA.sh` (hourly): exits when `medusa` is not running (**C**).
- If `/data/autostart/medusa.sh` exists, `medusa.sh` starts nothing and
  `/etc/rc.d/autostart.sh` runs that file with `start` at boot (**C**).
- Do not use `/etc/rc.d/medusa.sh stop`: it runs `pkill python`, which hits `roscore` (**C**).

## Message definitions

The complete, commented ROS definitions are embedded as text in `/usr/lib/node/*.so`.
`deebot` also sends the definition of a topic in the connection header, so
`md5sum=*`, `type=*` is enough to subscribe and read it (**T**).

## Services

All numbers little endian. Arrays: `u32` length, then the elements.

**`/task/WorkManage`** `ef9bcaf6bd18298a5c826e0a2ef8809f` (**R**)

| Field | Content |
|---|---|
| `u8` action | 0 start, 1 stop, 2 pause, 3 resume |
| `u8` task | 0 auto, 1 rooms, 2 zones, 5 dock, 7 current task, 13 empty into the station |
| `u8[]` ids | room numbers |
| `Dot[]` areas | `float x, y` in mm; two dots make one rectangle |
| `u8[]` cycles | `medusa` sends one element, 1, for rooms and zones; empty otherwise |
| `u8[]` states + 23 bytes | zero |

41 bytes without arguments, 43 for one room, 58 for one zone. The answer is one byte, 0 = accepted.

**`/setting/SettingManage`** `46b14820c46a58e3f825d9db387ca658` (**R**; fan, water, resume **T**).
Request 46 bytes: [0] 0 read / 1 write, [1] type, [25] = 5. Answer 41 bytes: [0] result,
[1] type; positions above 25 move down by 5.

| Type | Setting | Position in the request |
|---|---|---|
| 0 | resume after charging | [3] |
| 3 | several maps | [2] = 3, [3] |
| 4 | do not disturb | [4] on, [9] h, [10] min, [16] h, [17] min |
| 5 | sweep type | [19] |
| 6 | water level | [20] = level − 1 |
| 7 | suction | [22] 0 to 2, [23] 1 = quiet |
| 8 | carpet boost | [2] = 8, [3] |
| 10 | mop reminder | [34] on, [40] period |
| 12 | obstacle detection | [42] |
| 13 | auto empty | [43] |
| 14 | use own values per room (`setCleanPreference`; **T**) | [44] |
| 15 | passes | [45] |

**Others** (**R**)

| Service | md5 | Request → answer |
|---|---|---|
| `/task/RobotManage` | `cfd9e920d932894ddac5afdaed914536` | `u8` 1 sleep, 3 position known, 4 charging, 5 station → `u32` |
| `/lifespan/lifespan` | `08f1a8b5c6e114d9544298e42a81619a` | `u8` 0 read / 1 reset, `u8` 0 brush, 1 side brushes, 2 filter → `u8, u32, u32` left, `u32, u32` total (minutes) |
| `/worklog/GetLogInfo` | `349803b37ad93c0069b0431de1bb30cc` | `00` → `u32` runs, seconds, m² |
| `/map/ManipulateVirtualWall` | `5ac048cd1de2f92de83f97bf5aac52e9` | op 4 reads the no-go zones |

Changing no-go zones was **not** tried, so that byte layout is unknown.

**`/map/ManipulateSpotArea`** `b4c0915af6ea2e6647bc8ed10e8758db`, rooms.
Request: `u8` op, `u32` map, `u32[]` rooms, `Dot[]` line, `SpotArea[]` areas.
Answer: `u8` result (0 = ok), `u32` map, `u32` areasId, `SpotArea[]`.
Layout from the handler in `liberos_node_map.so`.

| Op | Effect | Used fields | |
|---|---|---|---|
| 0 | read | | **T** |
| 1 | name **and** type | areas: id, name, type | **C** |
| 2 | merge | rooms | **C** |
| 3 | split | one room, line of two dots | **C** |
| 4 | suction, water, passes | areas: id, fanlevel 0 to 3, waterlevel 0 to 3, cleancount | **T** |
| 5, 6 | set, clear the cleaning order (`cleanindex`) | areas: id, cleanindex | **C** |

`SpotArea`: `u32` id, string name, `u8` type, `Dot[]` outline, `Dot` centre, `u32[]`
neighbours, `u32` fanlevel, waterlevel, cleancount, `u8` cleanindex. Merging and splitting
renumber the rooms. The reason for a refusal arrives on `/wifimsg/wifimsgreport`
(`u8` type, `u8` event): 25 split failed, 26 merge failed, 27 too small, 28 crosses a door.
Map 0 returns the working copy, the map number the stored one.

## Topics

| Topic | Content |
|---|---|
| `/task/WorkState` | `u8` type, `u8` state (1 working, 2 paused, otherwise idle), WorkData, `u8` cause. Types: 0 auto, 1 rooms, 2 zones, 5 docking, 9 remote control |
| `/robot/Robot` | bytes 72 to 75: battery %, low, on charger (0/1/3), charge state (0 no, 1 charging, 2 full, 3 and 4 error) |
| `/alert/Alerts` | array of `u8` type, `u8` active. 0 dust box missing, 2 lifted, 3 main brush, 4 side brush, 5 and 6 wheel, 7 cliff sensor, 18 bumper, 31 stuck |
| `/audio/AudioPlayControl` | `u32[]` numbers → `/data/music/DE/default/<n>.ogg`, played through `netmon_ctl -s /tmp/audio_daemon.sock` |
| `/slam/SlamMap` | latched: `u16` w, h, `float` min x, max x, min y, max y, cell (50 mm), `u32` length, cells. **Column by column** (`x * 1200 + y`); 0 unknown, 1 to 127 floor, from 129 wall |

Stored maps and rooms: `/data/FILES/autosave/` (`showspotareas.json`, `chargerdock.json`,
`virtualWall.json`, `slammap`; `showmap.bin` is LZMA, 800 × 800).

## Command socket `/tmp/mds_cmd.sock`

`CFCmd/0.1\0`, `u32` length **big endian**, payload, `\0\0`. Payload of a request:
`element\0json\0`; of an answer: only the JSON. Without the two closing bytes `mdsctl`
hangs and ignores SIGTERM (**T**).

## Lost without medusa

Obstacle detection by camera (bumper and lidar stay with `deebot`), Ecovacs app, updates,
live video from the app, Wi-Fi setup by app, Wi-Fi LED. The keys on the robot: not checked.
