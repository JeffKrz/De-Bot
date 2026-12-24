# Firmware interface

How the stock firmware is structured and how `connectivity` controls it. Valid for firmware 1.4.9.

## Processes

| | `deebot` (ROS node `/node`) | `medusa` (ROS node `/ROSNODE`) |
|---|---|---|
| Job | motors, sensors, lidar, SLAM, navigation, cleaning, docking, settings, maps | translates between the Ecovacs cloud, `mdsctl` and `deebot` |
| Also | keeps running without `medusa` | camera AI, voice prompts, clock, Wi-Fi setup and LED, updates, live video |
| Interface | ROS services and topics, master at `localhost:11311` | plugins listed in `/tmp/deebot_px30_ai.conf` |

Commands run from the cloud through `medusa` to a ROS service of `deebot`; state runs back as ROS
topics. `deebot` knows nothing of the Ecovacs servers. Whoever calls the same services controls
the robot. That is how `connectivity` works.

Without `medusa` these functions are lost: obstacle detection by camera (bumper and lidar remain),
Ecovacs app and live video, updates, Wi-Fi setup and Wi-Fi LED. The keys on the robot were not
checked.

## Start scripts

| Script | Behavior |
|---|---|
| `/etc/rc.d/medusa.sh` | starts `medusa` in a loop. When it ends, the script kills `deebot` and starts again. **End the script before `medusa`** |
| `/etc/rc.d/deebot.sh` | starts `deebot` in a loop and kills `medusa` when `deebot` ends |
| `/etc/rc.d/autostart.sh` | runs every `/data/autostart/*.sh` with `start`, after `deebot` has started |
| `dog.sh` | sends `get_fw_manfest` through `mdsctl` every 65 s. Without `ok` in the answer it kills `medusa` and restarts the Wi-Fi. A replacement must answer |
| `autoOTA.sh` | hourly update check, exits when `medusa` is not running |

**Built-in switch:** if `/data/autostart/medusa.sh` exists, `medusa.sh` starts nothing. The same
applies to `deebot` with `/data/autostart/deebot.sh` *(from code)*. The system partition stays
unchanged; deleting the file restores the original.

## Message definitions

The complete, commented ROS definitions are embedded as text in `/usr/lib/node/*.so`. `deebot` also
sends the definition of a topic in the connection header: subscribing with `md5sum=*` and `type=*`
is enough.

All numbers are little endian. Arrays: `u32` length, then the elements.

## Services

### `/task/WorkManage`

md5 `ef9bcaf6bd18298a5c826e0a2ef8809f`. Starts and stops tasks. Answer: one byte, 0 = accepted.

| Field | Content |
|---|---|
| `u8` action | 0 start, 1 stop, 2 pause, 3 resume |
| `u8` task | 0 everything, 1 rooms, 2 zones, 5 return to station, 7 current task, 13 empty into the station |
| `u8[]` ids | room numbers |
| `Dot[]` areas | `float x, y` in mm; two dots make one rectangle |
| `u8[]` cycles | one element with value 1 for rooms and zones, otherwise empty |
| `u8[]` states + 23 bytes | zero |

Used by us: start for rooms, stop and return. The other combinations are *(recorded)*.

Length: 41 bytes without arguments, 43 for one room, 58 for one zone.

An accepted command is no proof that the robot acts on it, see [Known issues](known-issues.md).

### `/setting/SettingManage`

md5 `46b14820c46a58e3f825d9db387ca658`. Request 46 bytes: [0] 0 read / 1 write, [1] type, [25] = 5.
Answer 41 bytes: [0] result, [1] type; positions above 25 move down by 5.

| Type | Setting | Position in the request |
|---|---|---|
| 0 | resume after charging | [3] |
| 3 | several maps *(recorded)* | [2] = 3, [3] |
| 4 | do not disturb *(recorded)* | [4] on, [9] h, [10] min, [16] h, [17] min |
| 5 | sweep type *(recorded)* | [19] |
| 6 | water level | [20] = level − 1 |
| 7 | suction | [22] 0 to 2, [23] 1 = quiet |
| 8 | carpet boost *(recorded)* | [2] = 8, [3] |
| 10 | mop reminder *(recorded)* | [34] on, [40] period |
| 12 | obstacle detection *(recorded)* | [42] |
| 13 | auto empty *(recorded)* | [43] |
| 14 | use own values per room | [44] |
| 15 | passes *(recorded)* | [45] |

### `/map/ManipulateSpotArea`

