#!/usr/bin/env python3
"""Fetch snow, forecast, avalanche and webcam data for the SledBros page.

Writes site/data.json. Every source is optional: if one fails, the page
still renders with whatever else came back, and the failure is logged.
Run: python scripts/fetch_data.py [output_path]
"""
import csv
import functools
import os
import io
import json
import re
import sys
import urllib.request
from html import unescape
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UA = {"User-Agent": "sledbros-snow-page/1.0 (+github pages)"}
TZ = "America/Edmonton"

# kind: sled | ski | prairie
# elev: metres, the height we want the forecast for (riding / upper mountain)
# pillows: name fragments of BC snow-pillow stations to show measured depth
LOCATIONS = [
    # --- Mountain sledding (main focus) ---
    {"id": "valemount", "name": "Valemount", "kind": "sled", "lat": 52.62, "lon": -119.10, "elev": 1800,
     "hwy_lat": 52.83, "hwy_lon": -119.27,
     "pillow_avg": ["Azure River", "Mount Cook"], "pillows": ["Yellowhead"],
     "cams": [{"name": "Clemina Creek Cabin", "type": "varda", "slug": "clemina-creek"},
              {"name": "Allan Creek Cabin", "type": "varda", "slug": "allan-creek"},
              {"name": "Westridge (Valemount)", "type": "fixed", "url": "https://www.cclnetworks.ca/mms-westridge-cam.jpg"}],
     "links": [["VARDA (club)", "https://ridevalemount.com/"], ["Cams", "https://ridevalemount.com/webcam/"]]},
    {"id": "blueriver", "name": "Blue River", "kind": "sled", "lat": 52.10, "lon": -119.25, "elev": 1800,
     "pillows": ["Mount Cook"],
     "cams": [],
     "links": [["Sled Blue River (club)", "https://sledblueriver.com/"], ["Grooming", "https://sledblueriver.com/grooming-snow-conditions/"]]},
    {"id": "mcbride", "name": "McBride", "kind": "sled", "lat": 53.27, "lon": -120.05, "elev": 1800,
     "hwy_lat": 53.30, "hwy_lon": -120.17,
     "avwx": ["Renshaw", "Tommy Creek"], "pillows": ["McBride"],
     "cams": [],
     "links": [["Sled McBride (club)", "https://sledmcbride.ca/"]]},
    {"id": "golden", "name": "Golden", "kind": "sled", "lat": 51.30, "lon": -117.20, "elev": 1900,
     "resort_hs": "khmr", "pillows": [],
     "cams": [{"name": "Mt Abbott (Rogers Pass)", "type": "fixed", "url": "https://www.pc.gc.ca/images/remotecamera/sarnif/Abbott/landscape.jpg"},
              {"name": "Rogers Pass highway", "type": "fixed", "url": "https://www.drivebc.ca/images/101.jpg"}],
     "links": [["Sled Golden (club)", "https://sledgolden.com/"]]},
    {"id": "revelstoke", "name": "Revelstoke", "kind": "sled", "lat": 51.08, "lon": -118.10, "elev": 1700,
     "resort_hs": "rmr", "pillows": ["Mount Revelstoke"],
     "cams": [{"name": "Boulder Cabin", "type": "fixed", "url": "https://sledrevelstoke.com/cameras/revycam/CurrentImage.jpg"},
              {"name": "Frisby", "type": "fixed", "url": "https://sledrevelstoke.com/cameras/gcfrisbycam/CurrentImage.jpg"},
              {"name": "Yeti Cam", "type": "fixed", "url": "https://sledrevelstoke.com/cameras/yeticam/CurrentImage.jpg"},
              {"name": "Mt Fidelity snow stake", "type": "fixed", "url": "https://www.pc.gc.ca/images/remotecamera/sarnif/fidelity/snowstake.jpg"}],
     "links": [["Sled Revelstoke (club)", "https://sledrevelstoke.com/"], ["Snowcams", "https://sledrevelstoke.com/snowcams/"]]},
    {"id": "sicamous", "name": "Sicamous", "kind": "sled", "lat": 50.92, "lon": -118.85, "elev": 1700,
     "pillows": ["Enderby"],
     "cams": [{"name": "Queest Cabin", "type": "wp_page", "url": "https://sledsicamous.com/queest-web-cam/"},
              {"name": "Owlhead Cabin", "type": "wp_page", "url": "https://sledsicamous.com/owlhead-cam/"}],
     "links": [["Sled Sicamous (club)", "https://sledsicamous.com/"], ["Cameras", "https://sledsicamous.com/cameras/"]]},
    {"id": "whistler-sled", "name": "Whistler / Pemberton", "kind": "sled", "lat": 50.10, "lon": -123.15, "elev": 1600,
     "pillows": ["Tenquille", "Callaghan"],
     "cams": [],
     "links": [["Whistler sled areas", "https://www.whistler.com/activities/snowmobiling/"]]},

    # --- US sled areas (for fun) ---
    {"id": "cookecity", "name": "Cooke City, MT", "kind": "ussled", "lat": 45.03, "lon": -109.95, "elev": 2700,
     "snotel": {"triplet": "480:MT:SNTL", "name": "Fisher Creek", "elev": 2774},
     "avy": {"center": "GNFAC", "zone": "Cooke City"},
     "cams": [],
     "links": [["Gallatin avalanche center", "https://www.mtavalanche.com/"], ["Cooke City info", "https://www.cookecitychamber.org/"]]},
    {"id": "logan", "name": "Logan / Tony Grove, UT", "kind": "ussled", "lat": 41.89, "lon": -111.64, "elev": 2500,
     "snotel": {"triplet": "823:UT:SNTL", "name": "Tony Grove Lake", "elev": 2560},
     "avy": {"center": "UAC", "zone": "Logan"},
     "cams": [],
     "links": [["Utah avalanche center", "https://utahavalanchecenter.org/forecast/logan"]]},

    # --- Ski resorts ---
    {"id": "marmot", "name": "Marmot Basin", "kind": "ski", "lat": 52.80, "lon": -118.12, "elev": 2100,
     "resort_hs": "marmot",
     "links": [["Snow report", "https://www.skimarmot.com/mountain/weather-conditions/"]]},
    {"id": "sunshine", "name": "Sunshine Village", "kind": "ski", "lat": 51.08, "lon": -115.78, "elev": 2200,
     "resort_hs": "sunshine",
     "links": [["Snow report", "https://www.skibanff.com/conditions/"]]},
    {"id": "lakelouise", "name": "Lake Louise", "kind": "ski", "lat": 51.44, "lon": -116.16, "elev": 2100,
     "resort_hs": "louise",
     "links": [["Snow report", "https://www.skilouise.com/snow-conditions/"]]},
    {"id": "revelstoke-ski", "name": "Revelstoke Mountain", "kind": "ski", "lat": 50.96, "lon": -118.16, "elev": 2000,
     "resort_hs": "rmr", "pillows": ["Revelstoke"],
     "cams": [{"name": "Revelstoke: Stoke Chair", "type": "fixed", "url": "https://www.revelstokemountainresort.com/uploads/stoke/stoke.jpg"},
              {"name": "Revelstoke: Ripper", "type": "fixed", "url": "https://www.revelstokemountainresort.com/uploads/ripper/ripper.jpg"}],
     "links": [["Snow report", "https://www.revelstokemountainresort.com/mountain/conditions/snow-report/"]]},
    {"id": "kickinghorse", "name": "Kicking Horse", "kind": "ski", "lat": 51.30, "lon": -117.05, "elev": 2000,
     "resort_hs": "khmr",
     "links": [["Snow report", "https://kickinghorseresort.com/conditions/snow-report/"]]},
    {"id": "sunpeaks", "name": "Sun Peaks", "kind": "ski", "lat": 50.88, "lon": -119.89, "elev": 1900,
     "resort_hs": "sunpeaks",
     "links": [["Snow report", "https://www.sunpeaksresort.com/ski-ride/weather-conditions-cams/weather-snow-report"]]},
    {"id": "whistler-ski", "name": "Whistler Blackcomb", "kind": "ski", "lat": 50.06, "lon": -122.95, "elev": 1850,
     "resort_hs": "whistler",
     "links": [["Snow report", "https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/snow-and-weather-report.aspx"]]},

    # --- Alberta prairie (low priority) ---
    {"id": "swanhills", "name": "Swan Hills", "kind": "prairie", "lat": 54.71, "lon": -115.40},
    {"id": "whitecourt", "name": "Whitecourt", "kind": "prairie", "lat": 54.14, "lon": -115.68},
    {"id": "edson", "name": "Edson", "kind": "prairie", "lat": 53.58, "lon": -116.44},
]

