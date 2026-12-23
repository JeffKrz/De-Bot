# Laeuft AUF DEM ROBOTER (Python 2.7), wird von drive.py per SSH gestartet.
# Es wird nichts auf dem Roboter gespeichert.
#
# Steuert die Raeder direkt ueber das ROS-Topic /wheel/SetWheelSpeed. Der Weg ueber
# die App-Fernsteuerung ("move") haengt nach Pausen oft minutenlang in der Vorbereitung.
# ACHTUNG: Die Raeder behalten den letzten Wert, bis ein neuer kommt. Deshalb:
#   - Stopp, wenn DEADMAN s lang kein Kommando kommt
#   - ein Waechterprozess stoppt die Raeder, falls dieser Prozess stirbt
#   - Stossfaenger, Absturzsensor und Anheben werden hier geprueft
#
# stdin:  ein Kommando pro Zeile: Schluessel aus SPEEDS, "stop" (losgelassen),
#         "halt" (Notstopp, sofort), "ping", "lidar_on" oder "lidar_off",
#         "clean B S W": Buersten 0/1, Saugstufe 0-4, Wischplatte mit Wasserstufe 0-4
# stdout: JSON-Statuszeilen
import json, os, select, signal, struct, subprocess, sys, time

DRY = os.environ.get("DEBOT_DRY") == "1"
DEADMAN = 0.6      # s ohne neues Fahrkommando -> Stopp
MIN_MOVE = 0.3     # s, sonst verpufft kurzes Tippen
REPEAT = 0.25      # s, Radgeschwindigkeit erneut senden
ORPHAN = 20        # s ohne jede Zeile -> Verbindung tot, beenden

# (links, rechts) in mm/s; die Firmware selbst nutzt 160 und 300
SPEEDS = {
    "forward":       (160, 160),
    "fast":          (300, 300),
    "back":          (-160, -160),
    "left":          (-100, 100),
    "right":         (100, -100),
    "forward_left":  (90, 190),
    "forward_right": (190, 90),
}
FAN = (0, 6000, 13000, 16000, 24000)      # aus, leise, normal, stark, maximal (Firmwarewerte)
WATER = (0, 95, 80, 60, 59)              # Wischplatte aus, Wasserstufe 1-4 (Firmwarewerte)
SENSORS = {0: "bump", 1: "lifted", 2: "cliff"}   # Typen aus onOffInfo/OnOffInfo


def out(**kw):
    try:
        sys.stdout.write(json.dumps(kw) + "\n")
        sys.stdout.flush()
    except (IOError, OSError):
        pass            # Verbindung weg: stdin-Ende loest den Stopp aus


def query(method, params=None):
    if DRY:
        return {}
    msg = json.dumps({"todo": "IOTtest", "td": method, "cmd": json.dumps(params or {})})
    p = subprocess.Popen(["timeout", "-t", "2", "mdsctl", "wifihandler", msg],
                         stdout=subprocess.PIPE)
    try:
        return json.loads(p.communicate()[0])["result"]["body"]["data"]
    except (ValueError, KeyError, TypeError):
        return {}


def stub_roscpp(genpy):
    """rospy importiert roscpp nur fuer Logging-Dienste; das Paket fehlt auf dem Roboter."""
    import types
    pkg, srv, msg = [types.ModuleType(n) for n in ("roscpp", "roscpp.srv", "roscpp.msg")]
    empty = lambda name: type(name, (genpy.Message,), {
        "_type": "roscpp/" + name, "_md5sum": "0" * 32, "_full_text": "",
        "_has_header": False, "__slots__": [], "_slot_types": []})
    for n in ("GetLoggers", "SetLoggerLevel"):
        req, res = empty(n + "Request"), empty(n + "Response")
        setattr(srv, n + "Request", req)
        setattr(srv, n + "Response", res)
        setattr(srv, n, type(n, (object,), {
            "_type": "roscpp/" + n, "_md5sum": "0" * 32,
            "_request_class": req, "_response_class": res}))
    msg.Logger = empty("Logger")
    pkg.srv, pkg.msg = srv, msg
    sys.modules.update({"roscpp": pkg, "roscpp.srv": srv, "roscpp.msg": msg})


