# -*- coding: utf-8 -*-
"""Zustand und Befehle des Roboters ueber die ROS-Dienste von deebot.

Die Byte-Formate sind von medusa mitgeschnitten, siehe docs/medusa.md.
"""
from __future__ import print_function, unicode_literals
import base64, json, math, os, struct, subprocess, threading, time
import ros

MAPDIR = "/data/FILES/autosave"
VOICE = "/data/music/DE/default"
VOLUME = 100                 # ohne Angabe spielt audioDaemon stumm; siehe docs/audio.md
# Abweichungen je Ansage, z. B. {"119": 20}; liegt nur auf dem Roboter und wirkt sofort
VOLUMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "volumes.json")

WORK = ("/task/WorkManage", "ef9bcaf6bd18298a5c826e0a2ef8809f")
ROBOT = ("/task/RobotManage", "cfd9e920d932894ddac5afdaed914536")
SETTING = ("/setting/SettingManage", "46b14820c46a58e3f825d9db387ca658")
LIFE = ("/lifespan/lifespan", "08f1a8b5c6e114d9544298e42a81619a")
AREAS = ("/map/ManipulateSpotArea", "b4c0915af6ea2e6647bc8ed10e8758db")
TOTAL = ("/worklog/GetLogInfo", "349803b37ad93c0069b0431de1bb30cc")

START, STOP, PAUSE, RESUME = 0, 1, 2, 3                      # WorkManage: Aktion
AUTO, ROOMS, ZONE, DOCK, CURRENT = 0, 1, 2, 5, 7             # WorkManage: Aufgabe
TASKS = {0: "auto", 1: "rooms", 2: "zone", 4: "ai", 5: "dock", 6: "point",
         9: "remote", 12: "patrol", 14: "module"}
# Einstellung: (Typ, Byte in der Anfrage); in der Antwort sind Bytes ab 25 um 5 verschoben
SWITCHES = {"resume": (0, 3), "carpet": (8, 3), "obstacles": (12, 42),
            "byroom": (14, 44)}
FAN, WATER, COUNT = 7, 6, 15
GET, NAME, MERGE, SPLIT, VALUES = 0, 1, 2, 3, 4              # ManipulateSpotArea: Aktion
PARTS = {"brush": 0, "side": 1, "filter": 2}

CHARGE = ("no", "charging", "full", "error", "error")

ERRORS = {
    0: "Staubbehälter fehlt", 2: "Roboter ist angehoben", 3: "Hauptbürste blockiert",
    4: "Seitenbürste blockiert", 5: "Rad blockiert", 6: "Rad blockiert",
    7: "Absturzsensor meldet einen Fehler", 18: "Stoßfänger klemmt",
    31: "Roboter steckt fest", 32: "Fehler 209", 34: "Fehler 120"}


