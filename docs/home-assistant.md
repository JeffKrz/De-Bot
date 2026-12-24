# Home Assistant

[custom_components/debot/](../custom_components/debot/) connects Home Assistant to the `connectivity`
server on the robot. Nothing is changed or installed on the robot, no cloud, no extra packages.
Needs Home Assistant **2026.3** or newer (cleaning by area) and a robot running [connectivity](connectivity.md).

*(untested)* in a real Home Assistant and with the real robot, see [Tests](#tests).

## Installation

With HACS *(untested, needs this repository to be public)*: HACS → menu → Custom repositories → `https://github.com/JeffKrz/De-Bot`, type
Integration, then download "De-Bot" and continue with step 2.

By hand:

1. Copy the folder `custom_components/debot` into the `custom_components` folder next to
   `configuration.yaml` (create it if missing).
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → "De-Bot", enter the IP address of the robot.

Give the robot a fixed address in the router. If it changes: menu of the integration →
Reconfigure. Accepted are what `connectivity` accepts itself: IP addresses, plain names and names
ending in `.local`, `.lan`, `.home`, `.fritz.box`, `.home.arpa`.

## Entities

| Entity | Content |
|---|---|
| Vacuum | start, pause, stop, station, locate, suction (quiet, normal, strong, max), rooms |
| Water level, passes | settings, same as in the web app |
| Battery, charging, message | message shows the robot's faults in German, "Keine" if there are none |
| Main brush, side brushes, filter | remaining life in % |
| Cleanings, cleaning time, cleaned area | totals of the robot |

The device page links to the web app. Map, camera, zones, manual control, room editing and the
schedule are only in the web app.

## Cleaning rooms

1. In the settings of the vacuum entity, assign the robot's rooms to Home Assistant areas.
2. Use the action `vacuum.clean_area`:

```yaml
action: vacuum.clean_area
target:
  entity_id: vacuum.deebot
data:
  cleaning_area_id:
    - kitchen
```

**After splitting, merging or renaming rooms, or with a new map, the assignment must be checked
again.** Splitting and merging renumber the rooms, so an old number can mean another room. The
integration compares numbers and names, reports the change under Repairs and refuses to
clean rooms until then. Name the rooms in the web app: between unnamed rooms, a change that
leaves their number the same cannot be noticed.

## Behavior

- Updates arrive through `GET /api/events` within about half a second, nothing is polled. After a
  lost connection it tries again every 10 s; meanwhile the entities are unavailable.
- Start resumes a paused run. A new run is refused during another one and during manual control.
  Start during the return to the station begins a new run.
- Stop is always sent. **The robot can keep driving after a stop**, see
  [Known issues](known-issues.md#robot-keeps-driving-after-stop). Think of this before
  starting it by automation while nobody is at home.
- While a fault is reported and the robot is not working, the vacuum shows "error".
- `connectivity` has no login. Home Assistant reaches the robot itself, so do not forward the robot's
  port for access from outside. Whoever may use the vacuum there controls the robot.

## Tests

`python3 -W ignore -m unittest discover connectivity/tests` runs the integration against the real `connectivity` server
with a simulated `deebot`; Home Assistant and `aiohttp` are replaced by small stand-ins
([test_home_assistant.py](../connectivity/tests/test_home_assistant.py)). Covered: run, pause, resume,
station, stop, rooms, changed rooms, settings, sensors, faults, lost connection.
Not covered: setup dialog, translations, loading in a real Home Assistant.