class Wheels(object):
    """Veroeffentlicht Radgeschwindigkeiten und liest die Schutzsensoren."""

    def __init__(self, name, sensors):
        self.active = {}
        self.motors = [0] * 4              # Hauptbuerste, Seitenbuersten, Luefter, Wischplatte
        self.fault = False                 # Motorschutz hat ausgeloest
        if DRY:
            return
        os.environ.update(ROS_MASTER_URI="http://localhost:11311", ROS_HOSTNAME="localhost",
                          ROS_ROOT="/opt/ros/melodic/share/ros",
                          ROS_PACKAGE_PATH="/opt/ros/melodic/share")
        sys.path.insert(0, "/opt/ros/melodic/lib/python2.7/site-packages")
        import genpy
        stub_roscpp(genpy)
        import rospy

        class SetWheelSpeed(genpy.Message):
            _type = "wheel/SetWheelSpeed"
            _md5sum = "6136b114420b8e6600151ac57541e32e"
            _has_header = False
            _full_text = ("uint8 SPEED_TYPE_DRIVING = 0\nuint8 SPEED_TYPE_PHYSICAL = 1\n"
                          "uint8 speed_type\nfloat32[] speed\n")
            __slots__ = ["speed_type", "speed"]
            _slot_types = ["uint8", "float32[]"]

            def serialize(self, buff):
                buff.write(struct.pack("<BI2f", 1, 2, *self.speed))

        class ControlLds(genpy.Message):
            _type = "lds/ControlLds"
            _md5sum = "f6e2733be5bf870ca8285f3b16c4fde5"
            _has_header = False
            _full_text = ("uint8 LDS_CONTROL_START = 0\nuint8 LDS_CONTROL_STOP = 1\n"
                          "uint8 LDS_CONTROL_RESET_POSE = 2\nuint8 type\n")
            __slots__ = ["type"]
            _slot_types = ["uint8"]

            def serialize(self, buff):
                buff.write(struct.pack("<B", self.type))

        class SendSAData(genpy.Message):          # Rohdaten an den Motorcontroller
            _type = "protocol/SendSAData"
            _md5sum = "e1fec84077b768d5901783b5bfe7d778"
            _has_header = False
            _full_text = "byte mainCmd\nbyte subCmd\nuint16 size\nbyte[] data\nuint8 type\n"
            __slots__ = ["data"]
            _slot_types = ["byte[]"]

            def serialize(self, buff):
                buff.write(struct.pack("<2sHI", b"MC", 0, len(self.data)) + self.data + b"\0")

        class ControlMotor(genpy.Message):
            _type = "motor/ControlMotor"
            _md5sum = "8996f48ca99435163ff361bc18c06ab7"
            _has_header = False
            _full_text = ""
            __slots__ = ["data"]
            _slot_types = ["uint8[]"]

            def serialize(self, buff):
                buff.write(self.data)

        self.msg, self.lds_msg, self.sa_msg = SetWheelSpeed, ControlLds, SendSAData
        self.motor_msg = ControlMotor
        rospy.core.configure_logging = lambda *a, **k: None   # keine Logdateien
        rospy.init_node(name, anonymous=True, disable_signals=True)
        self.pub = rospy.Publisher("/wheel/SetWheelSpeed", SetWheelSpeed, queue_size=5)
        self.lds = rospy.Publisher("/lds/ControlLds", ControlLds, queue_size=1) if sensors else None
        self.sa = rospy.Publisher("/protocol/SendSAData", SendSAData, queue_size=2) if sensors else None
        self.motor = rospy.Publisher("/motor/ControlMotor", ControlMotor, queue_size=5)
        if sensors:
            rospy.Subscriber("/motor/ControlMotor", rospy.AnyMsg, self._foreign)
            rospy.Subscriber("/motor/MotorProtection", rospy.AnyMsg, self._protection)
            rospy.Subscriber("/onOffInfo/OnOffInfo", rospy.AnyMsg, self._sensors)
        end = time.time() + 10
        # der eigene Empfaenger zaehlt bei motor mit, deshalb 2
        while (self.pub.get_num_connections() < 1
               or self.motor.get_num_connections() < (2 if sensors else 1)
               or sensors and min(self.lds.get_num_connections(), self.sa.get_num_connections()) < 1):
            if time.time() > end:
                raise RuntimeError("Radsteuerung /node nicht erreichbar")
            time.sleep(0.05)

    def _sensors(self, m):
        n = struct.unpack("<I", m._buff[:4])[0]
        v = [struct.unpack("<BB", m._buff[4 + 2 * i:6 + 2 * i]) for i in range(n)]
        self.active = dict((SENSORS[t], x) for t, x in v if t in SENSORS and x)

    def _foreign(self, m):
        """Die Firmware schickt im Leerlauf "alles aus", sobald Buerstenstrom fliesst: erneut senden."""
        d = m._buff
        off = not any(struct.unpack("<H", d[i + 2:i + 4])[0] for i in range(4, len(d), 4))
        if off and any(self.motors):
            self.send_motors()

    def _protection(self, m):
        self.fault = True

    def send_motors(self):
        main, side, fan, mop = self.motors
        # (Typ, Regelart, Wert); 4 = Wischplatte, 8 = Duftspender (bleibt aus)
        v = [(0, 0, main), (1, 0, side), (3, 1, fan), (4, 4 if mop else 2, mop), (8, 2, 0)]
        self.motor.publish(self.motor_msg(data=struct.pack("<I", len(v)) + b"".join(
            struct.pack("<BBH", *x) for x in v)))

    def clean(self, brush, fan, mop):
        # leise laesst die Firmware auch die Hauptbuerste langsamer drehen
        self.motors = [brush and (90 if fan == 1 else 120), brush and 90, FAN[fan], WATER[mop]]
        if DRY:
            out(dry="clean", params=self.motors)
        else:
            self.send_motors()

    def clean_off(self):
        self.clean(0, 0, 0)
        if not DRY:
            time.sleep(0.05)
            self.send_motors()             # doppelt, falls gerade ein erneutes Senden lief

    def lidar_on(self):
        """Lidar starten. Die Firmware schaltet dabei den gemeinsamen Strom ein."""
        if DRY:
            out(dry="lidar", params="on")
        else:
            self.lds.publish(self.lds_msg(type=0))

    def lidar_off(self):
        """Lidar stoppen. Die Firmware schaltet dabei auch den Radstrom ab (MC 06 02)."""
        if DRY:
            out(dry="lidar", params="off")
        else:
            self.lds.publish(self.lds_msg(type=1))
            time.sleep(0.5)

    def power_on(self):
        """Nur den gemeinsamen Strom fuer Lidar und Raeder an (MC 06 01), Lidar bleibt stehen."""
        if DRY:
            out(dry="power", params="on")
        else:
            self.sa.publish(self.sa_msg(data=b"\x06\x01"))

    def quiet(self):
        query("clean", {"act": "stop"})    # laufende Firmware-Aufgabe beenden, Buersten aus
        if not DRY:
            time.sleep(0.5)
        self.lidar_off()
        self.power_on()

    def set(self, left, right):
        if DRY:
            out(dry="wheels", params=[left, right], t=round(time.time(), 2))
        else:
            self.pub.publish(self.msg(speed_type=1, speed=[float(left), float(right)]))

    def stop(self):
        for i in range(3):
            self.set(0, 0)
            if not DRY:
                time.sleep(0.03)

    def close(self):
        """Beim ROS-Master abmelden, sonst sammeln sich dort tote Eintraege."""
        if DRY:
            return
        import rospy
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.alarm(3)                    # haengt der Master, trotzdem enden
        time.sleep(0.2)                    # letzte Stopps noch hinausgehen lassen
        rospy.signal_shutdown("Ende")


