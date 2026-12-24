# -*- coding: utf-8 -*-
"""Eigener Zeitplan (statt /schedule/schedule von deebot)."""
from __future__ import print_function, unicode_literals
import json, os, re, threading, time


class Store(object):
    """Kleine JSON-Datei, wird vollstaendig und unteilbar ersetzt."""

    def __init__(self, path, default):
        self.path, self.lock = path, threading.Lock()
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (IOError, OSError):
            self.data = default
        except ValueError:
            os.rename(path, path + ".defekt")
            self.data = default

    def save(self, data):
        with self.lock:
            tmp = self.path + ".neu"
            with open(tmp, "w") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.rename(tmp, self.path)
            self.data = data


def renumber(plan, mapid, old, new):
    """Nach Teilen oder Verbinden: ein Raum ist derselbe, wenn sein Umriss gleich blieb."""
    to = dict((a["id"], b["id"]) for a in old for b in new if a["p"] == b["p"])
    out = []
    for p in plan:
        if p["rooms"] and p.get("map") == mapid:
            rooms = [to[r] for r in p["rooms"] if r in to]
            p = dict(p, rooms=rooms, on=p["on"] and len(rooms) == len(p["rooms"]))
        out.append(p)
    return out


def check(plan):
    """Prueft Eingaben aus der Web-App, wirft ValueError."""
    if not isinstance(plan, list) or len(plan) > 30:
        raise ValueError("Zeitplan ungültig")
    out = []
    for p in plan:
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", p["time"]):
            raise ValueError("Uhrzeit ungültig")
        out.append({"time": p["time"], "on": bool(p["on"]),
                    "days": sorted(set(int(d) for d in p["days"] if 0 <= int(d) <= 6)),
                    "rooms": [int(r) for r in p["rooms"] if 0 <= int(r) <= 255],
                    "map": p.get("map")})
    return out


def due(plan, now, last):
    """Faellige Eintraege; now: struct_time, last: zuletzt bearbeitete Minute.

    Faengt bis zu 5 verpasste Minuten nach, etwa nach einem Neustart des Dienstes.
    """
    t = now.tm_hour * 60 + now.tm_min
    for p in plan:
        h, m = p["time"].split(":")
        at = int(h) * 60 + int(m)
        if p["on"] and now.tm_wday in p["days"] and last < at <= t and t - at <= 5:
            yield p


class Scheduler(threading.Thread):
    def __init__(self, store, run):
        threading.Thread.__init__(self)
        self.daemon = True
        self.store, self.run_job = store, run

    def run(self):
        n = time.localtime()
        day, last = n.tm_yday, n.tm_hour * 60 + n.tm_min
        while True:
            time.sleep(10)
            n = time.localtime()
            if n.tm_yday != day:
                day, last = n.tm_yday, -1
            # Uhr nach dem Start noch nicht gestellt: nicht losfahren
            if n.tm_year >= 2026:
                for p in due(self.store.data, n, last):
                    try:
                        self.run_job(p)
                    except Exception as e:
                        print("Zeitplan %s: %s" % (p["time"], e))
            last = n.tm_hour * 60 + n.tm_min
