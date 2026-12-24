# -*- coding: utf-8 -*-
"""Nachgebauter ROS-Master mit deebot, fuer Tests ohne Roboter. Python 3.

Antwortet mit den auf dem Roboter mitgeschnittenen Bytes.
"""
import os, socket, struct, sys, threading, time
from xmlrpc.server import SimpleXMLRPCServer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ros


class Fake:
    def __init__(self, master_port=0):
        self.calls, self.fan, self.subs, self.life, self.byroom = [], 1, {}, 10094, 0
        self.work = (0, 0)
        self.got = []                 # (Topic, Bytes), die connectivity sendet
        box = lambda x0, y0, x1, y1: [x0, y0, x0, y1, x1, y1, x1, y0]
        self.mapid = 1234567890
        self.areas = [[0, b"", 0, box(-450, -700, 0, -100), 0, 1, 1], [1, b"", 0, box(0, -700, 400, -100), 1, 2, 1]]
        m = SimpleXMLRPCServer(("127.0.0.1", master_port), logRequests=False, allow_none=True)
        self.api = "http://localhost:%d/" % m.server_address[1]
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(20)
        self.port = self.sock.getsockname()[1]
        m.register_function(lambda me, s: [1, "", "rosrpc://localhost:%d" % self.port], "lookupService")
        m.register_function(lambda me, n: [1, "", self.api], "lookupNode")
        m.register_function(lambda me, t, p: [1, "", ["TCPROS", "localhost", self.port]], "requestTopic")
        m.register_function(self.publisher, "registerPublisher")
        m.register_function(lambda me, t, uri: [1, "", 1], "unregisterPublisher")
        for f in (m.serve_forever, self.accept):
            threading.Thread(target=f, daemon=True).start()

    def publisher(self, me, topic, kind, uri):
        """deebot abonniert jeden neuen Sender."""
        def listen():
            _, host, port = ros._proxy(uri).requestTopic("/node", topic, [["TCPROS"]])[2]
            c = socket.create_connection((host, port))
            c.sendall(ros.header(callerid="/node", topic=topic, type=kind, md5sum="*"))
            assert ros.parse_header(ros.frame(c))["type"] == kind
            try:
                while True:
                    self.got.append((topic, ros.frame(c)))
            except (ros.RosError, OSError):
                c.close()
        threading.Thread(target=listen, daemon=True).start()
        return [1, "", []]

    def accept(self):
        while True:
            threading.Thread(target=self.serve, args=(self.sock.accept()[0],), daemon=True).start()

    def serve(self, c):
        h = ros.parse_header(ros.frame(c))
        c.sendall(ros.header(callerid="/node", md5sum="x", type="x"))
        if "topic" in h:
            self.subs.setdefault(h["topic"], []).append(c)
            m = self.latched(h["topic"])
            if m:
                self.send(c, m)
            return
        body = ros.frame(c)
        self.calls.append((h["service"], h["md5sum"], body))
        r = self.service(h["service"], bytearray(body))
        c.sendall((b"\0" + struct.pack("<I", 4) + b"nein") if r is None
                  else b"\1" + struct.pack("<I", len(r)) + r)

    @staticmethod
    def send(c, m):
        c.sendall(struct.pack("<I", len(m)) + m)

    def publish(self, topic, m):
        for c in list(self.subs.get(topic, [])):
            try:
                self.send(c, m)
            except OSError:
                self.subs[topic].remove(c)            # Fahrprozess ist beendet

    def latched(self, t):
        if t == "/robot/Robot":
            return b"\0" * 72 + b"\x42\0\1\1" + b"\0" * 100
        if t == "/alert/Alerts":
            return b"\1\0\0\0\x23\0"
        if t == "/slam/SlamMap" and len(sys.argv) > 1 and os.path.exists(sys.argv[1] + "/slammap"):
            with open(sys.argv[1] + "/slammap", "rb") as f:       # python3 fake.py KARTENORDNER
                return struct.pack("<HH5fI", 1200, 1200, -30000, 30000, -30000, 30000, 50, 1440000) + f.read()
        if t == "/slam/SlamMap":
            w = h = 40
            d = bytearray(w * h)
            for x in range(10, 30):
                for y in range(5, 20):
                    d[x * h + y] = 129 if x in (10, 29) or y in (5, 19) else 127
            return struct.pack("<HH5fI", w, h, -1000, 1000, -1000, 1000, 50, w * h) + bytes(d)

    def service(self, s, b):
        if s == "/task/RobotManage":
            return struct.pack("<I", 0)
        if s == "/task/WorkManage":
            i = 6 + struct.unpack("<I", b[2:6])[0]                # ids
            i += 4 + 8 * struct.unpack("<I", b[i:i + 4])[0]       # customAreas
            i += 4 + struct.unpack("<I", b[i:i + 4])[0]           # cycles
            assert len(b) == i + 27, "WorkManage: falsche Laenge"
            self.work = {0: (b[1], 1), 1: (0, 0), 2: (self.work[0], 2), 3: (self.work[0], 1)}[b[0]]
            self.publish("/task/WorkState", bytes(bytearray(self.work)) + b"\0" * 30)
            return b"\0"
        if s == "/map/ManipulateSpotArea":
            return self.rooms(bytes(b))
        if s == "/setting/SettingManage":
            r = bytearray(41)
            r[1] = b[1]
            if b[1] == 7:
                if b[0]:
                    self.fan = -1 if b[23] else b[22]
                r[23], r[22] = (1, 0) if self.fan == -1 else (0, self.fan)
            elif b[1] == 6:
                r[20] = 3
            elif b[1] == 15:
                r[40] = 1
            elif b[1] == 8:
                r[2], r[3] = 8, 1
            elif b[1] == 14:
                if b[0]:
                    self.byroom = b[44]
                r[39] = self.byroom
            return bytes(r)
        if s == "/lifespan/lifespan":
            if b[0] == 1:
                self.life = 18000
            return struct.pack("<BIIII", 0, 1, self.life, 1, 18000)
        if s == "/worklog/GetLogInfo":
            return struct.pack("<III", 201, 201866, 1799)

    def rooms(self, b):
        """Wie SpotAreaNode in liberos_node_map.so: 0 lesen, 1 Name, 2 verbinden, 3 teilen, 4 Werte."""
        i = 5

        def take(f):
            nonlocal i
            v = struct.unpack_from("<" + f, b, i)
            i += struct.calcsize("<" + f)
            return v
        op, mapid = struct.unpack_from("<BI", b)
        ids = take("%dI" % take("I")[0])
        dots = take("%df" % (2 * take("I")[0]))
        new = {}
        for _ in range(take("I")[0]):
            k, n = take("II")
            name, kind = take("%dsB" % n)
            take("%df" % (2 * take("I")[0]))
            take("2f")
            take("%dI" % take("I")[0])
            new[k] = (name, kind) + take("3IB")
        assert i == len(b), "ManipulateSpotArea: falsche Laenge"
        ok, found = mapid == self.mapid, [a for a in self.areas if a[0] in (new or ids)]
        if op == 1:
            for a in found:
                a[1:3] = new[a[0]][:2]
        elif op == 4:
            for a in found:
                a[4:7] = new[a[0]][2:5]
        elif op == 2 and ok:
            xs = [v for a in found for v in a[3][::2]]
            keep = [a for a in self.areas if a not in found]
            self.areas = [[0, b"", 0, [min(xs), -700, min(xs), -100, max(xs), -100, max(xs), -700], 0, 1, 1]] + keep
        elif op == 3 and ok:
            a, x = found[0], dots[0]
            if not a[3][0] < x < a[3][4]:
                self.publish("/wifimsg/wifimsgreport", b"\0\x1b")
                ok = False
            else:
                rest = [q for q in self.areas if q is not a]
                l, r = list(a[3]), list(a[3])
                l[4] = l[6] = r[0] = r[2] = x
                self.areas = [[0, b"", 0, l, 0, 1, 1], [1, b"", 0, r, 0, 1, 1]] + rest
        if op in (2, 3):
            for n, a in enumerate(self.areas):
                a[0] = n
        out = struct.pack("<BIII", 0 if ok else 1, self.mapid, 5, len(self.areas) if op == 0 else 0)
        for k, name, kind, p, fan, water, count in self.areas if op == 0 else ():
            out += struct.pack("<II%dsBI%df2fI3IB" % (len(name), len(p)), k, len(name), name, kind, len(p) // 2, *p,
                               (p[0] + p[4]) / 2, (p[1] + p[3]) / 2, 0, fan, water, count, 0)
        return out


if __name__ == "__main__":
    f = Fake(11311)
    print("bereit", flush=True)
    a = 0
    while True:
        time.sleep(0.2)
        a += 0.02
        f.publish("/prediction/PredictPose", b"\0" * 44 + struct.pack("<3f", 300 * __import__("math").cos(a), -350 + 150 * __import__("math").sin(a), a + 1.57))
