"""
Kindle 4 e-ink dashboard renderer.

Renders a 600x800 greyscale PNG (two cities' time + weather, today's calendar split
into two columns, a quote of the day) and serves ONLY that image on your local
network at http://<this-machine-ip>:<port>/dash.png

Run:   python dashboard.py
Needs: pip install -r requirements.txt
Config: copy config.example.json to config.json and edit it (config.json is git-ignored).
"""
import datetime as dt
import http.server
import json
import os
import random
import re
import socket
import socketserver
import threading
import time
from urllib.parse import urlsplit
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


_CACHE = {}
_URL_RE = re.compile(r"https?://\S+")
_URLPATH_RE = re.compile(r"(url: )\S+", re.IGNORECASE)          # requests: "...with url: /path?query"
_PRIVATE_RE = re.compile(r"private-[0-9a-f]{8,}", re.IGNORECASE)  # Google secret iCal token


def redact(text):
    """Remove anything that could reveal the secret calendar URL from a message."""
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


def cached(key, max_age_sec, fn):
    """Return cached data if fresh enough; otherwise refetch.
    On failure: keep showing the last good data, and don't retry for RETRY_SEC
    (so an outage doesn't stall rendering with repeated timeouts)."""
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < max_age_sec:
        return hit[1]
    fail = _FAILED.get(key)
    if fail and now - fail[0] < RETRY_SEC:      # recently failed: don't hammer the network
        if hit:
            return hit[1]
        raise fail[1]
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
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "forecast_days": 3,
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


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
    lines = [l.strip() for l in open(path, encoding="utf-8") if l.strip() and not l.startswith("#")]
    random.seed(now.strftime("%Y%m%d"))  # same quote all day; not security-sensitive
    q = random.choice(lines)  # nosec B311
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
def render():
    now = dt.datetime.now(TZ)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    M = 30

    # Two columns: city time + date on top, that city's weather below
    COLW = (W - M * 2 - 40) // 2
    cols = [M, M + COLW + 40]
    d.line([(W // 2, 20), (W // 2, 370)], fill=0, width=1)
    f_city, f_time, f_date = _font(SANS_B, 22), _font(SANS_B, 76), _font(SANS, 22)
    f_temp, f_cond, f_small = _font(SANS_B, 60), _font(SANS_B, 24), _font(SANS, 20)
    CLK = 76
    while True:  # one clock size for both columns: widest time + AM/PM must fit the column
        _fb, _fa = _font(SANS_B, CLK), _font(SANS_B, max(18, CLK // 3))
        _w = d.textlength("00:00", font=_fb) + (10 + d.textlength("PM", font=_fa) if not CLOCK_24H else 0)
        if _w <= COLW or CLK <= 40:
            break
        CLK -= 2
    for x, city in zip(cols, CITIES[:2]):
        ctz = ZoneInfo(city["tz"])
        cnow = now.astimezone(ctz)
        d.text((x, 16), city["name"].upper(), font=f_city, fill=0)
        ttxt, tsuf = clock_parts(cnow)
        f_big, f_ap = _font(SANS_B, CLK), _font(SANS_B, max(18, CLK // 3))
        d.text((x, 40 + (76 - CLK) // 2), ttxt, font=f_big, fill=0)
        if tsuf:
            d.text((x + d.textlength(ttxt, font=f_big) + 10, 40 + (76 - CLK) // 2 + int(CLK * 0.62)), tsuf, font=f_ap, fill=0)
        d.text((x, 130), cnow.strftime("%a %d %b"), font=f_date, fill=60)

        y = 180
        try:
            w = get_weather(city["lat"], city["lon"], city["tz"])
            c, dly = w["current"], w["daily"]
            d.text((x, y), f"{round(c['temperature_2m'])}°", font=f_temp, fill=0)
            d.text((x, y + 74), ellipsize(d, WMO.get(c["weather_code"], "—"), f_cond, COLW), font=f_cond, fill=0)
            d.text((x, y + 106),
                   ellipsize(d, f"Feels {round(c['apparent_temperature'])}° · {round(c['wind_speed_10m'])} km/h", f_small, COLW),
                   font=f_small, fill=60)
            d.text((x, y + 134),
                   ellipsize(d, f"Today {round(dly['temperature_2m_min'][0])}–{round(dly['temperature_2m_max'][0])}° · "
                                f"Rain {dly['precipitation_probability_max'][0]}%", f_small, COLW),
                   font=f_small, fill=0)
            tm = dt.date.fromisoformat(dly["time"][1])
            d.text((x, y + 162),
                   ellipsize(d, f"{tm.strftime('%a')} {round(dly['temperature_2m_min'][1])}–{round(dly['temperature_2m_max'][1])}° · "
                                f"Rain {dly['precipitation_probability_max'][1]}%", f_small, COLW),
                   font=f_small, fill=90)
        except Exception as e:
            if not isinstance(e, requests.RequestException):
                log_error("weather", e)
            d.text((x, y), ellipsize(d, f"Weather unavailable ({type(e).__name__})", f_small, COLW), font=f_small, fill=0)
    rule(d, 385)

    # Calendar: two columns. Events whose title starts with split_prefix (e.g. "T:")
    # go in the second column, with the prefix removed.
    prefix = CFG.get("split_prefix", "T:")
    heads = ["EVENTS", CFG.get("split_label", "TO DO")]
    d.line([(W // 2, 400), (W // 2, 625)], fill=0, width=1)
    f_ev, f_time, f_hd = _font(SANS, 22), _font(SANS_B, 22), _font(SANS_B, 22)
    TIMEW = int(d.textlength("00:00" if CLOCK_24H else "12:30pm", font=f_time)) + 10
    for x, h in zip(cols, heads):
        d.text((x, 400), h, font=f_hd, fill=0)
    try:
        events = get_events(now)
        if events is None:
            d.text((M, 438), "Calendar not set up (add ics_url to config.json)", font=_font(SANS, 20), fill=60)
        else:
            main, split = [], []
            for allday, s, title in events:
                if prefix and title.strip().lower().startswith(prefix.lower()):
                    split.append((allday, s, title.strip()[len(prefix):].strip() or "(no title)"))
                else:
                    main.append((allday, s, title))
            for x, items in zip(cols, (main, split)):
                y = 438
                if not items:
                    d.text((x, y), "Nothing today", font=f_ev, fill=110)
                    continue
                shown = items[:5]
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
        d.text((M, 438), f"Calendar unavailable ({type(e).__name__})", font=_font(SANS, 20), fill=0)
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
    footer = f"Updated {clock_short(now)}"
    if STALE:
        footer += "  ·  offline: showing saved data"
    d.text((M, H - 26), footer, font=_font(SANS, 16), fill=110)

    tmp = OUT + ".tmp.png"
    img.save(tmp, "PNG")
    os.replace(tmp, OUT)


# ---------- server ----------
class Handler(http.server.BaseHTTPRequestHandler):
    """Serves exactly one thing: the rendered PNG. No file-system access, no listings.
    Unsupported methods (POST, PUT, ...) get 501 from BaseHTTPRequestHandler."""
    server_version = "dash"
    sys_version = ""
    timeout = 10  # seconds; drops slow or idle clients so they can't tie up threads

    def _send(self, body_wanted):
        if self.path.split("?")[0] not in ("/dash.png", "/"):
            self.send_error(404)
            return
        try:
            with open(OUT, "rb") as f:
                data = f.read()
        except OSError:
            self.send_error(503, "Not rendered yet")
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body_wanted:
            self.wfile.write(data)

    def do_GET(self):
        self._send(True)

    def do_HEAD(self):
        self._send(False)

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
    with socketserver.ThreadingTCPServer((bind, port), Handler) as srv:
        srv.serve_forever()
