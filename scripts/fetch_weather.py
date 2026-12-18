#!/usr/bin/env python3
"""Fetch town weather for the SledBros "Weather" tab.

Writes weather.json for weather.html, and appends history CSVs used later to
score how accurate the forecasts were. Every source is optional: if one fails
the page still shows whatever else came back, and the failure is logged.

Run: python scripts/fetch_weather.py [output_path]
"""
import csv
import json
import math
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_data import AREAS, LOCATIONS, get_json, log  # noqa: E402

TZ = "America/Edmonton"  # history slots use Edmonton time, like the snow history

# Places on the Weather tab. Edmonton-area places sit on their Environment
# Canada weather station, so forecast and "what happened" match up.
# zones: snow-page zone ids whose riding areas / ski hill belong to this place.
PLACES = [
    # --- Home ---
    {"id": "blatchford", "name": "Edmonton Blatchford", "group": "home", "lat": 53.573, "lon": -113.521, "stn": "BLATCHFORD", "obs_km": 8},
    # --- West: in order heading out Hwy 16 (and the branches off it) ---
    {"id": "villeneuve", "name": "Villeneuve", "group": "west", "lat": 53.668, "lon": -113.854, "stn": "VILLENEUVE", "obs_km": 8},
    {"id": "stonyplain", "name": "Stony Plain", "group": "west", "lat": 53.549, "lon": -114.108, "stn": "STONY PLAIN", "obs_km": 8},
    {"id": "barrhead", "name": "Barrhead", "group": "west", "lat": 54.100, "lon": -114.450, "stn": "BARRHEAD", "obs_km": 25},
    {"id": "whitecourt-town", "name": "Whitecourt", "group": "west", "lat": 54.143, "lon": -115.686, "stn": "WHITECOURT"},
    {"id": "edson-town", "name": "Edson", "group": "west", "lat": 53.581, "lon": -116.439, "stn": "EDSON"},
    {"id": "jasper", "name": "Jasper", "group": "west", "lat": 52.877, "lon": -118.080, "stn": "JASPER", "zones": ["marmot"]},
    {"id": "valemount-town", "name": "Valemount", "group": "west", "lat": 52.831, "lon": -119.265, "zones": ["valemount"], "no_obs": True},
    {"id": "mcbride-town", "name": "McBride", "group": "west", "lat": 53.300, "lon": -120.168, "zones": ["mcbride"], "no_obs": True},
    {"id": "blueriver-town", "name": "Blue River", "group": "west", "lat": 52.105, "lon": -119.290, "stn": "BLUE RIVER", "zones": ["blueriver"]},
    {"id": "sunpeaks-town", "name": "Sun Peaks", "group": "west", "lat": 50.883, "lon": -119.885, "obs_km": 10, "zones": ["sunpeaks"]},
    {"id": "kamloops", "name": "Kamloops", "group": "west", "lat": 50.702, "lon": -120.442, "stn": "KAMLOOPS", "obs_km": 15},
    {"id": "whistler-town", "name": "Whistler", "group": "west", "lat": 50.116, "lon": -122.957, "stn": "WHISTLER", "zones": ["whistler-sled", "whistler-ski"]},
    # --- South: in order heading down the QE2, then west on Hwy 1 ---
    {"id": "yeg", "name": "Edmonton Int'l Airport", "group": "south", "lat": 53.310, "lon": -113.580, "stn": "INTERNATIONAL", "obs_km": 8},
    {"id": "reddeer", "name": "Red Deer Airport", "group": "south", "lat": 52.182, "lon": -113.894, "stn": "RED DEER", "obs_km": 15},
    {"id": "yyc", "name": "Calgary Airport", "group": "south", "lat": 51.114, "lon": -114.020, "stn": "CALGARY INT", "obs_km": 10},
    {"id": "banff", "name": "Banff", "group": "south", "lat": 51.178, "lon": -115.571, "stn": "BANFF", "zones": ["sunshine"]},
    {"id": "lakelouise-town", "name": "Lake Louise", "group": "south", "lat": 51.425, "lon": -116.178, "stn": "LAKE LOUISE", "zones": ["lakelouise"]},
    {"id": "golden-town", "name": "Golden", "group": "south", "lat": 51.298, "lon": -116.964, "stn": "GOLDEN", "zones": ["golden", "kickinghorse"]},
    {"id": "revelstoke-town", "name": "Revelstoke", "group": "south", "lat": 50.998, "lon": -118.196, "obs_km": 10, "zones": ["revelstoke", "revelstoke-ski"]},
    {"id": "salmonarm", "name": "Salmon Arm", "group": "south", "lat": 50.700, "lon": -119.290, "stn": "SALMON ARM", "obs_km": 15, "zones": ["sicamous"]},
]
GROUPS = [["home", "Edmonton"], ["west", "West · Hwy 16"], ["south", "South · QE2"]]

