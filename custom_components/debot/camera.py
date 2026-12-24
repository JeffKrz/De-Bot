"""Front camera. The robot films only while a picture is requested or somebody watches."""

from __future__ import annotations

import asyncio
import io
import time

from aiohttp import web
from PIL import Image

from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DebotError
from .entity import DebotEntity

BOUNDARY = "debotframe"
STILL_AGE = 2  # seconds a picture may be reused
RETRIES, RETRY = 3, 2


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the camera."""
    async_add_entities([DebotCamera(entry.runtime_data)])


class Balance:
    """White balance as in the web app: the sensor delivers yellow-green pictures."""

    def __init__(self) -> None:
        self.red = self.blue = 1.0
        self.first = True

    def measure(self, rgb: bytes) -> None:
        """Adapt to a small RGB copy of the picture, ignoring overexposed pixels."""
        r = g = b = 1
        for i in range(0, len(rgb) - 2, 3):
            if max(rgb[i : i + 3]) < 240:
                r, g, b = r + rgb[i], g + rgb[i + 1], b + rgb[i + 2]
        step = 1 if self.first else 0.1
        self.first = False
        self.red += step * (min(1.9, max(0.6, g / r)) - self.red)
        self.blue += step * (min(1.9, max(0.6, g / b)) - self.blue)

    def table(self) -> list[int]:
        """Lookup table for the three channels."""
        return [min(255, round(v * f)) for f in (self.red, 1, self.blue) for v in range(256)]

    def apply(self, jpeg: bytes) -> bytes:
        """Return the corrected picture, or the original if it cannot be decoded."""
        try:
            picture = Image.open(io.BytesIO(jpeg)).convert("RGB")
            self.measure(picture.resize((38, 20)).tobytes())
            out = io.BytesIO()
            picture.point(self.table()).save(out, "JPEG", quality=80)
        except (OSError, SyntaxError, ValueError):
            return jpeg
        return out.getvalue()


class DebotCamera(DebotEntity, Camera):
    """Front camera as still picture and live picture (MJPEG)."""

    def __init__(self, coordinator) -> None:
        DebotEntity.__init__(self, coordinator, "camera")
        Camera.__init__(self)
        self._lock = asyncio.Lock()
        self._last: bytes | None = None
        self._last_time = 0.0

    async def _corrected(self, balance: Balance, jpeg: bytes) -> bytes:
        self._last = await self.hass.async_add_executor_job(balance.apply, jpeg)
        self._last_time = time.monotonic()
        return self._last

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Take one picture, or use the one of a running live picture."""
        async with self._lock:
            if self._last is None or time.monotonic() - self._last_time > STILL_AGE:
                pictures = self.coordinator.client.pictures()
                try:
                    await self._corrected(Balance(), await pictures.__anext__())
                except DebotError as err:
                    raise HomeAssistantError(str(err)) from err
                finally:
                    await pictures.aclose()  # switches the camera off
            return self._last

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        """Pass the pictures on until the viewer leaves."""
        response: web.StreamResponse | None = None
        balance, failed = Balance(), 0
        while failed < RETRIES:
            pictures = self.coordinator.client.pictures()
            try:
                async for raw in pictures:
                    jpeg = await self._corrected(balance, raw)
                    if response is None:
                        response = web.StreamResponse()
                        response.content_type = f"multipart/x-mixed-replace; boundary={BOUNDARY}"
                        await response.prepare(request)
                    # Raises when the viewer has left, which ends the live picture
                    await response.write(
                        f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                        f"Content-Length: {len(jpeg)}\r\n\r\n".encode()
                        + jpeg
                        + b"\r\n"
                    )
                    failed = 0
            except DebotError:
                if response is None:
                    return None
            finally:
                await pictures.aclose()  # switches the camera off
            failed += 1
            await asyncio.sleep(RETRY)
        return response
