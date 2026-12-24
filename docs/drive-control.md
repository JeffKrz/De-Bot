# Drive control

Direct control of wheels and lidar over ROS. Valid for firmware 1.4.9.

ROS Melodic, master `127.0.0.1:11311`. The hardware belongs to the node `/node` (process
`deebot`). Topics can be published as root, for example from Python 2.7.

## Wheels

Topic `/wheel/SetWheelSpeed`, type `wheel/SetWheelSpeed`, md5 `6136b114420b8e6600151ac57541e32e`:

```
uint8 speed_type      # 1
float32[] speed       # [left, right], apparently mm/s
```

| Movement | Values of the stock firmware |
|---|---|
| Forward | 160, 160 |
| Fast | 300, 300 |
| Turn right on the spot | 100, −100 |

**The wheels keep the last value.** Nothing stops them when the sender ends. Every program that
drives must

- send (0, 0) to stop,
- stop when commands fail to arrive (used here: 0.6 s),
- have a second process that stops the wheels if the first one dies,
- evaluate the safety sensors itself.

The reaction time is about 0.05 s. `/wheel/WheelDistanceReport` reports the cumulative distance
[left, right] in mm.

## Lidar and wheel power

Lidar and wheels share one power switch in the motor controller.

| Action | Message | Effect |
|---|---|---|
| Both on | `/lds/ControlLds` type 0 | power on, lidar spins |
| Both off | `/lds/ControlLds` type 1 | lidar stops, wheels without power |
| Power only | `/protocol/SendSAData` `MC`, data `06 01` | wheels work, lidar stays off |
| Power off | `/protocol/SendSAData` `MC`, data `06 02` | both off |

To drive without the lidar: `ControlLds` 1, wait 0.5 s, then `MC 06 01`. `deebot` can lose its
position this way.

**Never cut the power during a task:** `deebot` hangs afterwards, see
[Known issues](known-issues.md#robot-keeps-driving-after-stop).

| Type | Definition | md5 |
|---|---|---|
| `lds/ControlLds` | `uint8 type` | `f6e2733be5bf870ca8285f3b16c4fde5` |
| `protocol/SendSAData` | `byte mainCmd, byte subCmd, uint16 size, byte[] data, uint8 type`; `size` 0 works | `e1fec84077b768d5901783b5bfe7d778` |

## Safety sensors

`/onOffInfo/OnOffInfo`: `uint32` count, then pairs of `uint8` type and value, about once per second
when idle.

| Type | Sensor |
|---|---|
| 0 | bumper |
| 1 | lifted |
| 2 | cliff *(untested)* |
| 5 | water box: 0 none, 1 normal, 2 ultra |

## App commands

The commands of the stock app are also available locally:

```sh
mdsctl wifihandler '{"todo":"IOTtest","td":"getBattery","cmd":"{}"}'
```

`cmd` is a JSON string. Working: `getBattery`, `getChargeState`, `getError`, `getCleanInfo_V2` and
`clean`. `clean` with `{"act":"stop"}` ends the current task. `connectivity` answers these commands as well.
`move` is unsuitable, see [Known issues](known-issues.md#approaches-that-failed).

## Programming on the robot

- Python 2.7 without `zlib` and `roscpp`. `rospy` needs a stub for `roscpp` as well as `ROS_ROOT` and
  `ROS_PACKAGE_PATH`, see `wasd/agent.py`. `connectivity/ros.py` works without `rospy`.
- Old busybox: `timeout -t 5 cmd`.
- The system clock runs in UTC.

## WASD tool

`python3 wasd/drive.py` starts a remote control on the computer with camera, lidar map and cleaning
motors. It sends its scripts over SSH and stores nothing on the robot. For everyday use, the manual
control in `connectivity` is preferable.

- Starting it **ends a running cleaning**.
- Run only one instance: when it ends, it cuts the wheel power.
- It stops when the key is released, after 0.6 s without a signal, and on bumper, lift or cliff.
- Keys: B brushes, 0 to 4 suction, M mop, C camera, L lidar, Shift fast, space everything off.
