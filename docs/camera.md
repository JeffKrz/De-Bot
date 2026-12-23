# Camera

Status 2026-12-23, firmware 1.4.9. "Tested" means tested on the robot.

## Hardware and pipeline (read from the robot)

- One front colour sensor `m00_b_jx_h65`, 1280x960, 10 bit Bayer, connected over MIPI
  to the ISP of the PX30 (`rkisp1`).
- `/dev/video0` main path, `/dev/video1` self path, `/dev/video2` raw,
  `/dev/video4` statistics, `/dev/video5` ISP parameters.
- Sensor controls: `/dev/v4l-subdev2`.
- Stock use (`medusa`): `video1` 1280x960 XBGR for object detection on the RK1608 AI
  chip, `video0` 864x480 NV12 for the app's H.264 live video. When idle, `medusa` does
  not hold the video devices open.

## Capturing (tested)

```sh
v4l2-ctl -d /dev/video0 --set-fmt-video=width=640,height=480,pixelformat=NV12 \
         --stream-mmap=3 --stream-skip=20 --stream-count=1 --stream-to=/tmp/x.nv12
```

The ISP scales to 640x480. The housing window covers the edges; the visible part is
about x 16-624, y 120-440.

**Exposure:** without `medusa` nothing controls it and pictures are nearly black.

| Control | Id | Range |
|---|---|---|
| `exposure` (lines) | `0x00980911` | 4 up to about frame length (1000 at vblank 40, 2000 at 1040) |
| `vertical_blanking` | `0x009e0901` | 40 = apparently 30 fps, 1040 = 15 fps (measured) |
| `analogue_gain` | `0x009e0903` | 0-127, strong effect |
| `gain` | `0x00980913` | no visible effect from 1024 to 4096 |

Lower `exposure` before lowering `vertical_blanking`, otherwise the driver rejects it.

White balance and gamma of the ISP are not set either (the kernel log says
"can not get first iq setting"), so raw pictures look yellow-green.

## Live picture in the WASD app (tested)

`wasd/camera.py` runs on the robot over its own SSH connection, separate from driving:
v4l2-ctl -> FIFO in `/tmp` -> crop to 608x320 -> `libjpeg.so.9` via ctypes -> stdout.
It controls the exposure itself. White balance is done in the browser (SVG filter).
`drive.py` serves the newest frame at `POST /frame`.

- 15 fps, about 21 KB per picture (2.5 Mbit/s), first picture after 1.7 s.
- About 14 % of total CPU, plus 2 % for v4l2-ctl.
- The camera runs only while a visible page requests pictures and stops about 4 s
  later, also if the app on the Mac is killed. Nothing is stored on the robot.
- Sensor controls are restored on exit.

**Do not show the frames with `<img>` + `decode()`:** in Firefox (162) one bad frame made
every later `decode()` fail with "Invalid image request." until the page was reloaded.
The page draws with `createImageBitmap` on a canvas instead and skips bad frames
(tested in headless Firefox with broken frames injected).

**"Kamera wird schon benutzt":** `/dev/video0` has one user at a time. An orphaned
`v4l2-ctl` can block it: a child of Python inherits an ignored SIGPIPE and keeps
running when its reader is gone. `camera.py` therefore restores SIGPIPE, sets
PR_SET_PDEATHSIG and kills leftovers of dead runs at start (tested with SIGKILL).
Find the owner: `ps -ef | grep v4l2-ctl` (parent 1 = orphan).

## Limits

- Only one user at a time. Do not run the live picture during a stock cleaning: both
  need the same sensor. **How the firmware reacts is not tested**, nor is object
  detection after the app has used the camera.
- In the dark: noise and motion blur (up to 66 ms exposure). Bright daylight is not
  tested yet.
- Lens distortion is not corrected.