OM = "https://api.open-meteo.com/v1/forecast"
EC = "https://api.weather.gc.ca/collections"
PLACE_VARS = ["temperature_2m", "dew_point_2m", "precipitation_probability", "rain", "showers", "snowfall",
              "weather_code", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "is_day"]
AREA_VARS = ["temperature_2m", "precipitation_probability", "snowfall", "rain", "showers", "weather_code",
             "wind_speed_10m", "wind_gusts_10m", "freezing_level_height", "cloud_cover"]
DAYS = 7
HOURS_KEPT = 84  # hourly values kept in weather.json, starting 3 h before the run


# ---------------------------------------------------------------- feels like
def wind_chill(t, v):
    """Environment Canada wind chill index (T in C, wind in km/h)."""
    if t is None or v is None or t > 0 or v < 5:
        return None
    p = v ** 0.16
    return 13.12 + 0.6215 * t - 11.37 * p + 0.3965 * t * p


def humidex(t, td):
    """Environment Canada humidex (T and dew point in C)."""
    if t is None or td is None or t < 20:
        return None
    e = 6.11 * math.exp(5417.7530 * (1 / 273.16 - 1 / (273.15 + td)))
    return t + 0.5555 * (e - 10)


def feels(t, v, td):
    wc = wind_chill(t, v)
    if wc is not None:
        return wc
    return humidex(t, td)


# ---------------------------------------------------------------- forecast
def _r(x, n=0):
    if x is None:
        return None
    return round(x, n) if n > 0 else int(round(x, n))


def _sum(a):
    vals = [x for x in a if x is not None]
    return sum(vals) if vals else None


def _om(points, variables, elev=False):
    q = {
        "latitude": ",".join(str(p["lat"]) for p in points),
        "longitude": ",".join(str(p["lon"]) for p in points),
        "hourly": ",".join(variables),
        "timezone": "auto",
        "timeformat": "unixtime",
        "forecast_days": DAYS + 1,
        "past_days": 1,
        "wind_speed_unit": "kmh",
    }
    if elev:
        q["elevation"] = ",".join(str(p.get("elev", "nan")) for p in points)
    data = get_json(OM + "?" + urllib.parse.urlencode(q, safe=","))
    return data if isinstance(data, list) else [data]


def _hourly(d, variables, now):
    """Cut Open-Meteo hourly arrays to HOURS_KEPT values from 3 h ago, plus local-day buckets."""
    h = d["hourly"]
    off = d.get("utc_offset_seconds", 0)
    times = h["time"]
    start = next((i for i, t in enumerate(times) if t >= now - 3 * 3600), 0)
    cut = slice(start, start + HOURS_KEPT)
    out = {"t0": times[start], "tz": d.get("timezone"), "off": off}
    for v in variables:
        out[v] = h.get(v, [None] * len(times))
    by_day = {}
    for i, t in enumerate(times):
        day = datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d")
        by_day.setdefault(day, []).append(i)
    return h, cut, out, by_day


