# -*- coding: utf-8 -*-
"""Laeuft AUF dem Roboter (von drive.py per SSH gestartet, wird dort nicht gespeichert).

Liest die Frontkamera (rkisp1, /dev/video0) ueber v4l2-ctl, regelt die Belichtung und
schreibt JPEGs nach stdout: 4 Byte Laenge (big endian) + Daten. Beginnen die Daten mit
"{", ist es eine Fehlermeldung als JSON. Endet, sobald stdin geschlossen wird.
"""
import ctypes as C, fcntl, glob, json, math, os, select, signal, struct, subprocess, sys, time

W, H = 640, 480                             # Ausgabe des ISP (Sensor: 1280x960)
X0, Y0, CW, CH = 16, 120, 608, 320          # sichtbarer Teil, Rest ist Gehaeuserand (Vielfache von 16)
QUALITY = 60
TARGET = 85.0                               # gewuenschte mittlere Helligkeit
SENSOR = "/dev/v4l-subdev2"
EXPOSURE, VBLANK, AGAIN = 0x00980911, 0x009e0901, 0x009e0903
MAX_LINES = 2000                            # mit VBLANK 1040: 15 Bilder/s


FIFO = "/tmp/wasd-cam-"                      # + PID


def send(data):
    data = struct.pack(">I", len(data)) + data
    while data:
        data = data[os.write(1, data):]


class Exposure:
    """Einfache Belichtungsregelung: erst laenger belichten, dann analog verstaerken."""

    def __init__(self):
        self.fd = os.open(SENSOR, os.O_RDWR)
        self.old = dict((c, self.get(c)) for c in (EXPOSURE, VBLANK, AGAIN))
        self.set(VBLANK, 1040)
        self.level, self.n = 13.0, 0        # Blendenstufen: 2^level Zeilen
        self.apply()

    def get(self, cid):
        return struct.unpack("Ii", fcntl.ioctl(self.fd, 0xC008561B, struct.pack("Ii", cid, 0)))[1]

    def set(self, cid, value):
        fcntl.ioctl(self.fd, 0xC008561C, struct.pack("Ii", cid, value))

    def apply(self):
        full = math.log(MAX_LINES, 2)
        self.set(EXPOSURE, int(max(4, min(MAX_LINES, 2 ** self.level))))
        self.set(AGAIN, int(max(0, min(127, 16 * (self.level - full)))))

    def update(self, mean):
        self.n += 1
        if self.n % 4:                      # neue Werte wirken erst ein paar Bilder spaeter
            return
        diff = math.log(TARGET / max(mean, 1.0), 2)
        if abs(diff) > 0.25:
            self.level = max(2.0, min(19.0, self.level + max(-1.5, min(1.5, 0.6 * diff))))
            self.apply()

    def restore(self):
        for cid in (EXPOSURE, AGAIN, VBLANK):
            try:
                self.set(cid, self.old[cid])
            except (IOError, OSError):
                pass


