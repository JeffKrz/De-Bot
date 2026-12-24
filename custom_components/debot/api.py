"""Client for the HTTP interface of connectivity/server.py. Does not depend on Home Assistant."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import json
import re
from typing import Any

import aiohttp

# Same names that connectivity accepts in the Host header, see HOST in server.py
HOST = re.compile(
    r"(\d+\.\d+\.\d+\.\d+|[\w-]+|[\w-]+\.(local|lan|home|fritz\.box|home\.arpa))(:\d+)?",
    re.ASCII,
)
READ = aiohttp.ClientTimeout(total=15)
COMMAND = aiohttp.ClientTimeout(total=30)
# connectivity sends the state at least every 15 s, silence means the connection is dead
EVENTS = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=40)
# The first picture takes about 1.5 s
CAMERA = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=9)
MAX_PICTURE = 1_000_000


class DebotError(Exception):
    """connectivity is unreachable or refused; the text is meant for the user."""


def clean_host(text: str) -> str | None:
    """Reduce an address or URL to host[:port], None if connectivity would not accept it."""
    host = re.sub(r"^http://", "", text.strip(), flags=re.IGNORECASE).rstrip("/").lower()
    return host if HOST.fullmatch(host) else None


class DebotClient:
    """Talks to one robot."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        self.url = f"http://{host}"
        self._session = session

    async def _request(
        self, method: str, path: str, timeout: aiohttp.ClientTimeout, body: Any = None
    ) -> Any:
        try:
            async with self._session.request(
                method,
                self.url + path,
                json=body,
                headers={"X-Debot": "1"},
                timeout=timeout,
            ) as response:
                data = await response.json()
                status = response.status
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise DebotError(f"connectivity nicht erreichbar: {err or type(err).__name__}") from err
        if status != 200:
            text = data.get("error") if isinstance(data, dict) else None
            raise DebotError(text or f"HTTP {status}")
        return data

    async def state(self) -> dict[str, Any]:
        """Read the current state."""
        data = await self._request("GET", "/api/state", READ)
        if not isinstance(data, dict) or "online" not in data or "state" not in data:
            raise DebotError("Unter dieser Adresse antwortet kein connectivity")
        return data

    async def map(self) -> dict[str, Any]:
        """Read the map: grid, rooms, station."""
        return await self._request("GET", "/api/map", READ)

    async def trace(self) -> list[list[int]]:
        """Read the path of the current or last run."""
        return await self._request("GET", "/api/trace", READ)

    async def rooms(self) -> tuple[int | None, list[dict[str, Any]]]:
        """Read map number and rooms."""
        data = await self.map()
        try:
            return data["id"], [
                {"id": r["id"], "name": r["name"] or f"Raum {r['id'] + 1}"}
                for r in data["rooms"]
            ]
        except (KeyError, TypeError) as err:
            raise DebotError("Räume nicht lesbar") from err

    async def command(self, do: str, **values: Any) -> None:
        """Send a command."""
        await self._request("POST", "/api/cmd", COMMAND, {"do": do, **values})

    async def events(self) -> AsyncIterator[dict[str, Any]]:
        """Yield the state at once and after every change, until the connection ends."""
        try:
            async with self._session.get(self.url + "/api/events", timeout=EVENTS) as response:
                if response.status != 200:
                    raise DebotError(f"HTTP {response.status}")
                async for line in response.content:
                    if line.startswith(b"data: "):
                        yield json.loads(line[6:])
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise DebotError(f"Verbindung verloren: {err or type(err).__name__}") from err

    async def pictures(self) -> AsyncIterator[bytes]:
        """Yield JPEGs. The robot films only while this runs, so close it when done."""
        try:
            async with self._session.get(
                self.url + "/api/camera", headers={"X-Debot": "1"}, timeout=CAMERA
            ) as response:
                if response.status != 200:
                    data = await response.json()
                    raise DebotError(data.get("error") or f"HTTP {response.status}")
                while True:
                    size = int.from_bytes(await response.content.readexactly(4), "big")
                    if not 0 < size <= MAX_PICTURE:
                        raise DebotError("Kamerabild unlesbar")
                    yield await response.content.readexactly(size)
        except (
            aiohttp.ClientError,
            asyncio.IncompleteReadError,
            TimeoutError,
            ValueError,
        ) as err:
            raise DebotError(f"Kamera unterbrochen: {err or type(err).__name__}") from err
