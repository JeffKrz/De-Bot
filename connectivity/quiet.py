# -*- coding: utf-8 -*-
"""Leise Fahrt: Buersten, Saugmotor und Wischplatte aus, solange nicht gereinigt wird.

Gilt auf dem Weg zum gewaehlten Raum oder Bereich und beim Zurueckfahren zur Station.
deebot schaltet die Motoren mit /motor/ControlMotor ein; wir schicken "alles aus"
hinterher und nach der Ankunft seine letzte Nachricht noch einmal. Siehe docs/cleaning.md.
"""
from __future__ import print_function
import struct, threading, time
import ros

NAME = "/connectivity_quiet"
MOTOR = "/motor/ControlMotor"
TOPICS = {MOTOR: ("motor/ControlMotor", "8996f48ca99435163ff361bc18c06ab7")}
# (Typ, Regelart, Wert) wie die Firmware selbst alles ausschaltet
OFF = struct.pack("<I", 5) + b"".join(struct.pack("<BBH", *x) for x in (
    (0, 0, 0), (1, 0, 0), (3, 1, 0), (4, 2, 0), (8, 2, 0)))
ROOMS, ZONE, DOCK = 1, 2, 5
WORKING, PAUSED = 1, 2
LIMIT = 300                 # s; danach lieber laut reinigen als gar nicht


def parse_work(m):
    """WorkState -> (Aufgabe, Zustand, Raumnummern, Eckpunkte)."""
    task, state, n = struct.unpack("<BBI", m[:6])
    ids = tuple(bytearray(m[6:6 + n]))
    k = struct.unpack("<I", m[6 + n:10 + n])[0]
    dots = struct.unpack("<%df" % (2 * k), m[10 + n:10 + n + 8 * k])
    return task, state, ids, dots


def rectangles(dots):
    """Je zwei Punkte sind gegenueberliegende Ecken eines Bereichs."""
    out = []
    for i in range(0, len(dots) - 3, 4):
        a, b, c, d = dots[i:i + 4]
        out.append([(a, b), (c, b), (c, d), (a, d)])
    return out


def inside(x, y, poly):
    hit = False
    for i, (x1, y1) in enumerate(poly):
        x0, y0 = poly[i - 1]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / float(y1 - y0) + x0:
            hit = not hit
    return hit


def running(m):
    return bool(m) and any(struct.unpack("<H", m[i + 2:i + 4])[0] for i in range(4, len(m), 4))


class Quiet(object):
    def __init__(self, rooms, send=None, clock=time.time):
        """rooms() liefert (Kartennummer, Raeume) wie Robot.rooms."""
        self.rooms, self.send, self.clock = rooms, send, clock
        self.lock = threading.RLock()
        self.job = None                    # laufende Aufgabe (Typ, Raeume, Punkte)
        self.mode = None                   # None, "way" oder "dock"
        self.targets = None                # Umrisse der Ziele; None: noch nicht gelesen
        self.last = None                   # letzte Motornachricht von deebot
        self.muted = False                 # unser "alles aus" steht gegen self.last
        self.hits = self.since = 0

    def start(self):
        t = threading.Thread(target=self._run)
        t.daemon = True
        t.start()

    def _run(self):
        while True:
            try:
                pub = ros.Publisher(NAME, TOPICS)
                break
            except Exception:
                time.sleep(5)              # ROS-Master ist noch nicht da
        self.send = lambda m: pub.send(MOTOR, m)
        ros.Listener(MOTOR, self.motor).start()
        ros.Listener("/task/WorkState", self.work).start()
        ros.Listener("/prediction/PredictPose", self.pose, 0.5).start()

    def motor(self, m):
        with self.lock:
            self.last, self.muted = m, False
            self._mute()

    def _mute(self):
        if self.mode and not self.muted and running(self.last):
            self.muted = bool(self.send(OFF))

    def _loud(self, why):
        with self.lock:
            if self.mode:
                print("Leise Fahrt zu Ende: %s" % why)
            self.mode = None
            if self.muted:
                self.muted = False
                self.send(self.last)

    def work(self, m):
        task, state, ids, dots = parse_work(m)
        with self.lock:
            if state == PAUSED:
                return                     # beim Fortsetzen gilt, was vorher galt
            if state != WORKING:
                # deebot schaltet selbst aus; nichts wieder einschalten
                self.job = self.mode = None
                self.muted = False
                return
            job = (task, ids, dots)
            if job == self.job:
                return
            self.job, self.targets, self.hits, self.since = job, None, 0, self.clock()
            if task not in (ROOMS, ZONE, DOCK):
                return self._loud("andere Aufgabe")
            self.mode = "dock" if task == DOCK else "way"
            print("Leise Fahrt: %s" % ("zur Station" if task == DOCK else "zum Ziel"))
            self._mute()
        if task == DOCK:
            return
        targets = rectangles(dots)
        if task == ROOMS:
            try:
                targets = [r["p"] for r in self.rooms()[1] if r["id"] in ids]
            except Exception as e:
                print("Raeume nicht lesbar: %r" % e)
                targets = []
        with self.lock:
            if self.job == job and self.mode == "way":
                self.targets = targets
                if not targets:
                    self._loud("Ziel unbekannt")

    def pose(self, m):
        x, y, _ = struct.unpack("<3f", m[-12:])
        with self.lock:
            if self.mode != "way":
                return
            if self.clock() - self.since > LIMIT:
                return self._loud("Zeit abgelaufen")
            if self.targets is None:
                return
            # zwei Messungen: ein einzelner Sprung der Position zaehlt nicht
            self.hits = self.hits + 1 if any(inside(x, y, p) for p in self.targets) else 0
            if self.hits >= 2:
                self._loud("angekommen")
