# Pacific Surface Charts

**Live site: https://mattlutey.github.io/nws-radiofax/**

NOAA Pacific surface analyses from the [NWS Point Reyes radiofax page](https://www.weather.gov/marine/ptreyes), with the West (Part 2) and East (Part 1) charts combined into one full-Pacific chart. It updates automatically and keeps a 14-day archive.

## How it works
- `.github/workflows/update.yml` runs every 20 minutes. It checks NOAA's timestamps and, only when a chart has changed, downloads, stitches and republishes the site to GitHub Pages.
- `scripts/update.py` places the East chart 1199 px right of the West chart, with no vertical shift. Both are 1440×1728, so the combined chart is 2639×1728. A pair is stitched only once both halves are from the same run.
- `web/index.html` is the viewer. It has Surface, Archive (with a time slider and loop), Waves and 500 mb tabs, plus zoom/pan, Night mode and PNG download.
- Images aren't committed to git. Each run pulls the previous archive from the live site, so the repo stays small.

## One-time setup
1. The repo must be **public** (GitHub Pages is free for public repos).
2. Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. Go to **Actions → Update charts → Run workflow** to run it the first time.

## Settings
- Archive length: `--keep-days` in the workflow (default 14).
- Check frequency: the `cron` line in the workflow.