def blocked(cmd, active):
    """Grund, warum cmd gerade nicht erlaubt ist, sonst None."""
    if "lifted" in active:
        return "lifted"
    if cmd != "back":
        return "cliff" if "cliff" in active else "bump" if "bump" in active else None
    return None


def guard(fd):
    """Waechter: endet der Fahrprozess (egal wie), Raeder auf 0."""
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)
    os.close(0)
    try:
        w = Wheels("wasd_guard", False)
        os.write(fd[1], b"g")          # Waechter ist bereit
        os.close(fd[1])
        while os.read(fd[2], 1):
            pass
        w.stop()
        w.clean_off()
        if not DRY:
            time.sleep(0.3)
        w.close()
    finally:
        os._exit(0)


def bye(*_):
    sys.exit(0)


def main():
    up_r, up_w = os.pipe()             # Waechter -> Fahrprozess: bereit
    life_r, life_w = os.pipe()         # schliesst sich, wenn der Fahrprozess endet
    if os.fork() == 0:
        os.close(life_w)
        os.close(up_r)
        guard((None, up_w, life_r))
    os.close(up_w)
    os.close(life_r)
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(s, bye)
    wheels = Wheels("wasd", True)
    if not os.read(up_r, 1):
        raise RuntimeError("Waechterprozess startet nicht")

    wheels.quiet()
    cur = why = None
    lidar = lidar_want = False
    clean, latched = (0, 0, 0), False      # latched: nach Schutzabschaltung erst "aus" abwarten
    last_line = last_drive = time.time()
    last_send = next_status = started = stop_at = 0
    buf = b""
    out(ready=True)
    try:
        while True:
            r = select.select([0], [], [], 0.03)[0]
            now = time.time()
            if r:
                data = os.read(0, 4096)
                if not data:
                    return
                last_line = now
                lines = (buf + data).split(b"\n")
                buf = lines.pop()
                want = [l.decode("ascii", "ignore").strip() for l in lines]
                for w in want:
                    if w in ("lidar_on", "lidar_off"):
                        lidar_want = w == "lidar_on"
                    if w.startswith("clean "):
                        try:
                            b, f, m = [int(x) for x in w.split()[1:]]
                        except ValueError:
                            continue
                        c = (int(b > 0), min(max(f, 0), 4), min(max(m, 0), 4))
                        if not any(c):
                            latched = wheels.fault = False
                        if c != clean and not latched:
                            if not any(clean):
                                wheels.power_on()
                            clean = c
                            if any(c):
                                wheels.clean(*c)
                            else:
                                wheels.clean_off()
                want = [w for w in want if w in ("stop", "halt") or w in SPEEDS]
                if want:
                    # nur das neueste zaehlt, ein Notstopp geht nie verloren
                    w = "halt" if "halt" in want else want[-1]
                    if w == "halt":
                        stop_at = now if cur else 0
                    elif w == "stop":
                        if cur and not stop_at:
                            stop_at = max(now, started + MIN_MOVE)
                    else:
                        last_drive, stop_at = now, 0
                        reason = blocked(w, wheels.active)
                        if reason:
                            if why != reason:
                                out(state="stop", blocked=reason)
                            why = reason
                        elif w != cur:
                            why = None
                            out(state=w, blocked=None)
                            if not cur:
                                wheels.power_on()
                            cur, started, last_send = w, now, now
                            wheels.set(*SPEEDS[w])
            if any(clean) and (wheels.fault or "lifted" in wheels.active):
                clean, latched = (0, 0, 0), True
                wheels.clean_off()
                out(clean_off="protect" if wheels.fault else "lifted")
            if cur:
                reason = blocked(cur, wheels.active)
                dead = now - last_drive > DEADMAN
                if reason or dead or (stop_at and now >= stop_at):
                    cur, stop_at, why = None, 0, reason
                    wheels.stop()
                    out(state="stop", blocked=reason, reason="kein Signal" if dead else "ok")
                elif now - last_send > REPEAT:
                    last_send = now
                    wheels.set(*SPEEDS[cur])
            elif lidar != lidar_want:                  # nur im Stand: kappt kurz den Radstrom
                lidar = lidar_want
                if lidar:
                    wheels.lidar_on()
                else:
                    wheels.lidar_off()
                    wheels.power_on()
            elif now > next_status and now - last_drive > 1:
                next_status = now + 15
                out(battery=query("getBattery").get("value"),
                    errors=query("getError").get("code"))
            if now - last_line > ORPHAN:
                return
    finally:
        for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)   # Stopp nicht unterbrechen lassen
        wheels.stop()
        wheels.clean_off()
        if query("getCleanInfo_V2").get("state") == "idle":
            wheels.lidar_off()                 # Strom wieder aus, wie im Leerlauf
        wheels.close()
        os._exit(0)                            # Waechter stoppt danach nochmals


main()
