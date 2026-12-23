# -*- coding: utf-8 -*-
"""Laeuft AUF dem Roboter (von drive.py per SSH gestartet, wird dort nicht gespeichert).

Liest nur mit: abonniert /lds/Lds und schreibt jede Umdrehung kompakt nach stdout:
  4 Byte Laenge (big endian), "LDS1", 3 x float32 Position (x mm, y mm, Winkel rad),
  dann int16-Paare x, y in mm im Roboter-System (x vorn, y links), little endian.
Beginnen die Daten mit "{", ist es eine Fehlermeldung als JSON. Ein- und ausgeschaltet
wird der Lidar von agent.py, weil er sich den Strom mit den Raedern teilt.
"""
import array, json, os, select, signal, socket, struct, xmlrpclib


def send(data):
    data = struct.pack(">I", len(data)) + data
    while data:
        data = data[os.write(1, data):]


def read(sock, n):
    parts = []
    while n:
        d = sock.recv(min(n, 65536))
        if not d:
            raise IOError("Verbindung zu /node beendet")
        parts.append(d)
        n -= len(d)
    return b"".join(parts)


def subscribe(topic):
    """Topic ohne rospy abonnieren (TCPROS direkt), spart Startzeit und Speicher."""
    me = "/wasd_lidar"
    uri = xmlrpclib.ServerProxy("http://127.0.0.1:11311").lookupNode(me, "/node")[2]
    info = xmlrpclib.ServerProxy(uri).requestTopic(me, topic, [["TCPROS"]])[2]
    sock = socket.create_connection((info[1], info[2]), 5)
    head = b""
    for k, v in (("callerid", me), ("topic", topic), ("type", "*"), ("md5sum", "*")):
        f = ("%s=%s" % (k, v)).encode()
        head += struct.pack("<I", len(f)) + f
    sock.sendall(struct.pack("<I", len(head)) + head)
    read(sock, struct.unpack("<I", read(sock, 4))[0])
    return sock


def compact(d):
    o = 16 + struct.unpack_from("<I", d, 12)[0]             # Header ueberspringen
    n = struct.unpack_from("<I", d, o)[0]
    pts = array.array("f")
    pts.fromstring(d[o + 4:o + 4 + 20 * n])                 # je Punkt x, y, rho, theta, power
    xy = array.array("h", [0]) * (2 * n)
    lim = lambda v: int(max(-32000, min(32000, v)))
    xy[0::2] = array.array("h", map(lim, pts[0::5]))
    xy[1::2] = array.array("h", map(lim, pts[1::5]))
    return b"LDS1" + d[-12:] + xy.tostring()                # Ende: Position bei der Messung


def main():
    signal.alarm(20)
    try:
        sock = subscribe("/lds/Lds")
        while True:
            signal.alarm(20)            # haengt die Verbindung, beendet sich der Prozess selbst
            ready = select.select([sock, 0], [], [], 10)[0]
            if 0 in ready and not os.read(0, 100):
                return
            if not ready:
                return send(json.dumps({"error": "Lidar liefert keine Daten"}).encode())
            if sock in ready:
                send(compact(read(sock, struct.unpack("<I", read(sock, 4))[0])))
    except (IOError, socket.error, xmlrpclib.Error, TypeError, IndexError) as e:
        send(json.dumps({"error": "Lidar: %s" % e}).encode())


main()
