import struct
import zlib
from pathlib import Path


def write_png(path: Path, rows) -> None:
    """Write a PNG with zero dependencies (rows is an HxWx3 nested list)."""

    h = len(rows)
    w = len(rows[0])
    raw = bytearray()
    for row in rows:
        raw.append(0)  # filter type 0
        for px in row:
            raw.extend((int(px[0]) & 255, int(px[1]) & 255, int(px[2]) & 255))

    write_png_scanlines(path, w, h, raw)


def write_png_scanlines(path: Path, width: int, height: int, scanlines: bytearray) -> None:
    """Write RGB8 scanlines, each prefixed with its PNG filter byte."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines, 6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)
