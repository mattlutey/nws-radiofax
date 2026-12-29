# Radiofax Charts - Pt. Reyes, CA

**Live site: https://npacradiofax.com**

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

## Eddie Aikau storm sets
`scripts/eddie.py` builds every surface analysis from 4 days before each past Eddie Aikau contest through contest day, from NCEI's archive, into `eddie/<year>/` with `data/eddie.json`. Run it from Actions → Update charts → Run workflow with **eddie** ticked; only missing frames are fetched, and regular updates keep them.
- 2002–2024 frames match the live site's 2639×1728 layout. 2001 (full-Pacific chart, decoded from raw 6-bit fax by `scripts/sixbit.py`) and 1999 (hand-drawn) use their own layouts, twice daily.

## Storage
- Each combined chart plus its thumbnail is about 140 KB. At 4 a day, that's roughly 200 MB a year.
- GitHub Pages sites must stay under 1 GB. The archive is kept forever (`--keep-days 0`) until the site reaches 900 MB (`--max-mb 900`, about 4 years). After that, the oldest charts are dropped one at a time to make room.

## Custom domain
The site is served at `npacradiofax.com` (registered and DNS at Cloudflare). DNS: four apex A records to GitHub Pages (185.199.108–111.153) and `www` CNAME to `mattlutey.github.io`, all **DNS only** (grey cloud; proxying breaks GitHub's HTTPS certificate). The domain is set in repo Settings → Pages, and the old `mattlutey.github.io/nws-radiofax/` address redirects to it. If the live site can't be reached during an update, `update.py` falls back to the Actions cache rather than starting an empty archive.

## Settings (in the workflow file)
- Archive length: `--keep-days` (0 = forever) and `--max-mb`.
- Check frequency: the `cron` line.
