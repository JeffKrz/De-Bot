# -*- coding: utf-8 -*-
"""Ersatz fuer medusas Befehls-Socket /tmp/mds_cmd.sock (Programm mdsctl).

Nur was auf dem Roboter noch gebraucht wird: dog.sh prueft damit, ob medusa lebt,
WLAN-Skripte spielen darueber Ansagen, und wasd/ fragt Akku und Fehler ab.
"""
from __future__ import print_function, unicode_literals
import json, os, socket, struct, threading

MAGIC = b"CFCmd/0.1\0"


def answer(robot, elem, msg):
    if elem == "sys0" and "get_fw_manfest" in msg:
        return {"ret": "ok", "fw_arm": "1.4.9", "product": "connectivity"}
    if elem == "audio0" and msg.get("cmd") == "play" and "file_number" in msg:
        robot.play(int(msg["file_number"]))
        return {"ret": "ok"}
    if elem == "linkkit" and msg.get("todo") == "network_online":
        return {"ret": "ok"}
    if elem == "wifihandler" and msg.get("todo") == "IOTtest":
        td, s, data = msg.get("td"), robot.s, {}
        if td == "getBattery" and s["battery"] is not None:
            data = {"value": s["battery"], "isLow": int(s["battery"] < 15)}
        elif td == "getChargeState":
            data = {"isCharging": int(s["charge"] == "charging"), "mode": "slot"}
        elif td == "getError":
            data = {"code": [1 if s["errors"] else 0]}
        elif td == "getCleanInfo_V2":
            data = {"state": "idle" if s["state"] == "idle" else "clean"}
        elif td == "clean" and json.loads(msg.get("cmd") or "{}").get("act") == "stop":
            robot.stop()
        else:
            return {"ret": "fail"}
        return {"result": {"body": {"code": 0, "msg": "ok", "data": data}}}
    return {"ret": "fail"}


def recv(c, n):
    b = b""
    while len(b) < n:
        d = c.recv(n - len(b))
        if not d:
            raise ValueError("Verbindung beendet")
        b += d
    return b


def serve_one(robot, c):
    try:
        c.settimeout(5)
        if recv(c, 10) != MAGIC:
            return
        n = struct.unpack(">I", recv(c, 4))[0]
        if n > 65536:
            return
        elem, msg = recv(c, n).split(b"\0", 1)
        recv(c, 2)                                # Abschluss, immer 0
        try:
            r = answer(robot, elem.decode(), json.loads(msg.rstrip(b"\0").decode()))
        except Exception as e:
            r = {"ret": "fail", "err_message": str(e)}
        r = json.dumps(r).encode()
        c.sendall(MAGIC + struct.pack(">I", len(r)) + r + b"\0\0")   # sonst haengt mdsctl
        c.recv(1)                                 # mdsctl legt zuerst auf
    except (socket.error, OSError, ValueError):
        pass
    finally:
        c.close()


def start(robot, path):
    if os.path.exists(path):
        os.unlink(path)
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    os.chmod(path, 0o600)
    s.listen(8)

    def loop():
        while True:
            t = threading.Thread(target=serve_one, args=(robot, s.accept()[0]))
            t.daemon = True
            t.start()
    t = threading.Thread(target=loop)
    t.daemon = True
    t.start()
