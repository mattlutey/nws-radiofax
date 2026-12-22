#!/usr/bin/env python3
"""Big Storms: chart sets for notable North Pacific storms, built like the Eddie sets.

Add an event to STORMS and run Actions -> Update charts -> Run workflow with
"eddie" ticked (it builds both sets). Output: storms/<id>/... and data/storms.json.

Event fields: id, title, label (button text), date (YYYY-MM-DD), dates (text),
start/end (first and last cycle, "YYYY-MM-DDTHH:MMZ"), peak, peak_time, note,
era ("pyba" for 2005-now), and optionally pairs {valid: [west, east]} giving the
exact NCEI files when a day's file names carry the wrong time.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

import eddie

STORMS = [
    {
        "id": "2020-12-bering",
        "title": "New Year's Eve Bering Sea storm",
        "label": "Dec 31, 2020 · Bering Sea",
        "date": "2020-12-31",
        "dates": "Dec 30, 2020 – Jan 2, 2021",
        "start": "2020-12-30T18:00Z",
        "end": "2021-01-02T00:00Z",
        "peak": "921 mb (Dec 31, 12Z–18Z)",
        "peak_time": "2020-12-31T12:00Z",
        "note": "Record low pressure for the North Pacific and Alaska",
        "era": "pyba",
        # NCEI's file stamps for 31 Dec 2020 - 1 Jan 2021 are ~5 h off (one reads hour 24);
        # these pairs were matched by each chart's ISSUED block. 31 Dec 00Z is not archived.
        "pairs": {
            "2020-12-30T18:00Z": ["2020/12/30/PYBA08_2020123021.gif", "2020/12/30/PYBA07_2020123021.gif"],
            "2020-12-31T06:00Z": ["2020/12/31/PYBA04_2020123105.gif", "2020/12/31/PYBA03_2020123105.gif"],
            "2020-12-31T12:00Z": ["2020/12/31/PYBA06_2020123111.gif", "2020/12/31/PYBA05_2020123111.gif"],
            "2020-12-31T18:00Z": ["2020/12/31/PYBA08_2020123116.gif", "2020/12/31/PYBA07_2020123116.gif"],
            "2021-01-01T00:00Z": ["2021/01/01/PYBA02_2021010124.gif", "2021/01/01/PYBA01_2021010124.gif"],
            "2021-01-01T06:00Z": ["2021/01/01/PYBA04_2021010105.gif", "2021/01/01/PYBA03_2021010105.gif"],
            "2021-01-01T12:00Z": ["2021/01/01/PYBA06_2021010111.gif", "2021/01/01/PYBA05_2021010111.gif"],
            "2021-01-01T18:00Z": ["2021/01/01/PYBA08_2021010116.gif", "2021/01/01/PYBA07_2021010116.gif"],
            "2021-01-02T00:00Z": ["2021/01/01/PYBA02_2021010123.gif", "2021/01/01/PYBA01_2021010123.gif"],
        },
    },
]


def build(session: requests.Session, out: Path, prev: dict | None = None) -> dict:
    return eddie.build(session, out, prev, events_cfg=STORMS, folder="storms", name="storms.json")


referenced = eddie.referenced

if __name__ == "__main__":
    s = requests.Session()
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    p = out / "data" / "storms.json"
    build(s, out, json.loads(p.read_text()) if p.exists() else None)