def work_body(action, task, rooms=(), zone=()):
    b = struct.pack("<BBI", action, task, len(rooms)) + bytes(bytearray(rooms))
    b += struct.pack("<I", len(zone) // 2) + struct.pack("<%df" % len(zone), *zone)
    cycles = b"\1" if rooms or zone else b""            # ein Durchgang, wie medusa
    b += struct.pack("<I", len(cycles)) + cycles
    return b + b"\0" * 27                               # states und ExtraWorkData leer


def setting_body(kind, values=None):
    b = bytearray(46)
    b[0], b[1], b[25] = 0 if values is None else 1, kind, 5
    for i, v in (values or {}).items():
        b[i] = v
    return bytes(b)


class RoomError(ValueError):
    """Aenderung an Raeumen nicht moeglich, Text ist fuer den Nutzer."""


# Ereignisse auf /wifimsg/wifimsgreport nach fehlgeschlagenem Teilen oder Verbinden
ROOM_ERRORS = {
    26: "Diese Räume lassen sich nicht verbinden. Sie müssen aneinander grenzen.",
    27: "Einer der neuen Räume wäre zu klein.",
    28: "Die Linie läuft durch eine Tür. Bitte daneben teilen."}


def area_body(op, mapid, ids=(), dots=(), areas=()):
    b = struct.pack("<BII", op, mapid, len(ids)) + struct.pack("<%dI" % len(ids), *ids)
    b += struct.pack("<I", len(dots) // 2) + struct.pack("<%df" % len(dots), *dots)
    b += struct.pack("<I", len(areas))
    for a in areas:                      # map/SpotArea; Umriss, Mitte, Nachbarn bleiben leer
        name = a.get("name", "").encode("utf-8")
        b += struct.pack("<II", a["id"], len(name)) + name
        b += struct.pack("<BI2fI", a.get("type", 0), 0, 0, 0, 0)
        b += struct.pack("<3IB", a.get("fan", 0), a.get("water", 1) - 1, a.get("count", 1), 0)
    return b


def parse_areas(r):
    """Antwort von ManipulateSpotArea -> (Kartennummer, Raeume)."""
    result, mapid, _, n = struct.unpack("<BIII", r[:13])
    if result:
        raise ros.RosError("Räume nicht lesbar")
    out, i = [], 13

    def take(f):
        size = struct.calcsize(f)
        v = struct.unpack(f, r[take.i:take.i + size])
        take.i += size
        return v
    take.i = i
    for _ in range(n):
        num, k = take("<II")
        name = take("<%ds" % k)[0].decode("utf-8", "replace")
        kind, k = take("<BI")
        p = take("<%df" % (2 * k))
        c = take("<2f")
        take("<%dI" % take("<I")[0])                                  # Nachbarraeume
        fan, water, count, _ = take("<3IB")
        out.append({"id": num, "name": name, "type": kind, "c": list(c),
                    "p": [list(q) for q in zip(p[::2], p[1::2])],
                    "fan": fan, "water": water + 1, "count": count})
    return mapid, out


def crop(raw):
    """SLAM-Karte (0 unbekannt, 1-127 Boden, ab 128 Wand) auf den belegten Teil kuerzen.

    Eine Zeile je x, darin y aufsteigend.
    """
    w, h, x0, _, y0, _, cell = struct.unpack("<HH5f", raw[:24])
    table = bytes(bytearray([0] + [1] * 127 + [2] * 128))
    d = raw[28:28 + w * h].translate(table)
    rows = [d[i * h:(i + 1) * h] for i in range(w)]
    used = [i for i, r in enumerate(rows) if r.strip(b"\0")]
    if not used:
        return None
    a, b = used[0], used[-1] + 1
    left = min(len(r) - len(r.lstrip(b"\0")) for r in rows[a:b] if r.strip(b"\0"))
    right = max(len(r.rstrip(b"\0")) for r in rows[a:b])
    return {"x": x0 + a * cell, "y": y0 + left * cell, "cell": cell, "nx": b - a,
            "ny": right - left,
            "data": base64.b64encode(b"".join(r[left:right] for r in rows[a:b])).decode()}


def load(name, default):
    try:
        with open(os.path.join(MAPDIR, name)) as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return default


class Robot(object):
    def __init__(self, on_change=lambda: None, sound=True):
        self.on_change, self.sound = on_change, sound
        self.lock = threading.Lock()              # ein Befehl nach dem anderen
        self.map_lock = threading.Lock()
        self.map_cache, self.map_time = None, 0
        self.trace = []
        self.event = None
        self.s = {"online": False, "task": None, "state": "unknown", "battery": None,
                  "docked": None, "charge": None, "located": None, "pose": None, "errors": [],
                  "settings": {}, "parts": {}, "total": None, "maprev": 0}

    def start(self):
        for t, h, every in (("/task/WorkState", self._work, 0),
                            ("/alert/Alerts", self._alerts, 0),
                            ("/wifimsg/wifimsgreport", self._report, 0),
                            ("/audio/AudioPlayControl", self._audio, 0),
                            ("/prediction/PredictPose", self._pose, 0.5)):
            ros.Listener(t, h, every).start()
        t = threading.Thread(target=self._poll)
        t.daemon = True
        t.start()

    def _set(self, **kw):
        if any(self.s.get(k) != v for k, v in kw.items()):
            self.s.update(kw)
            self.on_change()

    # --- Meldungen von deebot -------------------------------------------------
    def _work(self, m):
        task, state = struct.unpack("<BB", m[:2])
        print("WorkState %s" % base64.b16encode(m).decode())
        was = self.s["state"]
        now = {1: "working", 2: "paused"}.get(state, "idle")
        if now == "working" and was not in ("working", "paused"):
            self.trace = []
        self._set(state=now, task=TASKS.get(task, str(task)) if now != "idle" else None)

    def _alerts(self, m):
        n = struct.unpack("<I", m[:4])[0]
        a = bytearray(m[4:4 + 2 * n])
        self._set(errors=[ERRORS.get(a[i], "Meldung %d" % a[i])
                          for i in range(0, len(a), 2) if a[i + 1]])

    def _report(self, m):
        self.event = struct.unpack("<BB", m[:2])[1]

    def _pose(self, m):
        x, y, a = struct.unpack("<3f", m[-12:])
        if not all(abs(v) < 1e6 for v in (x, y, a)):
            return
        p = [int(round(x)), int(round(y)), round(a, 2)]
        if self.s["state"] == "working" and (
                not self.trace or math.hypot(p[0] - self.trace[-1][0],
                                             p[1] - self.trace[-1][1]) > 60):
            self.trace.append(p[:2])
            del self.trace[:-6000]
        self._set(pose=p)

    def _audio(self, m):
        for n in struct.unpack("<%dI" % (len(m) // 4 - 1), m[4:]):        # uint32[] audioIdx
            self.play(n)

    def play(self, number):
        f = "%s/%d.ogg" % (VOICE, number)
        if self.sound and os.path.exists(f):
            self.audio({"fileList": [{"path": f}], "audioType": 3,
                        "volume": load(VOLUMES, {}).get(str(number), VOLUME)})

    @staticmethod
    def audio(msg):
        try:
            subprocess.Popen(["timeout", "-t", "5", "netmon_ctl", "-s",
                              "/tmp/audio_daemon.sock", "-j", json.dumps(msg)],
                             stdout=subprocess.PIPE).communicate()
        except OSError as e:
            print("Ton: %s" % e)

    # --- regelmaessige Abfragen -------------------------------------------------
    def _poll(self):
        i = 0
        while True:
            try:
                self.refresh(slow=i % 12 == 0)
                i += 1
            except Exception as e:
                if self.s["online"]:
                    print("deebot nicht erreichbar: %r" % e)
                i = 0
                self._set(online=False, state="unknown", task=None)
            time.sleep(5)

    def refresh(self, slow=False):
        ask = lambda op: struct.unpack("<I", ros.call(ROBOT[0], ROBOT[1], struct.pack("B", op))[:4])[0]
        # robot/Robot: nach Header und Pose uint8 battery, lowPower, isOnCharger, chargeState
        b = bytearray(ros.once("/robot/Robot")[72:76])
        if b[0] > 100 or b[3] > 4:
            raise ValueError("robot/Robot unlesbar")
        new = {"battery": b[0], "docked": bool(b[2]), "charge": CHARGE[b[3]],
               "located": bool(ask(3))}
        if slow:
            new["settings"] = self.settings()
            new["parts"] = dict((k, self.part(v)) for k, v in PARTS.items())
            n, sec, area = struct.unpack("<III", ros.call(TOTAL[0], TOTAL[1], b"\0")[:12])
            new["total"] = {"count": n, "hours": sec // 3600, "area": area}
        if self.s["state"] == "unknown":
            new["state"] = "idle"             # WorkState meldet sich nur bei Aenderungen
        self._set(online=True, **new)

    def _get(self, kind):
        r = bytearray(ros.call(SETTING[0], SETTING[1], setting_body(kind)))
        if len(r) != 41 or r[0]:
            raise ros.RosError("Einstellung %d nicht lesbar" % kind)
        return r

    def settings(self):
        f = self._get(FAN)
        s = {"fan": 0 if f[23] else f[22] + 1, "water": self._get(WATER)[20] + 1,
             "count": self._get(COUNT)[40]}
        for k, (kind, i) in SWITCHES.items():
            s[k] = bool(self._get(kind)[i if i < 25 else i - 5])
        return s

    @staticmethod
    def part(n):
        r = struct.unpack("<BIIII", ros.call(LIFE[0], LIFE[1], struct.pack("BB", 0, n)))
        return {"left": r[2], "total": r[4]}  # Minuten

    # --- Befehle ----------------------------------------------------------------
    def work(self, *a, **kw):
        with self.lock:
            r = bytearray(ros.call(WORK[0], WORK[1], work_body(*a, **kw)))
        print("WorkManage %s -> %s" % (a, list(r)))
        if not r or r[0]:
            raise ros.RosError("Antwort %s" % list(r))

    def clean(self, rooms=(), zone=()):
        if rooms:
            self.work(START, ROOMS, rooms=rooms)
        elif zone:
            self.work(START, ZONE, zone=zone)
        else:
            self.work(START, AUTO)

    def pause(self):
        self.work(PAUSE, CURRENT)

    def resume(self):
        self.work(RESUME, CURRENT)

    def stop(self):
        self.work(STOP, CURRENT)

    def dock(self):
        if self.s["state"] in ("working", "paused") and self.s["task"] != "dock":
            self.work(STOP, CURRENT)
            time.sleep(1)
        self.work(START, DOCK)

    def set(self, key, value):
        if key == "fan":                      # 0 leise, 1 normal, 2 stark, 3 max
            kind, v = FAN, {23: 1} if value == 0 else {22: value - 1}
        elif key == "water":
            kind, v = WATER, {20: value - 1}
        elif key == "count":
            kind, v = COUNT, {45: value}
        else:
            kind, i = SWITCHES[key]
            v = {i: int(value)}
            if kind == 8:
                v[2] = 8
        with self.lock:
            ros.call(SETTING[0], SETTING[1], setting_body(kind, v))
            self._set(settings=self.settings())

    def reset_part(self, name):
        with self.lock:
            ros.call(LIFE[0], LIFE[1], struct.pack("BB", 1, PARTS[name]))
            self._set(parts=dict((k, self.part(v)) for k, v in PARTS.items()))

    # --- Raeume ---------------------------------------------------------------------
    def rooms(self):
        mapid = load("showspotareas.json", {}).get("mapid")
        if not mapid:
            return None, []
        return parse_areas(ros.call(AREAS[0], AREAS[1], area_body(GET, mapid)))

    def _change(self, mapid, ids, edit):
        """Prueft Karte und Raeume, fuehrt edit(raeume) aus, liefert Raeume vorher und nachher."""
        with self.lock:
            if self.s["state"] != "idle":
                raise RoomError("Räume lassen sich nur ändern, wenn der Roboter bereit ist.")
            now, old = self.rooms()
            by = dict((a["id"], a) for a in old)
            if now != mapid or not ids or any(i not in by for i in ids):
                self._new_map()
                raise RoomError("Die Karte hat sich geändert. Bitte noch einmal wählen.")
            try:
                edit(by)
            finally:
                self._new_map()
            return old, self.rooms()[1]

    def _new_map(self):
        with self.map_lock:
            self.map_cache = None
        self._set(maprev=self.s["maprev"] + 1)

    def _area(self, op, mapid, **kw):
        self.event = None
        r = bytearray(ros.call(AREAS[0], AREAS[1], area_body(op, mapid, **kw), 25))
        print("ManipulateSpotArea %d -> %s" % (op, r[0]))
        if not r[0]:
            return
        for _ in range(10):              # der Grund kommt getrennt ueber wifimsgreport
            if self.event in ROOM_ERRORS:
                break
            time.sleep(0.1)
        raise RoomError(ROOM_ERRORS.get(self.event, "So lässt sich der Raum nicht teilen. Die "
                                        "Linie muss ganz durch den Raum gehen." if op == SPLIT
                                        else "Der Roboter hat die Änderung nicht angenommen."))

    def name_room(self, mapid, room, name):
        # der Dienst ueberschreibt Name und Typ zusammen
        self._change(mapid, [room], lambda by: self._area(NAME, mapid, areas=[
            {"id": room, "name": name, "type": by[room]["type"]}]))

    def set_room(self, mapid, room, values):
        self._change(mapid, [room], lambda by: self._area(VALUES, mapid, areas=[
            dict(by[room], **values)]))

    def merge(self, mapid, rooms):
        return self._change(mapid, rooms, lambda by: self._area(MERGE, mapid, ids=rooms))

    def split(self, mapid, room, line):
        return self._change(mapid, [room], lambda by: self._area(SPLIT, mapid, ids=[room], dots=line))

    # --- Karte --------------------------------------------------------------------
    def map(self):
        with self.map_lock:
            keep = 4 if self.s["state"] == "working" else 30
            if self.map_cache is None or time.time() - self.map_time > keep:
                self.map_cache = self._read_map()
                self.map_time = time.time()
            return self.map_cache

    def _read_map(self):
        mapid, rooms = self.rooms()
        dock = load("chargerdock.json", {})
        walls = load("virtualWall.json", {})
        same = lambda d: d.get("mapid") == mapid
        return {
            "id": mapid, "rooms": rooms, "grid": crop(ros.once("/slam/SlamMap", 10)),
            "dock": [dock["x"], dock["y"]] if dock.get("GotDock") and same(dock) else None,
            "walls": len(walls.get("virtualWallList", [])) if same(walls) else 0}
