# SledBros Snow Report

One page showing snow, forecasts, avalanche ratings and cams for the SledBros sled zones, ski hills and Alberta prairie spots.

- `index.html`: the page (reads `data.json`).
- `scripts/fetch_data.py`: pulls Open-Meteo forecasts, Avalanche Canada ratings, BC snow pillows and webcam snapshots into `data.json`. Locations live in the `LOCATIONS` list at the top.
- `.github/workflows/update.yml`: runs the script every hour and publishes to GitHub Pages.

- `history/`: a snapshot every 3 hours (local 00, 03, 06 … 21 slots, written by the first hourly run in each slot), one file per month, committed by the workflow and also served at `/history/` on the site. `observed-YYYY-MM.csv` has one row per location per slot: the depth shown on the page (and its source and time), 24 h change, the latest Avalanche Canada MIN depth and the model blend's snowfall for yesterday. `forecasts-YYYY-MM.csv` has one row per location per model per slot (`blend`, RRFS, GEM Regional, GEM Global, GFS) with predicted snow in cm for today (`d0`) through 9 days out (`d9`). Blank means that model doesn't reach that far. Later these let us score each model against what fell and replay depth over seasons.

To refresh now: Actions tab, "Update snow data and publish", Run workflow.
