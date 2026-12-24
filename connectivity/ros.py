# -*- coding: utf-8 -*-
"""Kleinster ROS-Client: Dienste rufen und Topics lesen, nur Standardbibliothek.

Lesen und Dienstaufrufe brauchen keine Anmeldung beim ROS-Master. Nur Publisher meldet
sich an, immer unter demselben Namen: nach einem Absturz bleibt hoechstens ein Eintrag.
Laeuft mit Python 2.7 (Roboter) und 3 (Tests auf dem Mac).
"""
from __future__ import print_function
import os, re, socket, struct, threading, time
try:
    from xmlrpclib import ServerProxy, Transport
    from SimpleXMLRPCServer import SimpleXMLRPCServer
except ImportError:
    from xmlrpc.client import ServerProxy, Transport
    from xmlrpc.server import SimpleXMLRPCServer

MASTER = "http://localhost:11311"
NODE = "/node"                       # Prozess deebot
ME = "/connectivity"


class RosError(Exception):
    pass


class _Transport(Transport):
    def make_connection(self, host):
        c = Transport.make_connection(self, host)
        c.timeout = 4
        return c


def _proxy(url):
    return ServerProxy(url, transport=_Transport())


def _ask(r):
    if r[0] != 1:
        raise RosError(r[1])
    return r[2]


def _addr(url):
    m = re.match(r"\w+://([^:/]+):(\d+)", url)
    if not m:
        raise RosError("Adresse unlesbar: %s" % url)
    return m.group(1), int(m.group(2))


def read(c, n):
    b = bytearray()
    while len(b) < n:
        d = c.recv(min(n - len(b), 1 << 18))
        if not d:
            raise RosError("Verbindung beendet")
        b += d
    return bytes(b)


def frame(c):
    n = struct.unpack("<I", read(c, 4))[0]
    if n > 8 << 20:
        raise RosError("Nachricht zu gross")
    return read(c, n)


def header(**kw):
    b = b"".join(struct.pack("<I", len(k) + 1 + len(v)) + (k + "=" + v).encode()
                 for k, v in kw.items())
    return struct.pack("<I", len(b)) + b


def parse_header(h):
    f, i = {}, 0
    while i < len(h):
        n = struct.unpack("<I", h[i:i + 4])[0]
        k, v = h[i + 4:i + 4 + n].split(b"=", 1)
        f[k.decode()] = v.decode()
        i += 4 + n
    return f


def call(service, md5, body, timeout=5):
    """Ruft einen ROS-Dienst mit fertig gepackten Bytes, liefert die Antwortbytes."""
    c = socket.create_connection(
        _addr(_ask(_proxy(MASTER).lookupService(ME, service))), timeout)
    try:
        c.settimeout(timeout)
        c.sendall(header(callerid=ME, service=service, md5sum=md5))
        h = parse_header(frame(c))
        if "error" in h:
            raise RosError(h["error"])
        c.sendall(struct.pack("<I", len(body)) + body)
        ok = read(c, 1)
        r = frame(c)
        if ok != b"\1":
            raise RosError(r.decode("utf-8", "replace") or "%s abgelehnt" % service)
        return r
    finally:
        c.close()


def subscribe(topic, timeout=5):
    """Offene Verbindung zu einem Topic von deebot; Nachrichten mit frame() lesen."""
    api = _ask(_proxy(MASTER).lookupNode(ME, NODE))
    r = _ask(_proxy(api).requestTopic(ME, topic, [["TCPROS"]]))
    c = socket.create_connection((r[1], r[2]), timeout)
    try:
        c.settimeout(timeout)
        c.sendall(header(callerid=ME, topic=topic, md5sum="*", type="*"))
        h = parse_header(frame(c))
        if "error" in h:
            raise RosError(h["error"])
        return c
    except Exception:
        c.close()
        raise


def once(topic, timeout=5):
    c = subscribe(topic, timeout)
    try:
        return frame(c)
    finally:
        c.close()


