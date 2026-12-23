# De-Bot: custom firmware for the Ecovacs Deebot T9 AIVI

> **Unofficial project.** Not affiliated with or endorsed by Ecovacs. Product names
> belong to their owners. Use it only on a device you own, and at your own risk: it can
> damage the robot, and you may lose the warranty.
>
> **Stay close when the robot drives.** It has once kept driving after a stop command, see
> [docs/debot.md](docs/debot.md#stop-does-not-stop-the-wheels).
>
> **Home network only, never forward a port.** `debot` has no login: everyone in the network
> can control the robot and watch its camera. The telnet access from the rooting guide is an
> open root shell; remove it as soon as SSH works.

| Path | Content |
|---|---|
| [deebot-t9-rooting.md](deebot-t9-rooting.md) | Root access, U-Boot, SSH, autostart hook |
| [docs/drive-control.md](docs/drive-control.md) | How driving, lidar, brushes and sensors are controlled |
| [docs/camera.md](docs/camera.md) | Front camera: capture, exposure, live picture |
| [docs/lidar.md](docs/lidar.md) | Lidar data format, position, live map |
| [docs/cleaning.md](docs/cleaning.md) | Brushes, suction levels, mop plate and water levels |
| [docs/medusa.md](docs/medusa.md) | How `medusa` and `deebot` work together, services and messages |
| [docs/debot.md](docs/debot.md) | Our replacement for `medusa`: use, switching, what was tested |
| [docs/network.md](docs/network.md) | Open ports, internet block, access from outside |
| [docs/backup.md](docs/backup.md) | What is backed up, how to check it, what restoring would need |
| [docs/roadmap.md](docs/roadmap.md) | Replacing the stock firmware: stages, open questions |
| [docs/resources.md](docs/resources.md) | Flash, RAM, CPU, partitions, updates: how much room there is |
| [debot/](debot/) | Web app and server that replace `medusa` on the robot: `debot/deploy.sh try` |
| [robot/](robot/) | Scripts that run on the robot: internet block, closing ports |
| [wasd/](wasd/) | Browser WASD remote with live camera, lidar map and cleaning controls: `python3 wasd/drive.py` |

Findings about the robot are recorded in `docs/`. Mark what was tested on the
robot and what was only read from code.

## License

[MIT](LICENSE)
