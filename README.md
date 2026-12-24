# De-Bot: local control for the Ecovacs Deebot T9 AIVI

De-Bot replaces the cloud part of the robot's firmware. The robot is controlled through a
web app that runs on the robot itself, without Ecovacs servers, account or app. Motor
control, mapping, navigation and docking still come from the stock firmware.

> **Unofficial project.** Not affiliated with or endorsed by Ecovacs. Product names
> belong to their owners. Use it only on a device you own, and at your own risk: it can
> damage the robot, and you may lose the warranty.
>
> **Stay close when the robot drives.** The stock firmware can keep driving after a stop
> command, see [Known issues](docs/known-issues.md#robot-keeps-driving-after-stop).
>
> **Home network only, never forward a port.** `connectivity` has no login: everyone in the network
> can control the robot and watch its camera. The telnet access from the rooting guide is an
> open root shell; remove it as soon as SSH works.

## Converting a robot

1. [Get root and SSH access](deebot-t9-rooting.md).
2. [Follow the setup guide](docs/setup.md): backup, `connectivity`, internet block, open ports.

Everything here was developed on a single robot with firmware 1.4.9. Another firmware
version may use different interfaces.

## Documentation

| Setup and operation | |
|---|---|
| [Rooting](deebot-t9-rooting.md) | Root access, SSH, autostart hook |
| [Setup guide](docs/setup.md) | Converting a rooted robot step by step |
| [connectivity](docs/connectivity.md) | The web app and server: use, behavior, internals, test status |
| [Own sounds](docs/audio.md) | Replacing voice prompts, volume, formats |
| [Network](docs/network.md) | Internet block, open ports |
| [Backup](docs/backup.md) | Creating and checking a full backup |
| [Known issues](docs/known-issues.md) | Faults, remedies, approaches that failed |

| Technical reference | |
|---|---|
| [Firmware interface](docs/medusa.md) | Processes, start scripts, ROS services and topics |
| [Drive control](docs/drive-control.md) | Wheels, lidar power, safety sensors |
| [Cleaning motors](docs/cleaning.md) | Brushes, fan, mop plate |
| [Camera](docs/camera.md) | Capture, exposure, live picture |
| [Lidar](docs/lidar.md) | Data format, position |
| [System resources](docs/resources.md) | Flash, RAM, CPU, firmware updates |

| Planning | |
|---|---|
| [Roadmap](docs/roadmap.md) | Remaining work, replacing the rest of the firmware |
| [Kernel and ROS 2](docs/modern-kernel-ros.md) | Feasibility of a newer platform |

## Repository

| Path | Content |
|---|---|
| [connectivity/](connectivity/) | Server and web app, run on the robot |
| [robot/](robot/) | Boot scripts for the robot: internet block, closing ports |
| [wasd/](wasd/) | Development tool: remote control from a computer over SSH |

## Conventions in the documentation

Statements are **verified on the robot** unless marked otherwise:

| Mark | Meaning |
|---|---|
| *(recorded)* | seen in the live traffic of the stock firmware, not used by us |
| *(from code)* | read from scripts or binaries, never observed |
| *(untested)* | expected to work, not tried |

## License

[MIT](LICENSE)
