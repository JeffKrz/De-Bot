# -*- coding: utf-8 -*-
"""Manuelle Steuerung. Zwei Teile in einer Datei:

Manual          im Server: startet den Fahrprozess und reicht Kommandos weiter
main()          der Fahrprozess: sendet Radgeschwindigkeiten an deebot

ACHTUNG: Die Raeder behalten den letzten Wert, bis ein neuer kommt. Deshalb haelt der
Fahrprozess an, wenn DEADMAN s kein Kommando kommt oder der Server stirbt, und ein
Waechterprozess haelt an, falls der Fahrprozess selbst stirbt.

Der Strom fuer Raeder und Lidar wird nur zusammen geschaltet, so wie deebot es selbst
macht, und nur im Leerlauf: Ohne Lidar verliert deebot die Position, und Strom weg
waehrend einer Fahrt laesst es haengen (docs/connectivity.md).
"""
from __future__ import print_function, unicode_literals
import json, os, select, signal, struct, subprocess, sys, threading, time
import ros

DEADMAN = 0.6      # s ohne neues Fahrkommando -> Stopp
MIN_MOVE = 0.3     # s, sonst verpufft kurzes Tippen
REPEAT = 0.25      # s, Radgeschwindigkeit erneut senden
IDLE = 60          # s ohne Lebenszeichen der App -> Steuerung beenden

# (links, rechts) in mm/s; die Firmware selbst nutzt 160 und 300
SPEEDS = {
    "forward": (160, 160), "fast": (300, 300), "back": (-160, -160),
    "left": (-100, 100), "right": (100, -100),
    "forward_left": (90, 190), "forward_right": (190, 90),
}
FAN = (0, 6000, 13000, 16000, 24000)      # aus, leise, normal, stark, maximal (Firmwarewerte)
WATER = (0, 95, 80, 60, 59)               # Wischplatte aus, Wasserstufe 1-4 (Firmwarewerte)
SENSORS = {0: "bump", 1: "lifted", 2: "cliff"}

WHEEL, MOTOR, LDS = "/wheel/SetWheelSpeed", "/motor/ControlMotor", "/lds/ControlLds"
TOPICS = {WHEEL: ("wheel/SetWheelSpeed", "6136b114420b8e6600151ac57541e32e"),
          MOTOR: ("motor/ControlMotor", "8996f48ca99435163ff361bc18c06ab7"),
          LDS: ("lds/ControlLds", "f6e2733be5bf870ca8285f3b16c4fde5")}


# --- im Server ------------------------------------------------------------------
class Manual(object):
    def __init__(self, on_change=lambda: None):
        self.on_change, self.lock = on_change, threading.Lock()
        self.proc, self.owner, self.seq, self.seen = None, None, 0, 0
        self.s = {"on": False, "ready": False, "blocked": None, "error": None,
                  "clean": [0, 0, 0]}

    def _set(self, **kw):
        self.s.update(kw)
        self.on_change()

    def open(self, owner):
        with self.lock:
            if self.proc:
                if self.owner != owner and time.time() - self.seen < 5:
                    raise ValueError("Der Roboter wird schon auf einem anderen Gerät gesteuert")
            else:
                self.proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), ros.MASTER],
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             close_fds=True)
                t = threading.Thread(target=self._read, args=(self.proc,))
                t.daemon = True
                t.start()
                self._set(on=True, ready=False, blocked=None, error=None)
            self.owner, self.seq, self.seen = owner, 0, time.time()

    def command(self, owner, seq, line):
        """seq steigt mit jedem Kommando: ein ueberholtes altes darf nicht nachwirken."""
        with self.lock:
            if not self.proc or owner != self.owner:
                raise ValueError("Die manuelle Steuerung ist beendet")
            self.seen = time.time()
            if seq > self.seq:
                self.seq = seq
                self._write(line)

    def _write(self, line):
        try:
            self.proc.stdin.write((line + "\n").encode("ascii"))
            self.proc.stdin.flush()
        except (IOError, OSError, ValueError):
            pass                                  # Prozess endet gerade, _read meldet es

    def close(self, handover=False):
        """handover: gleich faehrt deebot selbst, der Strom bleibt an."""
        with self.lock:
            p = self.proc
            if p:
                self._write("handover" if handover else "end")
        end = time.time() + 6
        while p and self.proc is p and time.time() < end:
            time.sleep(0.05)
        if p and self.proc is p:
            raise ros.RosError("Die manuelle Steuerung lässt sich nicht beenden")

    def _read(self, p):
        error = "Die manuelle Steuerung wurde unerwartet beendet"
        for l in iter(p.stdout.readline, b""):
            try:
                m = json.loads(l.decode("utf-8"))
            except ValueError:
                continue
            if "end" in m:
                error = m["end"]
            else:
                self._set(**m)
        p.wait()
        p.stdin.close()
        p.stdout.close()
        self.proc = None
        print("Manuelle Steuerung beendet%s" % (": " + error if error else ""))
        self._set(on=False, ready=False, blocked=None, error=error)