class Jpeg:
    """NV12 -> JPEG mit libjpeg 9 (ABI 90, Strukturgroesse 584) ueber ctypes."""
    SIZE = 584

    def __init__(self, frame):
        self.lib = lib = C.CDLL("libjpeg.so.9")
        lib.jpeg_std_error.restype = C.c_void_p
        lib.jpeg_std_error.argtypes = [C.c_void_p]
        self.err = C.create_string_buffer(2048)
        self.c = C.create_string_buffer(self.SIZE)
        self.put(C.c_void_p, 0, lib.jpeg_std_error(self.err))
        lib.jpeg_CreateCompress(self.c, 90, C.c_size_t(self.SIZE))
        self.out = C.create_string_buffer(400000)
        self.outp, self.outn = C.c_void_p(), C.c_size_t()
        for off, val in ((48, CW), (52, CH), (56, 3), (60, 3)):      # Breite, Hoehe, 3 x YCbCr
            self.put(C.c_int, off, val)
        lib.jpeg_set_defaults(self.c)
        if [C.c_int.from_buffer(self.c, o).value for o in (88, 92, 96)] != [8, 3, 3]:
            raise RuntimeError("libjpeg: unerwarteter Strukturaufbau")
        lib.jpeg_set_quality(self.c, QUALITY, 1)
        self.put(C.c_int, 288, 1)           # raw_data_in
        self.put(C.c_int, 304, 0)           # do_fancy_downsampling
        self.put(C.c_int, 312, 1)           # JDCT_IFAST
        self.frame = frame
        self.u, self.v = (C.create_string_buffer(CW // 2 * CH // 2) for _ in "uv")
        y = C.addressof(C.c_char.from_buffer(frame)) + Y0 * W + X0
        u, v, h = C.addressof(self.u), C.addressof(self.v), CW // 2
        self.rows, self.keep = [], []
        for r in range(0, CH, 16):          # Zeilenzeiger je MCU-Zeile einmal vorab
            planes = [(C.c_void_p * 16)(*[y + (r + i) * W for i in range(16)]),
                      (C.c_void_p * 8)(*[u + (r // 2 + i) * h for i in range(8)]),
                      (C.c_void_p * 8)(*[v + (r // 2 + i) * h for i in range(8)])]
            self.keep.append(planes)
            self.rows.append((C.c_void_p * 3)(*[C.addressof(p) for p in planes]))

    def put(self, typ, off, val):
        typ.from_buffer(self.c, off).value = val

    def encode(self):
        h, us, vs = CW // 2, [], []
        for r in range(CH // 2):            # NV12: U und V liegen abwechselnd
            a = W * H + (Y0 // 2 + r) * W + X0
            line = self.frame[a:a + CW]
            us.append(line[::2])
            vs.append(line[1::2])
        C.memmove(self.u, bytes(bytearray().join(us)), h * CH // 2)
        C.memmove(self.v, bytes(bytearray().join(vs)), h * CH // 2)
        self.outp.value, self.outn.value = C.addressof(self.out), len(self.out)
        self.lib.jpeg_mem_dest(self.c, C.byref(self.outp), C.byref(self.outn))
        self.lib.jpeg_start_compress(self.c, 1)
        for row in self.rows:
            self.lib.jpeg_write_raw_data(self.c, row, 16)
        self.lib.jpeg_finish_compress(self.c)
        if self.outp.value != C.addressof(self.out):
            raise RuntimeError("Bild zu gross")
        return C.string_at(self.out, self.outn.value)


def cmdline(pid):
    try:
        with open("/proc/%s/cmdline" % pid) as f:
            return f.read().split("\0")
    except IOError:
        return []


def sweep():
    """Reste abgestuerzter Laeufe: v4l2-ctl beenden, dessen camera.py nicht mehr lebt."""
    for fifo in glob.glob(FIFO + "*"):
        if any("camera.py" in a for a in cmdline(fifo[len(FIFO):])):
            continue
        for pid in filter(str.isdigit, os.listdir("/proc")):
            if "--stream-to=" + fifo in cmdline(pid):
                os.kill(int(pid), signal.SIGKILL)
                time.sleep(0.3)
        os.unlink(fifo)


def child():
    """Im Kindprozess: mit camera.py sterben, auch bei SIGKILL."""
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)       # Python vererbt sonst "ignorieren"
    C.CDLL(None).prctl(1, signal.SIGKILL)               # PR_SET_PDEATHSIG


def bye(*_):
    sys.exit(0)


def main():
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(s, bye)                           # damit finally aufraeumt
    sweep()
    size = W * H * 3 // 2
    fifo = FIFO + str(os.getpid())
    os.mkfifo(fifo, 0o600)
    exp = cam = None
    try:
        fd = os.open(fifo, os.O_RDWR)       # RDWR: blockiert nicht beim Oeffnen
        src = os.fdopen(fd, "rb", 0)
        with open(os.devnull, "r+") as null:
            cam = subprocess.Popen(
                ["v4l2-ctl", "-d", "/dev/video0",
                 "--set-fmt-video=width=%d,height=%d,pixelformat=NV12" % (W, H),
                 "--stream-mmap=3", "--stream-to=" + fifo],
                stdin=null, stdout=null, stderr=null, preexec_fn=child)
        time.sleep(0.3)
        if cam.poll() is not None:          # nicht am Sensor drehen, wenn ihn ein anderer nutzt
            return send(json.dumps({"error": "Kamera wird schon benutzt"}).encode())
        exp = Exposure()
        frame = bytearray(size)
        view, jpeg = memoryview(frame), Jpeg(frame)
        while True:
            signal.alarm(20)                # haengt die Verbindung, beendet sich der Prozess selbst
            got = 0
            while got < size:
                ready = select.select([fd, 0], [], [], 4)[0]
                if 0 in ready and not os.read(0, 100):
                    return
                if not ready:
                    send(json.dumps({"error": "Kamera liefert keine Bilder"}).encode())
                    return
                if fd in ready:
                    part = os.read(fd, min(65536, size - got))
                    view[got:got + len(part)] = part
                    got += len(part)
            send(jpeg.encode())
            y = frame[Y0 * W:(Y0 + CH) * W:53]
            exp.update(sum(y) / float(len(y)))
    finally:
        if cam and cam.poll() is None:
            cam.kill()
            cam.wait()
        if exp:
            exp.restore()
        os.unlink(fifo)


main()
