# Brushes, suction, mop plate

"Tested" means run on the robot, standing on the floor. "Code" means read from
`liberos_node_task_manager.so` only.

## Command (tested)

ROS topic `/motor/ControlMotor`, type `motor/ControlMotor`,
md5 `8996f48ca99435163ff361bc18c06ab7`. Little endian: uint32 count, then per motor
`uint8 type, uint8 controlType, uint16 value`. Send all five entries at once:

| Motor | type | controlType | Values used by the firmware |
|---|---|---|---|
| Main brush | 0 | 0 (voltage) | 120, or 90 in silent mode |
| Side brushes (both) | 1 | 0 | 90 |
| Fan | 3 | 1 (speed) | silent 6000, normal 13000, strong 16000, max 24000 |
| Mop plate (vibrating, "ultra waterbox") | 4 | 4 (pump_start) | water level 1-4: 95, 80, 60, 59 |
| Fragrance dispenser ("xiangxun") | 8 | 3 | 848 (code; never switched on) |

Off: value 0; types 4 and 8 use controlType 2.
All off: `050000000000000001000000030100000402000008020000`.

The mop plate has one vibration strength: current and sound are the same at all four
levels. The level sets the water flow (known from the original app). **How much water
flows per level was not measured.** Entry 4 with controlType 3, value 848 also runs
the plate (tested; the firmware uses it in a few states, meaning of the difference unknown).

## The firmware switches motors off again (tested)

- While idle the firmware publishes "all off" about once per second as soon as
  `/motor/MotorCurrent` shows brush current above 10 (code: log "stop motor"), and
  otherwise every 10 s. Without a counter-measure a motor runs for 0.4 to 1 s.
- Working solution: subscribe to `/motor/ControlMotor` and publish the wanted values
  again whenever an all-off message arrives.
- **Side effect: the main brush speed goes up and down** (heard by the user). Re-sending
  does not prevent the stop, it only shortens it. Measured on `/protocol/SendSAData`
  and `RecvSAData`:

  | Running | Stops reaching the motor controller |
  |---|---|
  | Main brush only | 1 in 7 s (the regular 10 s one) |
  | Main and side brushes | 7 in 7 s, "on" follows after about 1 to 10 ms |

  The side brush current triggers the stop, but the stop hits all motors. That these
  short stops cause the audible change is likely, not proven: the robot reports no
  main brush speed or current.
- Where it comes from (code): the `/motor/MotorCurrent` handler in
  `liberos_node_task_manager.so`, work state byte 0x469 equal to 0 or 2, one of types
  0-2 above 10, then `backmotorControl(0)`, called at 0x13fcdc. The sender and the
  receiver are in the same process (`/node`), so it cannot be intercepted over ROS.
- With wheel current above 10 the same handler takes a branch that sets the wheel speed
  to 0 (code, log "stop robot"). Effect on driving in the app not measured.
- This idle stop is not a stall protection. Stall protection is a separate message,
  `/motor/MotorProtection`. **It was never triggered in a test.**
- Writing `MA` frames to `/protocol/SendSAData` does not work: the hardware node
  compares the echo and restores its own values at once.

## Mop plate while returning to the station (patch in memory only, tested once)

Read 2026-12-23 from `liberos_node_task_manager.so` (sha256 `1f8ef375...`, same on the robot)
and `liberos_node_return.so`.

The firmware runs the mop plate on purpose while it returns and searches:

1. Docking (work type 5, working) sets motor mode 2, `MOTOR_CONTROL_TYPE_RETURN`: main brush 0,
   side brushes 50, fan 0. With the ultra water box (type 2) the plate runs **with the set water
   level**, so it pumps water too.
2. `MonitorUltraWaterBox()` in the return module reports on `task/chargereport` (`u8` type 0, `u8`
   event, `u32` distance): event 0 = plate off, 2 = plate on. It starts with on, and sends
   off only when it sees the station's signals (held about 5 s), an obstacle closer than about
   30 cm with the 3D station, or on the charger. No station signal: the plate stays on.
3. `setMotorControl()` already has a branch "plate off" for mode 2, used after event 0.

**Smallest change: always take that branch.** One instruction, file offset = address:

| Address in `liberos_node_task_manager.so` | Original | New |
|---|---|---|
| `0x1bc340` | `40 0f 00 54` (`b.eq 0x1bc528`) | `7a 00 00 14` (`b 0x1bc528`) |

Only mode 2 gets there; cleaning (mode 1) is untouched. The original bytes were found at this place
in the running process.