# --- Fahrprozess ----------------------------------------------------------------
def out(**kw):
    try:
        os.write(1, (json.dumps(kw) + "\n").encode())
    except OSError:
        pass                                      # Server weg: das Ende von stdin stoppt uns


class Wheels(object):
    def __init__(self, name):
        self.motors, self.active, self.fault, self.busy = [0] * 4, {}, False, False
        self.pub = ros.Publisher(name, TOPICS)
        self.pub.wait()

    def listen(self):
        for t, f in (("/onOffInfo/OnOffInfo", self._sensors), (MOTOR, self._foreign),
                     ("/motor/MotorProtection", self._protection), ("/task/WorkState", self._work)):
            ros.Listener(t, f).start()

    def _sensors(self, m):
        n = struct.unpack("<I", m[:4])[0]
        v = struct.unpack("<%dB" % (2 * n), m[4:4 + 2 * n])
        self.active = dict((SENSORS[t], 1) for t, x in zip(v[::2], v[1::2]) if t in SENSORS and x)

    def _foreign(self, m):
        """deebot schickt im Leerlauf "alles aus", sobald Buerstenstrom fliesst: erneut senden."""
        off = not any(struct.unpack("<H", m[i + 2:i + 4])[0] for i in range(4, len(m), 4))
        if off and any(self.motors):
            self.send_motors()

    def _protection(self, m):
        self.fault = True

    def _work(self, m):
        self.busy = m[1:2] in (b"\1", b"\2")

    def set(self, left, right):
        return self.pub.send(WHEEL, struct.pack("<BI2f", 1, 2, left, right))

    def stop(self):
        for _ in range(3):
            self.set(0, 0)
            time.sleep(0.03)

    def send_motors(self):
        main, side, fan, mop = self.motors
        # (Typ, Regelart, Wert); 4 = Wischplatte, 8 = Duftspender (bleibt aus)
        v = [(0, 0, main), (1, 0, side), (3, 1, fan), (4, 4 if mop else 2, mop), (8, 2, 0)]
        self.pub.send(MOTOR, struct.pack("<I", len(v)) + b"".join(struct.pack("<BBH", *x) for x in v))

    def clean(self, brush, fan, mop):
        # leise laesst die Firmware auch die Hauptbuerste langsamer drehen
        self.motors = [brush and (90 if fan == 1 else 120), brush and 90, FAN[fan], WATER[mop]]
        self.send_motors()

    def power(self, on):
        self.pub.send(LDS, struct.pack("<B", 0 if on else 1))


def blocked(cmd, active):
    if "lifted" in active:
        return "lifted"
    if cmd != "back":
        return "cliff" if "cliff" in active else "bump" if "bump" in active else None
    return None


def guard(ready, life):
    """Haelt die Raeder an, wenn der Fahrprozess stirbt, ohne sich abzumelden."""
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)
    os.close(0)
    os.close(1)
    try:
        w = Wheels("/connectivity_guard")
        os.write(ready, b"g")
        os.close(ready)
        if os.read(life, 1) != b"x":              # x: ordentlich beendet
            w.stop()
            w.clean(0, 0, 0)
            time.sleep(0.2)
        w.pub.close()
    finally:
        os._exit(0)