def _code(codes):
    """Daily weather code: the heaviest rain/snow code if any hours have precipitation,
    otherwise the most common sky (so one foggy hour doesn't make the whole day "fog")."""
    c = [x for x in codes if x is not None]
    if not c:
        return None
    wet = [x for x in c if x >= 51]
    if len(wet) >= 2:
        return max(wet)
    dry = [x for x in c if x < 51]
    return max(set(dry), key=lambda x: (dry.count(x), x))


def fetch_places(now):
    data = _om(PLACES, PLACE_VARS)
    today = datetime.fromtimestamp(now, ZoneInfo(TZ)).strftime("%Y-%m-%d")
    out = {}
    for p, d in zip(PLACES, data):
        h, cut, info, by_day = _hourly(d, PLACE_VARS, now)
        n = len(h["time"])
        g = lambda v: h.get(v) or [None] * n  # noqa: E731
        temp, wind, td = g("temperature_2m"), g("wind_speed_10m"), g("dew_point_2m")
        rain = [_sum([a, b]) for a, b in zip(g("rain"), g("showers"))]
        fl = [feels(t, v, x) for t, v, x in zip(temp, wind, td)]
        hourly = {
            "t0": info["t0"],
            "temp": [_r(x, 1) for x in temp[cut]],
            "feel": [_r(x) for x in fl[cut]],
            "pop": [_r(x) for x in g("precipitation_probability")[cut]],
            "rain": [_r(x, 1) for x in rain[cut]],
            "snow": [_r(x, 1) for x in g("snowfall")[cut]],
            "code": g("weather_code")[cut],
            "wind": [_r(x) for x in wind[cut]],
            "gust": [_r(x) for x in g("wind_gusts_10m")[cut]],
            "dir": [_r(x) for x in g("wind_direction_10m")[cut]],
            "day": g("is_day")[cut],
        }
        days = []
        for day in sorted(by_day):
            idx = by_day[day]
            if len(idx) < 20 or day < (datetime.fromtimestamp(now + info["off"], timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d"):
                continue
            pick = lambda a: [a[i] for i in idx]  # noqa: E731
            dayt = [i for i in idx if 6 <= datetime.fromtimestamp(h["time"][i] + info["off"], timezone.utc).hour < 20]
            ts = [x for x in pick(temp) if x is not None]
            wcs = [x for x, t in zip(pick(fl), pick(temp)) if x is not None and t is not None and x < t]
            hxs = [x for x, t in zip(pick(fl), pick(temp)) if x is not None and t is not None and x > t]
            days.append({
                "date": day,
                "tmax": _r(max(ts), 1) if ts else None,
                "tmin": _r(min(ts), 1) if ts else None,
                "pop": _r(max([x for x in pick(g("precipitation_probability")) if x is not None], default=None)),
                "rain": _r(_sum(pick(rain)) or 0, 1),
                "snow": _r(_sum(pick(g("snowfall"))) or 0, 1),
                "wind": _r(max([x for x in pick(wind) if x is not None], default=None)),
                "gust": _r(max([x for x in pick(g("wind_gusts_10m")) if x is not None], default=None)),
                "code": _code([g("weather_code")[i] for i in (dayt or idx)]),
                "wcmin": _r(min(wcs)) if wcs else None,
                "hxmax": _r(max(hxs)) if hxs else None,
            })
        out[p["id"]] = {"tz": info["tz"], "hourly": hourly, "days": days[:DAYS + 1]}
    log(f"weather: forecasts for {len(out)} places (today {today})")
    return out


def area_points():
    """Riding areas and ski hills from the snow page, attached to their Weather-tab place."""
    owner = {z: p["id"] for p in PLACES for z in p.get("zones", [])}
    pts = []
    for zone, lst in AREAS.items():
        if zone not in owner:
            continue
        for a in lst:
            pts.append({"place": owner[zone], "name": a["name"], "kind": "sled", "lat": a["lat"], "lon": a["lon"],
                        "elev": a["elev"], "approx": a.get("approx", False)})
    for loc in LOCATIONS:
        if loc["kind"] == "ski" and loc["id"] in owner:
            pts.append({"place": owner[loc["id"]], "name": loc["name"], "kind": "ski", "lat": loc["lat"],
                        "lon": loc["lon"], "elev": loc["elev"], "approx": False})
    return pts


def fetch_areas(now):
    pts = area_points()
    data = _om(pts, AREA_VARS, elev=True)
    out = {}
    for a, d in zip(pts, data):
        h, cut, info, by_day = _hourly(d, AREA_VARS, now)
        n = len(h["time"])
        g = lambda v: h.get(v) or [None] * n  # noqa: E731
        # rain only counts above freezing at the area's own elevation (the models' rain isn't height-adjusted)
        rain = [(_sum([x, y]) or 0) if (t or 0) > 0.5 else 0
                for x, y, t in zip(g("rain"), g("showers"), g("temperature_2m"))]
        hourly = {
            "t0": info["t0"],
            "temp": [_r(x, 1) for x in g("temperature_2m")[cut]],
            "pop": [_r(x) for x in g("precipitation_probability")[cut]],
            "snow": [_r(x, 1) for x in g("snowfall")[cut]],
            "rain": [_r(x, 1) for x in rain[cut]],
            "code": g("weather_code")[cut],
            "wind": [_r(x) for x in g("wind_speed_10m")[cut]],
            "gust": [_r(x) for x in g("wind_gusts_10m")[cut]],
            "fzl": [_r(x, -1) if x is not None else None for x in g("freezing_level_height")[cut]],
            "cloud": [_r(x) for x in g("cloud_cover")[cut]],
        }
        days = []
        for day in sorted(by_day):
            idx = by_day[day]
            if len(idx) < 20:
                continue
            pick = lambda v: [x for x in (g(v)[i] for i in idx) if x is not None]  # noqa: E731
            ts = pick("temperature_2m")
            days.append({
                "date": day,
                "tmax": _r(max(ts), 1) if ts else None, "tmin": _r(min(ts), 1) if ts else None,
                "snow": _r(sum(pick("snowfall")), 1), "rain": _r(_sum([rain[i] for i in idx]) or 0, 1),
                "wind": _r(max(pick("wind_speed_10m"), default=None)),
                "gust": _r(max(pick("wind_gusts_10m"), default=None)),
                "fzl": _r(max(pick("freezing_level_height"), default=None), -1) if pick("freezing_level_height") else None,
                "code": _code(pick("weather_code")),
            })
        out.setdefault(a["place"], []).append({k: a[k] for k in ("name", "kind", "elev", "approx")} |
                                              {"lat": round(a["lat"], 3), "lon": round(a["lon"], 3), "tz": info["tz"], "hourly": hourly, "days": days})
    log(f"weather: forecasts for {len(pts)} riding areas / ski hills")
    return out


# ---------------------------------------------------------------- Environment Canada
def _bbox(p, km):
    dlat = km / 111.0
    dlon = km / (111.0 * math.cos(math.radians(p["lat"])))
    return f"{p['lon'] - dlon:.3f},{p['lat'] - dlat:.3f},{p['lon'] + dlon:.3f},{p['lat'] + dlat:.3f}"


def _km(lat1, lon1, lat2, lon2):
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6371 * math.hypot(x, y)


def fetch_alerts(p):
    """Active Environment Canada alerts covering this place."""
    url = f"{EC}/weather-alerts/items?f=json&lang=en&limit=50&bbox={_bbox(p, 1)}"
    feats = get_json(url).get("features", [])
    now = datetime.now(timezone.utc).isoformat()
    seen, out = set(), []
    for f in feats:
        pr = f.get("properties", {})
        if (pr.get("expiration_datetime") or "9") < now:
            continue
        if str(pr.get("status_en", "")).lower() in ("ended", "cancelled"):
            continue
        name = pr.get("alert_name_en") or pr.get("alert_short_name_en")
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "type": pr.get("alert_type"), "colour": pr.get("risk_colour_en"),
                    "area": pr.get("feature_name_en"), "text": (pr.get("alert_text_en") or "")[:1200],
                    "issued": pr.get("publication_datetime"), "ends": pr.get("event_end_datetime")})
    return out


