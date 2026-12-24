# -*- coding: utf-8 -*-
"""connectivity: Ersatz fuer medusa. Laeuft auf dem Roboter, ohne Ecovacs-Server.

python server.py [--port 80] [--data ORDNER] [--mds SOCKET]
Ohne --mds bleibt medusas Befehls-Socket unberuehrt (Betrieb neben medusa).
"""
from __future__ import print_function, unicode_literals
import argparse, io, json, os, re, socket, struct, subprocess, sys, threading, time
try:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from SocketServer import ThreadingMixIn
except ImportError:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from socketserver import ThreadingMixIn
import manual, mds, quiet, robot, schedule, video
from robot import Robot, PARTS, SWITCHES

HERE = os.path.dirname(os.path.abspath(__file__))
RANGES = {"fan": (0, 3), "water": (1, 4), "count": (1, 2)}
# Fremde Webseiten sollen den Roboter nicht ueber einen umgebogenen Namen erreichen
HOST = re.compile(r"^(\d+\.\d+\.\d+\.\d+|[\w-]+|[\w-]+\.(local|lan|home|fritz\.box|home\.arpa))(:\d+)?$")


class App(object):
    def __init__(self, data):
        self.cond, self.version = threading.Condition(), 0
        self.robot = Robot(self.changed)
        self.plan = schedule.Store(os.path.join(data, "zeitplan.json"), [])
        self.last_job = None
        self.camera = video.Camera()
        self.manual = manual.Manual(self.changed)
        self.quiet = quiet.Quiet(self.robot.rooms)

    def changed(self):
        with self.cond:
            self.version += 1
            self.cond.notify_all()

    def state(self):
        s = dict(self.robot.s)
        s.update(plan=self.plan.data, job=self.last_job, manual=self.manual.s,
                 clock=time.strftime("%H:%M"), points=len(self.robot.trace))
        return s

    def job(self, p):
        """Zeitplan-Eintrag ausfuehren, wenn der Roboter frei ist."""
        r = self.robot
        why = None
        if not r.s["online"]:
            why = "Roboter-Software nicht erreichbar"
        elif r.s["state"] != "idle" and r.s["task"] != "dock":
            why = "Roboter war beschäftigt"
        elif self.manual.s["on"]:
            why = "Roboter wurde von Hand gesteuert"
        elif r.s["errors"]:
            why = r.s["errors"][0]
        elif p["rooms"] and p.get("map") != r.map()["id"]:
            why = "Karte hat sich geändert, bitte Räume neu wählen"
        try:
            if not why:
                r.clean(rooms=p["rooms"])
        except Exception as e:
            why = "Start fehlgeschlagen: %s" % e
        self.last_job = {"time": time.strftime("%d.%m. %H:%M"), "error": why}
        print("Zeitplan %s: %s" % (p["time"], why or "gestartet"))
        self.changed()

    def renumber(self, mapid, old, new):
        """Raumnummern im Zeitplan nachziehen; Termine mit verschwundenen Raeumen abschalten."""
        plan = schedule.renumber(self.plan.data, mapid, old, new)
        if plan != self.plan.data:
            self.plan.save(plan)
            self.changed()

    def command(self, m):
        r, do = self.robot, m["do"]
        if do == "clean":
            rooms = [int(x) for x in m.get("rooms", [])]
            zone = [float(x) for x in m.get("zone", [])]
            if any(not 0 <= x <= 255 for x in rooms):
                raise ValueError("Raum ungültig")
            if zone and (len(zone) != 4 or any(not abs(x) <= 30000 for x in zone)):
                raise ValueError("Bereich ungültig")
            self.manual.close(handover=True)
            r.clean(rooms, zone)
        elif do in ("pause", "resume", "stop", "dock"):
            if do == "dock":
                self.manual.close(handover=True)
            getattr(r, do)()
        elif do == "manual":
            if not m["on"]:
                return self.manual.close()
            if not r.s["online"] or r.s["state"] != "idle":
                raise ValueError("Der Roboter arbeitet gerade. Bitte zuerst stoppen.")
            self.manual.open("%s" % m["id"])
        elif do == "drive":
            k = m["key"]
            if k == "clean":
                v = [int(x) for x in m["value"]]
                if len(v) != 3 or not (0 <= v[0] <= 1 and 0 <= v[1] <= 4 and 0 <= v[2] <= 4):
                    raise ValueError("Wert ungültig")
                k = "clean %d %d %d" % tuple(v)
            elif k not in manual.SPEEDS and k not in ("stop", "halt", "ping"):
                raise ValueError("Richtung ungültig")
            self.manual.command("%s" % m["id"], int(m["seq"]), k)
        elif do == "find":
            r.play(30)
        elif do == "set":
            k, v = m["key"], int(m["value"])
            lo, hi = (0, 1) if k in SWITCHES else RANGES[k]
            if not lo <= v <= hi:
                raise ValueError("Wert ungültig")
            r.set(k, v)
        elif do == "reset":
            if m["part"] not in PARTS:
                raise ValueError("Teil ungültig")
            r.reset_part(m["part"])
        elif do == "plan":
            self.plan.save(schedule.check(m["plan"]))
            self.changed()
        elif do == "name":
            r.name_room(int(m["map"]), int(m["room"]), " ".join(m["name"].split())[:20])
        elif do == "room":
            v = dict((k, int(m[k])) for k in RANGES if k in m)
            if not v or any(not RANGES[k][0] <= x <= RANGES[k][1] for k, x in v.items()):
                raise ValueError("Wert ungültig")
            r.set_room(int(m["map"]), int(m["room"]), v)
        elif do == "merge":
            rooms = sorted(set(int(x) for x in m["rooms"]))
            if len(rooms) < 2:
                raise ValueError("Mindestens zwei Räume wählen")
            self.renumber(int(m["map"]), *r.merge(int(m["map"]), rooms))
        elif do == "split":
            line = [float(x) for x in m["line"]]
            if len(line) != 4 or any(not abs(x) <= 30000 for x in line):
                raise ValueError("Linie ungültig")
            self.renumber(int(m["map"]), *r.split(int(m["map"]), int(m["room"]), line))
        else:
            raise ValueError("Unbekannter Befehl")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30
    app = None

    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        if HOST.match(self.headers.get("Host", "")):
            return True
        self.close_connection = True
        self.reply(403, {"error": "Bitte die IP-Adresse des Roboters verwenden"})

    def do_GET(self):
        if not self.allowed():
            return
        path, _, query = self.path.partition("?")
        try:
            if path == "/":
                with io.open(os.path.join(HERE, "index.html"), "rb") as f:
                    self.reply(200, f.read(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self.reply(200, self.app.state())
            elif path == "/api/map":
                self.reply(200, self.app.robot.map())
            elif path == "/api/trace":
                m = re.search(r"from=(\d+)", query)
                self.reply(200, self.app.robot.trace[int(m.group(1)) if m else 0:])
            elif path == "/api/camera":
                # wie bei Befehlen: den Kopf kann eine fremde Webseite nicht mitschicken
                if self.headers.get("X-Debot") != "1":
                    return self.reply(400, {"error": "Ungültige Anfrage"})
                self.stream()
            elif path == "/api/events":
                self.events()
            else:
                self.reply(404, {"error": "Nicht gefunden"})
        except (socket.error, OSError):
            self.close_connection = True          # Browser ist weg
        except Exception as e:
            self.reply(503, {"error": "%s" % e})

    def stream(self):
        """JPEGs hintereinander, je mit 4 Byte Laenge davor (big endian), bis einer aufhoert."""
        frames = self.app.camera.frames()
        try:
            data = next(frames)                  # Fehler beim Start werden ein normaler 503
            self.close_connection = True
            # kleiner Puffer: bei schlechtem WLAN lieber Bilder auslassen als nachhinken
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                self.wfile.write(struct.pack(">I", len(data)) + data)
                self.wfile.flush()
                try:
                    data = next(frames)
                except video.CameraError:
                    return                       # Verbindung endet, die App verbindet neu
        finally:
            frames.close()

    def events(self):
        """Zustand als Server-Sent Events: sofort, dann bei Aenderung, hoechstens 2 je s."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        while True:
            seen = self.app.version
            self.wfile.write(b"data: " + json.dumps(self.app.state()).encode() + b"\n\n")
            self.wfile.flush()
            time.sleep(0.5)
            with self.app.cond:
                if self.app.version == seen:
                    self.app.cond.wait(15)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            n = -1
        # Diesen Kopf kann eine fremde Webseite nicht ohne Erlaubnis mitschicken
        if self.path != "/api/cmd" or not 0 < n <= 65536 or self.headers.get("X-Debot") != "1":
            self.close_connection = True
            return self.reply(400, {"error": "Ungültige Anfrage"})
        body = self.rfile.read(n)
        try:
            self.app.command(json.loads(body.decode("utf-8")))
            self.reply(200, {"ok": True})
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.reply(400, {"error": "%s" % e})
        except Exception as e:
            print("Befehl %r: %r" % (body[:200], e))
            self.reply(502, {"error": "Roboter hat den Befehl nicht angenommen: %s" % e})


class Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, address):
        pass


def gateway(table="/proc/net/route"):
    """IP des Routers aus der Standardroute, oder None (z. B. WLAN noch nicht verbunden)."""
    with open(table) as f:
        for line in f:
            p = line.split()
            if len(p) > 2 and p[1] == "00000000" and p[2].strip("0"):
                return socket.inet_ntoa(struct.pack("<I", int(p[2], 16)))


def clock():
    """Stellt die Uhr taeglich nach dem Router (kein Internet noetig); die eingebaute laeuft falsch."""
    while True:
        try:
            router = gateway()
            ok = bool(router) and subprocess.call(["timeout", "-t", "40", "ntpd", "-n", "-q",
                                                   "-p", router]) == 0
        except (OSError, IOError):
            return
        print("Uhr gestellt" if ok else "Uhr nicht gestellt")
        time.sleep(86400 if ok else 300)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=80)
    a.add_argument("--data", default=os.path.join(HERE, "data"))
    a.add_argument("--mds")
    a.add_argument("--maps", help="Ordner mit gespeicherten Karten (Test)")
    a.add_argument("--tz", default="CET-1CEST,M3.5.0,M10.5.0/3")   # Deutschland
    a = a.parse_args()
    os.environ["TZ"] = str(a.tz)
    time.tzset()
    if a.maps:
        robot.MAPDIR = a.maps
    if not os.path.isdir(a.data):
        os.makedirs(a.data)
    app = Handler.app = App(a.data)
    server = Server(("", a.port), Handler)        # zuerst: scheitert, wenn schon einer laeuft
    if a.mds:                                     # nur wenn wir medusa wirklich ersetzen
        mds.start(app.robot, a.mds)
        t = threading.Thread(target=clock)
        t.daemon = True
        t.start()
    else:
        app.robot.sound = False                   # sonst spricht der Roboter doppelt
    app.robot.start()
    app.quiet.start()
    schedule.Scheduler(app.plan, app.job).start()
    print("connectivity laeuft auf Port %d" % a.port)
    server.serve_forever()


if __name__ == "__main__":
    # Zeilen sofort ins Protokoll; Umlaute auch ohne eingestellte Sprache
    if sys.version_info[0] == 2:
        import codecs
        sys.stdout = codecs.getwriter("utf-8")(os.fdopen(1, "wb", 0))
    else:
        sys.stdout.reconfigure(line_buffering=True)
    main()
