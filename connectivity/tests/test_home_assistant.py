# -*- coding: utf-8 -*-
"""Home-Assistant-Integration gegen den echten Server und den simulierten Roboter.

Home Assistant und aiohttp sind hier nur knapp nachgebaut (ohne Installation lauffaehig).
Das prueft unsere Logik und das Protokoll, nicht das Zusammenspiel mit Home Assistant.
"""
import asyncio, enum, importlib, itertools, json, os, sys, tempfile, struct, threading, types, unittest
import urllib.error, urllib.request
from xml.etree import ElementTree
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
import fake, robot, ros, server, video

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "custom_components")


# --- Ersatz fuer aiohttp ------------------------------------------------------------
class ClientError(Exception):
    pass


class Response:
    def __init__(self, r):
        self.r, self.status, self.content = r, r.status if hasattr(r, "status") else r.code, self

    async def json(self):
        return json.loads(await asyncio.to_thread_(self.r.read))

    async def __aiter__(self):
        while True:
            line = await asyncio.to_thread_(self.r.readline)
            if not line:
                return
            yield line

    async def readexactly(self, n):
        data = await asyncio.to_thread_(lambda: self.r.read(n))
        if len(data) < n:
            raise asyncio.IncompleteReadError(data, n)
        return data


class Request:
    def __init__(self, method, url, body, headers):
        data = None if body is None else json.dumps(body).encode()
        self.q = urllib.request.Request(url, data, headers or {}, method=method)

    def open(self):
        try:
            return urllib.request.urlopen(self.q, timeout=20)
        except urllib.error.HTTPError as e:
            return e
        except OSError as e:
            raise ClientError(str(e))

    async def __aenter__(self):
        self.r = await asyncio.to_thread_(self.open)
        return Response(self.r)

    async def __aexit__(self, *a):
        self.r.close()


class Session:
    def request(self, method, url, json=None, headers=None, timeout=None):
        return Request(method, url, json, headers)

    def get(self, url, headers=None, timeout=None):
        return Request("GET", url, None, headers)


class StreamResponse:
    """Zuschauer, der nach fuenf Bildern geht."""
    async def prepare(self, request):
        request.append(self)
        self.parts = []

    async def write(self, data):
        if len(self.parts) == 5:
            raise ConnectionResetError
        self.parts.append(data)


async def _thread(f):
    return await asyncio.get_running_loop().run_in_executor(None, f)
asyncio.to_thread_ = _thread


