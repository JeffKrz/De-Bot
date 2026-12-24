# -*- coding: utf-8 -*-
"""Livebild: startet camera.py (Frontkamera -> JPEG), solange mindestens einer zusieht.

camera.py ist dasselbe Skript wie in der WASD-App (wasd/camera.py), deploy.sh kopiert es mit.
"""
from __future__ import print_function, unicode_literals
import json, os, struct, subprocess, sys, threading, time

GRAB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camera.py")


class CameraError(Exception):
    """Text ist fuer den Nutzer."""


class Camera(object):
    def __init__(self, script=GRAB):
        self.script = script
        self.cond = threading.Condition()
        self.proc, self.data, self.seq, self.error, self.viewers = None, None, 0, None, 0

    def frames(self):
        """Liefert immer das neueste Bild; langsame Zuschauer ueberspringen Bilder."""
        with self.cond:
            self.viewers += 1
        try:
            with self.cond:
                # ein gerade endender Lauf gibt die Kamera erst noch frei
                self._wait(lambda: self.proc is None or not self.proc.stdin.closed, 8)
                if self.proc is None:
                    self._start()
                seen = self.seq
            while True:
                with self.cond:
                    self._wait(lambda: self.error or self.seq > seen, 12)
                    if self.seq <= seen:
                        raise CameraError(self.error or "Die Kamera liefert keine Bilder")
                    seen, data = self.seq, self.data
                yield data
        finally:
            with self.cond:
                self.viewers -= 1
                if not self.viewers and self.proc and not self.proc.stdin.closed:
                    self.proc.stdin.close()              # Zeichen fuer camera.py aufzuhoeren

    def _wait(self, ready, seconds):
        end = time.time() + seconds
        while not ready() and time.time() < end:
            self.cond.wait(1)

    def _start(self):
        self.error = self.data = None
        self.proc = subprocess.Popen([sys.executable, self.script], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, close_fds=True)
        t = threading.Thread(target=self._read, args=(self.proc,))
        t.daemon = True
        t.start()
        print("Kamera an")

    def _read(self, proc):
        error = "Die Kamera wurde beendet"
        while True:
            head = proc.stdout.read(4)
            size = struct.unpack(">I", head)[0] if len(head) == 4 else 0
            data = proc.stdout.read(size) if 0 < size < 1000000 else b""
            if not data or len(data) < size:
                break
            if data[:1] == b"{":
                error = json.loads(data.decode("utf-8"))["error"]
                break
            with self.cond:
                self.data, self.seq = data, self.seq + 1
                self.cond.notify_all()
        with self.cond:
            if not proc.stdin.closed:
                proc.stdin.close()
        proc.wait()
        proc.stdout.close()
        with self.cond:
            self.proc, self.error = None, error
            self.cond.notify_all()
        print("Kamera aus")