md5 `b4c0915af6ea2e6647bc8ed10e8758db`. Reads and changes rooms.

- Request: `u8` op, `u32` map, `u32[]` rooms, `Dot[]` line, `SpotArea[]` areas
- Answer: `u8` result (0 = ok), `u32` map, `u32` areasId, `SpotArea[]`
- `SpotArea`: `u32` id, string name, `u8` type, `Dot[]` outline, `Dot` center, `u32[]` neighbors,
  `u32` fanlevel, waterlevel, cleancount, `u8` cleanindex

| Op | Effect | Used fields |
|---|---|---|
| 0 | read | |
| 1 | set name **and** type | areas: id, name, type |
| 2 | merge | rooms |
| 3 | split | one room, line of two dots |
| 4 | set suction, water, passes | areas: id, fanlevel 0 to 3, waterlevel 0 to 3, cleancount |
| 5, 6 | set, clear the cleaning order *(from code)* | areas: id, cleanindex |

Merging and splitting renumber the rooms. Map 0 returns the working copy, the map number the stored
one. The reason for a refusal arrives on `/wifimsg/wifimsgreport` (`u8` type, `u8` event): 25 split
failed, 26 merge failed, 27 too small, 28 crosses a door.

### Other services

| Service | md5 | Request → answer |
|---|---|---|
| `/task/RobotManage` | `cfd9e920d932894ddac5afdaed914536` | `u8` 1 sleep, 3 position known, 4 charging, 5 station → `u32` |
| `/lifespan/lifespan` | `08f1a8b5c6e114d9544298e42a81619a` | `u8` 0 read / 1 reset *(recorded)*, `u8` 0 brush, 1 side brushes, 2 filter → `u8, u32, u32` left, `u32, u32` total (minutes) |
| `/worklog/GetLogInfo` | `349803b37ad93c0069b0431de1bb30cc` | `00` → `u32` runs, seconds, m² |
| `/map/ManipulateVirtualWall` | `5ac048cd1de2f92de83f97bf5aac52e9` | op 4 reads the no-go zones *(recorded)*; the format for changes is unknown |

## Topics

| Topic | Content |
|---|---|
| `/task/WorkState` | `u8` type, `u8` state (1 working, 2 paused, otherwise idle), WorkData, `u8` cause. Types: 0 everything, 1 rooms, 2 zones, 5 return, 9 remote control |
| `/robot/Robot` | bytes 72 to 75: battery %, low, on charger (0/1/3), charge state (0 no, 1 charging, 2 full, 3 and 4 error) |
| `/alert/Alerts` | array of `u8` type, `u8` active. 0 dust box missing, 2 lifted, 3 main brush, 4 side brush, 5 and 6 wheel, 7 cliff sensor, 18 bumper, 31 stuck |
| `/audio/AudioPlayControl` | `u32[]` numbers → `/data/music/DE/default/<n>.ogg`, played through `netmon_ctl -s /tmp/audio_daemon.sock` |
| `/slam/SlamMap` | latched: `u16` w, h, `float` min x, max x, min y, max y, cell (50 mm), `u32` length, cells. **Column by column** (`x * 1200 + y`); 0 unknown, 1 to 127 floor, from 129 wall |
| `/prediction/PredictPose` | position, see [Lidar](lidar.md#position) |

Other topics *(recorded)*:

- `medusa` to `deebot`: `/aiDetectRslt`, `/ai/AIFurnitures`, `/key/Key`, `/lds/ControlLds`,
  `/light/LightControls`, `/map/{AiAreas,DoorSills,ManipulateMap}`, `/rtc/*`,
  `/task/{MicState,VideoState}`, `/wheel/SetWheelSpeed`, `/wifimsg/*`
- `deebot` to `medusa`: `/task/{TaskResult,MapBuildState}`, `/map/*`, `/setting/*`,
  `/lifespan/Lifespan`, `/worklog/*`

Stored maps and rooms: `/data/FILES/autosave/` (`showspotareas.json`, `chargerdock.json`,
`virtualWall.json`, `slammap`; `showmap.bin` is LZMA, 800 × 800).

Nodes that end without signing off stay listed at the ROS master until the next reboot. Use fixed
node names or sign off at the end.

## Command socket

`mdsctl` talks to `medusa`, and now to `connectivity`, through `/tmp/mds_cmd.sock`:

`CFCmd/0.1\0`, `u32` length **big endian**, payload, `\0\0`

The payload of a request is `element\0json\0`, that of an answer only the JSON. Without the two
closing bytes `mdsctl` hangs and ignores SIGTERM.
