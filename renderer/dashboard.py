"""
Kindle 4 e-ink dashboard renderer.

Renders a 600x800 greyscale PNG (two cities' time + weather, today's calendar split
into two columns, a quote of the day) and serves it on your local network:

  /dash.png              the dashboard right now (for previewing in a browser)
  /kindle/manifest.txt   battery-saving sync for the Kindle: builds one frame per minute
  /kindle/frames.tar     until the next sync, so the Kindle can keep its clock ticking
                         with Wi-Fi off and sleep between minutes

Run:   python dashboard.py
Needs: pip install -r requirements.txt
Config: copy config.example.json to config.json and edit it (config.json is git-ignored).
"""
import datetime as dt
import functools
import http.server
import io
import json
import math
import os
import random
import re
import socket
import socketserver
import tarfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "config.json"), encoding="utf-8") as _f:
    CFG = json.load(_f)
TZ = ZoneInfo(CFG.get("timezone", "Australia/Melbourne"))
CLOCK_24H = str(CFG.get("clock_format", "12h")).lower() in ("24", "24h")


def clock_parts(t):
    """Return (time_text, suffix). 12h -> ('1:19', 'PM'); 24h -> ('13:19', '')."""
    if CLOCK_24H:
        return t.strftime("%H:%M"), ""
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d}", "AM" if t.hour < 12 else "PM"


def clock_short(t):
    """Compact one-string form for event rows: '1:30pm' or '13:30'."""
    a, b = clock_parts(t)
    return a + b.lower()
W, H = 600, 800
OUT = os.path.join(HERE, "dash.png")

WMO = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Freezing drizzle", 61: "Light rain", 63: "Rain",
    65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain", 71: "Light snow",
    73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Showers", 81: "Showers",
    82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm + hail", 99: "Thunderstorm + hail",
}


# ---------- fonts ----------
def _font(names, size):
    return _font_cached(tuple(names), size)


@functools.lru_cache(maxsize=64)
def _font_cached(names, size):
    dirs = [r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts",
            os.path.join(HERE, "fonts"), HERE]
    for n in names:
        for d in dirs:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


SANS = ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
SANS_B = ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
SERIF_I = ["georgiai.ttf", "timesi.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSerif.ttf"]


# ---------- data ----------
CITIES = CFG.get("cities", [
    {"name": "Melbourne", "lat": -37.8136, "lon": 144.9631, "tz": "Australia/Melbourne"},
    {"name": "Delhi", "lat": 28.6139, "lon": 77.2090, "tz": "Asia/Kolkata"},
])


def _valid_city(c):
    try:
        ZoneInfo(c["tz"]); float(c["lat"]); float(c["lon"]); str(c["name"])
        return True
    except Exception:
        return False


CITIES = [c for c in CITIES if isinstance(c, dict) and _valid_city(c)]
if len(CITIES) < 2:
    raise SystemExit("config.json: need two valid cities, each with name, lat, lon and tz")


_CACHE = {}
_URL_RE = re.compile(r"https?://\S+")
_URLPATH_RE = re.compile(r"(url: )\S+", re.IGNORECASE)          # requests: "...with url: /path?query"
_PRIVATE_RE = re.compile(r"private-[0-9a-f]{8,}", re.IGNORECASE)  # Google secret iCal token


def redact(text):
    """Remove anything that could reveal the secret calendar URL from a message."""
    if POLLEN_KEY:
        text = text.replace(POLLEN_KEY, "<redacted>")
    ics = CFG.get("ics_url", "").strip()
    if ics:
        parts = urlsplit(ics)
        for piece in (ics, parts.path, parts.query):
            if piece and len(piece) > 3:
                text = text.replace(piece, "<redacted>")
    text = _URL_RE.sub("<url>", text)
    text = _URLPATH_RE.sub(r"\1<redacted>", text)
    return _PRIVATE_RE.sub("<redacted>", text)


def log_error(where, exc):
    """Print an error without leaking URLs (the calendar URL is a secret)."""
    msg = redact(f"{type(exc).__name__}: {exc}")
    print(dt.datetime.now(TZ).strftime("%H:%M:%S"), f"[{where}]", msg, flush=True)


RETRY_SEC = int(CFG.get("retry_after_failure_min", 10)) * 60
_FAILED = {}      # key -> (time of last failed attempt, exception)
STALE = set()     # keys currently showing saved (old) data after a failed refresh


def cached(key, max_age_sec, fn, after=None):
    """Return cached data if fresh enough; otherwise refetch.
    If `after` is another cache key, the data also counts as out of date as soon as that one has been
    refreshed since (used to refresh pollen and air quality together with the weather).
    On failure: keep showing the last good data, and don't retry for RETRY_SEC
    (so an outage doesn't stall rendering with repeated timeouts)."""
    now = time.time()
    hit = _CACHE.get(key)
    if hit and after in _CACHE and _CACHE[after][0] > hit[0]:
        hit = (hit[0], hit[1], True)          # the weather moved on: refetch, but keep this as the fallback
    elif hit and now - hit[0] < max_age_sec:
        return hit[1]
    fail = _FAILED.get(key)
    if fail and now - fail[0] < RETRY_SEC:      # recently failed: don't hammer the network
        if hit:
            return hit[1]
        raise fail[1].with_traceback(None)   # a fresh traceback each time would grow without bound
    try:
        val = fn()
    except Exception as e:
        _FAILED[key] = (now, e)
        log_error(f"fetch {key[0]}", e)
        if hit:
            STALE.add(key)
            return hit[1]
        raise
    _CACHE[key] = (now, val)
    _FAILED.pop(key, None)
    STALE.discard(key)
    return val


