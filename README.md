# Radiofax Charts - Pt. Reyes, CA

**Live site: https://mattlutey.github.io/nws-radiofax/**

NOAA Pacific surface analyses from the [NWS Point Reyes radiofax page](https://www.weather.gov/marine/ptreyes), with the West (Part 2) and East (Part 1) charts combined into one full-Pacific chart. It updates automatically and keeps every combined chart in an archive.

## How it works
- `.github/workflows/update.yml` runs every 2 hours, at 5 past odd UTC hours. That's just after NOAA's usual posting times (around :35–:55 past 02, 08, 14 and 20 UTC). It checks NOAA's timestamps and, only when a chart has changed, downloads, stitches and republishes the site to GitHub Pages. If GitHub's publish step fails, it waits a minute and retries once.
- `scripts/update.py` places the East chart 1199 px right of the West chart, with no vertical shift. Both are 1440×1728, so the combined chart is 2639×1728. A pair is stitched only once both halves are from the same run.
- `web/index.html` is the viewer. It has Surface, Archive (with a period picker, time slider and loop), Waves and 500 mb tabs, plus zoom/pan, Night mode and PNG download.
- Images aren't committed to git. The archive lives on the published site and is kept between runs in the Actions cache, so each run downloads only what's missing.

## Backfilling older charts
NOAA only serves the latest charts, but NCEI keeps a permanent archive (`ncei.noaa.gov/data/ncep-charts/access/YYYY/MM/DD/`). To add past analyses, open Actions → Update charts → Run workflow and enter a start date in **backfill_from** (e.g. `2026-06-21`). Cycles already in the archive are left alone, and NCEI posts each month a few days after it ends.
- NCEI never archives PYBA07 (18Z East), so backfilled 18Z charts show only the West half and are labelled "West only".
- Cycles where NCEI is missing the West half (or the East half for 00/06/12Z) are skipped.

## Storage
- Each combined chart plus its thumbnail is about 140 KB. At 4 a day, that's roughly 200 MB a year.
- GitHub Pages sites must stay under 1 GB. The archive is kept forever (`--keep-days 0`) until the site reaches 900 MB (`--max-mb 900`, about 4 years). After that, the oldest charts are dropped one at a time to make room.

## Settings (in the workflow file)
- Archive length: `--keep-days` (0 = forever) and `--max-mb`.
- Check frequency: the `cron` line.