def _val(pr, *names):
    """SWOB properties come as e.g. 'air_temp' or 'air_temp-value'; return the first number found."""
    for n in names:
        for k in (n, n + "-value"):
            v = pr.get(k)
            if v not in (None, "", "MSNG"):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    return v
    return None


SWOB_KEYS_LOGGED = []


def fetch_obs(p):
    """Latest real observation from the nearest Environment Canada (SWOB) station."""
    km = p.get("obs_km", 30)
    since = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = (f"{EC}/swob-realtime/items?f=json&limit=1000&bbox={_bbox(p, km)}"
           f"&datetime={since}/..")
    feats = get_json(url).get("features", [])
    if feats and not SWOB_KEYS_LOGGED:
        SWOB_KEYS_LOGGED.append(1)
        log("swob sample keys:", sorted(feats[0].get("properties", {}).keys())[:200])
    best = {}
    for f in feats:
        pr = f.get("properties", {})
        lon, lat = (f.get("geometry") or {}).get("coordinates", [None, None])[:2]
        name = _val(pr, "stn_nam")
        when = _val(pr, "date_tm", "obs_date_tm")
        temp = _val(pr, "air_temp")
        if not name or not when or lat is None or not isinstance(temp, float):
            continue
        if p.get("stn") and p["stn"] not in str(name).upper():
            continue
        rec = {"station": str(name).title().replace(" Cs", " CS").replace(" Aut", " AUT"), "km": round(_km(p["lat"], p["lon"], lat, lon), 1), "time": str(when),
               "temp": temp,
               "max1h": _val(pr, "max_air_temp_pst1hr"), "min1h": _val(pr, "min_air_temp_pst1hr"),
               "pcpn1h": _val(pr, "pcpn_amt_pst1hr"),
               "wind": _val(pr, "avg_wnd_spd_10m_pst2mts", "avg_wnd_spd_10m_pst10mts", "wnd_spd"),
               "gust": _val(pr, "max_wnd_spd_10m_pst1hr", "max_wnd_gst_spd_10m_pst10mts"),
               "rh": _val(pr, "rel_hum"), "snowdepth": _val(pr, "snw_dpth")}
        old = best.get(rec["station"])
        if not old or rec["time"] > old["time"]:
            best[rec["station"]] = rec
    if not best:
        return None
    return min(best.values(), key=lambda r: r["km"])


