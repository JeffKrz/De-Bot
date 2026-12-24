# Known issues

Faults observed on the robot, their remedies, and approaches that failed. Keep an eye on the
robot until the first two are solved.

| Issue | Remedy | Cause |
|---|---|---|
| [Keeps driving after stop](#robot-keeps-driving-after-stop) | cut wheel power, restart `deebot` | partly known |
| [Does not find the station](#robot-does-not-find-the-station) | place it on the station by hand | unknown |
| [Accepts a start but does not drive](#robot-accepts-a-start-but-does-not-drive) | restart `deebot` | partly known |
| [Room not reached](#room-not-reached) | none | no path found |
| [Camera already in use](#camera-already-in-use) | end the orphaned process | known |

## Restarting deebot

Several faults are cleared by a restart of `deebot`. The stock script starts it again within
seconds, the stored map is kept, and `connectivity` reconnects by itself.

```sh
ssh deebot 'killall -9 deebot'
```

**Only while the robot stands still.** The wheels keep their last speed when `deebot` ends.

## Robot keeps driving after stop

**Symptom:** a stop during the search for the station ends the task and the app shows "Bereit",
but the robot drives on. Further stop commands are accepted without effect.

**Cause:** the station search inside `deebot` continues after the task has ended and keeps sending
wheel commands, about 100 per second. Why the stop does not reach it is unknown.

**Remedy:**

1. Cut the power of wheels and lidar (`/lds/ControlLds` type 1):

   ```sh
   ssh deebot 'cd /data/connectivity && python -c "import manual, time; w = manual.Wheels(\"/connectivity_off\"); w.power(False); time.sleep(0.5); w.pub.close()"'
   ```

2. Check that `deebot` no longer sends wheel commands. This must end with a timeout error:

   ```sh
   ssh deebot 'cd /data/connectivity && python -c "import ros; print(repr(ros.once(\"/wheel/SetWheelSpeed\", 3)))"'
   ```

3. Switch the power on again: the command from step 1 with `w.power(True)`.
4. Restart `deebot`. After the power cut it hangs and accepts docking commands without driving.

The sequence is verified on the robot; these command lines were only run against the simulated one.

The power cut is an emergency measure and deliberately not part of the stop button.

## Robot does not find the station

**Symptom:** after cleaning, the robot drives to the origin of the map instead of the station and
searches there for the infrared signal.

**Cause:** unknown. The position of the station was stored correctly and known to the cleaning
module, but the return started with the target 0, 0.

**Remedy:** place the robot on the station by hand. It charges at once, finds its position after a
few seconds and stores the station again. Whether the next return then works is untested.

`/map/ManipulateCharger` can change the stored station. Its request format is unknown; do not
experiment with it.

## Robot accepts a start but does not drive

A pause of 10 to 15 s after the start, with brushes and fan running, is normal: the robot is
searching for its position. This happens after it was carried or restarted.

**Symptom:** the robot stays in place even after that. Starts and docking commands are accepted, but
no movement follows.

**Cause:** if it does not find its position, `deebot` drops the chosen room and starts a complete
cleaning with a new map. If that is stopped, it stays stuck on the unfinished map.

**Remedy:** restart `deebot`. It loads the stored map again.

## Room not reached

**Symptom:** the robot turns back to the station a few seconds after the start.

**Cause:** the navigation found no path to the room (log entry
`astarFindDestinnation - fail`). Seen once; an influence of the quiet drive was not found, but not ruled
out either.

## Camera already in use

`/dev/video0` allows one user at a time. If the message "Kamera wird schon benutzt" stays although
nobody is watching, an orphaned `v4l2-ctl` blocks the device. `camera.py` removes leftovers of its
own earlier runs at the start. Find others with `ps -ef | grep v4l2-ctl` (parent process 1) and
end them.

## Approaches that failed

| Approach | Why it does not work |
|---|---|
| Driving with the app command `move` | works only in a prepared remote session; after a pause, commands are ignored without an error for minutes. Use the [wheel topic](drive-control.md#wheels) |
| Driving with the lidar switched off | works, but `deebot` can lose its position. `connectivity` switches both on together |
| Switching brushes on once while idle | the firmware switches them off again after 0.4 to 1 s, see [Cleaning motors](cleaning.md#idle-shutdown) |
| Controlling motors with raw `MA` frames on `/protocol/SendSAData` | the firmware compares the echo and restores its own values |
| Ending `medusa` alone | its start script then kills `deebot`. End the script first |
| `/etc/rc.d/medusa.sh stop` | also ends the ROS master *(from code)* |
| `mdsctl` without arguments | hangs at 100 % CPU |
| Static-PIE binaries | crash on the robot; build with `-static -no-pie` |
| SSH commands of about 12,000 characters | are dropped; send scripts over stdin |

## Diagnosis

| Log on the robot | Content |
|---|---|
| `/tmp/log/connectivity.log` | `connectivity`: commands, state changes |
| `/tmp/log/erg_log.txt` | navigation and cleaning |
| `/tmp/log/docking.txt` | return and station search |

`/tmp` is lost at a reboot. Copy the logs beforehand.
