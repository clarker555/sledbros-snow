# SledBros Snow Report

One page showing snow, forecasts, avalanche ratings and cams for the SledBros sled zones, ski hills and Alberta prairie spots.

- `index.html`: the page (reads `data.json`).
- `scripts/fetch_data.py`: pulls Open-Meteo forecasts, Avalanche Canada ratings, BC snow pillows and webcam snapshots into `data.json`. Locations live in the `LOCATIONS` list at the top.
- `.github/workflows/update.yml`: runs the script every 3 hours and publishes to GitHub Pages.

- `history/`: one snapshot a day (first run after 7 AM Mountain, normally the 7:17 AM run), committed by the workflow and also served at `/history/` on the site. `observed-YYYY.csv` has one row per location: the depth shown on the page (and its source and time), 24 h change, the latest Avalanche Canada MIN depth and the model blend's snowfall for yesterday. `forecasts-YYYY.csv` has one row per location per model (`blend`, RRFS, GEM Regional, GEM Global, GFS) with predicted snow in cm for today (`d0`) through 9 days out (`d9`). Blank means that model doesn't reach that far. Later these let us score each model against what fell and replay depth over seasons.

To refresh now: Actions tab, "Update snow data and publish", Run workflow.