# ---------------------------------------------------------------- history
HISTORY_EVERY_H = 3
WFC_COLS = ["slot", "logged", "place", "date", "lead_days", "tmax", "tmin", "pop", "rain_mm", "snow_cm",
            "wind_max", "gust_max", "code", "windchill_min"]
WOBS_COLS = ["obs_time", "logged", "place", "station", "km", "temp", "max1h", "min1h", "pcpn1h_mm", "wind",
             "gust", "rh", "snowdepth_cm"]


def _read_col(path, col):
    if not os.path.exists(path):
        return set()
    with open(path, newline="") as f:
        return {r.get(col) for r in csv.DictReader(f)}


def _append(path, cols, rows):
    if not rows:
        return
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def log_history(places, folder, now=None):
    """Forecast snapshot once per 3-hour slot; station observations every run (new ones only)."""
    now = now or datetime.now(ZoneInfo(TZ))
    os.makedirs(folder, exist_ok=True)
    month = now.strftime("%Y-%m")
    logged = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    fc_path = os.path.join(folder, f"weather-forecasts-{month}.csv")
    obs_path = os.path.join(folder, f"weather-observed-{month}.csv")
    slot = now.replace(hour=now.hour // HISTORY_EVERY_H * HISTORY_EVERY_H, minute=0, second=0,
                       microsecond=0).strftime("%Y-%m-%dT%H:%M")
    if slot not in _read_col(fc_path, "slot"):
        rows = []
        today = now.date()
        for p in places:
            for d in p.get("days", []):
                lead = (datetime.strptime(d["date"], "%Y-%m-%d").date() - today).days
                if lead < 0:
                    continue
                rows.append({"slot": slot, "logged": logged, "place": p["id"], "date": d["date"], "lead_days": lead,
                             "tmax": d["tmax"], "tmin": d["tmin"], "pop": d["pop"], "rain_mm": d["rain"],
                             "snow_cm": d["snow"], "wind_max": d["wind"], "gust_max": d["gust"], "code": d["code"],
                             "windchill_min": d["wcmin"]})
        _append(fc_path, WFC_COLS, rows)
        log(f"weather history: forecast slot {slot}, {len(rows)} rows")
    else:
        log(f"weather history: forecast slot {slot} already logged")
    have = set()
    if os.path.exists(obs_path):
        with open(obs_path, newline="") as f:
            have = {(r["place"], r["obs_time"]) for r in csv.DictReader(f)}
    rows = []
    for p in places:
        o = p.get("obs")
        if not o or (p["id"], o["time"]) in have:
            continue
        rows.append({"obs_time": o["time"], "logged": logged, "place": p["id"], "station": o["station"], "km": o["km"],
                     "temp": o["temp"], "max1h": o["max1h"], "min1h": o["min1h"], "pcpn1h_mm": o["pcpn1h"],
                     "wind": o["wind"], "gust": o["gust"], "rh": o["rh"], "snowdepth_cm": o["snowdepth"]})
    _append(obs_path, WOBS_COLS, rows)
    log(f"weather history: {len(rows)} new station observations")