# Riding areas inside each sled zone. Coordinates are approximate (alpine near
# the cabin / main bowl); only Allan Creek and Clemina come from published GPS.
# "approx": True marks spots placed from descriptions, not a published point.
AREAS = {
    # VARDA (ridevalemount.com). Allan Creek & Clemina from published cabin GPS.
    "valemount": [
        {"name": "Clemina Creek", "lat": 52.538, "lon": -118.947, "elev": 2000},
        {"name": "Allan Creek", "lat": 52.577, "lon": -119.161, "elev": 2000},
        {"name": "Keyhole", "lat": 52.56, "lon": -118.99, "elev": 2000, "approx": True},
        {"name": "Chappell Creek", "lat": 52.36, "lon": -119.17, "elev": 2100, "approx": True},
        {"name": "Westridge", "lat": 52.84, "lon": -119.33, "elev": 1200, "approx": True},
    ],
    # Blue River (sledblueriver.com). No GPS published; placed from staging
    # descriptions (Red Sands ~2 km N, Finn Creek ~22 km S of town).
    "blueriver": [
        {"name": "White River", "lat": 52.12, "lon": -119.35, "elev": 1830, "approx": True},
        {"name": "Coulees", "lat": 52.05, "lon": -119.45, "elev": 1900, "approx": True},
        {"name": "Red Sands", "lat": 52.15, "lon": -119.20, "elev": 1900, "approx": True},
        {"name": "Finger Bowls", "lat": 52.17, "lon": -119.17, "elev": 2100, "approx": True},
        {"name": "Paradise", "lat": 52.20, "lon": -119.20, "elev": 2100, "approx": True},
        {"name": "Holy Grail", "lat": 52.22, "lon": -119.10, "elev": 2200, "approx": True},
        {"name": "Salmon Lakes", "lat": 51.92, "lon": -119.15, "elev": 2100, "approx": True},
        {"name": "Foam Creek", "lat": 51.90, "lon": -119.30, "elev": 1900, "approx": True},
        {"name": "Groundhog East", "lat": 51.88, "lon": -119.20, "elev": 2000, "approx": True},
        {"name": "Groundhog West", "lat": 51.88, "lon": -119.38, "elev": 1900, "approx": True},
    ],
    # McBride Big Country Snowmobile Assoc. (sledmcbride.ca), cabin GPS from club pages.
    "mcbride": [
        {"name": "Renshaw", "lat": 53.4717, "lon": -119.9706, "elev": 2000},
        {"name": "Lucille Mountain", "lat": 53.2553, "lon": -120.2531, "elev": 1900},
        {"name": "Bell Mountain", "lat": 53.289, "lon": -120.336, "elev": 1800, "approx": True},
        {"name": "Tommy Creek", "lat": 53.3917, "lon": -119.8417, "elev": 1900},
    ],
    # Sled Golden (sledgolden.com)
    "golden": [
        {"name": "Quartz Creek", "lat": 51.33, "lon": -117.38, "elev": 2100, "approx": True},
        {"name": "East Quartz", "lat": 51.36, "lon": -117.30, "elev": 2100, "approx": True},
        {"name": "Gorman Lake", "lat": 51.33, "lon": -117.10, "elev": 2100, "approx": True},
        {"name": "Silent Pass", "lat": 50.98, "lon": -116.75, "elev": 2100, "approx": True},
        {"name": "Old Man", "lat": 51.20, "lon": -117.05, "elev": 2000, "approx": True},
        {"name": "Westbench Trail", "lat": 51.32, "lon": -117.15, "elev": 1300, "approx": True},
    ],
    # Revelstoke Snowmobile Club (sledrevelstoke.com) manages Boulder and Frisby.
    "revelstoke": [
        {"name": "Boulder", "lat": 51.03, "lon": -118.05, "elev": 1900, "approx": True},
        {"name": "Frisby", "lat": 51.12, "lon": -118.27, "elev": 1900, "approx": True},
    ],
    # Eagle Valley Snowmobile Club (sledsicamous.com)
    "sicamous": [
        {"name": "Queest", "lat": 51.02, "lon": -118.80, "elev": 1900, "approx": True},
        {"name": "Eagle Pass", "lat": 50.97, "lon": -118.55, "elev": 2000, "approx": True},
        {"name": "Blue Lake", "lat": 50.88, "lon": -118.74, "elev": 1800, "approx": True},
        {"name": "Owlhead", "lat": 50.90, "lon": -118.68, "elev": 1900, "approx": True},
    ],
    "whistler-sled": [
        {"name": "Brandywine", "lat": 50.06, "lon": -123.15, "elev": 1700, "approx": True},
        {"name": "Rutherford / Icecap", "lat": 50.38, "lon": -123.00, "elev": 1900, "approx": True},
        {"name": "Hurley", "lat": 50.65, "lon": -122.95, "elev": 1600, "approx": True},
        {"name": "Miller / Meadows", "lat": 50.48, "lon": -123.10, "elev": 1600, "approx": True},
    ],
}

# Club grooming pages: we show their last-updated date and a short snippet.
GROOMING_PAGES = {
    "valemount": "https://ridevalemount.com/snowmobiling/grooming-updates/",
    "mcbride": "https://sledmcbride.ca/snow-trail-grooming/",
    "golden": "https://sledgolden.com/conditions-reports/",
    "revelstoke": "https://sledrevelstoke.com/grooming-reports/",
    "sicamous": "https://sledsicamous.com/grooming-report/",
}

BIG_DAY_CM = 10  # a forecast day at or above this is a "big dump"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_json(url):
    return json.loads(get(url))


# ---------------------------------------------------------------- forecast
# Forecast blend (suggested by a local guide): for the first ~3.5 days average
# NOAA RRFS North America (13 km), Canadian GEM Regional (10 km) and NOAA GFS;
# after RRFS and GEM Regional run out, average GFS and GEM Global.
MODELS = ["ncep_rrfs_north_america", "gem_regional", "gem_global", "gfs_seamless"]
MODELS_LABEL = ("RRFS 13 km + GEM Regional + GFS for the first 3.5 days, "
                "then GFS + GEM Global (Open-Meteo)")
HOURLY = ["snowfall", "temperature_2m", "wind_speed_10m", "weather_code", "freezing_level_height"]


def _blend(h, var, i):
    """Average of the available models at hour i (GEM Global only fills in when GEM Regional has no value)."""
    def v(m):
        a = h.get(f"{var}_{m}")
        return a[i] if a and i < len(a) else None
    gem = v("gem_regional")
    if gem is None:
        gem = v("gem_global")
    vals = [x for x in (v("ncep_rrfs_north_america"), gem, v("gfs_seamless")) if x is not None]
    if not vals:
        return None
    if var == "weather_code":  # codes are categories: take the most significant, don't average
        return max(vals)
    return sum(vals) / len(vals)


def fetch_forecasts(locs):
    """Open-Meteo multi-model blend for all locations; falls back to Open-Meteo best match."""
    try:
        return fetch_forecasts_blend(locs)
    except Exception as e:  # noqa: BLE001
        log("model blend failed, using best match:", e)
        return fetch_forecasts_best(locs)


def fetch_forecasts_blend(locs):
    lat = ",".join(str(l["lat"]) for l in locs)
    lon = ",".join(str(l["lon"]) for l in locs)
    elev = ",".join(str(l.get("elev", "nan")) for l in locs)
    url = ("https://api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}&elevation={elev}"
           f"&hourly={','.join(HOURLY)}&models={','.join(MODELS)}"
           f"&past_days=3&forecast_days=10&timezone={TZ}")
    data = get(url, timeout=90)
    data = json.loads(data)
    if isinstance(data, dict):
        data = [data]
    out = {}
    used = set()
    for loc, d in zip(locs, data):
        h = d["hourly"]
        for m in MODELS:
            if any(x is not None for x in h.get(f"snowfall_{m}", [])):
                used.add(m)
        per = {}
        pm = {}  # per-model daily snowfall: {model: {date: [sum, hours]}}
        for i, t in enumerate(h["time"]):
            k = t[:10]
            for m in MODELS:
                a = h.get(f"snowfall_{m}")
                if a and i < len(a) and a[i] is not None:
                    c = pm.setdefault(m, {}).setdefault(k, [0.0, 0])
                    c[0] += a[i]
                    c[1] += 1
            row = per.setdefault(k, {"snow": 0.0, "n": 0, "t": [], "w": [], "c": [], "f": []})
            sn = _blend(h, "snowfall", i)
            if sn is not None:
                row["snow"] += sn
                row["n"] += 1
            for var, key in (("temperature_2m", "t"), ("wind_speed_10m", "w"),
                             ("weather_code", "c"), ("freezing_level_height", "f")):
                x = _blend(h, var, i)
                if x is not None:
                    row[key].append(x)
        days = []
        for k in sorted(per):
            r = per[k]
            if not r["n"] and not r["t"]:
                continue
            days.append({
                "date": k,
                "snow": round(r["snow"], 1),
                "tmax": round(max(r["t"]), 1) if r["t"] else None,
                "tmin": round(min(r["t"]), 1) if r["t"] else None,
                "wind": round(max(r["w"])) if r["w"] else None,
                "code": int(round(max(r["c"]))) if r["c"] else None,
                "fzl": round(max(r["f"])) if r["f"] else None,
            })
        out[loc["id"]] = summarize(days)
        # only whole days (>= 20 of 24 hours) count, so a model's last partial day isn't logged as low
        MODEL_DAYS[loc["id"]] = {m: {k: round(v[0], 1) for k, v in dd.items() if v[1] >= 20}
                                 for m, dd in pm.items()}
        MODEL_DAYS[loc["id"]]["blend"] = {d["date"]: d["snow"] for d in days}
    log(f"forecast blend: models with data = {sorted(used)}")
    if not used:
        raise RuntimeError("no model returned snowfall")
    FORECAST_INFO["models"] = MODELS_LABEL
    FORECAST_INFO["used"] = sorted(set(FORECAST_INFO.get("used", [])) | used)
    return out


