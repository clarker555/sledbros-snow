# SledBros Snow Report

One page showing snow, forecasts, avalanche ratings and cams for the SledBros sled zones, ski hills and Alberta prairie spots.

- `index.html`: the page (reads `data.json`).
- `scripts/fetch_data.py`: pulls Open-Meteo forecasts, Avalanche Canada ratings, BC snow pillows and webcam snapshots into `data.json`. Locations live in the `LOCATIONS` list at the top.
- `weather.html` + `scripts/fetch_weather.py`: the blue **Weather** tab. Town forecasts (hourly, every 3 hours, 7 days, wind chill / humidex when it matters) from Open-Meteo, Environment Canada warnings and the nearest Environment Canada station reading, plus up-top forecasts for each riding area and ski hill. Sunrise and sunset are worked out in the browser from each place's coordinates. Places live in the `PLACES` list; riding areas come from `AREAS` in `fetch_data.py`. Writes `weather.json`.
- `.github/workflows/update.yml`: runs the script every hour and publishes to GitHub Pages.

- `history/`: a snapshot every 3 hours (local 00, 03, 06 … 21 slots, written by the first hourly run in each slot), one file per month, committed by the workflow and also served at `/history/` on the site. `observed-YYYY-MM.csv` has one row per location per slot: the depth shown on the page (and its source and time), 24 h change, the latest Avalanche Canada MIN depth and the model blend's snowfall for yesterday. `forecasts-YYYY-MM.csv` has one row per location per model per slot (`blend`, RRFS, GEM Regional, GEM Global, GFS) with predicted snow in cm for today (`d0`) through 9 days out (`d9`). Blank means that model doesn't reach that far. Later these let us score each model against what fell and replay depth over seasons.

  The Weather tab adds `weather-forecasts-YYYY-MM.csv` (every 3 hours: each place's forecast high, low, % chance, rain, snow, wind and wind chill for today through 7 days out, with `lead_days`) and `weather-observed-YYYY-MM.csv` (every new hourly reading from each place's Environment Canada station). These will score how close each forecast was.

- `cloudflare/hourly-trigger.js`: optional Cloudflare Worker that starts the workflow every hour, because GitHub's own schedule often runs only every 10-14 hours on free accounts. Setup steps are at the top of the file.

Snow sensor glitches: `fetch_pillows()` holds back a BC station reading that is far off that station's past-week median unless a station within 120 km saw a similar change; the last in-line reading is shown until it comes back. The Actions log says `HOLDING` or `confirmed by` when this kicks in.

To refresh now: Actions tab, "Update snow data and publish", Run workflow.
