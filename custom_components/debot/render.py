"""Draws the map as SVG, like the web app does. Does not depend on Home Assistant."""

from __future__ import annotations

import base64
from html import escape
import math
import struct
from typing import Any
import zlib

SIZE, PAD = 800, 16  # longer side of the map and margin
BACK, FLOOR, WALL = "#ffffff", "#dfe5e1", "#4a5550"
TEXT, ROOM, PATH = "#1c211f", "#13795b", "#5b7f72"


def _png(grid: dict[str, Any]) -> str:
    """Grid (one row per x, y upwards) as a palette PNG with y downwards."""
    data, nx, ny = base64.b64decode(grid["data"]), grid["nx"], grid["ny"]
    if len(data) != nx * ny:
        raise ValueError("grid does not match its size")
    rows = b"".join(b"\0" + data[y::ny] for y in reversed(range(ny)))

    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body)
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", nx, ny, 8, 3, 0, 0, 0))
        + chunk(b"PLTE", bytes.fromhex((BACK + FLOOR + WALL).replace("#", "")))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    return base64.b64encode(png).decode()


def draw(data: dict[str, Any], trace: list[list[int]], state: dict[str, Any]) -> bytes:
    """SVG from the answers of /api/map, /api/trace and the state."""
    grid = data["grid"]
    if not grid:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400">'
            f'<rect width="800" height="400" fill="{BACK}"/><text x="400" y="200" fill="{TEXT}" '
            'font-family="sans-serif" font-size="26" text-anchor="middle">Noch keine Karte</text></svg>'
        ).encode()
    k = SIZE / (max(grid["nx"], grid["ny"]) * grid["cell"])  # mm to units
    w, h = grid["nx"] * grid["cell"] * k, grid["ny"] * grid["cell"] * k

    def at(x: float, y: float) -> tuple[float, float]:
        return round(PAD + (x - grid["x"]) * k, 1), round(PAD + h - (y - grid["y"]) * k, 1)

    def points(line: list[list[float]]) -> str:
        return " ".join("%s,%s" % at(*p[:2]) for p in line)

    def label(x: float, y: float, text: str) -> str:
        return f'<text x="{x}" y="{y}">{escape(text)}</text>'

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w + 2 * PAD:.0f} {h + 2 * PAD:.0f}">',
        f'<rect width="100%" height="100%" fill="{BACK}"/>',
        f'<image x="{PAD}" y="{PAD}" width="{w:.1f}" height="{h:.1f}" preserveAspectRatio="none" '
        f'style="image-rendering:pixelated" href="data:image/png;base64,{_png(grid)}"/>',
    ]
    for room in data["rooms"]:
        out.append(
            f'<polygon points="{points(room["p"])}" fill="{ROOM}" fill-opacity=".12" stroke="{ROOM}"/>'
        )
    if len(trace) > 1:
        out.append(
            f'<polyline points="{points(trace)}" fill="none" stroke="{PATH}" '
            'stroke-width="1.5" stroke-linejoin="round"/>'
        )
    out.append(
        f'<g fill="{TEXT}" stroke="{BACK}" stroke-width="4" paint-order="stroke" stroke-linejoin="round" '
        'font-family="sans-serif" font-size="18" text-anchor="middle" dominant-baseline="central">'
    )
    out += [label(*at(*r["c"]), r["name"] or f"Raum {r['id'] + 1}") for r in data["rooms"]]
    if data.get("dock"):
        x, y = at(*data["dock"])
        out.append(f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14"/>' + label(x, y - 19, "Station"))
    out.append("</g>")
    pose = state.get("pose")
    if pose and (state.get("located") or state.get("state") != "idle"):
        x, y = at(*pose[:2])
        r = round(max(9, 175 * k), 1)
        out.append(
            f'<g transform="translate({x} {y}) rotate({-math.degrees(pose[2]):.0f})" stroke="{BACK}" '
            f'stroke-width="2"><circle r="{r}" fill="{ROOM}"/><path d="M0 0H{r}"/></g>'
        )
    return "".join([*out, "</svg>"]).encode()