FORECAST_INFO = {}
MODEL_DAYS = {}  # {loc_id: {model or "blend": {date: snow_cm}}}, filled by fetch_forecasts_blend


def fetch_forecasts_best(locs):
    """One Open-Meteo call for all locations. 3 past days + 10 forecast days."""
    FORECAST_INFO.setdefault("models", "Open-Meteo best match")
    lat = ",".join(str(l["lat"]) for l in locs)
    lon = ",".join(str(l["lon"]) for l in locs)
    elev = ",".join(str(l.get("elev", "nan")) for l in locs)
    url = ("https://api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}&elevation={elev}"
           "&daily=snowfall_sum,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,weather_code"
           "&hourly=freezing_level_height"
           f"&past_days=3&forecast_days=10&timezone={TZ}")
    data = get_json(url)
    if isinstance(data, dict):
        data = [data]
    out = {}
    for loc, d in zip(locs, data):
        daily = d["daily"]
        days = []
        for i, day in enumerate(daily["time"]):
            days.append({
                "date": day,
                "snow": round(daily["snowfall_sum"][i] or 0, 1),
                "tmax": daily["temperature_2m_max"][i],
                "tmin": daily["temperature_2m_min"][i],
                "wind": daily["wind_speed_10m_max"][i],
                "code": daily["weather_code"][i],
            })
        # freezing level: daily max of hourly values
        fl = {}
        h = d.get("hourly", {})
        for t, v in zip(h.get("time", []), h.get("freezing_level_height", [])):
            if v is not None:
                k = t[:10]
                fl[k] = max(fl.get(k, 0), v)
        for day in days:
            day["fzl"] = round(fl[day["date"]]) if day["date"] in fl else None
        out[loc["id"]] = summarize(days)
    return out


def fetch_model_depth(locs):
    """Open-Meteo modelled snow depth (cm) for places with no snow-pillow station.
    Separate call so a failure here never takes out the main forecast."""
    lat = ",".join(str(l["lat"]) for l in locs)
    lon = ",".join(str(l["lon"]) for l in locs)
    url = ("https://api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}&hourly=snow_depth"
           f"&past_days=8&forecast_days=1&timezone={TZ}")
    data = get_json(url)
    if isinstance(data, dict):
        data = [data]
    now = datetime.now(ZoneInfo(TZ)).strftime("%Y-%m-%dT%H:%M")
    out = {}
    for loc, d in zip(locs, data):
        h = d.get("hourly", {})
        vals = [(t, v) for t, v in zip(h.get("time", []), h.get("snow_depth", [])) if v is not None and t <= now]
        if not vals:
            continue
        t, v = vals[-1]
        by_t = dict(vals)

        def ago(hrs):
            k = (datetime.strptime(t, "%Y-%m-%dT%H:%M") - timedelta(hours=hrs)).strftime("%Y-%m-%dT%H:%M")
            return round((v - by_t[k]) * 100) if k in by_t else None

        out[loc["id"]] = {"station": "Model estimate", "model": True, "depth": round(v * 100),
                          "time": t, "chg24": ago(24), "chg7d": ago(168)}
    return out


def summarize(days):
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    past = [d for d in days if d["date"] < today]
    future = [d for d in days if d["date"] >= today]
    s = {
        "past72": round(sum(d["snow"] for d in past[-3:]), 1),
        "past24": round(past[-1]["snow"], 1) if past else 0,
        "next3": round(sum(d["snow"] for d in future[:3]), 1),
        "next7": round(sum(d["snow"] for d in future[:7]), 1),
        "days": days,
    }
    big = next((d for d in future if d["snow"] >= BIG_DAY_CM), None)
    s["nextBig"] = {"date": big["date"], "snow": big["snow"]} if big else None
    return s


# ---------------------------------------------------------------- highway cams
_HWY = None
HWY_CSV = ("https://catalogue.data.gov.bc.ca/dataset/6b39a910-6c77-476f-ac96-7b4f18849b1c/"
           "resource/a9d52d85-8402-4ce7-b2ac-a2779837c48a/download/webcams.csv")


def load_hwy_cams():
    """BC HighwayCams open data CSV -> list of {name, lat, lon, img}. Column names vary, so match loosely."""
    global _HWY
    if _HWY is not None:
        return _HWY
    raw = get(HWY_CSV, timeout=60).decode("utf-8-sig", "replace")
    rows = list(csv.DictReader(io.StringIO(raw)))
    hdr = list(rows[0].keys()) if rows else []
    log("hwy cam columns:", hdr)

    def col(*keys, avoid=()):
        for h in hdr:
            hl = h.lower()
            if any(k in hl for k in keys) and not any(a in hl for a in avoid):
                return h
        return None
    c_lat, c_lon = col("lat"), col("lon", "lng")
    c_name, c_cap = col("name", avoid=("file",)), col("caption", "description")
    c_img = col("image", "url", avoid=("thumb",))
    c_id = col("id")
    out = []
    for r in rows:
        try:
            lat, lon = float(r[c_lat]), float(r[c_lon])
        except (TypeError, ValueError, KeyError):
            continue
        img = (r.get(c_img) or "").strip() if c_img else ""
        if not img.startswith("http") and c_id and r.get(c_id):
            img = f"https://images.drivebc.ca/bchighwaycam/pub/cameras/{r[c_id].strip()}.jpg"
        if not img.startswith("http"):
            continue
        name = (r.get(c_name) or "").strip() if c_name else ""
        cap = (r.get(c_cap) or "").strip() if c_cap else ""
        out.append({"name": name or cap or "Highway cam", "caption": cap, "lat": lat, "lon": lon, "img": img})
    log(f"hwy cams loaded: {len(out)}; sample: {out[:1]}")
    _HWY = out
    return out


def nearest_hwy_cams(lat, lon, n=2, max_km=60):
    import math
    def km(a, b, c, d):
        p = math.pi / 180
        x = (d - b) * p * math.cos((a + c) / 2 * p); y = (c - a) * p
        return 6371 * math.hypot(x, y)
    cams = sorted(load_hwy_cams(), key=lambda c: km(lat, lon, c["lat"], c["lon"]))
    picked, seen = [], set()
    for c in cams:
        d = km(lat, lon, c["lat"], c["lon"])
        if d > max_km or len(picked) >= n:
            break
        base = c["name"].split(" - ")[0].split()[0].lower()
        if base in seen:
            continue
        seen.add(base)
        picked.append({"name": f"Hwy: {c['name']}"[:48], "img": c["img"], "time": None, "hwy": True, "km": round(d)})
    return picked


# ---------------------------------------------------------------- Alberta 511 cams
_AB = None


