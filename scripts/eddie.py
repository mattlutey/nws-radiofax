#!/usr/bin/env python3
"""Build storm-period chart sets for past Eddie Aikau contests from NCEI's archive.

For each event: every surface analysis from 00Z four days before the contest
through 18Z on contest day (UTC), normalized so frames from the same era line up.

Chart eras in NCEI's archive (measured 2026-12-08):
  pyba   2005-now   PYBA02/PYBA01 halves stored sideways (1728x1446): rotate
                    clockwise, trim 6 px on the left, stitch East at +1199 px.
                    -> identical frame to the live site (2639x1728).
  halves 2001-2005  historical pacw.sfc / pace.sfc (1728x1440): rotate counter-
                    clockwise, West up 1 px, East at (+1199, +1) -> same frame.
  wide   2000-2001  only the combined full-Pacific chart (pacsfc ...3084/3091,
                    1728x2691). Jan 2001 exists only as raw 6-bit fax (see
                    sixbit.py): decode, rotate clockwise. Own frame (2691x1728).
  hand   1997-1999  hand-drawn PAC SURFACE ANALYSIS (1728x2691): rotated
                    counter-clockwise for display (2691x1728). Own frame.
  For wide/hand only 00Z and 12Z share one frame (06Z/18Z use a smaller area),
  so those eras are twice daily.

Output (relative to --out): eddie/<id>/<YYYYMMDD_HHZ>.png (+ thumbs/), data/eddie.json
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path

import requests
from PIL import Image

import sixbit

NCEI = os.environ.get("NCEI_BASE", "https://www.ncei.noaa.gov/data/ncep-charts/access/")
HIST = NCEI + "historical/"
THUMB_H = 140
OFFSET_X = 1199

EVENTS = [
    {"id": "1999", "date": "1999-01-01", "winner": "Noah Johnson", "era": "hand"},
    {"id": "2001", "date": "2001-01-12", "winner": "Ross Clarke-Jones", "era": "wide"},
    {"id": "2002", "date": "2002-01-07", "winner": "Kelly Slater", "era": "halves"},
    {"id": "2004", "date": "2004-12-15", "winner": "Bruce Irons", "era": "halves"},
    {"id": "2009", "date": "2009-12-08", "winner": "Greg Long", "era": "pyba"},
    {"id": "2016", "date": "2016-02-25", "winner": "John John Florence", "era": "pyba"},
    {"id": "2023", "date": "2023-01-22", "winner": "Luke Shepardson", "era": "pyba"},
    {"id": "2024", "date": "2024-12-22", "winner": "Landon McNamara", "era": "pyba"},
]
FRAME = {"pyba": "standard", "halves": "standard", "wide": "full-pacific", "hand": "hand-drawn"}
DAYS_BEFORE = 4
# Bump an era's number to rebuild its frames on the next --eddie run.
ERA_REV = {"hand": 2}
# NCEI folders whose charts are from another date (checked against each chart's own
# VALID/ISSUED block). 2023/01/20 holds byte-identical copies of the 26 Jan 2023 charts.
MISFILED = ("2023/01/20/",)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class Fetch:
    def __init__(self, session: requests.Session):
        self.s = session
        self.listings: dict[str, list[str]] = {}

    def get(self, url: str, tries: int = 3) -> bytes | None:
        for i in range(tries):
            try:
                r = self.s.get(url, timeout=90)
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                return r.content
            except requests.RequestException as e:
                log(f"  {url}: {e} (try {i + 1}/{tries})")
        return None

    def ls(self, url: str) -> list[str]:
        if url not in self.listings:
            body = self.get(url)
            names = re.findall(r'href="([^"?/][^"]*)"', body.decode("latin-1")) if body else []
            self.listings[url] = [n for n in names if n != ".."]
        return self.listings[url]

    def img(self, url: str) -> Image.Image | None:
        b = self.get(url)
        return Image.open(io.BytesIO(b)).convert("L") if b else None


def cw(im):  return im.rotate(-90, expand=True)
def ccw(im): return im.rotate(90, expand=True)


def stitch(w: Image.Image, e: Image.Image, w_pos=(0, 0), e_pos=(OFFSET_X, 0)) -> Image.Image:
    c = Image.new("L", (OFFSET_X + 1440, 1728), 255)
    c.paste(w, w_pos)
    c.paste(e, e_pos)
    return c


def _t(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)


def cycles(event: dict, hours=(0, 6, 12, 18)):
    if "start" in event:                                   # explicit window (Big Storms)
        v, end = _t(event["start"]), _t(event["end"])
        while v <= end:
            if v.hour in hours:
                yield v
            v += dt.timedelta(hours=6)
        return
    d = dt.date.fromisoformat(event["date"])
    for k in range(DAYS_BEFORE, -1, -1):
        day = d - dt.timedelta(days=k)
        for h in hours:
            yield dt.datetime(day.year, day.month, day.day, h, tzinfo=dt.timezone.utc)


# --- era loaders: return (image, issued-or-None, sources) or None ---------------

def load_pyba(f: Fetch, event: dict):
    """Pick the newest PYBA0x per cycle from the day folders around the event.

    An event may instead list its files: "pairs": {valid: [west, east]} (paths under
    NCEI), for days whose file names carry the wrong time (checked by each chart's
    own ISSUED block)."""
    if "pairs" in event:
        def get_listed(v):
            p = event["pairs"].get(iso(v))
            if not p:
                return None
            w, e = f.img(NCEI + p[0]), f.img(NCEI + p[1])
            if not (w and e):
                return None
            w, e = cw(w), cw(e)
            w, e = w.crop((w.width - 1440, 0, w.width, 1728)), e.crop((e.width - 1440, 0, e.width, 1728))
            return stitch(w, e), None, [NCEI + p[0], NCEI + p[1]]
        return get_listed
    pairs = {0: ("PYBA02", "PYBA01"), 6: ("PYBA04", "PYBA03"), 12: ("PYBA06", "PYBA05"), 18: ("PYBA08", "PYBA07")}
    of = {c: (h, s) for h, p in pairs.items() for c, s in zip(p, "WE")}
    d = dt.date.fromisoformat(event["date"])
    found: dict[dt.datetime, dict[str, tuple[dt.datetime, str]]] = {}
    for k in range(DAYS_BEFORE + 1, -2, -1):
        day = d - dt.timedelta(days=k)
        url = f"{NCEI}{day:%Y/%m/%d}/"
        if any(url.endswith(b) for b in MISFILED):
            continue
        for n in f.ls(url):
            m = re.fullmatch(r"(PYBA0[1-8])_(\d{10})\.gif", n)
            if not m:
                continue
            h, side = of[m.group(1)]
            issued = dt.datetime.strptime(m.group(2), "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
            v = issued.replace(hour=h)
            if v > issued:
                v -= dt.timedelta(days=1)
            cur = found.setdefault(v, {}).get(side)
            if cur is None or issued > cur[0]:
                found[v][side] = (issued, url + n)

    def get(v):
        halves = found.get(v, {})
        if "W" not in halves or "E" not in halves:
            return None
        w, e = f.img(halves["W"][1]), f.img(halves["E"][1])
        if not (w and e):
            return None
        w, e = cw(w), cw(e)
        w, e = w.crop((w.width - 1440, 0, w.width, 1728)), e.crop((e.width - 1440, 0, e.width, 1728))
        return stitch(w, e), max(halves["W"][0], halves["E"][0]), [halves["W"][1], halves["E"][1]]
    return get


def load_halves(f: Fetch, event: dict):
    def get(v):
        folder = f"{HIST}archives/{v:%Y%m}/{v:%Y%m%d}/"
        names = f.ls(folder)
        pick = lambda p: sorted(n for n in names if n.startswith(f"{p}.sfc.{v:%H}."))
        w, e = pick("pacw"), pick("pace")
        if not (w and e):
            return None
        wi, ei = f.img(folder + w[-1]), f.img(folder + e[-1])
        if not (wi and ei):
            return None
        return stitch(ccw(wi), ccw(ei), (0, -1), (OFFSET_X, 1)), None, [folder + w[-1], folder + e[-1]]
    return get


def _combined(f: Fetch, v: dt.datetime, folders: list[str]):
    num = {0: "3084", 12: "3091"}[v.hour]
    for folder in folders:
        for n in f.ls(folder):
            if n.startswith(f"pacsfc.{v:%H}.{num}.1728.2691"):
                b = f.get(folder + n)
                if not b:
                    continue
                if n.endswith(".gif"):
                    return Image.open(io.BytesIO(b)).convert("L"), folder + n
                return sixbit.decode(b), folder + n
    return None, None


def load_wide(f: Fetch, event: dict):
    def get(v):
        folders = [f"{HIST}archives/{v:%Y%m}/{v:%Y%m%d}/", f"{HIST}hires/patch/{v:%Y%m%d}/"]
        im, src = _combined(f, v, folders)
        if im is None:
            return None
        # GIFs are stored rotated the other way from the raw 6-bit files.
        return (ccw(im) if src.endswith(".gif") else cw(im)), None, [src]
    return get


def load_hand(f: Fetch, event: dict):
    def get(v):
        folders = [f"{HIST}archives/{v:%Y%m}/{v:%Y%m%d}/", f"{HIST}hires/{v:%Y%m}/{v:%Y%m%d}/"]
        im, src = _combined(f, v, folders)
        return (ccw(im), None, [src]) if im is not None else None
    return get


LOADERS = {"pyba": load_pyba, "halves": load_halves, "wide": load_wide, "hand": load_hand}


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%MZ")


KEEP = ("id", "date", "winner", "era", "title", "label", "dates", "peak", "peak_time", "note", "start", "end")


def build(session: requests.Session, out: Path, prev: dict | None = None,
          events_cfg: list | None = None, folder: str = "eddie", name: str = "eddie.json") -> dict:
    """Build every event's frames, reusing frames already present in out."""
    f = Fetch(session)
    events_cfg = EVENTS if events_cfg is None else events_cfg
    prev_frames = {e["id"]: {fr["valid"]: fr for fr in e.get("frames", [])} for e in (prev or {}).get("events", [])}
    events = []
    for ev in events_cfg:
        hours = (0, 12) if ev["era"] in ("wide", "hand") else (0, 6, 12, 18)
        get = LOADERS[ev["era"]](f, ev)
        frames, missing = [], []
        for v in cycles(ev, hours):
            stamp = v.strftime("%Y%m%d_%HZ")
            fp, tp = f"{folder}/{ev['id']}/{stamp}.png", f"{folder}/{ev['id']}/thumbs/{stamp}.png"
            old = prev_frames.get(ev["id"], {}).get(iso(v))
            if old and any(b in src for src in old.get("sources", []) for b in MISFILED):
                old = None                      # drop frames built from a misfiled folder
            rev = ERA_REV.get(ev["era"], 1)
            listed = ev.get("pairs", {}).get(iso(v))
            if old and listed and [s.replace(NCEI, "") for s in old.get("sources", [])] != listed:
                old = None                      # the event's file list changed for this cycle
            if old and old.get("rev", 1) == rev and (out / fp).exists() and (out / tp).exists():
                frames.append(old)
                continue
            try:
                res = get(v)
            except (OSError, ValueError) as e:
                log(f"  {ev['id']} {iso(v)}: {e}")
                res = None
            if res is None:
                if old and (out / fp).exists() and (out / tp).exists():
                    frames.append(old)          # couldn't rebuild; keep the published frame
                else:
                    missing.append(iso(v))
                continue
            img, issued, srcs = res
            (out / fp).parent.mkdir(parents=True, exist_ok=True)
            (out / tp).parent.mkdir(parents=True, exist_ok=True)
            img.save(out / fp, optimize=True)
            t = img.copy()
            t.thumbnail((10_000, THUMB_H), Image.LANCZOS)
            t.save(out / tp, optimize=True)
            frames.append({"valid": iso(v), "cycle": f"{v:%H}Z", "file": fp, "thumb": tp,
                           "w": img.width, "h": img.height, "rev": rev,
                           "issued": iso(issued) if issued else None,
                           "sources": [s.replace(NCEI, "") for s in srcs]})
        d = dt.date.fromisoformat(ev["date"])
        start = ev.get("start") or iso(dt.datetime.combine(d - dt.timedelta(days=DAYS_BEFORE), dt.time(), dt.timezone.utc))
        events.append({**{k: ev[k] for k in KEEP if k in ev}, "frame": FRAME[ev["era"]], "start": start,
                       "frames": frames, "missing": missing})
        log(f"{folder} {ev['id']}: {len(frames)} frames, {len(missing)} missing {missing or ''}")
    manifest = {"source": "NCEI ncep-charts archive", "events": events}
    if folder == "eddie":
        manifest["days_before"] = DAYS_BEFORE
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "data" / name).write_text(json.dumps(manifest, indent=1))
    return manifest


def referenced(manifest: dict) -> list[str]:
    return [p for e in manifest.get("events", []) for fr in e["frames"] for p in (fr["file"], fr["thumb"])]


if __name__ == "__main__":
    s = requests.Session()
    s.headers["User-Agent"] = "pacific-surface-charts (github.com; personal swell forecasting)"
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    p = out / "data" / "eddie.json"
    build(s, out, json.loads(p.read_text()) if p.exists() else None)
