# Camera

Capturing pictures from the front camera. Valid for firmware 1.4.9.

## Hardware

One color sensor `m00_b_jx_h65`, 1280x960, 10 bit Bayer, connected to the image processor of the PX30
(`rkisp1`).

| Device | Function |
|---|---|
| `/dev/video0` | main path, used here |
| `/dev/video1` | second path, used by the stock object detection |
| `/dev/video2`, `4`, `5` | raw data, statistics, parameters |
| `/dev/v4l-subdev2` | exposure and gain of the sensor |

## Capturing

```sh
v4l2-ctl -d /dev/video0 --set-fmt-video=width=640,height=480,pixelformat=NV12 \
         --stream-mmap=3 --stream-skip=20 --stream-count=1 --stream-to=/tmp/x.nv12
```

The housing covers the edges. The visible part is about x 16 to 624, y 120 to 440.

## Exposure

Without `medusa` nothing controls the exposure, and pictures are nearly black. The sensor must be
controlled by our own software:

| Control | Id | Range |
|---|---|---|
| `exposure` (lines) | `0x00980911` | from 4 to about the frame length: 1000 at vblank 40, 2000 at 1040 |
| `vertical_blanking` | `0x009e0901` | 40 = about 30 fps, 1040 = 15 fps |
| `analogue_gain` | `0x009e0903` | 0 to 127, strong effect |
| `gain` | `0x00980913` | no visible effect |

Lower `exposure` before `vertical_blanking`, otherwise the driver rejects the value. White balance is not
set either, so raw pictures look yellow-green.

## Live picture

`wasd/camera.py` serves both the WASD tool and `connectivity`: `v4l2-ctl` → FIFO in `/tmp` → crop to 608x320 →
`libjpeg.so.9` → stdout. It controls the exposure, restores the sensor values at the end and stores
nothing on the robot. The browser corrects the white balance.

In the WASD tool: 15 fps, about 21 KB per picture, first picture after 1.7 s, about 16 % of the total CPU.

Notes for changes:

- Draw the pictures with `createImageBitmap` on a canvas. With `<img>` and `decode()`, a single broken
  picture stopped the display in Firefox until the page was reloaded.
- Child processes of Python inherit an ignored SIGPIPE and keep running without a reader. `camera.py`
  therefore restores SIGPIPE and sets `PR_SET_PDEATHSIG`.

## Limits

- Only one user at a time, see [Known issues](known-issues.md#camera-already-in-use).
- Noise and motion blur in the dark, exposure up to 66 ms. Bright daylight is untested.
- Lens distortion is not corrected.
- With `medusa` active: do not use it during a cleaning, both need the same sensor. The effect on the
  stock obstacle detection is untested.