class Listener(threading.Thread):
    """Haelt ein Topic offen und verbindet neu, wenn deebot neu startet.

    every: Sekunden Pause zwischen zwei Lesungen; dazwischen Angekommenes wird bis auf
    die letzte Nachricht verworfen (fuer Topics mit fester Laenge und hoher Rate).
    """

    def __init__(self, topic, handler, every=0):
        threading.Thread.__init__(self)
        self.daemon = True
        self.topic, self.handler, self.every = topic, handler, every
        self.connected = False

    def run(self):
        while True:
            c = None
            try:
                c = subscribe(self.topic)
                # ohne Zeitgrenze: viele Topics melden sich nur bei Aenderungen
                c.settimeout(None)
                c.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                self.connected = True
                while True:
                    m = self._latest(c) if self.every else frame(c)
                    try:
                        self.handler(m)
                    except (struct.error, IndexError, ValueError) as e:
                        print("%s: unlesbare Nachricht: %r" % (self.topic, e))
                    if self.every:
                        time.sleep(self.every)
            except Exception:
                pass                 # deebot startet neu oder ist noch nicht da
            finally:
                self.connected = False
                if c:
                    c.close()
            time.sleep(2)

    @staticmethod
    def _latest(c):
        m = frame(c)
        size = len(m) + 4
        while True:
            c.setblocking(False)
            try:
                more = len(c.recv(size, socket.MSG_PEEK)) == size
            except (socket.error, OSError):
                more = False
            finally:
                c.settimeout(None)
            if not more:
                return m
            m = frame(c)


class Publisher(object):
    """Sendet Nachrichten an deebot. topics: {Topic: (Typ, md5)}."""

    def __init__(self, name, topics):
        self.name, self.topics = name, topics
        self.conns = dict((t, []) for t in topics)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(10)
        port = self.sock.getsockname()[1]
        api = SimpleXMLRPCServer(("127.0.0.1", 0), logRequests=False, allow_none=True)
        api.register_function(lambda me, t, p: [1, "", ["TCPROS", "localhost", port]]
                              if t in topics else [0, "unbekannt", 0], "requestTopic")
        api.register_function(lambda *a: [1, "", 0], "publisherUpdate")
        api.register_function(lambda *a: [1, "", 0], "shutdown")
        api.register_function(lambda me: [1, "", os.getpid()], "getPid")
        self.uri = "http://localhost:%d/" % api.server_address[1]
        for f in (api.serve_forever, self._accept):
            t = threading.Thread(target=f)
            t.daemon = True
            t.start()
        for t, (kind, _) in topics.items():
            _ask(_proxy(MASTER).registerPublisher(name, t, kind, self.uri))

    def _accept(self):
        while True:
            c = self.sock.accept()[0]
            try:
                c.settimeout(3)
                t = parse_header(frame(c)).get("topic")
                if t not in self.topics:
                    raise RosError("unbekanntes Topic")
                kind, md5 = self.topics[t]
                c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                c.sendall(header(callerid=self.name, topic=t, type=kind, md5sum=md5, latching="0"))
                c.settimeout(1)
                self.conns[t].append(c)
            except Exception:
                c.close()

    def wait(self, timeout=10):
        """Wartet, bis deebot alle Topics abonniert hat."""
        end = time.time() + timeout
        while not all(self.conns.values()):
            if time.time() > end:
                raise RosError("deebot hoert nicht zu")
            time.sleep(0.02)

    def send(self, topic, body):
        """Liefert, wie viele Empfaenger es bekommen haben."""
        n = 0
        for c in list(self.conns[topic]):
            try:
                c.sendall(struct.pack("<I", len(body)) + body)
                n += 1
            except (socket.error, OSError):
                self.conns[topic].remove(c)
                c.close()
        return n

    def close(self):
        for t in self.topics:
            try:
                _proxy(MASTER).unregisterPublisher(self.name, t, self.uri)
            except Exception:
                pass
