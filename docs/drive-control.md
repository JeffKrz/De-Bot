# Drive control

Status 2026-12-23, firmware 1.4.9. "Tested" means tested on the robot.

## Architecture

ROS melodic, master `127.0.0.1:11311`. Nodes: `/node` (process `deebot`) and
`/ROSNODE` (`medusa`). Raw topics can be published as root from Python 2.7.

## Wheels (tested)

Topic `/wheel/SetWheelSpeed`, type `wheel/SetWheelSpeed`,
md5 `6136b114420b8e6600151ac57541e32e`:

```
uint8 speed_type      # 1
float32[] speed       # [left, right], apparently mm/s
```

- Stock values: 160 forward, 300 fast, (100,-100) spin right.
- Reaction about 0.05 s. All directions tested.
- **The wheels keep the last value.** Always send (0,0) to stop; nothing in the stock
  firmware stops them for you on this path.
- `/wheel/WheelDistanceReport`: cumulative distance [left, right] in mm, not deltas.

## Lidar and wheel power (tested)

Lidar and wheels share one power switch in the motor controller.

| Action | Message | Effect |
|---|---|---|
| lidar on | `/lds/ControlLds` type 0 | power on, lidar spins |
| lidar off | `/lds/ControlLds` type 1 | lidar stops, **wheels lose power too** |
| power only | `/protocol/SendSAData` `MC`, data `06 01` | wheels work, lidar stays off |
| power off | `/protocol/SendSAData` `MC`, data `06 02` | both off |

To drive without lidar: ControlLds 1, wait 0.5 s, then `MC 06 01`.

- `lds/ControlLds`: `uint8 type`, md5 `f6e2733be5bf870ca8285f3b16c4fde5`
- `protocol/SendSAData`: `byte mainCmd, byte subCmd, uint16 size, byte[] data, uint8 type`,
  md5 `e1fec84077b768d5901783b5bfe7d778`. `size` 0 works.

## Brushes (tested)

The IOTtest command `clean` with `{"act":"stop"}` ends the current firmware task and
stops the brushes. It also aborts a running cleaning.
Direct control of brushes, fan and mop plate: [cleaning.md](cleaning.md).

## Sensors

`/onOffInfo/OnOffInfo`: uint32 count, then (type, value) byte pairs. Types: 0 bumper,
1 lifted, 2 cliff. About 1 Hz when idle.
Bumper stop in the WASD app: tested. **Lifted and cliff: not tested.**

## App commands without the cloud (tested)

```sh
mdsctl wifihandler '{"todo":"IOTtest","td":"getBattery","cmd":"{}"}'
```

Also working: `getChargeState`, `getError`, `getCleanInfo_V2`, `clean`, `move`.
`cmd` is a JSON string. **Never run `mdsctl` without arguments**, it hangs at 100 % CPU.

### Why not `move`

`move` (`{"act":"forward"}`, `backward`, `stop`, `turnLeft`, ...) works only while a
remote session is ready. After a pause the firmware enters a preparation phase and
silently ignores commands, seen for more than 3 minutes with the lidar running. The
reply is always an empty `{}`.

## Robot environment gotchas

- Python 2.7 without `zlib` and `roscpp`. `rospy` needs a stub for `roscpp`, plus
  `ROS_ROOT` and `ROS_PACKAGE_PATH`. See `wasd/agent.py`.
- Very long SSH commands (about 12,000 characters) are dropped; send code over stdin.
- Old busybox: `timeout -t 5 cmd`.
- The robot's clock is UTC.

## WASD app

`drive.py` (Mac) serves the page and sends `agent.py` over SSH; nothing is stored on
the robot. Safeguards: stop on key release, stop after 0.6 s without signal, a guard
process that stops the wheels if the agent dies, bumper/lift/cliff block. On exit it
turns lidar and wheel power off if the robot is idle.

Run only one instance: a second one that exits cuts the wheel power of the first.
