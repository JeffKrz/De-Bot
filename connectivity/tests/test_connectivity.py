# -*- coding: utf-8 -*-
"""python3 -m unittest discover connectivity/tests"""
import base64, json, os, socket, struct, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
import fake, manual, mds, quiet, robot, ros, schedule, server, video

F = fake.Fake()
ros.MASTER = F.api
robot.Robot.audio = staticmethod(lambda m: None)


def wait(f, t=8):
    end = time.time() + t
    while time.time() < end:
        if f():
            return True
        time.sleep(0.05)
    return False


class Bytes(unittest.TestCase):
    """Gegen die von medusa mitgeschnittenen Anfragen (dort nicht belegte Bytes auf 0)."""

    def test_voice_has_volume(self):
        sent, old = [], (robot.VOICE, robot.VOLUMES, robot.Robot.audio)
        with tempfile.TemporaryDirectory() as d:
            for n in (119, 178):
                open(os.path.join(d, "%d.ogg" % n), "w").close()
            robot.VOICE, robot.VOLUMES = d, os.path.join(d, "volumes.json")
            robot.Robot.audio = staticmethod(sent.append)
            try:
                robot.Robot()._audio(struct.pack("<II", 1, 178))       # ohne Datei
                with open(robot.VOLUMES, "w") as f:
                    f.write('{"119": 20}')
                robot.Robot()._audio(struct.pack("<III", 2, 178, 119))
            finally:
                robot.VOICE, robot.VOLUMES = old[:2]
                robot.Robot.audio = staticmethod(old[2])
        # ohne Lautstaerke bleibt audioDaemon stumm
        self.assertEqual([m["volume"] for m in sent], [robot.VOLUME, robot.VOLUME, 20])

    def test_work(self):
        z = b"\0"
        self.assertEqual(robot.work_body(1, 7), b"\1\7" + z * 39)
        self.assertEqual(robot.work_body(0, 5), b"\0\5" + z * 39)
        # Laengen und Anfang so, wie medusa sie gesendet hat (Aufzeichnung)
        for kw, n, head in (
                (dict(rooms=[0]), 43, b"\0\1\1\0\0\0\0" + z * 4 + b"\1\0\0\0\1"),
                (dict(rooms=[0, 3]), 44, b"\0\1\2\0\0\0\0\3" + z * 4 + b"\1\0\0\0\1"),
                (dict(zone=[-1000, 500, 200, -300]), 58,
                 b"\0\2" + z * 4 + b"\2\0\0\0\0\0z\xc4\0\0\xfaC\0\0HC\0\0\x96\xc3\1\0\0\0\1")):
            body = robot.work_body(0, 1 if "rooms" in kw else 2, **kw)
            self.assertEqual((len(body), body), (n, head + z * (n - len(head))))

    def test_setting(self):
        b = robot.setting_body(7, {23: 1})
        self.assertEqual((len(b), b[0], b[1], b[23], b[25]), (46, 1, 7, 1, 5))


class Areas(unittest.TestCase):
    def test_get_as_recorded(self):
        self.assertEqual(robot.area_body(0, 1234567890), b"\0\xd2\x02\x96I" + b"\0" * 12)


class Plan(unittest.TestCase):
    def test_due(self):
        p = [{"time": "10:00", "on": True, "days": [2], "rooms": []}]
        at = lambda h, m, d=2: time.struct_time((2026, 12, 23, h, m, 0, d, 357, 0))
        self.assertEqual(len(list(schedule.due(p, at(10, 0), 599))), 1)
        self.assertEqual(len(list(schedule.due(p, at(10, 0), 600))), 0)
        self.assertEqual(len(list(schedule.due(p, at(10, 3), 599))), 1)
        self.assertEqual(len(list(schedule.due(p, at(10, 30), 599))), 0)
        self.assertEqual(len(list(schedule.due(p, at(10, 0, 3), 599))), 0)

    def test_check(self):
        for bad in ("24:00", "9:00", "x"):
            with self.assertRaises(ValueError):
                schedule.check([{"time": bad, "on": 1, "days": [], "rooms": []}])


