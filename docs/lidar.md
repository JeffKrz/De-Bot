# Lidar

Status 2026-12-23, firmware 1.4.9. "Tested" means tested on the robot.
Switching the lidar on and off (shared power with the wheels): see
[drive-control.md](drive-control.md#lidar-and-wheel-power-tested).

## Data (tested)

Topic `/lds/Lds`, type `lds/Lds`, md5 `ba4104feb5e50b9c15d3e29666224d02`, one message
per turn: 5 per second, about 1320 points, 26 KB.

```
Header header
LdsPoint[] points            # float32 x, y, rho, theta, power
prediction/PredictPose ldsPose   # Pose predictPose, Pose pose (Header, float32 x, y, theta)
```

- Points are in the robot frame in mm: **x forward, y left**, origin at the robot
  centre. Fitted from recorded turns with known motion: offset angle about 0 (-2)
  degrees, no measurable shift (30 mm grid), about 25 mm mean error.
- `rho` 0.28 to 7.4 m seen. `power` was always 1000.
- The last 12 bytes are the position at the measurement: x, y in mm, theta in rad,
  counter-clockwise.
- After switching on, data arrives after about 1 s (once 4 s).

## Position (tested)

`/prediction/PredictPose` (md5 `7b470216c350f9e55e9123b5b063d5d3`) is updated also
without a cleaning and with the lidar off. Its origin is arbitrary and it survives
restarts of the app. Drift over long drives has **not** been measured, and it is
unknown whether the firmware corrects it by SLAM in this mode.

## Map in the WASD app (tested)

`wasd/lidar.py` runs on the robot over its own SSH connection, only reads, and sends
x, y as int16 plus the position (about 5 KB per turn). `agent.py` switches the lidar,
only while standing, because switching off cuts the wheel power for a moment.
`drive.py` serves the newest turn at `POST /scan`.

The page keeps hits in 50 mm cells, shown from two hits on. Turns taken while rotating
faster than 0.03 rad per turn are shown but not added, because they are distorted.

- The map lives only in the page and is gone after a reload.
- Cells are never removed: moving people leave traces ("Neu" clears the map).
- The lidar sees one height only. Low obstacles and stairs are not visible.
- It does not stop the robot.

## Unused, not examined

`/slam/SlamMap`, `/map/CompressMap` and others publish the firmware's own map.
