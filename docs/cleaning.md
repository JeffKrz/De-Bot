# Cleaning motors

Control of brushes, fan and mop plate. Valid for firmware 1.4.9.

## Command

Topic `/motor/ControlMotor`, type `motor/ControlMotor`, md5 `8996f48ca99435163ff361bc18c06ab7`.
Format: `uint32` count, then per motor `uint8 type, uint8 controlType, uint16 value`. Send all five
entries at once:

| Motor | type | controlType | Values of the firmware |
|---|---|---|---|
| Main brush | 0 | 0 (voltage) | 120, in silent mode 90 |
| Side brushes (both) | 1 | 0 | 90 |
| Fan | 3 | 1 (speed) | silent 6000, normal 13000, strong 16000, max 24000 |
| Mop plate | 4 | 4 (pump) | water level 1 to 4: 95, 80, 60, 59 |
| Fragrance dispenser | 8 | 3 | 848 *(from code)* |

Off: value 0, for types 4 and 8 with controlType 2. Everything off:
`050000000000000001000000030100000402000008020000`

The mop plate has a single vibration strength; the level sets only the water flow. The amount per
level was not measured. The plate cannot be lifted. Do not leave it running on one spot, because it
keeps pumping water. The firmware also uses controlType 3 with value 848 for the plate; the difference
is unknown.

## Checking that a motor runs

`/motor/MotorCurrent`, md5 `9315d98a2bebeaf27f1848006d18100f`: `uint32` count, then
`uint8 type, uint16 current`, about once per second.

| Motor | Current when running |
|---|---|
| Side brushes (types 1 and 2) | about 60 and 50 |
| Mop plate (type 4) | about 1300 to 1600, up to 5300 when starting |
| Main brush, fan | always about 0, not measured by the robot |

## Idle shutdown

While idle, `deebot` switches all motors off every 10 s, and about once per second as soon as the side
brushes draw current. A motor switched on by hand therefore runs for only 0.4 to 1 s.

**Solution:** subscribe to `/motor/ControlMotor` and send the wanted values again after every
"everything off". `connectivity` and the WASD tool do this. The shutdown still reaches the motors for a few
milliseconds, which probably causes the audible change in the speed of the main brush. The sender and
the receiver are in the same process, so it cannot be intercepted over ROS.

This is not a stall protection. That is reported on `/motor/MotorProtection` *(never triggered)*; the
motors must then stay off until they are switched on again on purpose.

## Quiet drive

[connectivity/quiet.py](../connectivity/quiet.py) keeps brushes, fan and mop plate off on the way to the chosen rooms
or zone and back to the station. The firmware would run them the whole way, and pump water while doing so.

- `connectivity` answers every "on" from `deebot` with "everything off". Once two readings of the position lie
  inside a target, it sends the last message of `deebot` again.
- Normal cleaning resumes at once if the rooms cannot be read, `deebot` changes the task, or the target
  is not reached within 5 minutes.
- Motors twitch briefly when `deebot` switches them on. With several rooms, only the way to the first
  one is quiet. The function does not apply to "clean everything".
- If `connectivity` ends on the way, the motors stay off until the next motor message from `deebot`.

Test status: the motors stay off on both ways. Switching on at arrival and a return after a complete
cleaning are untested.

## Alternative: patch for the return

Keeps the mop plate off during the return without `connectivity`. Not in use, because the quiet drive covers
the same case. The patch avoids only the brief twitch.

During the return the firmware uses motor mode 2, which leaves the plate running until the robot sees
the signal of the station. The patch always takes the existing branch "plate off":

| Address in `liberos_node_task_manager.so` (sha256 `1f8ef375…`) | Original | New |
|---|---|---|
| `0x1bc340` (file offset = address) | `40 0f 00 54` (`b.eq 0x1bc528`) | `7a 00 00 14` (`b 0x1bc528`) |

It was written into the memory of the running process through `/proc/<pid>/mem` while idle, and worked
on one return; the next cleaning used the plate normally. A restart of `deebot` removes it. To make it
permanent, a patched copy would have to be bind mounted from `/data` over the original and `deebot`
restarted once *(untested)*. Some alerts during the return switch the plate on regardless *(from code)*.