class QuietDrive(unittest.TestCase):
    """Motornachrichten und WorkState wie am 23.12.2026 mitgeschnitten."""
    motors = staticmethod(lambda *v: struct.pack("<I", 5) + b"".join(struct.pack("<BBH", *x) for x in v))
    CLEAN = motors.__func__((0, 0, 120), (1, 0, 90), (3, 1, 13000), (4, 3, 848), (8, 2, 0))
    BACK = motors.__func__((0, 0, 0), (1, 0, 50), (3, 1, 0), (4, 2, 0), (8, 2, 0))
    ROOM6 = bytes.fromhex("0101010000000600000000010000000100000000000000000000000000000000000000000000000000000009")
    DOCK, IDLE, AUTO = b"\5\1" + b"\0" * 40, b"\7\0" + b"\0" * 40, b"\0\1" + b"\0" * 40

    def setUp(self):
        self.sent, self.now = [], 0
        room = {"id": 6, "p": [[0, 0], [0, 1000], [1000, 1000], [1000, 0]]}
        self.q = quiet.Quiet(lambda: (1, [room, {"id": 2, "p": [[-1000, 0], [-1000, 1000], [0, 1000], [0, 0]]}]),
                             lambda m: self.sent.append(m) or 1, lambda: self.now)

    def at(self, x, y, n=2):
        for _ in range(n):
            self.q.pose(b"\0" * 44 + struct.pack("<3f", x, y, 0))

    def test_way_to_room(self):
        self.q.motor(quiet.OFF)
        self.q.work(self.ROOM6)
        self.q.motor(self.CLEAN)
        self.assertEqual(self.sent, [quiet.OFF])
        self.at(-500, 500)                       # im falschen Raum
        self.at(500, 500, 1)                     # einzelner Sprung
        self.at(-500, 500, 1)
        self.assertEqual(self.sent, [quiet.OFF])
        self.at(500, 500)
        self.assertEqual(self.sent, [quiet.OFF, self.CLEAN])
        self.q.motor(self.CLEAN)                 # angekommen: ab jetzt nicht mehr eingreifen
        self.q.work(b"\1\2" + self.ROOM6[2:])
        self.q.work(self.ROOM6)                  # Pause und weiter
        self.at(-500, 500)
        self.q.motor(self.CLEAN)
        self.assertEqual(len(self.sent), 2)

    def test_return_and_next_run(self):
        self.q.work(self.ROOM6)
        self.at(500, 500)
        self.q.motor(self.CLEAN)
        self.assertEqual(self.sent, [])
        self.q.work(self.DOCK)
        self.q.motor(self.BACK)
        self.at(500, 500)
        self.assertEqual(self.sent, [quiet.OFF] * 2)
        self.q.motor(quiet.OFF)
        self.q.work(self.IDLE)
        self.assertEqual(self.sent, [quiet.OFF] * 2)
        self.q.motor(self.CLEAN)                 # Handsteuerung und Leerlauf bleiben unberuehrt
        self.assertEqual(len(self.sent), 2)

    def test_stop_on_the_way_stays_off(self):
        self.q.work(self.ROOM6)
        self.q.motor(self.CLEAN)
        self.q.work(self.IDLE)
        self.at(500, 500)
        self.assertEqual(self.sent, [quiet.OFF])

    def test_loud_again_when_unsure(self):
        for end in (lambda: self.q.work(self.AUTO), self.late):
            self.setUp()
            self.q.work(self.ROOM6)
            self.q.motor(self.CLEAN)
            end()
            self.assertEqual(self.sent, [quiet.OFF, self.CLEAN])
        self.setUp()
        self.q.rooms = lambda: 1 // 0
        self.q.motor(self.CLEAN)
        self.q.work(self.ROOM6)
        self.assertEqual(self.sent, [quiet.OFF, self.CLEAN])

    def late(self):
        self.now = quiet.LIMIT + 1
        self.at(-500, 500, 1)

    def test_zone(self):
        self.q.work(b"\2\1" + b"\0" * 4 + struct.pack("<I4f", 1 + 1, -1000, 500, 200, -300) + b"\0" * 30)
        self.q.motor(self.CLEAN)
        self.at(300, 0)
        self.assertEqual(len(self.sent), 1)
        self.at(0, 0)
        self.assertEqual(self.sent, [quiet.OFF, self.CLEAN])


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = robot.MAPDIR = tempfile.mkdtemp()
        with open(cls.dir + "/showspotareas.json", "w") as f:
            json.dump({"mapid": F.mapid}, f)
        cls.app = server.Handler.app = server.App(cls.dir)
        cls.srv = server.Server(("127.0.0.1", 0), server.Handler)
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.app.robot.start()
        assert wait(lambda: cls.app.robot.s["online"] and "/task/WorkState" in F.subs)

    def req(self, path, body=None, **head):
        h = {"X-Debot": "1"}
        h.update({k.replace("_", "-"): v for k, v in head.items()})
        r = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return a.status, json.loads(a.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_state(self):
        self.req("/api/cmd", {"do": "set", "key": "fan", "value": 2})
        s = self.req("/api/state")[1]
        self.assertEqual((s["battery"], s["docked"], s["charge"], s["errors"]), (66, True, "charging", []))
        self.assertEqual((s["settings"]["fan"], s["settings"]["water"], s["settings"]["carpet"]), (2, 4, True))
        self.assertEqual(s["total"], {"count": 201, "hours": 56, "area": 1799})

    def test_clean_cycle(self):
        st = lambda: (self.app.robot.s["state"], self.app.robot.s["task"])
        for cmd, want in (({"do": "clean", "rooms": [0]}, ("working", "rooms")), ({"do": "pause"}, ("paused", "rooms")),
                          ({"do": "resume"}, ("working", "rooms")), ({"do": "stop"}, ("idle", None)),
                          ({"do": "dock"}, ("working", "dock")), ({"do": "stop"}, ("idle", None))):
            self.assertEqual(self.req("/api/cmd", cmd)[0], 200)
            self.assertTrue(wait(lambda: st() == want), (cmd, st()))

    def test_fan(self):
        for v in (0, 1, 2, 3):
            self.assertEqual(self.req("/api/cmd", {"do": "set", "key": "fan", "value": v})[0], 200)
            self.assertEqual(self.app.robot.s["settings"]["fan"], v)

    def test_map(self):
        g = self.req("/api/map")[1]["grid"]
        d = base64.b64decode(g["data"])
        self.assertEqual((g["x"], g["y"], g["nx"], g["ny"], len(d)), (-500, -750, 20, 15, 300))
        self.assertEqual((d[0], d[16]), (2, 1))

    def test_rooms(self):
        cmd = lambda **m: self.req("/api/cmd", dict(m, map=F.mapid))
        rooms = lambda: self.req("/api/map")[1]["rooms"]
        a, b = rooms()
        self.assertEqual((a["fan"], a["water"], a["count"], a["p"][0], a["c"]), (0, 2, 1, [-450, -700], [-225, -400]))
        # Name und Werte lassen alles andere stehen
        self.assertEqual(cmd(do="name", room=1, name="  Küche ")[0], 200)
        self.assertEqual(cmd(do="room", room=1, fan=3, water=4)[0], 200)
        self.assertEqual(cmd(do="room", room=1, count=2)[0], 200)
        self.assertEqual(rooms(), [a, dict(b, name="Küche", fan=3, water=4, count=2)])
        # Teilen: Termin fuer Raum 1 folgt der neuen Nummer, der fuer Raum 0 geht aus
        plan = [{"time": "09:30", "on": True, "days": [0], "rooms": [r], "map": F.mapid} for r in (0, 1)]
        self.req("/api/cmd", {"do": "plan", "plan": plan})
        rev = self.app.robot.s["maprev"]
        self.assertEqual(cmd(do="split", room=0, line=[-200, -800, -200, 0])[0], 200)
        self.assertGreater(self.app.robot.s["maprev"], rev)
        self.assertEqual([r["name"] for r in rooms()], ["", "", "Küche"])
        self.assertEqual([(p["rooms"], p["on"]) for p in self.app.plan.data], [([], False), ([2], True)])
        # Ablehnung mit Grund
        self.assertEqual(cmd(do="split", room=0, line=[900, 0, 900, 1]),
                         (400, {"error": "Einer der neuen Räume wäre zu klein."}))
        self.assertEqual(cmd(do="merge", rooms=[0, 1])[0], 200)
        self.assertEqual([r["name"] for r in rooms()], ["", "Küche"])
        for m in (dict(do="merge", rooms=[1, 1]), dict(do="room", room=0, fan=7), dict(do="room", room=0),
                  dict(do="room", room=9, fan=1), dict(do="split", room=0, line=[1, 2])):
            self.assertEqual(cmd(**m)[0], 400, m)
        self.assertEqual(self.req("/api/cmd", {"do": "room", "map": 5, "room": 0, "fan": 1})[0], 400)
        self.req("/api/cmd", {"do": "set", "key": "byroom", "value": 1})
        self.assertTrue(self.app.robot.s["settings"]["byroom"])

    def test_rooms_only_idle(self):
        self.app.robot.s["state"] = "working"
        try:
            self.assertEqual(self.req("/api/cmd", {"do": "room", "map": F.mapid, "room": 0, "fan": 1})[0], 400)
        finally:
            self.app.robot.s["state"] = "idle"

    def test_camera(self):
        grab = self.dir + "/grab.py"
        with open(grab, "w") as f:         # wie camera.py: endet, wenn stdin schliesst
            f.write("""import os, select, struct, sys, time
n = 0
while not select.select([0], [], [], 0.02)[0]:
    n += 1
    d = b"\\xff\\xd8" + str(n).encode() * 1000
    os.write(1, struct.pack(">I", len(d)) + d)
""")
        cam = self.app.camera = video.Camera(grab)
        self.assertEqual(self.req("/api/camera", X_Debot="0")[0], 400)
        self.assertIsNone(cam.proc)

        def watch():
            r = urllib.request.urlopen(urllib.request.Request(self.url + "/api/camera", headers={"X-Debot": "1"}), timeout=5)
            return r, lambda: r.read(struct.unpack(">I", r.read(4))[0])
        (a, pic_a), (b, pic_b) = watch(), watch()
        first = cam.proc.pid
        self.assertTrue(all(p()[:2] == b"\xff\xd8" for p in (pic_a, pic_b, pic_a, pic_b)))
        a.close()
        self.assertTrue(wait(lambda: cam.viewers == 1))
        self.assertEqual((pic_b()[:2], cam.proc.pid), (b"\xff\xd8", first))        # laeuft fuer b weiter
        b.close()
        self.assertTrue(wait(lambda: cam.proc is None and cam.viewers == 0))
        with open(grab, "w") as f:
            f.write("""import os, struct
d = b'{"error": "Kamera wird schon benutzt"}'
os.write(1, struct.pack(">I", len(d)) + d)
""")
        self.assertEqual(self.req("/api/camera"), (503, {"error": "Kamera wird schon benutzt"}))
        self.assertTrue(wait(lambda: cam.viewers == 0))

    def drive(self, key, seq, who="a", **kw):
        return self.req("/api/cmd", dict(kw, do="drive", id=who, key=key, seq=seq))

    def manual_on(self):
        del F.got[:]
        self.assertEqual(self.req("/api/cmd", {"do": "manual", "on": 1, "id": "a"})[0], 200)
        self.assertTrue(wait(lambda: self.app.manual.s["ready"]), self.app.manual.s)

    def manual_off(self):
        self.assertEqual(self.req("/api/cmd", {"do": "manual", "on": 0})[0], 200)
        self.assertFalse(self.app.manual.s["on"])

    def test_manual(self):
        speed = lambda: [struct.unpack("<BI2f", m)[2:] for t, m in list(F.got) if t == manual.WHEEL]
        lds = lambda: [m for t, m in list(F.got) if t == manual.LDS]
        self.addCleanup(self.app.manual.close)
        self.manual_on()
        self.assertTrue(wait(lambda: lds() == [b"\0"]))                # Lidar und Raeder zusammen an
        self.assertEqual(speed(), [])
        self.assertEqual(self.drive("forward", 1)[0], 200)
        self.assertTrue(wait(lambda: (160, 160) in speed()))
        # Ohne weiteres Kommando haelt er von selbst an
        self.assertTrue(wait(lambda: speed()[-1] == (0, 0), 1.2))
        # Ein ueberholtes altes Kommando wirkt nicht
        self.drive("halt", 9)
        time.sleep(0.2)                                               # Halt kommt dreifach
        n = len(speed())
        self.drive("forward", 8)
        time.sleep(0.2)
        self.assertEqual(len(speed()), n)
        # Stossfaenger: vorwaerts gesperrt, rueckwaerts frei
        F.publish("/onOffInfo/OnOffInfo", b"\2\0\0\0\0\1\1\0")
        time.sleep(0.2)
        self.drive("forward", 10)
        self.assertTrue(wait(lambda: self.app.manual.s["blocked"] == "bump"))
        self.assertEqual(len(speed()), n)
        self.drive("back", 11)
        self.assertTrue(wait(lambda: (-160, -160) in speed()))
        self.assertTrue(wait(lambda: self.app.manual.s["blocked"] is None))
        self.drive("halt", 12)
        F.publish("/onOffInfo/OnOffInfo", b"\2\0\0\0\0\0\1\0")
        # Buersten: gegen das "alles aus" von deebot erneut senden
        self.drive("clean", 13, value=[1, 2, 0])
        self.assertTrue(wait(lambda: self.app.manual.s["clean"] == [1, 2, 0]))
        motor = lambda: [m for t, m in list(F.got) if t == manual.MOTOR]
        self.assertEqual(motor()[-1].hex(), "05000000" "00007800" "01005a00" "0301c832" "04020000" "08020000")
        F.publish(manual.MOTOR, bytes.fromhex("050000000000000001000000030100000402000008020000"))
        self.assertTrue(wait(lambda: len(motor()) == 2))
        # Ein zweites Geraet kommt nicht dazwischen
        self.assertEqual(self.req("/api/cmd", {"do": "manual", "on": 1, "id": "b"})[0], 400)
        self.assertEqual(self.drive("forward", 99, "b")[0], 400)
        self.app.job({"time": "09:30", "rooms": []})
        self.assertEqual(self.app.last_job["error"], "Roboter wurde von Hand gesteuert")
        self.manual_off()
        self.assertEqual((speed()[-1], lds()), ((0, 0), [b"\0", b"\1"]))
        self.assertEqual(motor()[-1].hex(), "050000000000000001000000030100000402000008020000")
        self.assertEqual(self.drive("forward", 100)[0], 400)

    def test_manual_handover(self):
        """Startet deebot selbst, bleibt der Strom an."""
        lds = lambda: [m for t, m in list(F.got) if t == manual.LDS]
        self.manual_on()
        self.assertEqual(self.req("/api/cmd", {"do": "clean", "rooms": [0]})[0], 200)
        self.assertEqual((self.app.manual.s["on"], lds()), (False, [b"\0"]))
        self.assertTrue(wait(lambda: self.app.robot.s["state"] == "working"))
        self.assertEqual(self.req("/api/cmd", {"do": "manual", "on": 1, "id": "a"})[0], 400)
        self.req("/api/cmd", {"do": "stop"})
        self.assertTrue(wait(lambda: self.app.robot.s["state"] == "idle"))
        self.manual_on()                                              # Taste am Geraet
        F.publish("/task/WorkState", b"\0\1" + b"\0" * 30)
        self.assertTrue(wait(lambda: not self.app.manual.s["on"]))
        self.assertEqual(lds(), [b"\0"])
        F.publish("/task/WorkState", b"\0\0" + b"\0" * 30)
        self.assertTrue(wait(lambda: self.app.robot.s["state"] == "idle"))

    def test_manual_killed(self):
        """Stirbt der Fahrprozess mitten in der Fahrt, haelt der Waechter die Raeder an."""
        speed = lambda: [struct.unpack("<BI2f", m)[2:] for t, m in list(F.got) if t == manual.WHEEL]
        self.manual_on()
        self.drive("fast", 1)
        self.assertTrue(wait(lambda: (300, 300) in speed()))
        self.app.manual.proc.kill()
        self.assertTrue(wait(lambda: speed()[-1] == (0, 0), 1))
        self.assertTrue(wait(lambda: not self.app.manual.s["on"]))
        self.assertIn("unerwartet", self.app.manual.s["error"])

    def test_rejects(self):
        self.assertEqual(self.req("/api/cmd", {"do": "stop"}, X_Debot="0")[0], 400)
        self.assertEqual(self.req("/api/state", Host="evil.example.com")[0], 403)
        for b in ({"do": "clean", "zone": [1, 2]}, {"do": "set", "key": "fan", "value": 9}, {"do": "x"}, {},
                  {"do": "clean", "rooms": [300]}, {"do": "clean", "zone": [0, 0, 1, float("nan")]}, []):
            self.assertEqual(self.req("/api/cmd", b)[0], 400, b)

    def test_quiet_over_ros(self):
        self.app.quiet.start()
        self.assertTrue(wait(lambda: quiet.MOTOR in F.subs and self.app.quiet.send))
        time.sleep(0.5)
        F.publish("/task/WorkState", QuietDrive.DOCK)
        self.assertTrue(wait(lambda: self.app.quiet.mode == "dock"))
        F.publish(quiet.MOTOR, QuietDrive.BACK)
        self.assertTrue(wait(lambda: (quiet.MOTOR, quiet.OFF) in F.got))
        F.publish("/task/WorkState", QuietDrive.IDLE)
        self.assertTrue(wait(lambda: self.app.quiet.mode is None and self.app.robot.s["state"] == "idle"))

    def test_plan_saved(self):
        p = [{"time": "09:30", "on": True, "days": [0], "rooms": [], "map": None}]
        self.assertEqual(self.req("/api/cmd", {"do": "plan", "plan": p})[0], 200)
        self.assertEqual(schedule.Store(self.dir + "/zeitplan.json", []).data, p)

    def test_alert_blocks_plan(self):
        F.publish("/alert/Alerts", b"\1\0\0\0\2\1")
        self.assertTrue(wait(lambda: self.app.robot.s["errors"] == ["Roboter ist angehoben"]))
        n = len([c for c in F.calls if c[0] == "/task/WorkManage"])
        self.app.job({"time": "09:30", "rooms": []})
        self.assertEqual(len([c for c in F.calls if c[0] == "/task/WorkManage"]), n)
        self.assertEqual(self.app.last_job["error"], "Roboter ist angehoben")
        F.publish("/alert/Alerts", b"\1\0\0\0\2\0")
        self.assertTrue(wait(lambda: not self.app.robot.s["errors"]))

    def test_mds(self):
        path = "/tmp/connectivity_test_%d.sock" % os.getpid()
        mds.start(self.app.robot, path)
        try:
            c = socket.socket(socket.AF_UNIX)
            c.connect(path)
            m = b'sys0\0{"get_fw_manfest":"get_all"}\0'
            c.sendall(mds.MAGIC + struct.pack(">I", len(m)) + m + b"\0\0")
            r = c.recv(4096)
            c.close()
            self.assertIn(b'"ok"', r)
            self.assertEqual(len(r), 14 + struct.unpack(">I", r[10:14])[0] + 2)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