def load_ab_cams():
    """511 Alberta camera list (no key). Handles v2 (Views list) and flat shapes."""
    global _AB
    if _AB is not None:
        return _AB
    d = None
    key = os.environ.get("AB511_KEY", "").strip()
    if not key:
        log("ab511: no AB511_KEY secret set; skipping Alberta cams")
        _AB = []
        return _AB
    try:
        d = get_json(f"https://511.alberta.ca/api/v2/get/cameras?key={key}&format=json")
        log("ab511 ok:", len(d))
    except Exception as e:  # noqa: BLE001
        log("ab511 failed:", e)
    out = []
    for c in d or []:
        try:
            lat, lon = float(c.get("Latitude")), float(c.get("Longitude"))
        except (TypeError, ValueError):
            continue
        views = c.get("Views") or [{"Url": c.get("Url"), "Description": c.get("Name")}]
        for v in views:
            u = v.get("Url") or ""
            if u.startswith("http") and (v.get("Status") in (None, "Enabled")):
                nm = c.get("Location") or c.get("Name") or "Highway cam"
                nm = " ".join(w for w in nm.split() if "_" not in w).title() if "_" in nm else nm
                road = c.get("Roadway") or ""
                if road and not nm.lower().startswith(road.lower()):
                    nm = f"{road}: {nm}"
                out.append({"name": nm, "lat": lat, "lon": lon, "img": u})
                break
    if out:
        try:
            req = urllib.request.Request(out[0]["img"], headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                log("ab511 image check:", r.status, r.headers.get("Content-Type"))
        except Exception as e:  # noqa: BLE001
            log("ab511 image check failed:", e)
    _AB = out
    return out


def nearest_ab_cams(lat, lon, n=2, max_km=40):
    import math
    def km(a, b, c, e):
        p = math.pi / 180
        return 6371 * math.hypot((e - b) * p * math.cos((a + c) / 2 * p), (c - a) * p)
    res = []
    for c in sorted(load_ab_cams(), key=lambda c: km(lat, lon, c["lat"], c["lon"])):
        if km(lat, lon, c["lat"], c["lon"]) > max_km or len(res) >= n:
            break
        res.append({"name": f"Hwy: {c['name']}"[:48], "img": c["img"], "time": None, "hwy": True})
    return res


# ---------------------------------------------------------------- grooming
def fetch_grooming_page(url):
    html = get(url).decode("utf-8", "replace")
    m = re.search(r'(?:article:modified_time|dateModified)"?\s*(?:content=|:)\s*"([0-9T:+-]{10,25})', html)
    updated = m.group(1)[:10] if m else None
    body = re.sub(r"(?is)<(script|style|header|nav|footer)[^>]*>.*?</\1>", " ", html)
    m2 = re.search(r"(?is)<(?:main|article)[^>]*>(.*?)</(?:main|article)>", body)
    text = re.sub(r"<[^>]+>", " ", m2.group(1) if m2 else body)
    text = re.sub(r"\s+", " ", text).strip()
    out = {"url": url, "updated": updated, "snippet": text[:400], "areas": {}}
    # Structured tables (e.g. Sled Sicamous): Riding Area | Last groomed | ...
    for row in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", html):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                 for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", row)]
        if len(cells) >= 2 and cells[0] and not re.match(r"(?i)riding area|area$", cells[0]):
            info = " ".join(c for c in cells[4:5] if c)
            out["areas"][cells[0]] = {"last": cells[1], "info": info[:120]}
    return out


# ---------------------------------------------------------------- avalanche
def fetch_avalanche(loc):
    url = f"https://api.avalanche.ca/forecasts/en/products/point?lat={loc['lat']}&long={loc['lon']}"
    d = get_json(url)
    rep = (d or {}).get("report") or {}
    ratings = rep.get("dangerRatings") or []
    if not ratings:
        return None
    first = ratings[0].get("ratings", {})

    def band(k):
        r = (first.get(k) or {}).get("rating") or {}
        return {"value": r.get("value"), "display": r.get("display")}

    return {
        "region": rep.get("title") or ((d.get("area") or {}).get("name")),
        "issued": rep.get("dateIssued"),
        "alp": band("alp"), "tln": band("tln"), "btl": band("btl"),
        "highlights": re.sub(r"<[^>]+>", "", rep.get("highlights") or "").strip()[:300],
        "url": d.get("url") or "https://avalanche.ca/map",
    }


# ---------------------------------------------------------------- Avalanche Canada weather stations
# Avalanche Canada's station network (its own remote stations plus Parks Canada and
# MoTI avalanche program stations). Marshall pointed us at the AvCan Renshaw station.
AVWX = "https://weather.prod.avalanche.ca"


def _avwx_stations():
    d = get_json(f"{AVWX}/stations")
    items = d if isinstance(d, list) else (d.get("stations") or d.get("items") or d.get("data") or [])
    out = []
    for st in items:
        if not isinstance(st, dict):
            continue
        lat = st.get("latitude") or st.get("lat")
        lon = st.get("longitude") or st.get("lon") or st.get("lng")
        if lat is None or lon is None:
            ll = _latlon(st)
            if not ll:
                continue
            lat, lon = ll
        out.append({"id": st.get("id") or st.get("stationId") or st.get("station"),
                    "name": st.get("name") or st.get("stationName") or "",
                    "lat": float(lat), "lon": float(lon),
                    "elev": _num(st.get("elevation") or st.get("elev")), "raw_keys": sorted(st.keys())})
    return out


def _avwx_hs(sid):
    raw = get(f"{AVWX}/stations/{sid}/measurements")
    d = json.loads(raw)
    rows = d if isinstance(d, list) else (d.get("measurements") or d.get("data") or [])
    if not rows:
        log(f"  avwx {sid} raw: {raw[:400]!r}")
    rows = [r for r in rows if isinstance(r, dict)]
    key_t = next((k for k in ("measurementDateTime", "dateTime", "datetime", "time") if rows and k in rows[0]), None)
    key_h = next((k for k in ("snowHeight", "snow_height", "snowDepth", "hs", "HS") if rows and k in rows[0]), None)
    if not rows or not key_t or not key_h:
        log(f"  avwx {sid}: no snow height (keys {sorted(rows[0].keys()) if rows else []})")
        return None
    pts = []
    for r in rows:
        try:
            t = datetime.fromisoformat(str(r[key_t]).replace("Z", "+00:00"))
            h = float(r[key_h])
        except (TypeError, ValueError):
            continue
        if -5 <= h <= 800:
            pts.append((t, max(0.0, h)))
    if not pts:
        return None
    pts.sort()
    t, h = pts[-1]
    if t.tzinfo and (datetime.now(timezone.utc) - t) > timedelta(days=3):
        log(f"  avwx {sid}: newest snow height is old ({t})")
        return None

    def ago(hrs):
        older = [p for p in pts if p[0] <= t - timedelta(hours=hrs)]
        return round(h - older[-1][1]) if older else None

    return {"depth": round(h), "time": t.strftime("%Y-%m-%d %H:%M"), "chg24": ago(24), "chg7d": ago(168)}


def fetch_avwx_depths(zones):
    """{zone id: station reading} for zones that list avwx station names; logs stations near each sled zone."""
    import math
    stns = _avwx_stations()
    log(f"avwx: {len(stns)} stations; sample keys {stns[0]['raw_keys'] if stns else []}")
    out = {}
    for z in zones:
        near = []
        for st in stns:
            km = 6371 * math.hypot(math.radians(st["lat"] - z["lat"]),
                                   math.radians(st["lon"] - z["lon"]) * math.cos(math.radians(st["lat"])))
            if km <= 80:
                near.append((round(km), st))
        near.sort(key=lambda x: x[0])
        log(f"  avwx near {z['id']}: {[(km, st['id'], st['name'], st['elev']) for km, st in near[:6]]}")
        for want in z.get("avwx_probe", []):
            st = next((st for _, st in near if want.lower() in st["name"].lower()), None)
            if st:
                try:
                    log(f"  avwx probe {z['id']} {st['name']}: {_avwx_hs(st['id'])}")
                except Exception as e:  # noqa: BLE001
                    log(f"  avwx probe {st['name']} failed:", e)
        for want in z.get("avwx", []):
            st = next((st for _, st in near if want.lower() in st["name"].lower()), None)
            if not st:
                continue
            try:
                r = _avwx_hs(st["id"])
            except Exception as e:  # noqa: BLE001
                log(f"  avwx {st['name']} failed:", e)
                continue
            log(f"  avwx {z['id']} <- {st['name']}: {r}")
            if r:
                out[z["id"]] = {"station": st["name"] + " (Avalanche Canada)", "stationElev": st["elev"],
                                "url": f"https://avalanche.ca/weather/stations/{st['id']}", **r}
                break
    return out


# ---------------------------------------------------------------- MIN reports
# Avalanche Canada Mountain Information Network: field reports by guides and
# recreationists. Snow depth (HS) is rarely a structured field, so we look for it
# in any field (including the comments) and show it marked with * and its date.
MIN_HOSTS = ["https://api.avalanche.ca", "https://avcan-services-api.prod.avalanche.ca"]
MIN_DAYS = 10
MIN_KM = 40
HS_PATTERNS = [
    r"\bHS\s*(?:of|=|:|~|was|is|around|approx\.?|about)?\s*~?(\d{2,3})\s*(?:cm)?\b",
    r"\b(\d{2,3})\s*cm\s*(?:HS|total\s+depth|of\s+snow\s+on\s+the\s+ground|total\s+snow|snowpack|snow\s*depth|base)\b",
    r"\b(?:snow\s*depth|snowpack\s*depth|total\s*depth|height\s*of\s*snow)\s*(?:of|=|:|~|was|is|around|about)?\s*~?(\d{2,3})\s*cm\b",
]


