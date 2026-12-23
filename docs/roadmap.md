# Towards our own firmware

Goal: the robot runs without the Ecovacs app and servers. Status 2026-12-23.
Read from the robot (scripts, processes, ROS graph). **Stage 1 is built and was tried
idle**: [debot.md](debot.md) replaces `medusa`; a real cleaning run is still to do.

## What the stock firmware consists of

| Process | Job | Needed later |
|---|---|---|
| `deebot` (`/node`) | motor controller (`/dev/ttyS1`, `/dev/ttyS4`), lidar, SLAM, navigation, cleaning, docking | yes, or a full replacement |
| `medusa` (`/ROSNODE`) | cloud (connected to 2 Ecovacs servers), app commands, camera AI, keys, clock, updates | no, but its local jobs need a replacement |
| `dog.sh` | restarts `medusa` and Wi-Fi when they hang | adapt |
| `autoOTA.sh` (cron, hourly) | updates | remove |

## Built-in switch

- If `/data/autostart/medusa.sh` exists, `/etc/rc.d/medusa.sh` exits without starting `medusa`.
- If `/data/autostart/deebot.sh` exists, the same happens for `deebot`.

So both can be replaced without writing to the system partitions; deleting the file
brings the original back. Catches: `dog.sh` kills `medusa` when it does not answer, and
`deebot.sh` kills `medusa` each time `deebot` ends.

## Two stages

1. **Without the cloud:** replace `medusa`, keep `deebot`. SLAM, room cleaning and
   docking stay; our own server controls them.
2. **Without `deebot`:** own driver for the motor controller, then own navigation.

## To find out before stage 1

1. ~~Full backup of p1 to p9.~~ Done 2026-12-23, see [backup.md](backup.md).
2. Way back: start the second slot (p6/p7) once, and test UART access. `boot_cnt.sh`
   writes a counter to `sys` at every boot; its meaning for the fallback is unknown.
3. Does `deebot` clean, dock and charge without `medusa`? Which commands does it need
   (`/task/WorkManage`, `/setting/SettingManage`, `/map/...`, `/wifimsg/wifimsg`)?
   Commands: known, see [medusa.md](medusa.md). `deebot` keeps running and accepts
   settings and stop; **cleaning, docking and charging still to be tested**.
4. Local jobs of `medusa`: clock and voice prompts are replaced (prompts untested); keys
   not checked; Wi-Fi setup and AI obstacle detection have no replacement.
5. ~~Reading the stock map, rooms and position.~~ Done, see [medusa.md](medusa.md).

## To find out before stage 2

1. Motor controller protocol on the serial port, including: **do wheels and motors stop
   when `deebot` dies or the port goes silent?** Who feeds `/dev/watchdog`?
2. Charging: who controls it, does it end by itself, dock signals (`/power/*`).
3. Untested sensors: cliff, carpet (ultrasonic), 3D range (`/rangeDet`), gyro, dust box.
4. Load during a real cleaning run (RAM, CPU): no swap, only measured idle.
5. LEDs, sound, keys.

Not needed for the start: water flow per level, fragrance dispenser, camera AI.

## Signing off from the ROS master

Nodes that end without signing off stay listed at the master. The agent signs off
since 2026-12-23 (tested: no entry left after a normal end). Not covered: an agent
killed with SIGKILL, and the roughly 50 entries from before; a reboot clears them.
