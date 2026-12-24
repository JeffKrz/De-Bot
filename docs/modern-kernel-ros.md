# Kernel and ROS 2: feasibility

Assessment of whether a newer Linux kernel and ROS 2 are possible and worthwhile. **Nothing here was built
or booted.** Sources of the statements: **R** = read from the robot or its backup, **S** = source code or
official pages, **A** = own assessment.

## Result

| | Possible | Worthwhile |
|---|---|---|
| Newer kernel | yes in principle. Mainline cannot read the flash format, Rockchip's 6.1 kernel supports it | only for a concrete reason |
| ROS 2 | yes, also on the old kernel, but `deebot` cannot use it | only with own navigation, stage 2 of the [roadmap](roadmap.md) |

**Recommended order (A):** decode the motor controller protocol, then run ROS 2 on a computer in the home
network with a small driver on the robot, a new kernel last.

## Starting point (R)

Kernel 4.4.185 (vendor build), glibc 2.23, Python 2.7, reduced ROS Melodic (6.9 MB). Melodic has been without
support since 2023, ROS 1 as a whole since May 2025 (S).

`deebot` opens only `/dev/ttyS1` and `/dev/ttyS4` as hardware and loads no kernel module of its own. It could
therefore probably run on a newer kernel (A).

## Hardware support in mainline (7.4 source tree)

| Part | Mainline (S) | Remark |
|---|---|---|
| PX30, serial ports, I2C, SPI, USB, watchdog | yes, `px30.dtsi` | own device tree needed for this board |
| Wi-Fi RTL8188FU, USB `0bda:f179` | yes, `rtl8xxxu` | stability on this robot unknown |
| Camera interface and ISP | yes, `rkisp1` | |
| Camera sensor `jx_h65` | **no** | driver in Rockchip's 6.1 tree, would need porting |
| AI chip RK1608 | **not found** | only `medusa` uses it; we do not need it |
| Sound RK809 | not checked | |
| NAND chip, ID `98 dc 90 26 76 16` | yes (TC58NVG2S0H), controller `px30-nfc` | **but not the data format on it** |

### The flash problem

The partitions do not lie directly on the NAND. Rockchip's translation layer (SFTL 5.0.55, R)
is in between, and mainline has none. A mainline kernel therefore cannot read `/data`, the
root file system or even the partition table.

| Way | Effect |
|---|---|
| **Rockchip kernel 6.1** (`develop-6.1`, 6.1.172) | contains SFTL and the NAND controller node for PX30 (S). Flash layout, both slots and the stock system can stay |
| Mainline, SFTL carried over | SFTL is shipped as generated assembly (14,179 lines), to be adapted for each kernel |
| Mainline, flash reformatted (UBI) | clean, but replaces boot loader and all partitions. **The stock system is gone**, and the backup cannot simply be written back, because it holds the partitions as seen through SFTL |
| Mainline, kernel in the boot slot, system in RAM | no flash access at all, so no permanent storage. Good for a first test only |

6.1 is supported until Dec 2027, 6.18 until Dec 2028 (S, kernel.org).

### Starting another kernel

- The boot slots are Android boot images with an LZ4 kernel and a resource part (R). Slot
  size 6 MiB, 5.1 MB used: **a new kernel must be trimmed.**
- No AVB signature in the boot image (R). This suggests that unsigned kernels start; **untested**.
- U-Boot contains `fastboot` and `rockusb` commands (R). Loading a test kernel into RAM over
  USB would leave the flash untouched. Unknown: where the USB port is reachable on the board.
- SD, SDIO and eMMC are disabled in the device tree (R): no easy start from a card.

## ROS 2

Current long-term version: Lyrical Luth (May 2026, supported until May 2031), arm64 with
Ubuntu 26.04 is tier 1 (S).

- **On the old kernel:** glibc still accepts kernels from 3.7 on arm64 (S), and our dropbear
  built with a current Debian runs. So ROS 2 with its own root directory on `/data` should
  start (A, untested). Packages that need newer system calls may fail.
- **Memory:** 500 MB in total, no swap, about 245 MB available with `deebot` running; it
  uses 126 MB itself (R). Nav2 plus SLAM on the robot would be tight; no reliable
  measurement is known (A).
- **Storage:** 256 MB free on `/data` (R). A full installation does not fit comfortably; a cut-down
  one is needed (A).
- **`deebot` speaks only ROS 1.** The official `ros1_bridge` needs ROS 1 and does not support
  Ubuntu 24.04 or newer (S). A small translator of our own, like the ROS 1 code in
  `connectivity/ros.py`, is the better way (A).

## Benefits (A)

| | Real benefit here | Little benefit here |
|---|---|---|
| New kernel | maintained Wi-Fi driver, own and reproducible build, debugging tools, security fixes | speed; security counts less because the robot has no internet access |
| ROS 2 | ready-made SLAM, navigation, simulation, recording and display; current Python and C++ | as long as `deebot` does the navigation: almost none |

Neither improves the cleaning by itself.

## Effort and risk (A)

| Step | Effort | Risk | Needs hands on the robot |
|---|---|---|---|
| ROS 2 on a computer, translator to ROS 1 | small to medium | low | no |
| ROS 2 cut down on the robot | medium | low (memory) | no |
| Rockchip 6.1 kernel in the spare slot | large | medium | yes, UART and way back |
| Mainline, system in RAM as a test | large | low if loaded over USB | yes, UART and USB |
| Mainline permanently, flash reformatted | very large | **high**, stock system lost | yes, USB loader mode |
| Own driver and navigation instead of `deebot` | very large | medium, wheels keep turning without stop | yes, driving tests |

The last row is the main work, and no kernel or ROS version removes it: motor controller
protocol, lidar, bumper and cliff safety, docking, charging, room cleaning.

## Before touching the kernel

1. Test UART access and the USB loader mode, and restore one partition as a trial.
2. Find out how the slot switch in `sys` works and boot slot 1 once.
3. Read the boot log for the secure boot state.
4. Take the device tree from the boot image as the basis for our own.

## Sources

- Mainline: [px30.dtsi](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/rockchip/px30.dtsi),
  [NAND driver](https://github.com/torvalds/linux/blob/master/drivers/mtd/nand/raw/rockchip-nand-controller.c),
  [rtl8xxxu](https://github.com/torvalds/linux/blob/master/drivers/net/wireless/realtek/rtl8xxxu/core.c),
  [rkisp1](https://github.com/torvalds/linux/blob/master/drivers/media/platform/rockchip/rkisp1/rkisp1-dev.c)
- Rockchip 6.1: [rkflash with SFTL](https://github.com/rockchip-linux/kernel/tree/develop-6.1/drivers/rkflash),
  [jx_h65.c](https://github.com/rockchip-linux/kernel/blob/develop-6.1/drivers/media/i2c/jx_h65.c)
- [Kernel support periods](https://www.kernel.org/category/releases.html)
- [ROS 2 Lyrical](https://discourse.openrobotics.org/t/ros-2-lyrical-luth-released/55021),
  [platforms](https://docs.ros.org/en/lyrical/Releases/lyrical/supported-platforms.html),
  [ros1_bridge](https://github.com/ros2/ros1_bridge),
  [end of Melodic](https://ubuntu.com/blog/ros-foxy-ros-melodic-eol)
