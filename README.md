# SledBros Snow Report

One page showing snow, forecasts, avalanche ratings and cams for the SledBros sled zones, ski hills and Alberta prairie spots.

- `index.html`: the page (reads `data.json`).
- `scripts/fetch_data.py`: pulls Open-Meteo forecasts, Avalanche Canada ratings, BC snow pillows and webcam snapshots into `data.json`. Locations live in the `LOCATIONS` list at the top.
- `.github/workflows/update.yml`: runs the script hourly 6 AM-10 PM Mountain time (every 3 hours overnight) and publishes to GitHub Pages.

To refresh now: Actions tab, "Update snow data and publish", Run workflow.
