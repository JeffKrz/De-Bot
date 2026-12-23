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