def _min_list():
    end = datetime.now(timezone.utc).date()
    q = f"fromdate={end - timedelta(days=MIN_DAYS)}&todate={end}&pagesize=500"
    last = None
    for host in MIN_HOSTS:
        for path in ("/min/submissions", "/min/en/submissions"):
            try:
                d = get_json(f"{host}{path}?{q}")
            except Exception as e:  # noqa: BLE001
                last = e
                continue
            items = d if isinstance(d, list) else (d.get("items") or d.get("data") or d.get("results") or d.get("submissions") or [])
            log(f"MIN {host}{path}: {len(items)} reports")
            if items:
                log(f"  MIN sample keys: {sorted(items[0].keys())[:30]}")
                return items
    if last:
        raise last
    return []


def _latlon(s):
    loc = s.get("location") if isinstance(s, dict) else None
    for c in (loc, s):
        if isinstance(c, dict):
            lat = c.get("lat") or c.get("latitude")
            lon = c.get("lng") or c.get("lon") or c.get("longitude")
            if lat is not None and lon is not None:
                return float(lat), float(lon)
            co = c.get("coordinates")
            if isinstance(co, (list, tuple)) and len(co) >= 2:
                a, b = float(co[0]), float(co[1])
                return (a, b) if abs(a) < 90 and abs(b) > 90 else (b, a)
        if isinstance(c, (list, tuple)) and len(c) >= 2:
            a, b = float(c[0]), float(c[1])
            return (a, b) if abs(a) < 90 and abs(b) > 90 else (b, a)
        if isinstance(c, str) and "," in c:
            a, b = (float(x) for x in c.split(",")[:2])
            return (a, b) if abs(a) < 90 and abs(b) > 90 else (b, a)
    return None


def _strings(o, key=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _strings(v, k)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v, key)
    elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
        yield key, o


def _min_hs(s):
    for k, v in _strings(s):
        if isinstance(v, (int, float)) and re.fullmatch(r"(?i)(hs|snow_?depth|snowpack_?depth|height_?of_?snow)", k):
            if 10 <= v <= 600:
                return int(v)
        if isinstance(v, str):
            txt = re.sub(r"<[^>]+>", " ", v)
            for pat in HS_PATTERNS:
                m = re.search(pat, txt, re.I)
                if m and 10 <= int(m.group(1)) <= 600:
                    return int(m.group(1))
    return None


def fetch_min_depths(zones):
    """{zone id: newest MIN report with a snow depth within MIN_KM, MIN_DAYS}."""
    import math
    items = _min_list()
    out = {}
    found = 0
    for s in items:
        try:
            ll = _latlon(s)
        except (TypeError, ValueError):
            ll = None
        if not ll:
            continue
        hs = _min_hs(s)
        if hs is None:
            continue
        found += 1
        date = str(s.get("date") or s.get("datetime") or s.get("observedAt") or s.get("submittedAt") or "")[:10]
        sid = s.get("submissionID") or s.get("subid") or s.get("id") or s.get("submissionId")
        elev = None
        for _, v in _strings(s):
            if isinstance(v, str):
                m = re.search(r"\b([12]\d{3})\s*m\b", v)
                if m:
                    elev = int(m.group(1))
                    break
        for z in zones:
            km = 6371 * math.hypot(math.radians(ll[0] - z["lat"]),
                                   math.radians(ll[1] - z["lon"]) * math.cos(math.radians(ll[0])))
            if km > MIN_KM:
                continue
            cur = out.get(z["id"])
            if cur is None or (date, -km) > (cur["date"], -cur["km"]):
                out[z["id"]] = {"depth": hs, "date": date, "km": round(km), "elev": elev,
                                "title": str(s.get("title") or s.get("name") or "")[:80],
                                "url": f"https://avalanche.ca/mountain-information-network/submissions/{sid}" if sid else
                                       "https://avalanche.ca/map"}
    log(f"MIN: {found} reports with a snow depth; matched {[(k, v['depth'], v['date']) for k, v in out.items()]}")
    return out


# ---------------------------------------------------------------- US sources
_US_AVY = None


def fetch_us_avalanche(avy):
    """avalanche.org public map layer: one overall danger level per forecast zone."""
    global _US_AVY
    if _US_AVY is None:
        _US_AVY = get_json("https://api.avalanche.org/v2/public/products/map-layer").get("features", [])
    names = {1: "1 - Low", 2: "2 - Moderate", 3: "3 - Considerable", 4: "4 - High", 5: "5 - Extreme"}
    values = {1: "low", 2: "moderate", 3: "considerable", 4: "high", 5: "extreme"}
    for f in _US_AVY:
        pr = f.get("properties", {})
        if avy["zone"].lower() in (pr.get("name") or "").lower() and \
                avy["center"].lower() in (pr.get("center_id") or "").lower():
            lvl = pr.get("danger_level")
            r = {"value": values.get(lvl, "norating"), "display": names.get(lvl, "No rating")}
            return {"region": pr.get("name"), "overall": r, "url": pr.get("link") or "https://avalanche.org",
                    "issued": pr.get("start_date")}
    return None


def fetch_snotel(st):
    """NRCS SNOTEL daily snow depth (inches -> cm), latest plus 1- and 7-day change."""
    vals = []
    try:
        end = datetime.now().date()
        begin = end - timedelta(days=10)
        d = get_json("https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data?"
                     f"stationTriplets={st['triplet']}&elements=SNWD&duration=DAILY"
                     f"&beginDate={begin}&endDate={end}")
        for v in d[0]["data"][0]["values"]:
            if v.get("value") is not None:
                vals.append((v["date"][:10], float(v["value"])))
    except Exception as e:  # noqa: BLE001
        log("snotel rest failed, trying csv:", e)
        raw = get("https://wcc.sc.egov.usda.gov/reportGenerator/view_csv/customSingleStationReport/daily/"
                  f"{st['triplet']}%7Cid=%22%22%7Cname/-10,0/SNWD::value").decode("utf-8", "replace")
        for line in raw.splitlines():
            if line and line[0].isdigit():
                parts = line.split(",")
                if len(parts) > 1 and parts[1].strip():
                    vals.append((parts[0], float(parts[1])))
    if not vals:
        return None
    vals.sort()
    cm = lambda inch: round(inch * 2.54)
    date, depth = vals[-1]
    by_date = dict(vals)

    def ago(n):
        k = str(datetime.strptime(date, "%Y-%m-%d").date() - timedelta(days=n))
        return cm(depth) - cm(by_date[k]) if k in by_date else None

    return {"station": st["name"] + " SNOTEL", "stationElev": st.get("elev"), "depth": cm(depth),
            "time": date, "chg24": ago(1), "chg7d": ago(7)}


# ---------------------------------------------------------------- snow pillows
# Sensor glitch check. BC snow sensors sometimes report nonsense for a few hours
# (McBride Upper jumped 34 -> 423 cm on 2026-12-10 while every station nearby moved
# 0-3 cm). A reading that is far from the station's own past-week median is held
# back (the last in-line reading is shown instead) unless nearby stations saw a
# similar change. We compare changes, not depths, since neighbours sit at
# different elevations. If station locations can't be loaded, only a looser
# self-check is applied.
GLITCH_TOL_CM = 40          # off by more than max(this, half the median) -> suspect
GLITCH_TOL_NO_NEIGHBOURS = 100  # looser limit when neighbours can't be checked
NEIGHBOUR_KM = 120
NEIGHBOUR_CONFIRM = 0.5     # a neighbour gaining half the jump (same direction) confirms it


@functools.lru_cache(maxsize=1)
def _station_coords():
    """{station code: (lat, lon)} for BC automated snow stations."""
    url = ("https://openmaps.gov.bc.ca/geo/pub/wfs?service=WFS&version=2.0.0&request=GetFeature"
           "&typeName=pub:WHSE_WATER_MANAGEMENT.SSL_SNOW_ASWS_STNS_SP&outputFormat=json&srsName=EPSG:4326")
    out = {}
    for f in get_json(url).get("features", []):
        g, pr = f.get("geometry") or {}, f.get("properties") or {}
        sid = pr.get("LOCATION_ID") or pr.get("SNOW_ASWS_STN_ID")
        if g.get("type") == "Point" and sid:
            lon, lat = g["coordinates"][:2]
            out[sid] = (lat, lon)
    return out


