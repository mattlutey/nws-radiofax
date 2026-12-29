#!/usr/bin/env python3
"""Fetch NOAA Point Reyes radiofax charts, stitch West + East Pacific surface
analyses into one chart, keep a rolling archive, and write a static site.

The previous state (manifest + archived images) is pulled from the live site,
so nothing large is ever committed to git. In GitHub Actions the build folder is
also kept in the Actions cache between runs, so only missing files are downloaded.

Exit behaviour: writes `changed=true|false` to $GITHUB_OUTPUT (if set).
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from PIL import Image

NOAA = os.environ.get("NOAA_BASE", "https://tgftp.nws.noaa.gov/fax/")
UA = {"User-Agent": "pacific-surface-charts (github.com; personal swell forecasting)"}

# Measured 2026-11-27: East chart sits 1199 px right of West, 0 px down. Both 1440x1728.
OFFSET_X, OFFSET_Y = 1199, 0

# cycle hour -> (west id, east id)
ANALYSES = {0: ("PYBA02", "PYBA01"), 6: ("PYBA04", "PYBA03"),
            12: ("PYBA06", "PYBA05"), 18: ("PYBA08", "PYBA07")}

# Single (already full-coverage or region-only) charts: set -> list of (id, title, vt label, lead hrs, note)
SINGLES = {
    "surface": [
        ("PPBE00", "24 hr forecast", "VT 00Z", 24, "East Pacific only"),
        ("PPBE01", "24 hr forecast", "VT 12Z", 24, "East Pacific only"),
        ("PWBI98", "48 hr forecast", "VT 00Z", 48, ""),
        ("PWBI99", "48 hr forecast", "VT 12Z", 48, ""),
        ("PPBK98", "72 hr forecast", "VT 12Z", 72, ""),
        ("PWBM99", "96 hr forecast", "VT 12Z", 96, ""),
    ],
    "waves": [
        ("PJBA99", "Sea state analysis", "00Z", 0, ""),
        ("PJBI98", "48 hr wind / wave", "VT 00Z", 48, ""),
        ("PJBI99", "48 hr wind / wave", "VT 12Z", 48, ""),
        ("PJBI88", "48 hr period / swell dir", "VT 00Z", 48, ""),
        ("PJBI89", "48 hr period / swell dir", "VT 12Z", 48, ""),
        ("PJBK88", "72 hr wind / wave", "VT 12Z", 72, ""),
        ("PKBK88", "72 hr period / direction", "VT 12Z", 72, ""),
        ("PJBM98", "96 hr wind / wave", "VT 12Z", 96, ""),
        ("PJBM88", "96 hr period / swell dir", "VT 12Z", 96, ""),
    ],
    "upper": [
        ("PPBA50", "500 mb analysis", "00Z", 0, ""),
        ("PBBA51", "500 mb analysis", "12Z", 0, ""),
        ("PPBE50", "24 hr 500 mb", "VT 00Z", 24, ""),
        ("PPBE51", "24 hr 500 mb", "VT 12Z", 24, ""),
        ("PPBI50", "48 hr 500 mb", "VT 00Z", 48, ""),
        ("PPBI51", "48 hr 500 mb", "VT 12Z", 48, ""),
        ("PHBK50", "72 hr 500 mb", "VT 12Z", 72, ""),
        ("PPBM50", "96 hr 500 mb", "VT 12Z", 96, ""),
    ],
}

THUMB_H = 140

# NCEI's permanent archive of NWS radiofax charts, one folder per UTC day:
#   .../access/YYYY/MM/DD/PYBA01_YYYYMMDDHH.gif   (HH = hour issued)
# Used only by --backfill-from. NCEI does not archive PYBA07 (18Z East), so
# backfilled 18Z charts are West-only. NCEI posts each month a few days after it ends.
NCEI = os.environ.get("NCEI_BASE", "https://www.ncei.noaa.gov/data/ncep-charts/access/")
CYCLE_OF = {cid: (hour, side) for hour, pair in ANALYSES.items() for cid, side in zip(pair, ("W", "E"))}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def head_lm(session: requests.Session, cid: str) -> str | None:
    try:
        r = session.head(f"{NOAA}{cid}.gif", timeout=30)
        if r.ok:
            return r.headers.get("Last-Modified")
        log(f"HEAD {cid}: HTTP {r.status_code}")
    except requests.RequestException as e:
        log(f"HEAD {cid}: {e}")
    return None


def get_img(session: requests.Session, cid: str) -> Image.Image:
    r = session.get(f"{NOAA}{cid}.gif", timeout=60)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("L")


def save_png(img: Image.Image, path: Path, thumb: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    thumb.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)
    t = img.copy()
    t.thumbnail((10_000, THUMB_H), Image.LANCZOS)
    t.save(thumb, optimize=True)


def stitch(west: Image.Image, east: Image.Image) -> Image.Image:
    w = max(west.width, OFFSET_X + east.width)
    h = max(west.height, OFFSET_Y + east.height)
    canvas = Image.new("L", (w, h), 255)
    canvas.paste(west, (0, 0))
    canvas.paste(east, (OFFSET_X, OFFSET_Y))
    return canvas


def valid_time(cycle_hour: int, lm: dt.datetime) -> dt.datetime:
    """Latest cycle time <= Last-Modified (charts post ~3h after cycle)."""
    v = lm.replace(hour=cycle_hour, minute=0, second=0, microsecond=0)
    if v > lm:
        v -= dt.timedelta(days=1)
    return v


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def load_previous(session: requests.Session, site_url: str | None, out: Path) -> dict:
    empty = {"analyses": [], "singles": {}}
    if not site_url:
        p = out / "data" / "manifest.json"
        return json.loads(p.read_text()) if p.exists() else empty
    local = out / "data" / "manifest.json"          # copy kept in the Actions cache
    try:
        r = session.get(f"{site_url.rstrip('/')}/data/manifest.json", timeout=30)
        if r.status_code == 200:
            return r.json()
        problem = f"HTTP {r.status_code}"
    except (requests.RequestException, ValueError) as e:
        problem = str(e)
    # The live site didn't answer (e.g. while a new domain's DNS or HTTPS settles).
    # Never start an empty archive over a real one: use the cached copy, or stop.
    if local.exists():
        log(f"Live manifest unavailable ({problem}); using the cached copy")
        return json.loads(local.read_text())
    if problem == "HTTP 404":
        log("No previous manifest (HTTP 404); starting fresh")
        return empty
    sys.exit(f"Live manifest unavailable ({problem}) and no cached copy; not publishing.")


def restore_files(session, site_url, out: Path, paths: list[str]) -> set[str]:
    """Copy previously published images into the new build. Returns paths that failed."""
    missing = set()
    for p in paths:
        dest = out / p
        if dest.exists():
            continue
        if not site_url:
            missing.add(p)
            continue
        try:
            r = session.get(f"{site_url.rstrip('/')}/{p}", timeout=60)
            if r.status_code == 200:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(r.content)
            else:
                missing.add(p)
        except requests.RequestException:
            missing.add(p)
    return missing


def _ncei_get(session: requests.Session, url: str, tries: int = 3) -> requests.Response | None:
    for i in range(tries):
        try:
            r = session.get(url, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            log(f"NCEI {url}: {e} (try {i + 1}/{tries})")
            time.sleep(5 * (i + 1))
    return None


def backfill_ncei(session: requests.Session, out: Path, keep: dict, start: dt.date, end: dt.date) -> int:
    """Add past analyses from NCEI's archive for cycles not already in `keep`.

    A pair is stitched when both halves exist. 18Z is stitched West-only when only
    PYBA08 exists (NCEI never has PYBA07). Other incomplete cycles are skipped.
    """
    # 1. List each day's folder; for each (cycle, side) keep the latest issued file
    #    (NOAA sometimes re-sends a corrected chart).
    found: dict[dt.datetime, dict[str, tuple[dt.datetime, str]]] = {}
    day = start
    while day <= end:
        url = f"{NCEI}{day:%Y/%m/%d}/"
        r = _ncei_get(session, url)
        if r is not None:
            for name in sorted(set(re.findall(r'href="(PYBA0[1-8])_(\d{10})\.gif"', r.text))):
                cid, ts = name
                if cid not in CYCLE_OF:
                    continue
                hour, side = CYCLE_OF[cid]
                issued = dt.datetime.strptime(ts, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
                v = valid_time(hour, issued)
                cur = found.setdefault(v, {}).get(side)
                if cur is None or issued > cur[0]:
                    found[v][side] = (issued, f"{url}{cid}_{ts}.gif")
        day += dt.timedelta(days=1)

    # 2. Stitch what's missing from the archive.
    added = 0
    first = dt.datetime.combine(start, dt.time(), dt.timezone.utc)
    for v in sorted(found):
        key = iso(v)
        if key in keep or v < first:
            continue
        halves = found[v]
        if "W" not in halves or ("E" not in halves and v.hour != 18):
            log(f"Backfill {key}: only {''.join(halves)} archived; skipping")
            continue
        try:
            imgs = {}
            for side, (_, url) in halves.items():
                r = _ncei_get(session, url)
                if r is None:
                    raise OSError(f"missing {url}")
                imgs[side] = Image.open(io.BytesIO(r.content)).convert("L")
            if "E" in imgs:
                img = stitch(imgs["W"], imgs["E"])
            else:
                blank = Image.new("L", imgs["W"].size, 255)
                img = stitch(imgs["W"], blank)
        except OSError as e:
            log(f"Backfill {key}: {e}; skipping")
            continue
        stamp = v.strftime("%Y%m%d_%HZ")
        f, t = f"charts/analysis/{stamp}.png", f"charts/analysis/thumbs/{stamp}.png"
        save_png(img, out / f, out / t)
        hour = v.hour
        entry = {"valid": key, "cycle": f"{hour:02d}Z", "issued": iso(max(i for i, _ in halves.values())),
                 "file": f, "thumb": t, "sources": [c for c in ANALYSES[hour] if CYCLE_OF[c][1] in imgs],
                 "w": img.width, "h": img.height, "archive": "NCEI"}
        if "E" not in imgs:
            entry["note"] = "West only"
        keep[key] = entry
        added += 1
        if added % 50 == 0:
            log(f"Backfill: {added} charts so far")
    log(f"Backfill: added {added} analyses from NCEI ({start} to {end})")
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-url", help="Live site URL to restore previous state from")
    ap.add_argument("--out", default="_site")
    ap.add_argument("--web", default="web", help="Folder with index.html etc.")
    ap.add_argument("--keep-days", type=int, default=0, help="Archive age limit in days (0 = keep forever)")
    ap.add_argument("--max-mb", type=float, default=900, help="Size cap for the published site; oldest analyses are dropped past it")
    ap.add_argument("--force", action="store_true", help="Rebuild site even if no chart changed")
    ap.add_argument("--backfill-from", help="YYYY-MM-DD: also add past analyses from NCEI's archive from this date on")
    ap.add_argument("--eddie", action="store_true", help="Build any missing Eddie Aikau and Big Storms charts (see eddie.py, storms.py)")
    ap.add_argument("--backfill-to", help="YYYY-MM-DD: last day to backfill (default: yesterday, UTC)")
    args = ap.parse_args()

    out = Path(args.out)
    s = requests.Session()
    s.headers.update(UA)

    prev = load_previous(s, args.site_url, out)
    prev_analyses = {a["valid"]: a for a in prev.get("analyses", [])}
    prev_singles = prev.get("singles", {})
    prev_lm = prev.get("source_lm", {})

    # 1. What changed at NOAA?
    ids = [c for pair in ANALYSES.values() for c in pair] + [c[0] for v in SINGLES.values() for c in v]
    lms = {cid: head_lm(s, cid) for cid in ids}
    changed_ids = {cid for cid, lm in lms.items() if lm and lm != prev_lm.get(cid)}
    log(f"Changed at NOAA: {sorted(changed_ids) or 'none'}")

    if not changed_ids and not args.force and not args.backfill_from and not args.eddie:
        log("Nothing new.")
        _gh_output(False)
        return

    # 2. Build dir: may already hold images restored from the Actions cache.
    #    Anything still missing is fetched from the live site below.
    out.mkdir(parents=True, exist_ok=True)
    web = Path(args.web)
    if web.exists():
        shutil.copytree(web, out, dirs_exist_ok=True)

    now = dt.datetime.now(dt.timezone.utc)
    if args.keep_days > 0:
        cutoff = now - dt.timedelta(days=args.keep_days)
        keep = {v: a for v, a in prev_analyses.items()
                if dt.datetime.strptime(v, "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc) >= cutoff}
    else:
        keep = dict(prev_analyses)
    restore = [p for a in keep.values() for p in (a["file"], a["thumb"])]
    restore += [p for it in prev_singles.values() for p in (it["file"], it["thumb"])]
    missing = restore_files(s, args.site_url, out, restore)
    log(f"Archive: {len(keep)} analyses ({len(restore) - len(missing)} files present or restored)")
    if missing and len(missing) > max(10, len(restore) // 10):
        # Losing this many at once means the site was unreachable, not that files are gone.
        sys.exit(f"Could not restore {len(missing)} of {len(restore)} archive files; not publishing.")
    if missing:
        log(f"Could not restore {len(missing)} files; dropping them from manifest")
        keep = {v: a for v, a in keep.items() if a["file"] not in missing}
        prev_singles = {k: it for k, it in prev_singles.items() if it["file"] not in missing}

    # Event chart sets (Eddie Aikau -> eddie/, Big Storms -> storms/) live outside charts/,
    # so step 6 leaves them alone.
    EVENT_SETS = (("eddie", "eddie.json"), ("storms", "storms.json"))
    events_prev = {}
    for mod, fname in EVENT_SETS:
        if args.site_url:
            try:
                r = s.get(f"{args.site_url.rstrip('/')}/data/{fname}", timeout=30)
                if r.status_code == 200:
                    events_prev[mod] = r.json()
            except (requests.RequestException, ValueError):
                pass
        if mod not in events_prev and (out / "data" / fname).exists():
            events_prev[mod] = json.loads((out / "data" / fname).read_text())

    new_lm = dict(prev_lm)
    produced = 0

    # 3. Surface analyses: stitch when both halves are from the same run.
    for hour, (wid, eid) in ANALYSES.items():
        if wid not in changed_ids and eid not in changed_ids:
            continue
        lw, le = lms.get(wid), lms.get(eid)
        if not (lw and le):
            continue
        tw, te = parsedate_to_datetime(lw), parsedate_to_datetime(le)
        vw, ve = valid_time(hour, tw), valid_time(hour, te)
        if vw != ve:
            log(f"{hour:02d}Z: halves from different runs ({iso(vw)} vs {iso(ve)}); waiting")
            continue
        v = iso(ve)
        try:
            img = stitch(get_img(s, wid), get_img(s, eid))
        except (requests.RequestException, OSError) as e:
            log(f"{hour:02d}Z: download/stitch failed: {e}")
            continue
        stamp = ve.strftime("%Y%m%d_%HZ")
        f = f"charts/analysis/{stamp}.png"
        t = f"charts/analysis/thumbs/{stamp}.png"
        save_png(img, out / f, out / t)
        keep[v] = {"valid": v, "cycle": f"{hour:02d}Z", "issued": iso(max(tw, te)),
                   "file": f, "thumb": t, "sources": [wid, eid], "w": img.width, "h": img.height}
        new_lm[wid], new_lm[eid] = lw, le
        produced += 1
        log(f"Stitched {v}")

    # 4. Single charts: latest only.
    singles = dict(prev_singles)
    for group in SINGLES.values():
        for cid, *_ in group:
            if cid not in changed_ids:
                continue
            try:
                img = get_img(s, cid)
            except (requests.RequestException, OSError) as e:
                log(f"{cid}: download failed: {e}")
                continue
            f, t = f"charts/latest/{cid}.png", f"charts/latest/thumbs/{cid}.png"
            save_png(img, out / f, out / t)
            singles[cid] = {"file": f, "thumb": t, "issued": iso(parsedate_to_datetime(lms[cid])),
                            "w": img.width, "h": img.height}
            new_lm[cid] = lms[cid]
            produced += 1

    # 3b. One-off backfill of older analyses from NCEI.
    if args.backfill_from:
        start = dt.date.fromisoformat(args.backfill_from)
        end = dt.date.fromisoformat(args.backfill_to) if args.backfill_to else (now - dt.timedelta(days=1)).date()
        produced += backfill_ncei(s, out, keep, start, end)

    # 3c. Event sets: restore what's published; build missing frames when asked (--eddie builds both).
    import importlib
    for mod, fname in EVENT_SETS:
        prev = events_prev.get(mod)
        if not (prev or args.eddie):
            continue
        m = importlib.import_module(mod)
        if prev:
            gone = restore_files(s, args.site_url, out, m.referenced(prev))
            if gone:
                log(f"{mod}: {len(gone)} files could not be restored")
        if args.eddie:
            m.build(s, out, prev)
            produced += 1
        else:
            (out / "data").mkdir(parents=True, exist_ok=True)
            (out / "data" / fname).write_text(json.dumps(prev, indent=1))

    if not produced and not args.force:
        log("Nothing complete yet; not publishing.")
        _gh_output(False)
        return

    # 5. Size cap: GitHub Pages sites must stay under 1 GB. Drop the oldest analyses past --max-mb.
    analyses = sorted(keep.values(), key=lambda a: a["valid"], reverse=True)
    fsize = lambda p: (out / p).stat().st_size if (out / p).exists() else 0
    budget = args.max_mb * 1024 * 1024 - sum(fsize(p) for it in singles.values() for p in (it["file"], it["thumb"]))
    used, kept = 0, []
    for a in analyses:
        used += fsize(a["file"]) + fsize(a["thumb"])
        if used > budget and kept:
            log(f"Size cap {args.max_mb:g} MB reached; dropping {len(analyses) - len(kept)} oldest analyses")
            break
        kept.append(a)
    analyses = kept

    # 6. Remove files no longer referenced (e.g. pruned, or stale in the cache).
    referenced = {p for a in analyses for p in (a["file"], a["thumb"])}
    referenced |= {p for it in singles.values() for p in (it["file"], it["thumb"])}
    charts_dir = out / "charts"
    if charts_dir.exists():
        for f in charts_dir.rglob("*"):
            if f.is_file() and f.relative_to(out).as_posix() not in referenced:
                f.unlink()

    # 7. Manifest.
    sets = {k: [{"id": cid, "title": title, "vt": vt, "lead": lead, "note": note, **singles[cid]}
                for cid, title, vt, lead, note in v if cid in singles]
            for k, v in SINGLES.items()}
    manifest = {
        "updated": iso(now),
        "stitch": {"offset_x": OFFSET_X, "offset_y": OFFSET_Y},
        "analyses": analyses,
        "sets": sets,
        "singles": singles,
        "source_lm": new_lm,
    }
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "data" / "manifest.json").write_text(json.dumps(manifest, indent=1))
    log(f"Manifest: {len(analyses)} analyses, {len(singles)} single charts")
    _gh_output(True)


def _gh_output(changed: bool):
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as fh:
            fh.write(f"changed={'true' if changed else 'false'}\n")


if __name__ == "__main__":
    main()