WEATHER_SEC = int(CFG.get("weather_refresh_min", 180)) * 60
CAL_SEC = int(CFG.get("calendar_refresh_min", 120)) * 60


def get_weather(lat, lon, tz):
    return cached(("wx", lat, lon), WEATHER_SEC, lambda: _fetch_weather(lat, lon, tz))


def _fetch_weather(lat, lon, tz):
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat, "longitude": lon, "timezone": tz,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_gusts_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "forecast_days": 4,
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


POLLEN_KEY = str(CFG.get("pollen_api_key", "")).strip()      # Google Maps Pollen API key (optional)
POLLEN_CITY = str(CFG.get("pollen_city", CITIES[0]["name"])).strip().lower()
# Where the pollen line comes from: "melbournepollen" (the Melbourne Pollen website, grass level for today),
# "google" (Google Pollen API, needs pollen_api_key), or "" (default: Google if a key is set, otherwise off).
POLLEN_SOURCE = str(CFG.get("pollen_source", "")).strip().lower() or ("google" if POLLEN_KEY else "")
if POLLEN_SOURCE == "google" and not POLLEN_KEY:
    POLLEN_SOURCE = ""
POLLEN_ON = POLLEN_SOURCE in ("google", "melbournepollen")
POLLEN_SEC = int(CFG.get("pollen_refresh_min", CFG.get("weather_refresh_min", 180))) * 60   # same rhythm as the weather
_POLLEN_LEVEL = {"VERY_LOW": "V.low", "LOW": "Low", "MODERATE": "Mod", "HIGH": "High", "VERY_HIGH": "V.high"}


def get_pollen(lat, lon):
    return cached(("pollen", lat, lon), POLLEN_SEC, lambda: _fetch_pollen(lat, lon), after=("wx", lat, lon))


def _fetch_pollen(lat, lon):
    r = requests.get(
        "https://pollen.googleapis.com/v1/forecast:lookup",
        params={"location.latitude": lat, "location.longitude": lon, "days": 3},
        headers={"X-Goog-Api-Key": POLLEN_KEY},      # in a header, so the key never shows up in a URL or log
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def pollen_lines(data, today):
    """Pollen text for the given date, as up to two short lines (['Pollen: Grass Mod', 'Tree Low · Weed Low']).
    Returns None if the forecast doesn't cover that date."""
    for day in data.get("dailyInfo", []):
        dd = day.get("date") or {}
        try:
            if dt.date(dd["year"], dd["month"], dd["day"]) != today:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        parts = []
        for t in day.get("pollenTypeInfo", []):
            lvl = (t.get("indexInfo") or {}).get("category", "").upper().replace(" ", "_")
            if t.get("code") in ("GRASS", "TREE", "WEED") and lvl in _POLLEN_LEVEL:
                parts.append(f"{t['code'].title()} {_POLLEN_LEVEL[lvl]}")
        if not parts:
            return ["Pollen: none in season"]
        return ["Pollen: " + parts[0]] + ([" · ".join(parts[1:])] if len(parts) > 1 else [])
    return None


AQI_CITY = str(CFG.get("aqi_city", CITIES[1]["name"])).strip().lower()   # "" turns the air-quality line off
_AQI_BANDS = ((50, "Good"), (100, "Moderate"), (150, "Unhealthy (sensitive)"), (200, "Unhealthy"),
              (300, "Very unhealthy"), (10 ** 9, "Hazardous"))


def get_aqi(lat, lon):
    return cached(("aqi", lat, lon), WEATHER_SEC, lambda: _fetch_aqi(lat, lon), after=("wx", lat, lon))


def _fetch_aqi(lat, lon):
    # Open-Meteo's air-quality feed is free, needs no key and covers the whole world (CAMS global model, ~45 km grid).
    r = requests.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={"latitude": lat, "longitude": lon, "current": "us_aqi"},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def aqi_line(data):
    """'AQI 212 · Very unhealthy' (US scale), or None if the feed has no value."""
    v = (data.get("current") or {}).get("us_aqi")
    if v is None:
        return None
    v = round(v)
    return f"AQI {v} · " + next(name for limit, name in _AQI_BANDS if v <= limit)


MP_URL = "https://www.melbournepollen.com.au/"
_MP_LEVEL_RE = re.compile(r'id="plevel"[^>]*>\s*([A-Za-z]+)\s*<', re.IGNORECASE)
_MP_DATE_RE = re.compile(r'id="pdate"[^>]*>\s*([^<]+?)\s*<', re.IGNORECASE)
_MP_SHORT = {"low": "Low", "moderate": "Mod", "high": "High", "extreme": "Extreme"}
_MP_WARNED = []


def get_melbournepollen(city):
    return cached(("mp",), POLLEN_SEC, _fetch_melbournepollen, after=("wx", city["lat"], city["lon"]))


def _fetch_melbournepollen():
    # One plain page request every few hours, same as opening the site in a browser.
    r = requests.get(MP_URL, timeout=20, headers={"User-Agent": "kindle-dashboard (personal use)"})
    r.raise_for_status()
    return r.text


def mp_lines(html, today):
    """['Pollen: Grass High'] from the Melbourne Pollen home page, if the page is showing today's forecast.
    Returns None if the page is for another date (e.g. out of season) or its layout is not what we expect."""
    lvl, date = _MP_LEVEL_RE.search(html), _MP_DATE_RE.search(html)
    if not (lvl and date and lvl.group(1).lower() in _MP_SHORT):
        if not _MP_WARNED:      # say so once, not every minute
            _MP_WARNED.append(1)
            log_error("pollen", ValueError("Melbourne Pollen page layout not recognised - pollen line left out"))
        return None
    try:
        page_day = dt.datetime.strptime(date.group(1).strip(), "%A, %B %d, %Y").date()
    except ValueError:
        return None
    if page_day != today:
        return None
    return ["Pollen: Grass " + _MP_SHORT[lvl.group(1).lower()]]


def pollen_text(city, today):
    """Pollen lines for this city from the chosen source, or None."""
    if POLLEN_SOURCE == "melbournepollen":
        return mp_lines(get_melbournepollen(city), today)
    if POLLEN_SOURCE == "google":
        return pollen_lines(get_pollen(city["lat"], city["lon"]), today)
    return None


def get_events(now):
    url = CFG.get("ics_url", "").strip()
    if not url:
        return None
    import icalendar
    import recurring_ical_events

    def _fetch_ics():
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        return r.content

    raw = cached(("ics", url), CAL_SEC, _fetch_ics)
    cal = icalendar.Calendar.from_ical(raw)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=1)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        s = ev.get("DTSTART").dt
        allday = not isinstance(s, dt.datetime)
        if not allday:
            s = s.astimezone(TZ) if s.tzinfo else s.replace(tzinfo=TZ)
        out.append((allday, s, str(ev.get("SUMMARY", "(no title)"))))
    out.sort(key=lambda e: (not e[0], e[1] if not e[0] else start))
    return out


