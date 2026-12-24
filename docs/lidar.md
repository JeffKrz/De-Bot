# Lidar

Reading distance data and position. Valid for firmware 1.4.9. Switching it on and off, with the power
shared with the wheels: [Drive control](drive-control.md#lidar-and-wheel-power).

## Data

Topic `/lds/Lds`, type `lds/Lds`, md5 `ba4104feb5e50b9c15d3e29666224d02`. One message per turn, 5 per
second, about 1320 points, 26 KB. Data arrives about 1 s after switching on, at most 4 s so far.

```
Header header
LdsPoint[] points               # float32 x, y, rho, theta, power
prediction/PredictPose ldsPose  # Pose predictPose, Pose pose (Header, float32 x, y, theta)
```

- Points are in mm in the robot frame: **x forward, y left**, origin at the center of the robot.
- Mean error about 25 mm, no measurable offset between lidar and robot frame.
- Observed range 0.28 to 7.4 m. `power` is always 1000.
- The last 12 bytes are the position at the measurement: x, y in mm, theta in rad, counterclockwise.

The lidar sees a single height. Low obstacles and stairs stay invisible.

## Position

`/prediction/PredictPose`, md5 `7b470216c350f9e55e9123b5b063d5d3`, is also updated without a cleaning and
with the lidar off. The origin is arbitrary. The drift over long drives was not measured.

The map of the stock firmware is on `/slam/SlamMap`, see [Firmware interface](medusa.md#topics).

## Map in the WASD tool

`wasd/lidar.py` only reads and sends x, y as int16 plus the position, about 5 KB per turn. The page
collects hits in 50 mm cells and shows a cell from two hits on. Turns during a rotation faster than
0.03 rad per turn are distorted and not added.

The map exists only in the page. Cells are not removed, so moving people leave traces. It does not stop
the robot in front of obstacles.
