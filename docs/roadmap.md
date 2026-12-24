# Roadmap

## Stages

| Stage | Content | State |
|---|---|---|
| 1 | Replace `medusa` with `connectivity`: no cloud, no Ecovacs app | in use, tests open |
| 2 | Replace `deebot`: own motor controller driver, then own navigation | not started |

`deebot` provides SLAM, navigation, cleaning, docking and charging. Stage 2 therefore needs a complete
replacement for all of these.

## Open in stage 1

1. Make stop and return to the station reliable, see [Known issues](known-issues.md).
2. Test a complete cleaning run: way to the room, motors on at arrival, return, charging.
3. Test the reboot with `connectivity`, internet block and closed ports.
4. Test the remaining functions, see [connectivity](connectivity.md#test-status).
5. Check the keys on the robot.

There is no replacement yet for the Wi-Fi setup, obstacle detection by camera and editing of no-go zones.

## Requirements for stage 2

1. **Way back:** test UART access, start the second system slot once, restore one partition as a trial. The
   meaning of the boot counter in `sys` is unknown.
2. **Motor controller protocol** on `/dev/ttyS1` and `/dev/ttyS4`. Most important question: do the wheels
   stop when `deebot` ends or the port goes silent? Also: what serves `/dev/watchdog`?
3. **Charging:** what controls and ends it, signals of the station (`/power/*`).
4. **Sensors:** cliff, carpet (ultrasonic), 3D range (`/rangeDet`), gyroscope, dust box.
5. **Load** during a cleaning run; so far only measured while idle.
6. LEDs, sound and keys.

Newer kernel and ROS 2: [assessment](modern-kernel-ros.md). Not needed: water flow per level, fragrance
dispenser, camera AI.