def get_quote(now):
    path = os.path.join(HERE, "quotes.txt")
    try:
        with open(path, encoding="utf-8") as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    except OSError:
        lines = []
    if not lines:
        return "", ""
    rng = random.Random(now.strftime("%Y%m%d"))  # same quote all day; not security-sensitive
    q = rng.choice(lines)  # nosec B311
    text, _, author = q.partition("|")
    return text.strip(), author.strip()


# ---------- drawing helpers ----------
def wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def ellipsize(draw, text, font, width):
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def rule(d, y):
    d.line([(30, y), (W - 30, y)], fill=0, width=2)


# ---------- render ----------
M = 30
COLW = (W - M * 2 - 40) // 2
COLS = [M, M + COLW + 40]


@functools.lru_cache(maxsize=1)
def clock_size():
    """One clock size for both columns: widest time + AM/PM must fit the column."""
    d = ImageDraw.Draw(Image.new("L", (1, 1), 255))
    clk = 76
    while True:
        _fb, _fa = _font(SANS_B, clk), _font(SANS_B, max(18, clk // 3))
        _w = d.textlength("00:00", font=_fb) + (10 + d.textlength("PM", font=_fa) if not CLOCK_24H else 0)
        if _w <= COLW or clk <= 40:
            return clk
        clk -= 2


def draw_clocks(d, now):
    """The parts that change every minute: each city's time and date.
    They sit on blank space left by draw_static(), so they can be redrawn per frame."""
    if not SHOW_CLOCK:
        if not SHOW_DATE:
            return
        sz = 44
        while sz > 24 and d.textlength("Wed 30 Sep", font=_font(SANS_B, sz)) > COLW:
            sz -= 2
        f_day = _font(SANS_B, sz)
        for x, city in zip(COLS, CITIES[:2]):
            d.text((x, 62), now.astimezone(ZoneInfo(city["tz"])).strftime("%a %d %b"), font=f_day, fill=0)
        return
    CLK = clock_size()
    f_big, f_ap, f_date = _font(SANS_B, CLK), _font(SANS_B, max(18, CLK // 3)), _font(SANS, 22)
    for x, city in zip(COLS, CITIES[:2]):
        cnow = now.astimezone(ZoneInfo(city["tz"]))
        ttxt, tsuf = clock_parts(cnow)
        d.text((x, 40 + (76 - CLK) // 2), ttxt, font=f_big, fill=0)
        if tsuf:
            d.text((x + d.textlength(ttxt, font=f_big) + 10, 40 + (76 - CLK) // 2 + int(CLK * 0.62)), tsuf, font=f_ap, fill=0)
        d.text((x, 130), cnow.strftime("%a %d %b"), font=f_date, fill=60)


# ---------- weather strip: icons, crisp text, 3-day chart ----------
def T(d, xy, text, font, fill=0, anchor=None):
    """d.text(), but small text is drawn without anti-aliasing (pure black pixels) so it stays sharp on e-ink."""
    crisp = CRISP and getattr(font, "size", 99) <= CRISP_MAX_PX
    old = d.fontmode
    if crisp:
        d.fontmode, fill = "1", 0
    try:
        d.text(xy, text, font=font, fill=fill, anchor=anchor)
    finally:
        d.fontmode = old


def icon_kind(code):
    """Which drawn icon goes with a WMO weather code."""
    if code in (0, 1):
        return "sun"
    if code == 2:
        return "partly"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    return "cloud"


def _cloud(d, cx, cy, s=1.0):
    def e(x0, y0, x1, y1):
        d.ellipse([cx + x0 * s, cy + y0 * s, cx + x1 * s, cy + y1 * s], fill=255, outline=0, width=3)
    e(-22, -4, 0, 16); e(-8, -14, 14, 10); e(2, -2, 24, 16)
    d.rectangle([cx - 12 * s, cy + 2 * s, cx + 14 * s, cy + 14 * s], fill=255)
    d.line([(cx - 12 * s, cy + 16 * s), (cx + 14 * s, cy + 16 * s)], fill=0, width=3)


def _sun(d, cx, cy, r, ray0, ray1):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=0, width=3)
    for a in range(0, 360, 45):
        c, sn = math.cos(math.radians(a)), math.sin(math.radians(a))
        d.line([(cx + ray0 * c, cy + ray0 * sn), (cx + ray1 * c, cy + ray1 * sn)], fill=0, width=3)


def draw_icon(d, kind, cx, cy, pct=None):
    """~60x60 icon centred on (cx, cy). Wet icons carry the chance of precipitation inside the cloud."""
    if kind == "sun":
        _sun(d, cx, cy, 11, 16, 22)
    elif kind == "partly":
        _sun(d, cx - 10, cy - 10, 8, 12, 17)
        _cloud(d, cx + 5, cy + 2, 1.15)
    elif kind == "cloud":
        _cloud(d, cx, cy - 4, 1.5)
    elif kind == "fog":
        _cloud(d, cx, cy - 14, 1.1)
        for i, yy in enumerate((10, 18, 26)):
            d.line([(cx - 24 + i * 4, cy + yy), (cx + 24 - i * 4, cy + yy)], fill=0, width=3)
    else:   # rain / snow / storm: big cloud with the % inside, weather symbols underneath
        _cloud(d, cx, cy - 12, 1.45)
        if pct is not None:
            T(d, (cx + 2, cy - 1), f"{pct}%", _font(SANS_B, 13), anchor="mm")
        if kind == "rain":
            for dx in (-14, 0, 14):
                d.line([(cx + dx, cy + 16), (cx + dx - 4, cy + 25)], fill=0, width=3)
        elif kind == "snow":
            for dx in (-14, 0, 14):
                d.line([(cx + dx - 4, cy + 21), (cx + dx + 4, cy + 21)], fill=0, width=2)
                d.line([(cx + dx, cy + 17), (cx + dx, cy + 25)], fill=0, width=2)
        else:   # storm: lightning bolt
            d.line([(cx + 5, cy + 14), (cx - 4, cy + 23), (cx + 3, cy + 23), (cx - 6, cy + 33)], fill=0, width=3)


def draw_weather_strip(d, now, x, city):
    """One city's weather: name, current conditions, then a 3-day chart (icon, high/low lines)."""
    f_name, f_temp, f_cond = _font(SANS_B, 11), _font(SANS_B, 29), _font(SANS_B, 12)
    f_sm, f_smb = _font(SANS, 10), _font(SANS_B, 10)
    T(d, (x, 16), city["name"].upper(), f_name)
    try:
        w = get_weather(city["lat"], city["lon"], city["tz"])
        c, dly = w["current"], w["daily"]
        times = dly["time"]
        today = now.date().isoformat()   # frames for later dates (after midnight) must not show yesterday's numbers
        i0 = times.index(today) if today in times[:len(times) - 2] else 0
        gust = c.get("wind_gusts_10m")
        wind = f"gusts {round(gust)} km/h" if gust is not None else f"wind {round(c['wind_speed_10m'])} km/h"
        T(d, (x, 34), f"{round(c['temperature_2m'])}°", f_temp)
        T(d, (x, 68), ellipsize(d, WMO.get(c["weather_code"], "—"), f_cond, COLW), f_cond)
        T(d, (x, 84), ellipsize(d, f"Feels {round(c['apparent_temperature'])}° · {wind}", f_sm, COLW), f_sm)
        d.line([(x, 102), (x + COLW, 102)], fill=200, width=1)
        hi = [round(dly["temperature_2m_max"][i0 + k]) for k in range(3)]
        lo = [round(dly["temperature_2m_min"][i0 + k]) for k in range(3)]
        lo_t, span = min(lo) - 1, max(max(hi) + 1 - (min(lo) - 1), 1)
        Y = lambda t: 232 - (t - lo_t) / span * 26
        cw = COLW / 3
        cxs = [x + cw * (k + 0.5) for k in range(3)]
        for k in range(3):
            label = "Today" if k == 0 else dt.date.fromisoformat(times[i0 + k]).strftime("%a")
            T(d, (cxs[k], 107), label, f_smb if k == 0 else f_sm, anchor="mm")
            pop = dly["precipitation_probability_max"][i0 + k]
            draw_icon(d, icon_kind(dly["weather_code"][i0 + k]), cxs[k], 153, None if pop is None else round(pop))
        hp = [(cxs[k], Y(hi[k])) for k in range(3)]
        lp = [(cxs[k], Y(lo[k])) for k in range(3)]
        d.line(hp, fill=0, width=4)
        d.line(lp, fill=130, width=3)
        for k in range(3):
            for (px, py), val, up in ((hp[k], hi[k], True), (lp[k], lo[k], False)):
                d.ellipse([px - 4, py - 4, px + 4, py + 4], fill=0)
                T(d, (px, py - 11 if up else py + 11), f"{val}°", f_smb if up else f_sm, anchor="mm")
    except Exception as e:
        if not isinstance(e, requests.RequestException):
            log_error("weather", e)
        T(d, (x, 36), ellipsize(d, f"Weather unavailable ({type(e).__name__})", f_sm, COLW), f_sm)
        return
    # One extra line under the chart: pollen and/or air quality, for the cities they are set up for.
    name, line = city["name"].strip().lower(), None
    try:
        if POLLEN_ON and name == POLLEN_CITY:
            parts = pollen_text(city, now.date())
            line = " · ".join(parts) if parts else None
        if line is None and AQI_CITY and name == AQI_CITY:
            line = aqi_line(get_aqi(city["lat"], city["lon"]))
    except Exception as e:          # no key / quota / offline: just leave the line out
        if not isinstance(e, requests.RequestException):
            log_error("air", e)
    if line:
        T(d, (x, 256), ellipsize(d, line, f_sm, COLW), f_sm)


def draw_static(d, now, footer):
    """Everything except the clocks: city names, weather, calendar, quote, footer."""
    wx_rule = WX_BOTTOM if STRIP else 385      # the line between the weather and the calendar
    d.line([(W // 2, 20), (W // 2, wx_rule - 12 if STRIP else 370)], fill=0, width=1)
    f_city = _font(SANS_B, 22)
    f_small = _font(SANS, 20)
    # Where the weather starts depends on what is drawn above it (clock, date, or nothing).
    if SHOW_CLOCK:
        y, f_temp, f_cond, offs = 180, _font(SANS_B, 60), _font(SANS_B, 24), (74, 106, 134, 162)
    elif SHOW_DATE:
        y, f_temp, f_cond, offs = 130, _font(SANS_B, 60), _font(SANS_B, 24), (74, 106, 134, 162, 190)
    else:
        y, f_temp, f_cond, offs = 62, _font(SANS_B, 76), _font(SANS_B, 28), (96, 134, 164, 194, 224)
    days = max(1, min(FORECAST_DAYS, len(offs) - 2))   # today + the days after it that fit
    for x, city in zip(COLS, CITIES[:2]):
        if STRIP:
            draw_weather_strip(d, now, x, city)
            continue
        d.text((x, 16), city["name"].upper(), font=f_city, fill=0)
        try:
            w = get_weather(city["lat"], city["lon"], city["tz"])
            c, dly = w["current"], w["daily"]
            today = now.date().isoformat()   # frames for later dates (after midnight) must not show yesterday's numbers
            times = dly["time"]
            i0 = times.index(today) if today in times[:len(times) - (days - 1)] else 0
            d.text((x, y), f"{round(c['temperature_2m'])}°", font=f_temp, fill=0)
            d.text((x, y + offs[0]), ellipsize(d, WMO.get(c["weather_code"], "—"), f_cond, COLW), font=f_cond, fill=0)
            d.text((x, y + offs[1]),
                   ellipsize(d, f"Feels {round(c['apparent_temperature'])}° · {round(c['wind_speed_10m'])} km/h", f_small, COLW),
                   font=f_small, fill=60)
            d.text((x, y + offs[2]),
                   ellipsize(d, f"Today {round(dly['temperature_2m_min'][i0])}–{round(dly['temperature_2m_max'][i0])}° · "
                                f"Rain {dly['precipitation_probability_max'][i0]}%", f_small, COLW),
                   font=f_small, fill=0)
            for k in range(1, days):
                tm = dt.date.fromisoformat(times[i0 + k])
                d.text((x, y + offs[2 + k]),
                       ellipsize(d, f"{tm.strftime('%a')} {round(dly['temperature_2m_min'][i0 + k])}–{round(dly['temperature_2m_max'][i0 + k])}° · "
                                    f"Rain {dly['precipitation_probability_max'][i0 + k]}%", f_small, COLW),
                       font=f_small, fill=90 if k == 1 else 110)
        except Exception as e:
            if not isinstance(e, requests.RequestException):
                log_error("weather", e)
            d.text((x, y), ellipsize(d, f"Weather unavailable ({type(e).__name__})", f_small, COLW), font=f_small, fill=0)
            continue
        # Pollen (only for the one city it is set up for), under the forecast, if there is room above the rule.
        if POLLEN_ON and city["name"].strip().lower() == POLLEN_CITY:
            py = y + offs[1 + days] + 30
            try:
                lines = pollen_text(city, now.date()) or []
            except Exception as e:      # no key / quota / offline: just leave the lines out
                if not isinstance(e, requests.RequestException):
                    log_error("pollen", e)
                lines = []
            f_pol = _font(SANS, 18)
            for line in lines:
                if py + 24 > 380:       # no room left above the rule
                    break
                d.text((x, py), ellipsize(d, line, f_pol, COLW), font=f_pol, fill=0)
                py += 24
    rule(d, wx_rule)

    # Calendar: two columns. Events whose title starts with split_prefix (e.g. "T:")
    # go in the second column, with the prefix removed.
    prefix = CFG.get("split_prefix", "T:")
    heads = ["EVENTS", CFG.get("split_label", "TO DO")]
    cal_head, cal_y0 = wx_rule + 15, wx_rule + 53      # heading row, first event row
    max_ev = max(1, (625 - cal_y0) // 34)              # as many rows as fit above the quote
    d.line([(W // 2, cal_head), (W // 2, 625)], fill=0, width=1)
    f_ev, f_time, f_hd = _font(SANS, 22), _font(SANS_B, 22), _font(SANS_B, 22)
    TIMEW = int(d.textlength("00:00" if CLOCK_24H else "12:30pm", font=f_time)) + 10
    for x, h in zip(COLS, heads):
        d.text((x, cal_head), h, font=f_hd, fill=0)
    try:
        events = get_events(now)
        if events is None:
            d.text((M, cal_y0), "Calendar not set up (add ics_url to config.json)", font=_font(SANS, 20), fill=60)
        else:
            main, split = [], []
            for allday, s, title in events:
                if prefix and title.strip().lower().startswith(prefix.lower()):
                    split.append((allday, s, title.strip()[len(prefix):].strip() or "(no title)"))
                else:
                    main.append((allday, s, title))
            for x, items in zip(COLS, (main, split)):
                y = cal_y0
                if not items:
                    d.text((x, y), "Nothing today", font=f_ev, fill=110)
                    continue
                shown = items[:max_ev]
                for allday, s, title in shown:
                    label = "All day" if allday else clock_short(s)
                    if allday:
                        d.text((x, y), ellipsize(d, title, f_ev, COLW), font=f_ev, fill=0)
                    else:
                        d.text((x, y), label, font=f_time, fill=0)
                        d.text((x + TIMEW, y), ellipsize(d, title, f_ev, COLW - TIMEW), font=f_ev, fill=0)
                    y += 34
                if len(items) > len(shown):
                    d.text((x, y), f"+{len(items) - len(shown)} more", font=_font(SANS, 18), fill=90)
    except Exception as e:
        if not isinstance(e, requests.RequestException):   # fetch errors are already logged by cached()
            log_error("calendar", e)
        d.text((M, cal_y0), f"Calendar unavailable ({type(e).__name__})", font=_font(SANS, 20), fill=0)
    rule(d, 640)

    # Quote
    text, author = get_quote(now)
    fq = _font(SERIF_I, 24)
    lines = wrap(d, f"“{text}”", fq, W - M * 2)[:3]
    y = 655
    for l in lines:
        d.text((M, y), l, font=fq, fill=0)
        y += 32
    if author:
        d.text((W - M - d.textlength(f"— {author}", font=_font(SANS, 20)), y + 2),
               f"— {author}", font=_font(SANS, 20), fill=60)

    # Footer
    T(d, (M, H - 26), footer, _font(SANS, 16), 40)



def footer_text(now, battery=None):
    footer = f"Updated {clock_short(now)}"
    if battery is not None:
        footer += f"  ·  Kindle battery {battery}%"
    if any(k[0] not in ("pollen", "aqi", "mp") for k in STALE):   # a failed pollen/air-quality fetch isn't "offline"
        footer += "  ·  offline: showing saved data"
    return footer


def render():
    """Render the live dashboard to dash.png (what you see when you open /dash.png)."""
    now = dt.datetime.now(TZ)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    draw_static(d, now, footer_text(now))
    draw_clocks(d, now)
    tmp = OUT + ".tmp.png"
    img.save(tmp, "PNG")
    os.replace(tmp, OUT)


# ---------- Kindle battery-saving bundle ----------
# The Kindle connects only every sync_every_hours. Each sync downloads one full-screen
# frame per minute until the next sync (plus clock_margin_min of spare frames in case a
# sync fails), so it can show the right time each minute and sleep with Wi-Fi off.
SYNC_HOURS = min(24, max(1, int(CFG.get("sync_every_hours", 6))))
MARGIN_MIN = min(720, max(0, int(CFG.get("clock_margin_min", 120))))
FULL_REFRESH_MIN = max(0, int(CFG.get("full_refresh_every_min", 60)))
KINDLE_RETRY_MIN = max(5, int(CFG.get("kindle_retry_min", 15)))
# show_clock=false: no clock on the screen (just the date), so only one frame per frame_step_min
# (default 30) is needed. Far less to download and the Kindle wakes only every 30 minutes.
SHOW_CLOCK = bool(CFG.get("show_clock", True))
SHOW_DATE = bool(CFG.get("show_date", SHOW_CLOCK))   # only matters when the clock is off
FORECAST_DAYS = max(1, min(3, int(CFG.get("forecast_days", 3))))   # today + 2 more (the clock layout has room for 2)
FRAME_STEP = int(CFG.get("frame_step_min", 1 if SHOW_CLOCK else 30))
if FRAME_STEP < 1 or 60 % FRAME_STEP:
    FRAME_STEP = 1 if SHOW_CLOCK else 30
MAX_FRAMES = 2000
PART_FRAMES = 40   # frames per download part (~0.7 MB): small parts survive a slow Kindle Wi-Fi
GREY16 = [(v * 15 + 127) // 255 * 17 for v in range(256)]   # e-ink shows 16 greys
# New weather look: current conditions + a 3-day high/low chart with drawn icons. Only used when the clock and
# date are both off (they need the room); set "weather_style": "text" to keep the older text-only look.
STRIP = str(CFG.get("weather_style", "strip")).lower() == "strip" and not SHOW_CLOCK and not SHOW_DATE
CRISP = bool(CFG.get("crisp_text", True))   # small text drawn without anti-aliasing: sharper on e-ink
CRISP_MAX_PX = 20                           # text up to this size is "small"
WX_BOTTOM = 280                             # y of the line under the weather in the strip layout

_BUNDLE_LOCK = threading.Lock()
_BUNDLE = {}   # {"id": int, "start": int, "frames": int, "next_sync": int, "parts": [tar bytes, ...]}


DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
AFTER_WIFI_MIN = max(0, int(CFG.get("sync_after_wifi_on_min", 30)))   # router boot time


def _parse_wifi_off(rules):
    """config "wifi_off": [{"start_days": ["Sun", ...], "from": "22:00", "to": "06:00"}, ...]
    start_days = the day each off period STARTS (22:00 Sunday -> 06:00 Monday is "Sun")."""
    out = []
    for r in rules or []:
        days = {DAY_NAMES.index(d[:3].title()) for d in r.get("start_days", [])}
        f = dt.time.fromisoformat(r["from"])
        t = dt.time.fromisoformat(r["to"])
        out.append((days, f, t))
    return out


WIFI_OFF = _parse_wifi_off(CFG.get("wifi_off"))


def wifi_off_windows(now, days_ahead=3):
    """Merged (start, end) datetimes when home Wi-Fi is off, from yesterday to days_ahead."""
    wins = []
    for k in range(-1, days_ahead + 1):
        day = (now + dt.timedelta(days=k)).date()
        for days, f, t in WIFI_OFF:
            if day.weekday() in days:
                st = dt.datetime.combine(day, f, tzinfo=TZ)
                en = dt.datetime.combine(day, t, tzinfo=TZ)
                if en <= st:
                    en += dt.timedelta(days=1)
                wins.append((st, en))
    wins.sort()
    merged = []
    for st, en in wins:
        if merged and st <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], en))
        else:
            merged.append((st, en))
    return merged


def next_sync_after(now):
    """Next sync time: every SYNC_HOURS from 00:01 local time, so the date and 'today'
    (calendar, quote) roll over right after midnight. A sync that falls while the Wi-Fi
    is off moves to just after it comes back. Always at least 5 minutes away."""
    wins = wifi_off_windows(now)
    day0 = now.replace(hour=0, minute=1, second=0, microsecond=0)
    times = [day0 + dt.timedelta(hours=k * SYNC_HOURS) for k in range(0, 24 // SYNC_HOURS + 1)]
    times = [t for t in times if t < day0 + dt.timedelta(days=1)]
    times = [t + dt.timedelta(days=k) for k in range(3) for t in times]   # wall-clock: DST-safe
    soon_ts = now.timestamp() + 300   # absolute time: wall-clock arithmetic is wrong across DST changes
    for t in times:
        for st, en in wins:
            if st <= t < en + dt.timedelta(minutes=AFTER_WIFI_MIN):
                t = en + dt.timedelta(minutes=AFTER_WIFI_MIN)
        if t.timestamp() > soon_ts:
            return t
    return times[-1]


def build_bundle(battery=None):
    """Render one frame per minute from now until the next sync + margin, as a tar of PNGs."""
    t0 = time.time()
    key = int(t0 // 60)
    start = key // FRAME_STEP * FRAME_STEP   # first frame: this minute, or the last frame_step boundary before it
    with _BUNDLE_LOCK:
        if _BUNDLE.get("id") == key:   # one bundle per minute whatever the battery value, so part sizes never change under a client
            return dict(_BUNDLE)   # same minute: reuse (cheap protection against repeat requests)
        now = dt.datetime.fromtimestamp(t0, TZ)
        nxt = next_sync_after(now)
        n = min(MAX_FRAMES, int((nxt.timestamp() + MARGIN_MIN * 60 - start * 60) // (60 * FRAME_STEP)) + 1)
        footer = footer_text(now, battery)
        statics = {}
        parts = []
        buf = tar = None
        for i in range(n):
            if i % PART_FRAMES == 0:
                if tar:
                    tar.close()
                    parts.append(buf.getvalue())
                buf = io.BytesIO()
                tar = tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT)
            t = dt.datetime.fromtimestamp((start + i * FRAME_STEP) * 60, TZ)
            if t.date() not in statics:          # calendar/quote are per day
                base = Image.new("L", (W, H), 255)
                draw_static(ImageDraw.Draw(base), t, footer)
                statics[t.date()] = base
            img = statics[t.date()].copy()
            draw_clocks(ImageDraw.Draw(img), t)
            png = io.BytesIO()
            img.point(GREY16).save(png, "PNG")
            data = png.getvalue()
            info = tarfile.TarInfo(f"f{i:04d}.png")
            info.size, info.mtime, info.mode = len(data), int(t0), 0o644
            tar.addfile(info, io.BytesIO(data))
        tar.close()
        parts.append(buf.getvalue())
        quiet = [(int(a.timestamp()), int(b.timestamp())) for a, b in wifi_off_windows(now) if b > now]
        _BUNDLE.clear()
        _BUNDLE.update(id=key, start=start, battery=battery, frames=n, next_sync=int(nxt.timestamp()),
                       quiet=quiet, parts=parts)
        print(now.strftime("%H:%M:%S"), f"[kindle] built {n} frames in {len(parts)} parts ({sum(map(len, parts)) // 1024} KB) "
              f"in {time.time() - t0:.1f}s, next sync {nxt.strftime('%a %H:%M')}", flush=True)
        return dict(_BUNDLE)


def manifest_text(b):
    """Plain key=value lines; the Kindle reads only digits from them (never executes them)."""
    return "".join(f"{k}={v}\n" for k, v in [
        ("version", 1),
        ("id", b["id"]),
        ("server_epoch", int(time.time())),   # lets the Kindle correct its own clock
        ("start_minute", b["start"]),
        ("frame_step", FRAME_STEP),
        ("frames", b["frames"]),
        ("next_sync", b["next_sync"]),
        ("retry_sec", KINDLE_RETRY_MIN * 60),
        ("full_refresh_min", FULL_REFRESH_MIN),
        ("after_wifi_sec", AFTER_WIFI_MIN * 60),
    ] + [("part", f"{k}-{len(t)}") for k, t in enumerate(b["parts"])] + [("quiet", f"{a}-{c}") for a, c in b["quiet"]]   # Wi-Fi off: don't retry in these
    ).encode("ascii")


def _int_param(q, name, lo, hi):
    try:
        v = int(q.get(name, [""])[0])
    except ValueError:
        return None
    return v if lo <= v <= hi else None


# ---------- server ----------
class Handler(http.server.BaseHTTPRequestHandler):
    """Serves only generated content: the live PNG, and the Kindle sync manifest + frames.
    No file-system paths come from the request, no listings.
    Unsupported methods (POST, PUT, ...) get 501 from BaseHTTPRequestHandler."""
    server_version = "dash"
    sys_version = ""
    timeout = 60  # seconds; drops idle clients, but is long enough for the Kindle's slow Wi-Fi

    def _reply(self, ctype, data, body_wanted):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body_wanted:
            mv = memoryview(data)    # chunked: the socket timeout then applies per chunk, not to the whole body
            for i in range(0, len(data), 16384):
                self.wfile.write(mv[i:i + 16384])

    def _send(self, body_wanted):
        try:
            parts = urlsplit(self.path)
        except ValueError:
            self.send_error(400)
            return
        path, q = parts.path, parse_qs(parts.query)
        if path in ("/dash.png", "/"):
            try:
                with open(OUT, "rb") as f:
                    data = f.read()
            except OSError:
                self.send_error(503, "Not rendered yet")
                return
            self._reply("image/png", data, body_wanted)
        elif path == "/kindle/ping":
            # tiny answer the Kindle uses to find this server if its address changes
            self._reply("text/plain; charset=us-ascii", b"kindle-dashboard\n", body_wanted)
        elif path == "/kindle/manifest.txt":
            if not body_wanted:
                self.send_error(405)   # building frames is work: GET only
                return
            try:
                b = build_bundle(_int_param(q, "batt", 0, 100))
            except Exception as e:
                log_error("kindle bundle", e)
                self.send_error(500)
                return
            self._reply("text/plain; charset=us-ascii", manifest_text(b), True)
        elif path == "/kindle/frames.tar":
            with _BUNDLE_LOCK:
                b = dict(_BUNDLE)
            k = _int_param(q, "p", 0, 10**6)
            if not b or _int_param(q, "id", 0, 10**12) != b["id"] or k is None or k >= len(b["parts"]):
                self.send_error(409, "Stale id or bad part: fetch the manifest again")
                return
            self._reply("application/x-tar", b["parts"][k], body_wanted)
        else:
            self.send_error(404)

    def do_GET(self):
        try:
            self._send(True)
        except (BrokenPipeError, ConnectionResetError):
            pass   # the client went away mid-download

    def do_HEAD(self):
        try:
            self._send(False)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        # Escape control characters so a crafted request line can't inject terminal codes.
        line = (fmt % args).encode("ascii", "backslashreplace").decode("ascii")
        line = "".join(c if c.isprintable() else repr(c)[1:-1] for c in line)
        print(dt.datetime.now(TZ).strftime("%H:%M:%S"), self.client_address[0], line, flush=True)


def render_loop():
    every = int(CFG.get("render_every_sec", 60))
    while True:
        try:
            render()
        except Exception as e:
            log_error("render", e)
        time.sleep(every)


def lan_ip():
    """Best guess at this machine's LAN address, for the start-up message only.
    A UDP 'connect' sends no packets; it just asks the OS which interface it would use."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))  # TEST-NET-1 (RFC 5737): never routed, nothing is sent
        return s.getsockname()[0]
    except OSError:
        return "<this-machine-ip>"
    finally:
        s.close()


if __name__ == "__main__":
    port = int(CFG.get("port", 8765))
    print(f"\nDashboard ready. Kindle URL:  http://{lan_ip()}:{port}/dash.png\n"
          f"Preview it in your browser at the same address. Ctrl+C to stop.\n", flush=True)
    threading.Thread(target=render_loop, daemon=True).start()   # first render happens immediately
    socketserver.TCPServer.allow_reuse_address = True
    # 0.0.0.0 = reachable from your LAN, which the Kindle needs. Never port-forward this. See SECURITY.md.
    bind = CFG.get("bind", "0.0.0.0")  # nosec B104
    with http.server.ThreadingHTTPServer((bind, port), Handler) as srv:
        srv.serve_forever()
