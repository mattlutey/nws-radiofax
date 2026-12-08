#!/usr/bin/env python3
"""Decode NWS/NCEP "6-bit" raw fax charts (DIFAX era, pre-GIF) to a PIL image.

Some older charts in NCEI's archive (e.g. historical/hires/patch/200101/...) are
stored only in this format: no extension, e.g. "pacsfc.00.3084.1728.2691".
Port of GEMPAK's pg_xplane / pg_getsix / pg_read_cuts (Unidata/gempak,
gempak/source/driver/active/gn/).

Layout:
  * bytes 0-2   FF FF FF
  * bytes 3-47  header text, 6-bit codes (1-26 = A-Z, 27-36 = 0-9, else space),
                e.g. "F3084 00Z PRELIM PAC SFC 0253Z 10JAN"
  * byte 48 on  6-bit symbols, packed MSB first. Each symbol = 2-bit flag + 4-bit value:
        flag 0  white run, flag 1  black run   (length in 4-pixel units; consecutive
                same-flag symbols add higher hex digits, least significant first)
        flag 2  4 literal pixels (MSB = leftmost)
        flag 3  value 0 = end of scanline, value 3 = end of chart
  * data ends at the next 1440-byte record starting FF FF; an FF FF FD record
    there holds the "cut" table (subset no., scanlines, width in bytes).

Orientation: decoded rows are 1728 px wide; rotate 90 deg clockwise for a
north-up chart.
"""
from __future__ import annotations

import sys

from PIL import Image

REC = 1440
HEADER = 48


def header_text(b: bytes) -> str:
    out = []
    for v in b[3:48]:
        if 1 <= v <= 26:
            out.append(chr(v + 64))
        elif 27 <= v <= 36:
            out.append(chr(v + 21))
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def _cut(b: bytes, stop: int):
    if stop + 2 < len(b) and b[stop + 2] == 0xFD:
        p = stop + 16
        return {"subset": (b[p] << 8) | b[p + 1], "ysize": (b[p + 6] << 8) | b[p + 7],
                "xsize": b[p + 10] << 3}
    return None


def decode(b: bytes) -> Image.Image:
    if b[:3] != b"\xff\xff\xff":
        raise ValueError("not a 6-bit fax file (missing FF FF FF start)")
    stop = REC
    while stop < len(b) and not (b[stop] == 0xFF and b[stop + 1] == 0xFF):
        stop += REC
    cut = _cut(b, stop)
    width = (cut or {}).get("xsize") or 1728

    rows: list[bytearray] = []
    row, x = bytearray(width), 0

    def put(n: int, v: int):
        nonlocal x
        if v:
            end = min(width, x + n)
            row[x:end] = b"\x01" * (end - x)
        x = min(width, x + n)

    runval, runlen, ctr = 2, 0, 0
    nsix = (stop - HEADER) * 8 // 6
    for i in range(nsix):
        tb = i * 6
        bs, bit = (tb >> 3) + HEADER, tb & 7
        v = (b[bs] << 8) | (b[bs + 1] if bs + 1 < len(b) else 0)
        ch = (v >> (10 - bit)) & 0x3F
        flag, text = ch >> 4, ch & 15
        if flag in (0, 1):
            if runval == flag:
                runlen += text << (4 * ctr)
                ctr += 1
            else:
                if runval in (0, 1):
                    put(runlen * 4, runval)
                runlen, ctr = text, 1
            runval = flag
        elif flag == 2:
            if runval in (0, 1):
                put(runlen * 4, runval)
            for k in (3, 2, 1, 0):
                put(1, (text >> k) & 1)
            runlen, runval = 0, 2
        else:
            if text == 0:
                if runval in (0, 1):
                    put(runlen * 4, runval)
                rows.append(row)
                row, x = bytearray(width), 0
                runlen = 0
                if len(rows) >= 7200:
                    break
            elif text == 3:
                break
            runval = 2

    img = Image.new("L", (width, len(rows)), 255)
    img.putdata([0 if p else 255 for r in rows for p in r])
    return img


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    data = open(src, "rb").read()
    print(header_text(data))
    im = decode(data).rotate(-90, expand=True)  # north-up
    im.save(dst, optimize=True)
    print(f"{dst}: {im.width}x{im.height}")