def loop(w):
    """Bis zum Ende der Steuerung; liefert (Text fuer den Nutzer, Strom aus?)."""
    cur = why = None
    clean, latched = (0, 0, 0), False             # latched: nach Schutzabschaltung erst "aus"
    last_line = last_drive = time.time()
    last_send = started = stop_at = 0
    buf = b""
    while True:
        r = select.select([0], [], [], 0.03)[0]
        now = time.time()
        if w.busy:                                # Taste am Geraet: deebot faehrt jetzt selbst
            return "Der Roboter hat selbst eine Aufgabe begonnen", False
        want = []
        if r:
            data = os.read(0, 4096)
            if not data:
                return "Der Server wurde beendet", True
            last_line = now
            lines = (buf + data).split(b"\n")
            buf = lines.pop()
            for l in lines:
                l = l.decode("ascii", "ignore")
                if l in ("end", "handover"):
                    return None, l == "end"
                if l.startswith("clean "):
                    c = tuple(int(x) for x in l.split()[1:])
                    if not any(c):
                        latched = w.fault = False
                    if c != clean and not latched:
                        clean = c
                        w.clean(*c)
                        out(clean=c)
                elif l in SPEEDS or l in ("stop", "halt"):
                    want.append(l)
        if want:
            # nur das neueste zaehlt, ein Notstopp geht nie verloren
            k = "halt" if "halt" in want else want[-1]
            if k == "halt":
                stop_at = now if cur else 0
            elif k == "stop":
                if cur and not stop_at:
                    stop_at = max(now, started + MIN_MOVE)
            else:
                last_drive, stop_at = now, 0
                reason = blocked(k, w.active)
                if reason != why:
                    why = reason
                    out(blocked=why)
                if not reason and k != cur:
                    if not cur:
                        started = now
                    cur, last_send = k, now
                    if not w.set(*SPEEDS[k]):
                        return "deebot antwortet nicht mehr", False
        if any(clean) and (w.fault or "lifted" in w.active):
            clean, latched = (0, 0, 0), True
            w.clean(*clean)
            why = "lifted" if "lifted" in w.active else "motor"
            out(clean=clean, blocked=why)
        if cur:
            reason = blocked(cur, w.active)
            if reason or now - last_drive > DEADMAN or (stop_at and now >= stop_at):
                cur, stop_at, why = None, 0, reason
                w.stop()
                out(blocked=reason)
            elif now - last_send > REPEAT:
                last_send = now
                if not w.set(*SPEEDS[cur]):
                    return "deebot antwortet nicht mehr", False
        if now - last_line > IDLE:
            return "Beendet, weil die App nicht mehr verbunden war", True


def main():
    ros.MASTER = sys.argv[1]
    up_r, up_w = os.pipe()                        # Waechter ist bereit
    life_r, life_w = os.pipe()                    # schliesst sich, wenn wir enden
    if os.fork() == 0:
        os.close(life_w)
        os.close(up_r)
        guard(up_w, life_r)
    os.close(up_w)
    os.close(life_r)
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: sys.exit(0))
    w, text, off = None, "Die Steuerung ist abgestürzt", False
    try:
        w = Wheels("/connectivity")
        if not os.read(up_r, 1):
            raise ros.RosError("Wächter startet nicht")
        w.listen()
        w.power(True)
        out(ready=True, clean=(0, 0, 0))
        text, off = loop(w)
    except Exception as e:
        text = "Manuelle Steuerung nicht möglich: %s" % e
    finally:
        for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)
        if w:
            if not w.busy:
                w.stop()
                if any(w.motors):
                    w.clean(0, 0, 0)
            if off and not w.busy:
                w.power(False)
            time.sleep(0.2)
            w.pub.close()
            os.write(life_w, b"x")
        out(end=text)
        os._exit(0)


if __name__ == "__main__":
    main()