# ---------------------------------------------------------------- main
def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "weather.json"
    now = int(datetime.now(timezone.utc).timestamp())
    errors = []
    try:
        fc = fetch_places(now)
    except Exception as e:  # noqa: BLE001
        errors.append(f"forecast: {e}")
        log("weather forecast failed:", e)
        fc = {}
    try:
        areas = fetch_areas(now)
    except Exception as e:  # noqa: BLE001
        errors.append(f"area forecast: {e}")
        log("area forecast failed:", e)
        areas = {}

    places = []
    for p in PLACES:
        item = {k: p[k] for k in ("id", "name", "group", "lat", "lon")}
        item.update(fc.get(p["id"]) or {"tz": None, "hourly": None, "days": []})
        item["areas"] = areas.get(p["id"], [])
        try:
            item["alerts"] = fetch_alerts(p)
        except Exception as e:  # noqa: BLE001
            errors.append(f"alerts {p['id']}: {e}")
            item["alerts"] = []
        item["noStation"] = bool(p.get("no_obs"))
        try:
            item["obs"] = None if p.get("no_obs") else fetch_obs(p)
        except Exception as e:  # noqa: BLE001
            errors.append(f"station {p['id']}: {e}")
            item["obs"] = None
        o = item["obs"] or {}
        log(f"  {p['id']}: days={len(item['days'])} areas={len(item['areas'])} alerts={[a['name'] for a in item['alerts']]} "
            f"station={o.get('station')} {o.get('km')} km {o.get('temp')}C at {o.get('time')}")
        places.append(item)

    data = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "groups": GROUPS,
        "places": places,
        "errors": errors,
    }
    with open(out_path, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    log(f"wrote {out_path} ({os.path.getsize(out_path) // 1024} KB); {len(errors)} errors")
    try:
        log_history(places, os.environ.get("HISTORY_DIR", "history"))
    except Exception as e:  # noqa: BLE001
        log("weather history failed:", e)
    for e in errors:
        log("  -", e)


if __name__ == "__main__":
    main()