# --- Ersatz fuer Home Assistant ------------------------------------------------------
class AnyName(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return name.lower()


class Names(metaclass=AnyName):
    pass


class Coordinator:
    def __init__(self, hass, log, config_entry, name, always_update):
        self.hass, self.config_entry, self.listeners = hass, config_entry, []
        self.data, self.last_update_success = None, True

    async def async_config_entry_first_refresh(self):
        self.data = await self._async_update_data()

    def async_set_updated_data(self, data):
        self.data, self.last_update_success = data, True
        self.async_update_listeners()

    def async_set_update_error(self, err):
        if self.last_update_success:
            self.last_update_success = False
            self.async_update_listeners()

    def async_update_listeners(self):
        for f in self.listeners:
            f()


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator, self.writes = coordinator, 0
        coordinator.listeners.append(self._handle_coordinator_update)

    @property
    def available(self):
        return self.coordinator.last_update_success

    def _handle_coordinator_update(self):
        self.writes += 1


class Vacuum:
    last_seen_segments, issue = None, False

    def async_create_segments_issue(self):
        self.issue = True


class Segment:
    def __init__(self, id, name):
        self.id, self.name = id, name


class Image:
    def __init__(self, hass):
        pass


class NoPicture:
    """Pillow fehlt hier: die Bilder gehen unveraendert durch."""
    @staticmethod
    def open(f):
        raise OSError


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class UpdateFailed(Exception):
    pass


CLOCK = itertools.count(1)


def install():
    Activity = enum.Enum("VacuumActivity", "CLEANING DOCKED IDLE PAUSED RETURNING ERROR")
    Feature = enum.IntFlag("Feature", "STATE START PAUSE STOP RETURN_HOME FAN_SPEED LOCATE CLEAN_AREA")
    empty = lambda n: type(n, (), {})
    mods = {
        "PIL": dict(Image=NoPicture),
        "aiohttp.web": dict(StreamResponse=StreamResponse, Request=list),
        "homeassistant.util": {},
        "homeassistant.util.dt": dict(utcnow=lambda: next(CLOCK)),
        "homeassistant.helpers.event": dict(async_track_time_interval=None),
        "homeassistant.components.image": dict(ImageEntity=Image),
        "homeassistant.components.camera": dict(Camera=empty("Camera")),
        "aiohttp": dict(ClientError=ClientError, ClientSession=Session, ClientTimeout=lambda **k: k),
        "homeassistant": {}, "homeassistant.components": {}, "homeassistant.helpers": {},
        "homeassistant.config_entries": dict(ConfigEntry=empty("ConfigEntry")),
        "homeassistant.const": dict(CONF_HOST="host", PERCENTAGE="%", EntityCategory=Names, Platform=Names,
                                    UnitOfArea=Names, UnitOfTime=Names),
        "homeassistant.core": dict(HomeAssistant=empty("HomeAssistant"), callback=lambda f: f),
        "homeassistant.exceptions": dict(HomeAssistantError=HomeAssistantError,
                                         ServiceValidationError=ServiceValidationError),
        "homeassistant.helpers.aiohttp_client": dict(async_get_clientsession=lambda h: Session()),
        "homeassistant.helpers.device_registry": dict(DeviceInfo=dict),
        "homeassistant.helpers.entity_platform": dict(AddConfigEntryEntitiesCallback=None),
        "homeassistant.helpers.update_coordinator": dict(DataUpdateCoordinator=Coordinator, UpdateFailed=UpdateFailed,
                                                         CoordinatorEntity=CoordinatorEntity),
        "homeassistant.components.vacuum": dict(Segment=Segment, StateVacuumEntity=Vacuum, VacuumActivity=Activity,
                                                VacuumEntityFeature=Feature),
        "homeassistant.components.select": dict(SelectEntity=empty("SelectEntity")),
        "homeassistant.components.sensor": dict(SensorEntity=empty("SensorEntity"), SensorDeviceClass=Names,
                                                SensorStateClass=Names),
    }
    for name, content in mods.items():
        m = sys.modules[name] = types.ModuleType(name)
        m.__dict__.update(content)
        m.__path__ = []
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(sys.modules.setdefault(parent, m), child, m)


class Entry:
    entry_id = "e1"

    def __init__(self, host):
        self.data, self.tasks = {"host": host}, []

    def async_create_background_task(self, hass, coro, name):
        self.tasks.append(asyncio.ensure_future(coro))


class Hass:
    def __init__(self):
        self.config_entries, self.entities = self, {}

    async def async_forward_entry_setups(self, entry, platforms):
        for p in platforms:
            await importlib.import_module("debot." + p).async_setup_entry(
                self, entry, self.add)

    def add(self, entities):
        for e in entities:
            e.hass = self
            self.entities[e._attr_translation_key] = e

    async def async_add_executor_job(self, f, *a):
        return await asyncio.to_thread_(lambda: f(*a))


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = fake.Fake()
        ros.MASTER, robot.MAPDIR = cls.f.api, tempfile.mkdtemp()
        robot.Robot.audio = staticmethod(lambda m: None)
        with open(robot.MAPDIR + "/showspotareas.json", "w") as f:
            json.dump({"mapid": cls.f.mapid}, f)
        cls.app = server.App(robot.MAPDIR)
        # eigener Handler, damit test_connectivity.py seinen Server behaelt
        cls.srv = server.Server(("127.0.0.1", 0), type("H", (server.Handler,), {"app": cls.app}))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.app.robot.start()
        cls.path, cls.saved = list(sys.path), dict(sys.modules)
        install()
        sys.path.insert(0, ROOT)
        sys.modules.pop("debot", None)

    @classmethod
    def tearDownClass(cls):
        sys.path[:] = cls.path
        for m in set(sys.modules) - set(cls.saved):
            del sys.modules[m]
        cls.srv.shutdown()

    def run_with(self, test):
        async def main():
            self.hass = Hass()
            self.entry = Entry("127.0.0.1:%d" % self.srv.server_address[1])
            await importlib.import_module("debot").async_setup_entry(self.hass, self.entry)
            self.c, self.v = self.entry.runtime_data, self.hass.entities["vacuum"]
            try:
                await self.until(lambda: self.v.available and self.c.rooms)
                await test()
            finally:
                for t in self.entry.tasks:
                    t.cancel()
                self.app.changed()              # wartende Lesezugriffe beenden
        asyncio.new_event_loop().run_until_complete(main())

    async def until(self, f, seconds=10):
        for _ in range(seconds * 20):
            if f():
                return
            await asyncio.sleep(0.05)
        self.fail("Zeit abgelaufen: %s" % self.c.data)

    async def activity(self, name):
        await self.until(lambda: self.v._attr_activity and self.v._attr_activity.name == name)

    def test_cycle(self):
        async def t():
            v = self.v
            await self.activity("DOCKED")
            await v.async_pause()                        # nichts zu tun, kein Befehl
            await v.async_return_to_base()
            self.assertEqual([c for c in self.f.calls if c[0] == "/task/WorkManage"], [])
            await v.async_start()
            await self.activity("CLEANING")
            await v.async_pause()
            await self.activity("PAUSED")
            with self.assertRaises(ServiceValidationError):
                await v.async_clean_segments(["%d_0" % self.f.mapid])
            await v.async_start()
            await self.activity("CLEANING")
            await v.async_return_to_base()
            await self.activity("RETURNING")
            await v.async_stop()
            await self.activity("DOCKED")
            works = [c[2][:2] for c in self.f.calls if c[0] == "/task/WorkManage"]
            self.assertEqual(works, [b"\0\0", b"\2\7", b"\3\7", b"\1\7", b"\0\5", b"\1\7"])
        self.run_with(t)

    def test_rooms(self):
        async def t():
            v = self.v
            seg = await v.async_get_segments()
            self.assertEqual([(s.id, s.name) for s in seg],
                             [("%d_0" % self.f.mapid, "Raum 1"), ("%d_1" % self.f.mapid, "Raum 2")])
            v.last_seen_segments = seg
            await v.async_clean_segments([seg[1].id])
            await self.activity("CLEANING")
            self.assertEqual(self.f.calls[-1][2][:7], b"\0\1\1\0\0\0\1")
            await v.async_stop()
            await self.activity("DOCKED")
            self.assertFalse(v.issue)
            await self.c.command("name", map=self.f.mapid, room=0, name="Küche")
            await self.until(lambda: v.issue)            # Reparaturhinweis ueber den Ereignisstrom
            n = len(self.f.calls)
            with self.assertRaises(ServiceValidationError):
                await v.async_clean_segments([seg[1].id])
            self.assertFalse([c for c in self.f.calls[n:] if c[0] == "/task/WorkManage"])
            await self.c.command("name", map=self.f.mapid, room=0, name="")
        self.run_with(t)

    def test_values(self):
        async def t():
            e = self.hass.entities
            await self.until(lambda: e["runs"].native_value)
            got = {k: e[k].native_value for k in ("battery", "charge", "message", "brush", "runs", "hours", "area")}
            self.assertEqual(got, {"battery": 66, "charge": "charging", "message": "Keine", "brush": 56,
                                   "runs": 201, "hours": 56, "area": 1799})
            self.assertEqual((e["water"].current_option, e["count"].current_option), ("4", "1"))
            for i, name in enumerate(self.v._attr_fan_speed_list):
                await self.v.async_set_fan_speed(name)
                await self.until(lambda: self.v._attr_fan_speed == name)
            await e["water"].async_select_option("2")
            self.assertEqual(self.f.calls[-1][0], "/setting/SettingManage")
            self.f.publish("/alert/Alerts", b"\1\0\0\0\2\1")
            await self.activity("ERROR")
            self.assertEqual(e["message"].native_value, "Roboter ist angehoben")
            self.f.publish("/alert/Alerts", b"\1\0\0\0\2\0")
            await self.activity("DOCKED")
            n = self.v.writes                            # Fahrt meldet staendig die Position
            for i in range(4):
                self.app.robot._set(pose=[i, i, 0])
                await asyncio.sleep(0.6)
            self.assertEqual(self.v.writes, n)
        self.run_with(t)

    def test_blocked_and_offline(self):
        async def t():
            self.app.manual.s["on"] = True
            self.app.changed()
            await self.until(lambda: self.c.data["manual"])
            for f in (self.v.async_start(), self.v.async_clean_segments(["1_0"])):
                with self.assertRaises(ServiceValidationError):
                    await f
            self.app.manual.s["on"] = False
            self.app.robot._set(online=False)
            await self.until(lambda: not self.v.available)
            self.app.robot._set(online=True)
            await self.until(lambda: self.v.available)
            with self.assertRaises(HomeAssistantError) as e:
                await self.c.command("set", key="fan", value=9)
            self.assertEqual(str(e.exception), "Wert ungültig")
        self.run_with(t)

    def test_map(self):
        async def t():
            m = self.hass.entities["map"]
            m.async_write_ha_state = lambda: None
            await self.c.command("name", map=self.f.mapid, room=0, name="A<b>&\"ä")
            await self.until(lambda: self.c.rooms[0]["name"].startswith("A"))
            m._tick(None)
            self.f.publish("/prediction/PredictPose", b"\0" * 44 + struct.pack("<3f", 200, -300, 0.5))
            await self.until(lambda: self.c.live["pose"] == [200, -300, 0.5])
            first, svg = m._attr_image_last_updated, await m.async_image()
            if os.environ.get("KARTE"):
                with open(os.environ["KARTE"], "wb") as f:
                    f.write(svg)
            root = ElementTree.fromstring(svg)
            tags = [e.tag.rpartition("}")[2] for e in root.iter()]
            self.assertEqual((tags.count("polygon"), tags.count("image"), tags.count("circle")), (2, 1, 0))
            self.assertIn("A<b>&\"ä", [e.text for e in root.iter()])       # Raumnamen sind maskiert
            m._tick(None)                                   # in Ruhe zittert nur die Position
            self.assertEqual(m._attr_image_last_updated, first)
            self.assertIs(await m.async_image(), svg)       # nicht noch einmal gezeichnet
            await self.v.async_start()
            await self.activity("CLEANING")
            for x in (0, 200):
                self.f.publish("/prediction/PredictPose", b"\0" * 44 + struct.pack("<3f", x, -300, 0.5))
                await self.until(lambda: self.c.live["pose"][0] == x)
                await asyncio.sleep(0.6)
            m._tick(None)
            self.assertNotEqual(m._attr_image_last_updated, first)
            svg = await m.async_image()
            self.assertIn(b"<circle", svg)
            self.assertIn(b"<polyline", svg)
            if os.environ.get("KARTE"):
                with open(os.environ["KARTE"], "wb") as f:
                    f.write(svg)
            await self.v.async_stop()
            await self.activity("DOCKED")
            await self.c.command("name", map=self.f.mapid, room=0, name="")
        self.run_with(t)

    def test_empty_map(self):
        draw = importlib.import_module("debot.render").draw
        self.assertIn("Noch keine Karte".encode(), draw({"grid": None, "rooms": []}, [], {}))

    def test_camera(self):
        async def t():
            grab = os.path.join(robot.MAPDIR, "camera.py")
            with open(grab, "w") as f:
                f.write("""import os, select, struct, sys
n = 0
while not select.select([0], [], [], 0.03)[0]:
    n += 1
    d = b"bild%d" % n
    os.write(1, struct.pack(">I", len(d)) + d)
""")
            cam, e = video.Camera(grab), self.hass.entities["camera"]
            self.app.camera = cam
            off = lambda: cam.viewers == 0 and cam.proc is None
            self.assertTrue((await e.async_camera_image()).startswith(b"bild"))
            await self.until(off)                           # Kamera ist nach dem Einzelbild wieder aus
            same = await e.async_camera_image()
            self.assertTrue(off())                          # frisches Bild wird wiederverwendet
            self.assertEqual(same, e._last)
            seen = []
            with self.assertRaises(ConnectionResetError):
                await e.handle_async_mjpeg_stream(seen)
            self.assertIn(b"Content-Type: image/jpeg\r\nContent-Length: 5\r\n\r\nbild", seen[0].parts[0])
            self.assertEqual(len(set(seen[0].parts)), 5)
            await self.until(off)                           # Zuschauer weg, Kamera aus
            with open(grab, "w") as f:
                f.write("""import os, struct
d = b'{"error": "Kamera wird schon benutzt"}'
os.write(1, struct.pack(">I", len(d)) + d)
""")
            e._last = None
            with self.assertRaisesRegex(HomeAssistantError, "Kamera wird schon benutzt"):
                await e.async_camera_image()
            self.assertIsNone(await e.handle_async_mjpeg_stream([]))
        self.run_with(t)

    def test_white_balance(self):
        b = importlib.import_module("debot.camera").Balance()
        b.measure(bytes([100, 150, 80] * 100 + [255, 255, 255] * 100))      # gelbgruen, Rest ueberbelichtet
        t = b.table()
        self.assertEqual((t[100], t[256 + 150], t[512 + 80]), (150, 150, 150))
        self.assertEqual((len(t), t[255]), (768, 255))

    def test_reconnect(self):
        async def t():
            importlib.import_module("debot.coordinator").RECONNECT = 0.1
            real, broken = self.c.client.url, "http://127.0.0.1:1"
            self.c.client.url = broken
            self.entry.tasks.append(asyncio.ensure_future(self.c.listen()))
            await self.until(lambda: not self.v.available)
            self.c.client.url = real
            await self.until(lambda: self.v.available)
        self.run_with(t)

    def test_host(self):
        ok = importlib.import_module("debot.api").clean_host
        self.assertEqual([ok(x) for x in (" http://192.168.1.5/ ", "deebot.fritz.box", "Deebot:8080")],
                         ["192.168.1.5", "deebot.fritz.box", "deebot:8080"])
        self.assertEqual([ok(x) for x in ("", "https://deebot", "evil.example.com", "a/b", "u@h", "h\n.x")], [None] * 6)


if __name__ == "__main__":
    unittest.main()
