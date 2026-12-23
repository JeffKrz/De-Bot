#!/usr/bin/env python3
"""WASD-Steuerung fuer den Deebot T9.   Start: python3 wasd/drive.py"""
import argparse, hmac, json, os, secrets, shlex, subprocess, sys
import threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMANDS = {"stop", "halt", "forward", "fast", "back", "left", "right",
            "forward_left", "forward_right"}

BOOT = """import os
n, b = %d, b''
while len(b) < n:
    d = os.read(0, n - len(b))
    if not d: raise SystemExit
    b += d
exec(compile(b, '%s', 'exec'))"""


def ssh_python(host, name):
    """Skript auf dem Roboter starten, ohne es dort zu speichern."""
    # Code ueber stdin, sehr lange SSH-Kommandos lehnt der Roboter ab
    code = (HERE / name).read_bytes()
    proc = subprocess.Popen(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
         "-o", "ServerAliveInterval=2", "-o", "ServerAliveCountMax=3",
         host, "python -u -c " + shlex.quote(BOOT % (len(code), name))],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        proc.stdin.write(code)
        proc.stdin.flush()
    except OSError:
        pass            # SSH gescheitert, der Aufrufer merkt es am Ende von stdout
    return proc


class Robot:
    """Haelt eine SSH-Verbindung zum Agenten offen und verbindet neu."""

    def __init__(self, host, dry):
        self.host, self.dry = host, dry
        self.lidar = False              # gewuenschter Zustand des Lidars
        self.clean = (0, 0, 0)          # Buersten 0/1, Saugstufe 0-4, Wischen 0-4
        self.seen = 0                   # letzter Abruf durch die Seite
        self.lock = threading.Lock()
        self.proc = None
        self.status = {"connected": False, "battery": None, "errors": None,
                       "state": "stop", "blocked": None,
                       "clean": self.clean, "clean_off": None}
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._ping, daemon=True).start()

    def _start(self):
        if self.dry:
            return subprocess.Popen([sys.executable, "-u", str(HERE / "agent.py")],
                                    env={**os.environ, "DEBOT_DRY": "1"},
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        return ssh_python(self.host, "agent.py")

    def _run(self):
        while True:
            proc = self._start()
            with self.lock:
                self.proc = proc
            for line in proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("ready"):
                    self.status["connected"] = True
                    print("Verbunden.", flush=True)
                if "dry" in msg:
                    print("  trocken:", msg["dry"], msg["params"], flush=True)
                if msg.get("clean_off"):
                    print(time.strftime("%H:%M:%S"), "Reinigung aus:", msg["clean_off"], flush=True)
                    self.set_clean((0, 0, 0), msg["clean_off"])
                if "state" in msg:
                    note = " (kein Signal vom Browser)" if msg.get("reason") == "kein Signal" else ""
                    if msg.get("blocked"):
                        note = f" (Sensor: {msg['blocked']})"
                    print(time.strftime("%H:%M:%S"), msg["state"] + note, flush=True)
                self.status.update({k: msg[k] for k in ("battery", "errors", "state", "blocked") if k in msg})
            proc.wait()
            self.status.update(connected=False, state="stop", blocked=None)
            self.set_clean((0, 0, 0))           # nach einem Abbruch nicht von selbst anlaufen
            print("Keine Verbindung zum Roboter, neuer Versuch in 2 s ...", flush=True)
            time.sleep(2)

    def _ping(self):
        while True:
            time.sleep(5)
            if any(self.clean) and time.monotonic() - self.seen > 6:
                print(time.strftime("%H:%M:%S"), "Reinigung aus: Seite nicht offen", flush=True)
                self.set_clean((0, 0, 0))
            # wiederholt den Zustand, falls der Agent neu gestartet ist
            self.send("lidar_on" if self.lidar else "lidar_off")

    def set_lidar(self, on):
        self.lidar = on
        self.send("lidar_on" if on else "lidar_off")

    def set_clean(self, values, why=None):
        self.clean = tuple(values)
        self.status.update(clean=self.clean, clean_off=why)
        self.send("clean %d %d %d" % self.clean)

    def send(self, cmd):
        with self.lock:
            try:
                self.proc.stdin.write(cmd.encode() + b"\n")
                self.proc.stdin.flush()
            except (AttributeError, OSError, ValueError):
                pass


class Stream:
    """Startet eine Bildquelle beim ersten Abruf und schaltet sie ohne Abrufe wieder ab."""
    IDLE = 4

    def __init__(self, host, dry, name, script, switch=lambda on: None):
        self.host, self.dry, self.name, self.script, self.switch = host, dry, name, script, switch
        self.cond = threading.Condition()
        self.proc, self.data, self.seq, self.error, self.used = None, None, 0, None, 0
        self.waiting = 0                # Abrufe, die gerade auf Daten warten

    def frame(self, after):
        """Neueste Daten mit Nummer > after als (Nummer, Daten), sonst (0, Fehlertext)."""
        if self.dry:
            return 0, f"{self.name}: im Trockenlauf nicht verfügbar"
        with self.cond:
            if self.proc is None:
                self.used = time.monotonic()
                self.error = self.data = None
                self.proc = ssh_python(self.host, self.script)
                self.switch(True)
                print(time.strftime("%H:%M:%S"), self.name, "an", flush=True)
                threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
                threading.Thread(target=self._watch, args=(self.proc,), daemon=True).start()
            self.waiting += 1
            self.cond.wait_for(lambda: self.error or self.data and self.seq > after, 12)
            self.waiting -= 1
            self.used = time.monotonic()
            if self.data and self.seq > after:
                return self.seq, self.data
            return 0, self.error or f"{self.name}: keine Daten vom Roboter"

    def _read(self, proc):
        error = f"{self.name} getrennt"
        while True:
            head = proc.stdout.read(4)
            size = int.from_bytes(head, "big")
            data = proc.stdout.read(size) if len(head) == 4 and size < 1000000 else b""
            if not data or len(data) < size:
                break
            if data[:1] == b"{":
                error = json.loads(data)["error"]
                break
            with self.cond:
                self.data, self.seq = data, self.seq + 1
                self.cond.notify_all()
        self.close(proc)
        with self.cond:
            self.switch(False)
            self.proc, self.data, self.error = None, None, error
            self.cond.notify_all()
        print(time.strftime("%H:%M:%S"), self.name, "aus", flush=True)

    def _watch(self, proc):
        while proc.poll() is None:
            time.sleep(1)
            if not self.waiting and time.monotonic() - self.used > self.IDLE:
                return self.close(proc)

    @staticmethod
    def close(proc):
        """stdin schliessen: das Skript raeumt auf und endet."""
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


def make_handler(robot, streams, port, token):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    order = {"lock": threading.Lock(), "seq": 0}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def reply(self, code, body=b"", ctype="application/json", **headers):
            self.send_response(code)
            for key, val in headers.items():
                self.send_header(key.replace("_", "-"), val)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self.reply(403)
            if self.path != "/":
                return self.reply(404)
            page = (HERE / "index.html").read_text("utf-8").replace("__TOKEN__", token)
            self.reply(200, page.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            # Host + Token: fremde Webseiten sollen den Roboter nicht steuern koennen
            body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1000))
            if (self.headers.get("Host") not in hosts
                    or not hmac.compare_digest(self.headers.get("X-Token", ""), token)):
                return self.reply(403)
            robot.seen = time.monotonic()
            if self.path == "/drive":
                try:
                    msg = json.loads(body)
                    cmd, seq = msg["cmd"], float(msg["seq"])
                except (ValueError, KeyError, TypeError):
                    return self.reply(400)
                if cmd not in COMMANDS:
                    return self.reply(400)
                with order["lock"]:
                    if seq > order["seq"]:     # ueberholte Anfragen verwerfen
                        order["seq"] = seq
                        robot.send(cmd)
            elif self.path == "/clean":
                try:
                    msg = json.loads(body)
                    v = [msg["brush"], msg["fan"], msg["mop"]]
                except (ValueError, KeyError, TypeError):
                    return self.reply(400)
                if v[0] not in (0, 1) or v[1] not in range(5) or v[2] not in range(5):
                    return self.reply(400)
                robot.set_clean(v)
            elif self.path in streams:
                try:
                    after = int(json.loads(body)["after"])
                except (ValueError, KeyError, TypeError):
                    return self.reply(400)
                seq, data = streams[self.path].frame(after)
                if not seq:
                    return self.reply(503, json.dumps({"error": data}).encode())
                return self.reply(200, data, "application/octet-stream", X_Frame=str(seq))
            elif self.path != "/status":
                return self.reply(404)
            self.reply(200, json.dumps(robot.status).encode())

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="deebot", help="SSH-Host (Standard: deebot)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--dry-run", action="store_true", help="ohne Roboter, Befehle nur anzeigen")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    token = secrets.token_urlsafe(16)
    robot = Robot(a.host, a.dry_run)
    streams = {"/frame": Stream(a.host, a.dry_run, "Kamera", "camera.py"),
               "/scan": Stream(a.host, a.dry_run, "Lidar", "lidar.py", robot.set_lidar)}
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(robot, streams, a.port, token))
    server.daemon_threads = True
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Steuerung: {url}   (Beenden mit Strg+C)", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        robot.send("halt")
        robot.set_clean((0, 0, 0))
        time.sleep(0.5)


if __name__ == "__main__":
    main()