def _km(a, b):
    import math
    return 6371 * math.hypot(math.radians(a[0] - b[0]), math.radians(a[1] - b[1]) * math.cos(math.radians(a[0])))


def _week_median(series, now_t):
    week = sorted(v for t, v in series if t >= now_t - timedelta(days=7))
    return week[len(week) // 2] if week else None


def _drop_glitches(all_series, coords):
    """all_series: {column name: [(time, cm), ...]} -> same, with unconfirmed glitches removed."""
    stats = {}
    for name, ser in all_series.items():
        med = _week_median(ser, ser[-1][0])
        if med is not None:
            stats[name] = (med, ser[-1][1] - med)  # median, latest change vs median
    out = {}
    for name, ser in all_series.items():
        if name not in stats:
            out[name] = ser
            continue
        med, dev = stats[name]
        here = coords.get(name.split()[0]) if coords else None
        tol = max(GLITCH_TOL_CM, med / 2) if here else max(GLITCH_TOL_NO_NEIGHBOURS, med)
        bad = [(t, v) for t, v in ser if abs(v - med) > tol]
        if not bad:
            out[name] = ser
            continue
        confirmed_by = None
        if here and abs(dev) > tol:  # the latest reading is the odd one: do neighbours agree?
            for other, (omed, odev) in stats.items():
                there = coords.get(other.split()[0])
                if other != name and there and _km(here, there) <= NEIGHBOUR_KM \
                        and odev * dev > 0 and abs(odev) >= NEIGHBOUR_CONFIRM * abs(dev):
                    confirmed_by = f"{other} ({odev:+.0f} cm)"
                    break
        if confirmed_by:
            log(f"pillows: {name} big change {dev:+.0f} cm confirmed by {confirmed_by}")
            out[name] = ser
        else:
            now_held = abs(dev) > tol
            log(f"pillows: {name} {'HOLDING latest ' + format(ser[-1][1], '.0f') + ' cm' if now_held else 'latest ok'}, "
                f"dropped {len(bad)} out-of-line reading(s) this week, e.g. {bad[-1][1]:.0f} cm at {bad[-1][0]:%m-%d %H:%M} "
                f"(week median {med:.0f} cm, {'no neighbour agrees' if here else 'no station locations'})")
            out[name] = [(t, v) for t, v in ser if abs(v - med) <= tol]
    return out


def fetch_pillows():
    """BC River Forecast Centre automated snow depth (cm). Latest believable value per station."""
    raw = get("https://www.env.gov.bc.ca/wsd/data_searches/snow/asws/data/SD.csv", timeout=60).decode("utf-8", "replace")
    rows = list(csv.reader(io.StringIO(raw)))
    header, body = rows[0], rows[1:]

    all_series = {}
    for col in range(1, len(header)):
        series = []
        for r in body:
            if col < len(r) and r[col].strip():
                try:
                    v = float(r[col])
                except ValueError:
                    continue
                if 0 <= v <= 1000:
                    series.append((datetime.strptime(r[0][:16], "%Y-%m-%d %H:%M"), v))
        if series:
            # The feed holds months of data. Only the last 8 days matter (latest, 24 h and
            # 7 day change), and older readings would otherwise count as "out of line"
            # (early season the pack was shallower) and skew the 7 day change.
            recent = series[-1][0] - timedelta(days=8)
            all_series[header[col]] = [(t, v) for t, v in series if t >= recent]

    try:
        coords = _station_coords()
    except Exception as e:  # noqa: BLE001
        log("pillows: station locations failed, neighbour check off:", e)
        coords = {}
    all_series = _drop_glitches(all_series, coords)

    latest = {}
    for name, good in all_series.items():
        if not good:
            continue
        t, depth = good[-1]
        entry = {"depth": round(depth), "time": t.strftime("%Y-%m-%d %H:%M")}
        for key, hrs in (("chg24", 24), ("chg7d", 168)):
            cutoff = t - timedelta(hours=hrs)
            prev = next((v for pt, v in reversed(good) if pt <= cutoff), None)
            entry[key] = round(depth - prev) if prev is not None else None
        latest[name] = entry
    log(f"pillows: {len(latest)} stations, newest row {body[-1][0] if body else 'none'}")
    if os.environ.get("DEBUG"):
        for k, v in latest.items():
            log(f"  station {k}: {v['depth']} cm")
    return latest


# Station elevations (m) from BC River Forecast Centre ASP summary 2025-26
STATION_ELEV = {
    "1A01P": 1860, "1A02P": 1610, "1A03P": 1470, "1A05P": 1740, "1A14P": 1130, "1A15P": 1580, "1A17P": 1680,
    "1C05P": 1718, "1C12P": 1780, "1C14P": 1382, "1C18P": 1850, "1C38P": 1829, "1C40P": 1969, "1C41P": 1670,
    "1D06P": 1680, "1D08P": 1208, "1E02P": 1570, "1E03AP": 1880, "1E08P": 1640, "1E10P": 1770, "1E14P": 1280,
    "1F03P": 1890, "1F04P": 1950, "1F06P": 1500, "2A06P": 1850, "2A18P": 1840, "2A21P": 1935, "2A27P": 965,
    "2A30P": 2131, "2A31P": 2201, "2A32P": 2122, "2A33P": 2599, "2A34P": 1182, "2A35P": 577, "2B06P": 1620,
    "2B08P": 1800, "2F10P": 1840, "3A09P": 900, "3A19P": 1180, "3A20P": 1017, "3A25P": 1360, "3A28P": 1420,
}


def log_nearby_stations(latest):
    """Diagnostic: list the BC snow stations nearest each sled zone (helps choose better stations)."""
    url = ("https://openmaps.gov.bc.ca/geo/pub/wfs?service=WFS&version=2.0.0&request=GetFeature"
           "&typeName=pub:WHSE_WATER_MANAGEMENT.SSL_SNOW_ASWS_STNS_SP&outputFormat=json&srsName=EPSG:4326")
    feats = get_json(url).get("features", [])
    import math
    stns = []
    for f in feats:
        g = f.get("geometry") or {}
        pr = f.get("properties") or {}
        if g.get("type") == "Point":
            lon, lat = g["coordinates"][:2]
            stns.append((pr.get("LOCATION_ID") or pr.get("SNOW_ASWS_STN_ID") or "?", pr.get("LOCATION_NAME"), lat, lon,
                         pr.get("ELEVATION"), pr.get("STATUS")))
    have = {k.split()[0]: v["depth"] for k, v in latest.items()}
    for loc in LOCATIONS:
        if loc["kind"] != "sled":
            continue
        d = []
        for sid, nm, lat, lon, el, st in stns:
            km = 6371 * math.hypot(math.radians(lat - loc["lat"]),
                                   math.radians(lon - loc["lon"]) * math.cos(math.radians(lat)))
            d.append((round(km), sid, nm, el, st, have.get(sid)))
        d.sort()
        log(f"  nearby stations {loc['id']}: {d[:6]}")


def average_pillows(hits):
    """One combined reading from several stations (used where no single station is close)."""
    if len(hits) < 2:
        return hits[0] if hits else None

    def avg(k):
        v = [h[k] for h in hits if h.get(k) is not None]
        return round(sum(v) / len(v)) if len(v) == len(hits) else None

    return {"station": "Avg of " + " & ".join(h["station"] for h in hits),
            "stationElev": avg("stationElev"), "depth": avg("depth"),
            "time": min(h["time"] for h in hits), "chg24": avg("chg24"), "chg7d": avg("chg7d")}


def match_pillows(latest, frags):
    hits = []
    for f in frags:  # keep the order the fragments are listed in
        for name, v in latest.items():
            if f.lower() in name.lower() and not any(h["_name"] == name for h in hits):
                code = name.split()[0]
                hits.append({"_name": name, "station": re.sub(r"^\S+\s+", "", name),
                             "stationElev": STATION_ELEV.get(code), **v})
    return [{k: v for k, v in h.items() if k != "_name"} for h in hits[:2]]


# ---------------------------------------------------------------- resort snow stations
# A guide pointed out that the Glacier NP (Rogers Pass) pillow doesn't represent
# Revelstoke or Golden, so we use the ski resorts' own measurements there.
def _num(x):
    try:
        return int(round(float(x)))
    except (TypeError, ValueError):
        return None


@functools.lru_cache(maxsize=None)
def fetch_rmr_hs():
    """Revelstoke Mountain Resort snow report: base depth, 24h and 7-day new snow (cm)."""
    url = "https://www.revelstokemountainresort.com/mountain/conditions/snow-report/"
    html = get(url).decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))

    def field(label):
        m = re.search(label + r"\s*(\d+(?:\.\d+)?)\s*cm", text, re.I)
        return _num(m.group(1)) if m else None

    depth = field(r"Base Depth")
    if depth is None:
        raise RuntimeError("base depth not found")
    return {"station": "Revelstoke Mountain Resort", "stationElev": None, "depth": depth,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M"), "new24": field(r"24 hours"),
            "new7d": field(r"7 days"), "chg24": None, "chg7d": None, "url": url}