**State 2026-12-23:** written into the memory of the running `deebot` (PID 24324) through
`/proc/<pid>/mem`, robot idle in the station; read back correctly, `deebot` kept running and
answering. The file on the robot is unchanged; a restart of `deebot` or a reboot removes the patch.

**Recorded on one drive back (43 s, robot started from idle, not from a cleaning run):** the return
module asked for the plate twice (event 2, for 9 s and 13 s), `/motor/ControlMotor` kept it off
(`4:2/0`) with side brushes at 50, and the plate current never exceeded 300. The room cleaning
started afterwards switched the plate on (`4:3/848`), so cleaning still gets it.
**Not tested yet:** return after a longer cleaning run, a long search without station signal, alerts.

- Not covered: some alerts during docking switch to mode 5 (`WARNING`), which runs the plate too.
- The plate cannot be lifted: the wet pad is still dragged over the floor.
- The system partition is read only. For a trial, write the 4 bytes into the memory of `deebot`
  (gone when `deebot` restarts). Permanent: patched copy in `/data`, bind mounted over
  the original. `/data/autostart/*.sh` runs **after** `deebot` has started, so the script has to
  patch the running process as well or restart `deebot` once.
- Rejected: publishing event 0 ourselves (the return module repeats its own event about every
  200 ms) and water box type or level settings (no "off" level; would also affect cleaning).
- Alternative without touching `deebot`: debot watches `/motor/ControlMotor` and answers "main 0,
  side 50, fan 0, plate on" with the same message and plate off. The plate twitches briefly
  each time, and it works only while debot runs.

## Quiet drive (built in debot, only partly tested)

[debot/quiet.py](../debot/quiet.py), since 2026-12-23. Brushes, fan and mop plate stay off on the way
to the chosen rooms or zone, and on the whole way back to the station.

- How: debot listens to `/motor/ControlMotor` and answers each "on" from `deebot` with "all off". Once
  the position is inside a target (two readings, 0.5 s apart) it sends the last message of
  `deebot` again. After a pause the drive is not quiet again; after a stop nothing is switched on.
- Full cleaning again at once when: the rooms cannot be read, `deebot` changes to another task (for
  example a new map), or the target is not reached within 5 min.
- Limits: short twitch when a motor is switched on; only while debot runs; with several rooms only
  the drive to the first one; not for "clean everything". If debot dies on the way, the motors stay
  off until `deebot` sends the next motor message.
- Why not a patch as for the return: motor mode 1 covers the whole cleaning task and has no branch
  for "on the way". `libDeebot.so` has a pump state (`robot_get_pump_ctl()`, sent as
  `task/TaskStateReport` type 4) that the motor control ignores; its meaning is unknown.
- **Recorded 2026-12-23, start in the living room, room 1 (kitchen):** no current on side brushes and
  plate although `deebot` switched everything on; the same on the two ways back. The robot never
  reached the room: after 5.5 s `deebot` went to docking (work cause 7) without a command from
  the app. Its log shows why: no path from the living room to the kitchen
  (`searchPathToCustomRoom`, `astarFindDestinnation - fail`, `robot_get_clean_state 2`). The owner says
  they intervened, how is not recorded. A link to the quiet drive was not found, but not ruled out.
- **Full test still open:** drive to a room, motors on at arrival, way back after cleaning.
- The 4 byte patch above is not needed for this; it only avoids the twitch of the plate.

## Checking that a motor runs

`/motor/MotorCurrent` (md5 `9315d98a2bebeaf27f1848006d18100f`): uint32 count, then
`uint8 type, uint16 current`, about 1 Hz.

| Motor | Current when running |
|---|---|
| Side brushes (types 1 and 2) | about 60 and 50 |
| Mop plate (type 4) | about 1300 to 1600, up to 5300 when starting |
| Main brush, fan | always about 0: not measured by the robot, confirmed by ear |

`/onOffInfo/OnOffInfo` type 5 is the water box: 0 none, 1 normal, 2 ultra (attached here).

## In the WASD app

Agent command `clean B S W`: brushes 0/1, suction 0-4, mop plate with water level 0-4.
Keys: B, 0-4, M; space switches everything off.

The motors go off when:

| Case | State |
|---|---|
| App ended, or agent killed (SIGKILL, guard process) | tested, within about 1 s |
| Page closed or hidden for more than 6 s (checked every 5 s) | tested |
| Robot lifted (with message on the page) | tested by the user |
| Motor protection message | not tested |

After lifting or motor protection they stay off until switched on again.
Driving with everything running was tested. Do not leave the mop plate running on
one spot: it keeps pumping water.