@functools.lru_cache(maxsize=None)
def fetch_khmr_hs():
    """Kicking Horse Dogtooth snow study plot (2060 m), hourly HS from the advanced weather data page."""
    url = "https://kickinghorseresort.com/conditions/advanced-weather-data/"
    html = get(url).decode("utf-8", "replace")
    text = re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ")
    rows = []
    for line in text.splitlines():
        p = line.split()
        # month day hhmm temp RH HN24 HST HS ... (Dogtooth rows have 15+ columns; White Wall rows have 8-9)
        if len(p) >= 12 and all(re.fullmatch(r"-?\d+", x) for x in p[:8]):
            mon, day, hhmm, hs = int(p[0]), int(p[1]), int(p[2]), int(p[7])
            if 1 <= mon <= 12 and 1 <= day <= 31 and 0 <= hs < 1000:
                rows.append(((mon, day, hhmm), hs, _num(p[5])))
    if not rows:
        raise RuntimeError("no Dogtooth rows found")
    now = datetime.now()

    def when(k):
        mon, day, hhmm = k
        yr = now.year - (1 if mon > now.month else 0)  # Dec rows read in January
        return datetime(yr, mon, day) + timedelta(hours=hhmm // 100, minutes=hhmm % 100)

    rows = sorted(rows, key=lambda r: when(r[0]))
    (k, hs, hn24) = rows[-1]
    t = when(k)
    old = [r for r in rows if when(r[0]) <= t - timedelta(hours=24)]
    return {"station": "Kicking Horse (Dogtooth plot)", "stationElev": 2060, "depth": hs,
            "time": t.strftime("%Y-%m-%d %H:%M"), "new24": hn24,
            "chg24": hs - old[-1][1] if old else None, "chg7d": None, "url": url}


def _page_text(url):
    html = get(url, timeout=40).decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = unescape(re.sub(r"<[^>]+>", " ", text)).replace("\xa0", " ")
    return html, re.sub(r"\s+", " ", text)


def _resort(name, url, depth, where):
    if depth is None or not (0 <= depth < 1000):
        raise RuntimeError(f"{name}: base depth not found")
    return {"station": f"{name} snow report", "resort": True, "where": where, "stationElev": None,
            "depth": depth, "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "chg24": None, "chg7d": None, "url": url}


def _max_cm(pattern, text):
    vals = [_num(v) for v in re.findall(pattern, text, re.I)]
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


@functools.lru_cache(maxsize=None)
def fetch_marmot_hs():
    url = "https://www.skimarmot.com/mountain/weather-conditions/"
    _, t = _page_text(url)
    return _resort("Marmot Basin", url, _max_cm(r"Snow Base\s*(\d+)\s*cm", t), "base")


@functools.lru_cache(maxsize=None)
def fetch_sunshine_hs():
    # Upper mountain "Base" and mid mountain "Settled Base"; we chart upper mountain, so take the larger.
    url = "https://www.skibanff.com/conditions/"
    _, t = _page_text(url)
    return _resort("Sunshine Village", url, _max_cm(r"Base\s*(\d+)\s*cm", t), "upper mountain")


@functools.lru_cache(maxsize=None)
def fetch_louise_hs():
    # Blocks read "36 cm 14.17 in Base" (upper) and "30 cm 11.81 in Base" (mid).
    url = "https://www.skilouise.com/snow-conditions/"
    _, t = _page_text(url)
    return _resort("Lake Louise", url, _max_cm(r"(\d+)\s*cm\s*[\d.]+\s*in\s*Base", t), "upper mountain")


@functools.lru_cache(maxsize=None)
def fetch_sunpeaks_hs():
    url = "https://www.sunpeaksresort.com/ski-ride/weather-conditions-cams/weather-snow-report"
    _, t = _page_text(url)
    d = _max_cm(r"Alpine\s*(\d+)\s*cm", t)
    where = "alpine"
    if d is None:
        d, where = _max_cm(r"Mid Mountain\s*(\d+)\s*cm", t), "mid mountain"
    return _resort("Sun Peaks", url, d, where)


@functools.lru_cache(maxsize=None)
def fetch_whistler_hs():
    url = "https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/snow-and-weather-report.aspx"
    try:
        html, _ = _page_text(url)
        m = re.search(r'"BaseDepth"\s*:\s*\{[^}]*?"Centimeters"\s*:\s*"?(\d+)', html)
        if m:
            return _resort("Whistler Blackcomb", url, _num(m.group(1)), "base")
        log("whistler: BaseDepth not in resort page, trying OnTheSnow")
    except Exception as e:  # noqa: BLE001
        log("whistler resort page failed:", e)
    ots = "https://www.onthesnow.com/british-columbia/whistler-blackcomb/skireport"
    _, t = _page_text(ots)
    m = re.search(r"(\d+)\s*(?:\"|”|″|in\b)\s*base depth", t, re.I)
    r = _resort("Whistler Blackcomb", url, round(int(m.group(1)) * 2.54) if m else None, "base")
    r["via"] = "OnTheSnow"
    return r


RESORT_HS = {"rmr": fetch_rmr_hs, "khmr": fetch_khmr_hs, "marmot": fetch_marmot_hs,
             "sunshine": fetch_sunshine_hs, "louise": fetch_louise_hs, "sunpeaks": fetch_sunpeaks_hs,
             "whistler": fetch_whistler_hs}


# ---------------------------------------------------------------- webcams
def resolve_cam(cam):
    t = cam["type"]
    if t == "fixed":
        return {"name": cam["name"], "img": cam["url"], "time": None}
    if t == "varda":
        html = get("https://ridevalemount.com/webcam/").decode("utf-8", "replace")
        pat = rf"https://ridevalemount\.com/cms/wp-content/uploads/varda-camera-feed/{re.escape(cam['slug'])}/[^\"'\s]+?_(\d{{14}})\d*_TIMING\.jpg"
        found = [(m.group(1), m.group(0)) for m in re.finditer(pat, html) if "/thumbs/" not in m.group(0)]
        if not found:
            return None
        ts, url = max(found)
        return {"name": cam["name"], "img": url, "time": stamp(ts)}
    if t == "wp_page":
        html = get(cam["url"]).decode("utf-8", "replace")
        found = re.findall(r"https://sledsicamous\.com/wp-content/uploads/[^\"'\s]+?_(\d{14})\d*_TIMING[^\"'\s]*?\.jpg", html)
        urls = re.findall(r"https://sledsicamous\.com/wp-content/uploads/[^\"'\s]+?_\d{14}\d*_TIMING[^\"'\s]*?\.jpg", html)
        if not urls:
            return None
        ts, url = max(zip(found, urls))
        return {"name": cam["name"], "img": url, "time": stamp(ts), "page": cam["url"]}
    return None


def too_old(c, days=3):
    """Hide cams whose newest snapshot is more than a few days old (e.g. solar cams buried in snow)."""
    if not c.get("time"):
        return False
    return (datetime.now() - datetime.fromisoformat(c["time"])).days >= days


def stamp(ts):
    # camera filenames are local (Mountain/Pacific) time; keep as naive local string
    try:
        return datetime.strptime(ts, "%Y%m%d%H%M%S").strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


# ---------------------------------------------------------------- history
# One snapshot every 3 hours (local 00, 03, 06 ... 21), for later forecast
# scoring and snow-depth replays. The hourly run writes it the first time it
# runs inside each 3-hour slot; later runs in the same slot see it logged and
# skip. Files are one per month so none grows too big for GitHub.
HISTORY_EVERY_H = 3
OBS_COLS = ["slot", "logged", "location", "kind", "depth_cm", "depth_source", "depth_time", "chg24_cm",
            "min_hs_cm", "min_date", "model_snow_yesterday_cm"]
FC_COLS = ["slot", "logged", "location", "model"] + [f"d{i}" for i in range(10)]
FC_MODELS = ["blend"] + MODELS


def _logged_dates(path, col):
    if not os.path.exists(path):
        return set()
    with open(path, newline="") as f:
        return {r[col] for r in csv.DictReader(f)}


def _append(path, cols, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def log_history(result, folder, now=None):
    now = now or datetime.now(ZoneInfo(TZ))
    slot = now.replace(hour=now.hour // HISTORY_EVERY_H * HISTORY_EVERY_H, minute=0,
                       second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")
    os.makedirs(folder, exist_ok=True)
    month = now.strftime("%Y-%m")
    obs_path = os.path.join(folder, f"observed-{month}.csv")
    fc_path = os.path.join(folder, f"forecasts-{month}.csv")
    if slot in _logged_dates(obs_path, "slot"):
        log(f"history: {slot} already logged")
        return False
    logged = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    yday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    obs, fcs = [], []
    for it in result:
        p = (it.get("pillows") or [None])[0] or {}
        mn = it.get("minReport") or {}
        days = {d["date"]: d for d in (it.get("forecast") or {}).get("days", [])}
        obs.append({
            "slot": slot, "logged": logged, "location": it["id"], "kind": it["kind"],
            "depth_cm": p.get("depth"), "depth_source": p.get("station"),
            "depth_time": p.get("time") or p.get("date"), "chg24_cm": p.get("chg24"),
            "min_hs_cm": mn.get("depth"), "min_date": mn.get("date"),
            "model_snow_yesterday_cm": (days.get(yday) or {}).get("snow"),
        })
        per = MODEL_DAYS.get(it["id"], {})
        for m in FC_MODELS:
            dd = per.get(m)
            if not dd:
                continue
            row = {"slot": slot, "logged": logged, "location": it["id"], "model": m}
            for i in range(10):
                row[f"d{i}"] = dd.get((now + timedelta(days=i)).strftime("%Y-%m-%d"))
            fcs.append(row)
    _append(obs_path, OBS_COLS, obs)
    _append(fc_path, FC_COLS, fcs)
    log(f"history: logged {slot}: {len(obs)} observed rows, {len(fcs)} forecast rows")
    return True


# ---------------------------------------------------------------- main
def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "data.json"
    errors = []

    try:
        fc = fetch_forecasts(LOCATIONS)
    except Exception as e:  # noqa: BLE001
        errors.append(f"forecast: {e}")
        log("forecast failed:", e)
        fc = {}

    area_locs = [{"id": f"{z}/{a['name']}", **a} for z, lst in AREAS.items() for a in lst]
    try:
        area_fc = fetch_forecasts(area_locs)
    except Exception as e:  # noqa: BLE001
        errors.append(f"area forecast: {e}")
        log("area forecast failed:", e)
        area_fc = {}

    try:
        pillows = fetch_pillows()
    except Exception as e:  # noqa: BLE001
        errors.append(f"snow pillows: {e}")
        log("pillows failed:", e)
        pillows = {}

    ski_locs = [l for l in LOCATIONS if l["kind"] == "ski"]
    try:
        model_depth = fetch_model_depth(ski_locs)
        log(f"model depth: {[(k, v['depth']) for k, v in model_depth.items()]}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"model snow depth: {e}")
        log("model depth failed:", e)
        model_depth = {}

    try:
        log_nearby_stations(pillows)
    except Exception as e:  # noqa: BLE001
        log("nearby station list failed:", e)

    try:
        avwx = fetch_avwx_depths([l for l in LOCATIONS if l["kind"] == "sled"])
    except Exception as e:  # noqa: BLE001
        log("avalanche canada stations failed:", e)
        avwx = {}

    try:
        min_hs = fetch_min_depths([l for l in LOCATIONS if l["kind"] in ("sled", "ski")])
    except Exception as e:  # noqa: BLE001
        log("MIN reports failed:", e)
        min_hs = {}

    result = []
    for loc in LOCATIONS:
        item = {k: loc[k] for k in ("id", "name", "kind", "lat", "lon")}
        item["elev"] = loc.get("elev")
        item["links"] = loc.get("links", [])
        item["forecast"] = fc.get(loc["id"])
        item["minReport"] = min_hs.get(loc["id"])
        if loc["kind"] == "prairie":
            try:
                item["cams"] = nearest_ab_cams(loc["lat"], loc["lon"])
                log(f"  ab cams {loc['id']}: {[c['name'] for c in item['cams']]}")
            except Exception as e:  # noqa: BLE001
                errors.append(f"ab cams {loc['id']}: {e}")
        if loc["kind"] == "ski":
            item["cams"] = [c for c in (resolve_cam(c) for c in loc.get("cams", [])) if c]
            pk = match_pillows(pillows, loc["pillows"])[:1] if pillows and loc.get("pillows") else []
            item["pillows"] = pk or ([model_depth[loc["id"]]] if loc["id"] in model_depth else [])
            if loc.get("resort_hs"):
                try:
                    item["pillows"] = [dict(RESORT_HS[loc["resort_hs"]]())]
                    log(f"  resort depth {loc['id']}: {item['pillows'][0]['depth']} cm ({item['pillows'][0].get('where')})")
                except Exception as e:  # noqa: BLE001
                    errors.append(f"resort snow {loc['id']}: {e}")
                    log(f"  resort depth {loc['id']} failed, using {item['pillows'][0]['station'] if item['pillows'] else 'nothing'}:", e)
        if loc["kind"] in ("sled", "ussled"):
            us = loc["kind"] == "ussled"
            try:
                item["avalanche"] = fetch_us_avalanche(loc["avy"]) if us else fetch_avalanche(loc)
            except Exception as e:  # noqa: BLE001
                errors.append(f"avalanche {loc['id']}: {e}")
                item["avalanche"] = None
            if us:
                try:
                    sn = fetch_snotel(loc["snotel"])
                    item["pillows"] = [sn] if sn else []
                except Exception as e:  # noqa: BLE001
                    errors.append(f"snotel {loc['id']}: {e}")
                    item["pillows"] = []
            else:
                item["pillows"] = match_pillows(pillows, loc.get("pillows", [])) if pillows else []
                if loc["id"] in avwx:
                    item["pillows"].insert(0, avwx[loc["id"]])
                if loc.get("pillow_avg") and pillows:
                    av = average_pillows(match_pillows(pillows, loc["pillow_avg"]))
                    if av:
                        item["pillows"].insert(0, av)
                if loc.get("resort_hs"):
                    try:
                        item["pillows"].insert(0, dict(RESORT_HS[loc["resort_hs"]]()))
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"resort snow {loc['id']}: {e}")
            cams = []
            for cam in loc.get("cams", []):
                try:
                    c = resolve_cam(cam)
                    if c and not too_old(c):
                        cams.append(c)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"cam {cam['name']}: {e}")
            if loc["kind"] == "sled":
                try:
                    have = {c["img"] for c in cams}
                    hw = [c for c in nearest_hwy_cams(loc.get("hwy_lat", loc["lat"]), loc.get("hwy_lon", loc["lon"]),
                                                       n=loc.get("hwy_n", 2)) if c["img"] not in have]
                    cams += hw
                    log(f"  hwy cams {loc['id']}: {[(c['name'], c['km']) for c in hw]}")
                except Exception as e:  # noqa: BLE001
                    errors.append(f"hwy cams {loc['id']}: {e}")
            item["cams"] = cams
            areas = []
            for a in AREAS.get(loc["id"], []):
                f = area_fc.get(f"{loc['id']}/{a['name']}") or {}
                areas.append({"name": a["name"], "elev": a["elev"], "approx": a.get("approx", False),
                              "past72": f.get("past72"), "next3": f.get("next3"), "next7": f.get("next7"),
                              "nextBig": f.get("nextBig"),
                              "warmDays": sum(1 for d in f.get("days", [])[3:10] if (d.get("tmax") or -99) > 1)})
            item["areas"] = areas
            if loc["id"] in GROOMING_PAGES:
                try:
                    item["groomingReport"] = fetch_grooming_page(GROOMING_PAGES[loc["id"]])
                except Exception as e:  # noqa: BLE001
                    errors.append(f"grooming {loc['id']}: {e}")
            f_ = item["forecast"] or {}
            log(f"{loc['id']}: fc={f_.get('past72')}/{f_.get('next7')} big={f_.get('nextBig')} "
                f"aval={(item['avalanche'] or {}).get('region')} {(item['avalanche'] or {}).get('alp') or (item['avalanche'] or {}).get('overall')} "
                f"camtimes={[c.get('time') for c in cams]} "
                f"pillows={[(p['station'], p['depth']) for p in item['pillows']]} cams={[c['name'] for c in cams]}")
        result.append(item)

    data = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "bigDayCm": BIG_DAY_CM,
        "forecastModels": FORECAST_INFO.get("models"),
        "forecastModelsUsed": FORECAST_INFO.get("used", []),
        "locations": result,
        "errors": errors,
    }
    with open(out_path, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    log(f"wrote {out_path}; {len(errors)} errors")
    try:
        log_history(result, os.environ.get("HISTORY_DIR", "history"))
    except Exception as e:  # noqa: BLE001
        log("history log failed:", e)
    for e in errors:
        log("  -", e)


if __name__ == "__main__":
    main()
