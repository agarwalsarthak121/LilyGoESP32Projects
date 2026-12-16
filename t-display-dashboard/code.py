# Desk dashboard for the LilyGO T-Display-S3 (CircuitPython 10)
# https://github.com/agarwalsarthak121/LilyGoESP32Projects
# Screens: weather + analog clock, Zerodha portfolio, market indices, live cricket,
# top news, and a dim analog clock at night.
# Weather layout inspired by VolosR/tDisplayS3WeatherStation.
# Weather/air: Open-Meteo (no key).  Portfolio: Kite Connect Personal API (free).
#
# settings.toml keys used (all strings, all optional except the Kite ones):
#   WEATHER_TOWN="Delhi"  WEATHER_LAT="28.61"  WEATHER_LON="77.21"
#   KITE_API_KEY="..."    KITE_API_SECRET="..."
#   SCREEN_SECONDS="15"   (how long each screen shows before rotating)
#   AUTO_ROTATE="off"     (screens change only when you press the KEY button;
#                          can also be switched from the board's web page)
#   CRICKET_API_KEY="..." (free key from cricketdata.org)
#   CRICKET_TEAM="India"  (optional: follow this team's live matches; several, comma separated)
#   CRICKET_EVERY="300"   (seconds between score updates while a match is live)
#
#   FMP_API_KEY="..."     (free key from financialmodelingprep.com, for the MARKETS screen)
#   SCREEN_ORDER="weather,portfolio,markets,cricket,news"   (add "clock" for the big clock by day)
#   NEWS_FEED="..."       (any RSS feed; default: Google News India top stories)
#   NEWS_COUNT="10"       (how many top headlines to cycle through)
#   NEWS_SECONDS="6"      (how long each headline stays up)
#   NEWS_PER_VISIT="10"   (headlines shown before auto-rotate moves on; "2" = short visits)
#   THEME="terminal"      (the look: terminal (retro green screen), glass (frosted cards), neon (cyberpunk),
#                          eink (calm, minimal), aura (a different style per screen), classic (the original
#                          grey). The Settings page on the board can switch it too.)
#   NIGHT_SCREEN="clock"  (or an animation: matrix, fire, stars, plasma, fireworks, mystify, pipes, life,
#                          bounce; "cycle" = a different one every 20 minutes)
#   ANTHROPIC_API_KEY="sk-ant-..."  (Ask AI and Stock advisor pages; also upload anthropic_roots.pem)
#   CLAUDE_MODEL="claude-sonnet-5-5"
#   STAT_PLAYERS="253802:Virat Kohli,625383:Jasprit Bumrah:bowl"  (Cricinfo id:name[:bowl])
#   STAT_CLASS="11"       (11 all internationals, 1 Tests, 2 ODIs, 3 T20Is)
#   TRIVIA_SECONDS="30"   TRIVIA_SOURCE="india" (or "world" = Open Trivia DB, "mix")
#   PET_NAME="Sheru"      PING_HOST="1.1.1.1"
#   WATCHDOG="off"        (turn off the hang watchdog, e.g. while debugging over the REPL)
#   NIGHT_HOURS="23-7"    (dark, dim clock only at night; "" turns night mode off)
#   DAY_BRIGHTNESS="0.6"  NIGHT_BRIGHTNESS="0.05"
#
# Kite needs a login once a day: open http://<board-ip>:8080 on your phone.
# Pick a cricket match at http://<board-ip>:8080/cricket

import os
import time
import struct
import gc
import json
import random
import ipaddress
import board
import displayio
import vectorio
import bitmaptools
import digitalio
import microcontroller
import rtc
import terminalio
import wifi
import adafruit_connection_manager
import adafruit_requests
from adafruit_bitmap_font import bitmap_font
from adafruit_display_text.bitmap_label import Label as _Label
from adafruit_display_shapes.roundrect import RoundRect as _RoundRect
from adafruit_httpserver import Server, Request, Response

# ------------------------------------------------------------- settings store
# settings.toml holds the defaults. Anything changed on the board's Settings page
# (http://<board>:8080/settings) is kept in NVM and wins over settings.toml.
CFG_NVM = 128        # nvm[128:130] = length, then the settings as JSON


def _load_cfg():
    try:
        nv = microcontroller.nvm
        n = nv[CFG_NVM] | (nv[CFG_NVM + 1] << 8)
        if 2 <= n <= 3000:
            return json.loads(bytes(nv[CFG_NVM + 2:CFG_NVM + 2 + n]).decode())
    except Exception as e:  # noqa: BLE001
        print("settings in NVM unreadable:", repr(e))
    return {}


CFG = _load_cfg()


def cfg(key):
    """A setting: the Settings page's value if set there, else settings.toml's."""
    v = CFG.get(key)
    return os.getenv(key) if v is None else v


def save_cfg():
    b = json.dumps(CFG).encode()
    microcontroller.nvm[CFG_NVM:CFG_NVM + 2 + len(b)] = bytes([len(b) & 255, len(b) >> 8]) + b


try:    # if code.py ever dies with an error, restart it instead of leaving a dead screen
    import supervisor
    supervisor.set_next_code_file(None, reload_on_error=True)
except Exception as _e:  # noqa: BLE001
    print("auto-restart on error unavailable:", repr(_e))

try:
    import hashlib
    hashlib.sha256(b"x")
except Exception:  # noqa: BLE001 - fall back to the pure-Python version
    import adafruit_hashlib as hashlib

# ------------------------------------------------------------- settings
TOWN = cfg("WEATHER_TOWN") or "Delhi"
LAT = cfg("WEATHER_LAT") or "28.61"
LON = cfg("WEATHER_LON") or "77.21"
KITE_KEY = os.getenv("KITE_API_KEY") or ""
KITE_SECRET = os.getenv("KITE_API_SECRET") or ""
SCREEN_SECONDS = int(cfg("SCREEN_SECONDS") or "15")
auto_rotate = (cfg("AUTO_ROTATE") or "on").strip().lower() not in ("off", "0", "no", "false") \
    and SCREEN_SECONDS > 0
CRIC_KEY = os.getenv("CRICKET_API_KEY") or ""
CRIC_TEAM = (cfg("CRICKET_TEAM") or "").lower()
# cricket source: "cricbuzz" = Cricbuzz's match data (default; free, no key: score, overs,
#                              batters, bowler, run rates)
#                 "rss" = ESPNcricinfo live-scores feed (free, no key; scores, details when Cricinfo allows)
#                 "cricapi" = CricketData.org (needs key, 100 hits/day)
CRIC_SOURCE = (os.getenv("CRICKET_SOURCE") or "cricbuzz").lower()
CRIC_RSS = CRIC_SOURCE == "rss"
CRIC_CB = CRIC_SOURCE == "cricbuzz"
CRIC_ON = CRIC_RSS or CRIC_CB or bool(CRIC_KEY)
CRIC_EVERY = int(os.getenv("CRICKET_EVERY") or ("30" if (CRIC_RSS or CRIC_CB) else "300"))
CRIC_API = "https://api.cricapi.com/v1/"
RSS_URL = "https://static.cricinfo.com/rss/livescores.xml"
LOGIN_PORT = 8080

# look: "terminal" (default), "glass", "neon", "eink", "aura" (a different style per screen) or
# "classic" (the original grey). A choice made on the board's web page is kept in NVM and wins over
# settings.toml. The four "skins" (terminal, glass, neon, eink) use the aura layouts with their own
# colours, backgrounds and card styles (see SKIN below); terminal also uses the pixel fonts in /fonts/px.
THEMES = ("aura", "classic", "glass", "neon", "terminal", "eink")
THEME_ORDER = ("terminal", "glass", "neon", "eink", "aura", "classic")      # as listed on the web pages
THEME_NAMES = {"terminal": "Retro terminal", "glass": "Glass cards", "neon": "Neon / cyberpunk",
               "eink": "Minimal e-ink", "aura": "Aura", "classic": "Classic"}
THEME_ABOUT = {"terminal": "its own text-mode screens: a DESK overview, command-line layouts, ASCII bars and "
                           "graphs, typed-out news, a blinking cursor, phosphor green with scanlines",
               "glass": "deep blue-violet gradients, frosted cards, soft pastel colours",
               "neon": "black and purple, glowing cyan and magenta edges, a synthwave grid",
               "eink": "calm black and white, thin outlines, one teal accent",
               "aura": "a different style per screen: living sky, P&L dial, amber trading terminal",
               "classic": "the original grey look"}
THEME = (os.getenv("THEME") or "terminal").strip().lower()
THEME_FROM_WEB = False
try:
    if 1 <= microcontroller.nvm[0] <= len(THEMES):
        THEME = THEMES[microcontroller.nvm[0] - 1]
        THEME_FROM_WEB = True
except Exception:  # noqa: BLE001 - no NVM on this build
    pass
if THEME not in THEMES:
    THEME = "terminal"
CLASSIC = THEME == "classic"
SKIN = THEME in ("glass", "neon", "terminal", "eink")
TERM = THEME == "terminal"

WEATHER_EVERY = 10 * 60
AIR_EVERY = 30 * 60
NTP_EVERY = 6 * 60 * 60
KITE_EVERY_FAST = int(os.getenv("KITE_EVERY") or "5")   # market hours, portfolio or My stocks on screen
KITE_EVERY_OPEN = 60          # market hours, other screens showing
KITE_EVERY_CLOSED = 15 * 60   # outside market hours

WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=" + LAT + "&longitude=" + LON
    + "&current=temperature_2m,relative_humidity_2m,pressure_msl,wind_speed_10m,"
    "weather_code,apparent_temperature,is_day"
    "&hourly=temperature_2m&past_hours=23&forecast_hours=1"
    "&timezone=auto&wind_speed_unit=ms"
)
AIR_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=" + LAT
    + "&longitude=" + LON + "&current=pm2_5,pm10,us_aqi&timezone=auto"
)
KITE_API = "https://api.kite.trade"

WMO = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
    67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Rain showers", 81: "Rain showers",
    82: "Violent showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, hail",
}

# ------------------------------------------------------------- palette
GREYS = []
c = 210
for _ in range(11):
    GREYS.append((c << 16) | (c << 8) | c)
    c -= 20
BLACK = 0x000000
WHITE = 0xFFFFFF
GREEN = 0x4CD964
RED = 0xFF5A5A

pal = displayio.Palette(len(GREYS) + 2)
for i, g in enumerate(GREYS):
    pal[i] = g
I_BLACK = len(GREYS)
I_WHITE = len(GREYS) + 1
pal[I_BLACK] = BLACK
pal[I_WHITE] = WHITE

# ------------------------------------------------------------- fonts


def _font(name):
    """The terminal look uses the blocky pixel versions in /fonts/px when they're on the board."""
    if TERM:
        try:
            return bitmap_font.load_font("/fonts/px/" + name)
        except OSError:
            pass
    return bitmap_font.load_font("/fonts/" + name)


F_BIG = _font("big.pcf")
F_MONEY = _font("money.pcf")
F_TIME = _font("time.pcf")
F_TITLE = _font("title.pcf")
F_MED = _font("med.pcf")
F_NEWS = _font("news24.pcf")    # headline, readable across the room
F_NEWS2 = _font("news20.pcf")   # for headlines too long for 24 px
F_SMALL = terminalio.FONT

# ------------------------------------------------------------- drawing helpers
display = board.DISPLAY
try:
    display.brightness = 0.6
except Exception:  # noqa: BLE001
    pass

root = None   # the group the helpers below draw into


def rect(x, y, w, h, idx):
    root.append(vectorio.Rectangle(pixel_shader=pal, width=w, height=h, x=x, y=y,
                                   color_index=idx))


def rrect(x, y, w, h, r, idx):
    root.append(RoundRect(x, y, w, h, r, fill=GREYS[idx]))


def text(font, s, x, y, color, center=False, right=False):
    ax = 0.5 if center else (1.0 if right else 0.0)
    lbl = Label(font, text=s, color=color,
                anchor_point=(ax, 0.5 if center else 0.0), anchored_position=(x, y))
    root.append(lbl)
    return lbl


def px_width(font, t):
    w = 0
    for ch in t:
        g = font.get_glyph(ord(ch))
        if g:
            w += g.shift_x
    return w


def wrap_px(font, t, width, lines):
    """Word-wrap `t` to `width` pixels. Returns (lines, fits)."""
    out, cur = [], ""
    space = px_width(font, " ")
    cur_w = 0
    for word in t.split():
        ww = px_width(font, word)
        if cur and cur_w + space + ww <= width:
            cur += " " + word
            cur_w += space + ww
            continue
        if cur:
            out.append(cur)
        cur, cur_w = word, ww
        while cur_w > width and len(cur) > 1:      # one very long "word"
            k = len(cur) - 1
            while k > 1 and px_width(font, cur[:k]) > width:
                k -= 1
            out.append(cur[:k])
            cur = cur[k:]
            cur_w = px_width(font, cur)
    if cur:
        out.append(cur)
    if len(out) <= lines:
        return out, True
    out = out[:lines]
    last = out[-1]
    while last and px_width(font, last + "...") > width:
        last = last[:last.rfind(" ")] if " " in last else last[:-1]
    out[-1] = last.rstrip(",;:-") + "..."
    return out, False


def render_strip(font, s, height, base):
    """Render a string into a 2-colour Bitmap (for scrolling tickers)."""
    width = 0
    for ch in s:
        g = font.get_glyph(ord(ch))
        if g:
            width += g.shift_x
    bmp = displayio.Bitmap(max(width, 1), height, 2)
    x = 0
    for ch in s:
        g = font.get_glyph(ord(ch))
        if not g:
            continue
        gy = base - g.height - g.dy
        sx = g.tile_index * g.width if g.bitmap.width > g.width else 0
        if g.width and g.height:
            for yy in range(g.height):
                ty = gy + yy
                if 0 <= ty < height:
                    for xx in range(g.width):
                        if g.bitmap[sx + xx, yy]:
                            tx = x + g.dx + xx
                            if 0 <= tx < bmp.width:
                                bmp[tx, ty] = 1
        x += g.shift_x
    return bmp


class Ticker:
    """A scrolling one-line message box."""

    H = 14

    def __init__(self, x, y, w=166, bg=None, fg=None, box=10):
        self.W = w
        if box is not None:
            rrect(x - 4, y - 2, w + 8, 18, 3, box)
        self.bmp = displayio.Bitmap(self.W, self.H, 2)
        p = displayio.Palette(2)
        p[0] = ((SK["card"] if SKIN else GREYS[10]) if bg is None else bg)
        p[1] = tc(GREYS[1] if fg is None else fg)
        self.pal = p
        root.append(displayio.TileGrid(self.bmp, pixel_shader=p, x=x, y=y))
        self.src = render_strip(F_SMALL, " ", self.H, 10)
        self.x = -self.W

    def set(self, msg):
        self.src = render_strip(F_SMALL, msg + "      ", self.H, 10)
        self.x = -self.W

    def step(self):
        self.x += 1
        if self.x > self.src.width:
            self.x = -self.W
        self.bmp.fill(0)
        x1 = max(self.x, 0)
        x2 = min(self.x + self.W, self.src.width)
        if x2 > x1:
            bitmaptools.blit(self.bmp, self.src, x1 - self.x, 0,
                             x1=x1, y1=0, x2=x2, y2=self.H)


def stamp():
    t = time.localtime()
    return "  #Updated %02d:%02d" % (t.tm_hour, t.tm_min)


# ============================================================= ANALOG CLOCK
import math


def _circle(bmp, cx, cy, r, v):
    for yy in range(-r, r + 1):
        y = cy + yy
        if not 0 <= y < bmp.height:              # clipped, as in _ellipse
            continue
        half = int((r * r - yy * yy) ** 0.5 + 0.5)
        x1, x2 = max(0, cx - half), min(bmp.width, cx + half + 1)
        if x1 < x2:
            bitmaptools.fill_region(bmp, x1, y, x2, y + 1, v)


class AnalogClock:
    """Clock face in a bitmap + hour/minute/second hands as vectorio polygons.
    The second hand sweeps smoothly (it's redrawn every frame)."""

    def __init__(self, group, cx, cy, r, numbers=False, tip=False, blunt=False):
        self.cx, self.cy, self.r = cx, cy, r
        self.blunt = blunt              # straight-sided hands (station-clock style)
        c = r + 1
        self.fpal = displayio.Palette(5)            # 0 clear, 1 face, 2 rim, 3 minute ticks, 4 hour ticks
        self.fpal.make_transparent(0)
        face = displayio.Bitmap(2 * r + 3, 2 * r + 3, 5)
        _circle(face, c, c, r, 2)
        _circle(face, c, c, r - 2, 1)
        for k in range(60):
            a = k * math.pi / 30
            dx, dy = math.sin(a), -math.cos(a)
            major = k % 5 == 0
            r_out = r - 4
            r_in = r_out - (max(5, r // 7) if major else max(2, r // 22))
            x0, y0 = c + dx * r_in, c + dy * r_in
            x1, y1 = c + dx * r_out, c + dy * r_out
            widths = (-1, 0, 1) if (major and r >= 50) else ((0, 1) if major else (0,))
            for w in widths:                         # thicker hour marks
                ox, oy = -dy * w, dx * w
                bitmaptools.draw_line(face, int(x0 + ox + 0.5), int(y0 + oy + 0.5),
                                      int(x1 + ox + 0.5), int(y1 + oy + 0.5), 4 if major else 3)
        group.append(displayio.TileGrid(face, pixel_shader=self.fpal, x=cx - c, y=cy - c))
        self.nums = []
        if numbers:
            rn = r - max(5, r // 7) - 21
            for n, (dx, dy) in (("12", (0, -1)), ("3", (1, 0)), ("6", (0, 1)), ("9", (-1, 0))):
                lbl = Label(F_MED, text=n, color=0xFFFFFF, anchor_point=(0.5, 0.5),
                            anchored_position=(cx + int(dx * rn), cy + int(dy * rn) - 3))
                group.append(lbl)
                self.nums.append(lbl)
        self.hpal = displayio.Palette(4)             # hour, minute, second, centre cap
        dummy = [(0, 0), (1, 0), (0, 1)]
        self.hour = vectorio.Polygon(pixel_shader=self.hpal, points=dummy, x=cx, y=cy, color_index=0)
        self.minute = vectorio.Polygon(pixel_shader=self.hpal, points=dummy, x=cx, y=cy, color_index=1)
        self.second = vectorio.Polygon(pixel_shader=self.hpal, points=dummy, x=cx, y=cy, color_index=2)
        for h in (self.hour, self.minute, self.second):
            group.append(h)
        group.append(vectorio.Circle(pixel_shader=self.hpal, radius=max(2, r // 18),
                                     x=cx, y=cy, color_index=3))
        self.tip = None                 # the red disc near the end of a Swiss seconds hand
        if tip:
            self.tip = vectorio.Circle(pixel_shader=self.hpal, radius=max(3, r // 10),
                                       x=cx, y=cy, color_index=2)
            group.append(self.tip)
        self._last = [None, None, None]

    def _hand(self, i, poly, angle, length, width, tail):
        dx, dy = math.sin(angle), -math.cos(angle)
        px, py = -dy, dx                              # perpendicular
        hw = width / 2
        tw = hw * 0.8 if self.blunt and i < 2 else max(0.6, width / 5)
        pts = [(round(-dx * tail + px * hw), round(-dy * tail + py * hw)),
               (round(dx * length + px * tw), round(dy * length + py * tw)),
               (round(dx * length - px * tw), round(dy * length - py * tw)),
               (round(-dx * tail - px * hw), round(-dy * tail - py * hw))]
        if pts != self._last[i]:                      # only redraw when it actually moves
            self._last[i] = pts
            poly.points = pts

    def update(self, h, m, s, frac=0.0):
        r = self.r
        sec = s + frac
        mins = m + sec / 60
        hrs = (h % 12) + mins / 60
        self._hand(0, self.hour, hrs * math.pi / 6, r * 0.52, max(4, r * 0.09), r * 0.08)
        self._hand(1, self.minute, mins * math.pi / 30, r * 0.80, max(3, r * 0.06), r * 0.08)
        a = sec * math.pi / 30
        self._hand(2, self.second, a, r * 0.88, 2 if r < 60 else 3, r * 0.2)
        if self.tip:
            tx = self.cx + round(math.sin(a) * r * 0.62)
            ty = self.cy - round(math.cos(a) * r * 0.62)
            if (tx, ty) != (self.tip.x, self.tip.y):
                self.tip.x, self.tip.y = tx, ty

    def colours(self, face, rim, minor, major, hour, minute, second, numbers=None):
        if SKIN:                        # the skin's dial: dark face, its edge colour, bright ticks and hands
            k = 0.4 if luma(face) < 30 and luma(hour) < 160 else 1.0      # the dimmed night clock
            face, rim = SK["card"], _cscale(SK["edge"], k)
            minor, major, hour, minute = tuple(_cscale(tc(c), k) for c in (0x8A9099, 0xFFFFFF, 0xFFFFFF, 0xE0E0E0))
            for i, col in enumerate((face, rim, minor, major)):
                self.fpal[i + 1] = col
            for i, col in enumerate((hour, minute, _cscale(tf(second), k), _cscale(tf(second), k))):
                self.hpal[i] = col
            for n in self.nums:                     # labels map their own colour: pass the raw one
                n.color = 0xFFFFFF if k == 1.0 else (numbers if numbers is not None else 0x5A3A0A)
            return
        for i, col in enumerate((face, rim, minor, major)):
            self.fpal[i + 1] = tf(col)
        for i, col in enumerate((hour, minute, second, second)):
            self.hpal[i] = tf(col)
        for n in self.nums:
            n.color = numbers if numbers is not None else major


# ============================================================= THEME KIT
# THEME="aura" (default): every screen gets its own look - a living sky for the
# weather, a P&L dial whose glow follows the market, an amber trading terminal,
# broadcast-style cricket scorebug, a news lower-third and a station clock.
# THEME="classic": the original grey look.  The board's web page can switch too.

def mix(a, b, t):
    """Blend colour a towards colour b by t (0..1)."""
    out = 0
    for sh in (16, 8, 0):
        ca, cb = (a >> sh) & 255, (b >> sh) & 255
        out |= int(ca + (cb - ca) * t + 0.5) << sh
    return out


def ramp(stops, n):
    """n colours spread evenly along a list of colour stops."""
    out = []
    for i in range(n):
        p = i / (n - 1) * (len(stops) - 1)
        k = min(int(p), len(stops) - 2)
        out.append(mix(stops[k], stops[k + 1], p - k))
    return out


def luma(c):
    return (((c >> 16) & 255) * 299 + ((c >> 8) & 255) * 587 + (c & 255) * 114) // 1000


# ------------------------------------------------------------- SKINS
# THEME = terminal / glass / neon / eink: every colour the screens use goes through tc() (text) or
# tf() (fills, bars, icons, palettes), which repaints it in the skin's colours while keeping what it
# means (gains stay "good", losses stay "bad", warnings stay warm). Backdrops, cards and pills get the
# skin's own background, card fill and edge. With aura and classic, tc() and tf() change nothing.

def _hsv(c):
    r, g, b = (c >> 16) & 255, (c >> 8) & 255, c & 255
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        h = 0.0
    elif mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60.0, (d / mx if mx else 0.0), mx / 255.0


def hsv(h, s, v):
    h = (h % 360) / 60.0
    i = int(h)
    f = h - i
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    r, g, b = ((v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q))[i % 6]
    return (int(r * 255 + 0.5) << 16) | (int(g * 255 + 0.5) << 8) | int(b * 255 + 0.5)


def _cscale(c, k):
    k = max(0.0, min(1.0, k))
    return (int(((c >> 16) & 255) * k) << 16) | (int(((c >> 8) & 255) * k) << 8) | int((c & 255) * k)


def _grey(k):
    g = max(0, min(255, int(k * 255)))
    return (g << 16) | (g << 8) | g


def _family(h, s, v):
    """What a colour means: 'grey', 'red' (loss, alert), 'warm' (warning, gold), 'green' (gain), 'cool'."""
    if s < 0.32 or v < 0.22:
        return "grey"
    if h < 18 or h >= 300:
        return "red"
    if h < 68:
        return "warm"
    if h < 165:
        return "green"
    return "cool"


# each skin: ink (dark text on bright fills), the text / fill colour for every family, and the
# background stops, card tint, card edge, edge glow and grid for backdrops and the screen background
SK = {
    "terminal": {"ink": 0x000000, "fg": 0x46FF78, "red": 0xFF5A48, "warm": 0xFFB31A, "green": 0xC4FFD2,
                 "cool": 0x5CF0DC, "stops": (0x000000, 0x021007, 0x04180B), "tint": 0x0B3A18, "amount": 0.42,
                 "edge": 0x1F9A48, "card": 0x051A0B, "scan": True},
    "neon": {"ink": 0x05010C, "red": 0xFF2D6F, "warm": 0xFFD21F, "green": 0x39FF6E, "cool": 0x19E6FF,
             "stops": (0x020008, 0x0B0220, 0x18063C), "tint": 0x000000, "amount": 0.62,
             "edge": 0x19E6FF, "card": 0x0A0418, "grid": 0x4A1258},
    "eink": {"ink": 0x000000, "red": 0xE58A8A, "acc": 0x7FDCC8, "stops": (0x000000, 0x000000),
             "tint": 0x000000, "amount": 0.0, "edge": 0x3A3A3A, "card": 0x000000},
    "glass": {"ink": 0x0B1020, "stops": (0x101A45, 0x24205C, 0x3A1F66), "tint": 0xFFFFFF, "amount": 0.13,
              "edge": 0x6E78B4, "card": 0x2A3263},
}.get(THEME, {})

_TCACHE = {}


def _skin(c, text_):
    h, s, v = _hsv(c)
    L = luma(c) / 255
    fam = _family(h, s, v)
    if text_ and L < 0.1:
        return SK["ink"]                               # near-black text sits on a bright fill: keep it dark
    if THEME == "terminal":
        if fam == "grey":
            return _cscale(SK["fg"], (0.42 + 0.58 * L) if text_ else min(1.0, L ** 1.3 * 0.95))
        return _cscale(SK[fam], (max(v, 0.72) if v >= 0.5 else v * 1.15) if text_ else v)
    if THEME == "neon":
        if fam == "grey":
            if text_:
                return 0xF2F4FF if L > 0.72 else mix(0x6A5AA8, 0xA8E4FF, max(0.0, (L - 0.1) / 0.62))
            return mix(0x07020F, 0x2A1450, L / 0.25) if L < 0.25 else mix(0x2A1450, 0x8FD6FF, (L - 0.25) / 0.75)
        return _cscale(SK[fam], (1.0 if v >= 0.5 else v * 1.4) if text_ else max(v, 0.35))
    if THEME == "eink":
        if fam == "grey":
            return _grey((0.45 + 0.55 * L) if text_ else L ** 1.1)
        col = SK["red"] if fam == "red" else SK["acc"]
        return _cscale(col, (max(v, 0.75) if v >= 0.5 else v * 1.2) if text_ else v)
    # glass: soft pastels on deep blue-violet
    if fam == "grey":
        if text_:
            return 0xF4F6FF if L > 0.7 else mix(0x8A93B8, 0xE6EAF7, max(0.0, (L - 0.1) / 0.6))
        return mix(c, 0x2B3566, 0.35) if L < 0.4 else mix(c, 0xDDE3FF, 0.3)
    return hsv(h, min(s, 0.5), 1.0 if v >= 0.5 else v * 1.4) if text_ else hsv(h, min(s, 0.62), v)


def _mapped(c, text_):
    if not SKIN or c is None:
        return c
    key = c * 2 + (1 if text_ else 0)
    out = _TCACHE.get(key)
    if out is None:
        if len(_TCACHE) > 400:                          # colours that follow live data keep changing
            _TCACHE.clear()
        out = _TCACHE[key] = _skin(c, text_)
    return out


def tc(c):
    """A text colour in the current skin."""
    return _mapped(c, True)


def tf(c):
    """A fill / palette colour in the current skin."""
    return _mapped(c, False)


def tm(c):
    """Pixel art (the pet): one-colour shading in terminal and e-ink, the usual mapping otherwise."""
    if THEME in ("terminal", "eink") and c:
        L = luma(c) / 255
        return _cscale(SK["fg"], 0.15 + 0.85 * L) if TERM else _grey(0.12 + 0.88 * L)
    return tf(c)


def tband(c):
    """A coloured band with light text on it: dimmed in the dark skins so the text stays readable."""
    if THEME in ("terminal", "neon", "eink"):
        return _cscale(tf(c), 0.38)
    return tf(c)


def skin_card(fill, outline):
    """(fill, edge) for a rounded box: dark boxes become the skin's cards, coloured ones tinted pills."""
    if fill is None:
        return None, (None if outline is None else tc(outline))
    h, s, v = _hsv(fill)
    if _family(h, s, v) == "grey" and luma(fill) < 110:
        return SK["card"], (SK["edge"] if outline is None else tc(outline))
    edge = tf(fill)
    if THEME == "eink":
        return 0x000000, edge
    if THEME == "glass":
        return hsv(h, min(s, 0.55), min(v, 0.62)), mix(edge, 0xFFFFFF, 0.35)
    return _cscale(edge, 0.30), edge                    # terminal, neon: a dim tint with a bright edge


def skin_backdrop(stops):
    """Background stops, card tint, card amount, edge, glow and grid colours for a backdrop."""
    best, hue = 0.15, None
    for c in stops:
        h, s, v = _hsv(c)
        if s * v > best:
            best, hue = s * v, h
    if THEME == "glass":
        h = 228 if hue is None else hue
        if h >= 345 or h < 100:                        # warm skies: violet to rose, not muddy brown
            h = 295 + ((h + 15) % 360) / 115 * 45
        st = (hsv(h, 0.72, 0.16), hsv(h + 22, 0.62, 0.27), hsv(h + 48, 0.56, 0.36))
        return st, SK["tint"], SK["amount"], hsv(h + 22, 0.30, 0.75), None, None
    if THEME == "neon":
        edge = SK["edge"] if hue is None else tf(hsv(hue, 1.0, 1.0))
        eh = _hsv(edge)[0]
        grid = SK["grid"] if 150 <= eh < 270 else 0x0A3A50
        return SK["stops"], SK["tint"], SK["amount"], edge, _cscale(edge, 0.38), grid
    return SK["stops"], SK["tint"], SK["amount"], SK["edge"], None, None


if SKIN:                            # the grey palette of rect() follows the skin too
    for _i, _g in enumerate(GREYS):
        pal[_i] = tf(_g)
    pal[I_BLACK], pal[I_WHITE] = tf(BLACK), tf(WHITE)


class Label(_Label):
    """bitmap_label.Label whose colour follows the skin (also when it changes later)."""

    @property
    def color(self):
        return self._color

    @color.setter
    def color(self, new_color):
        new_color = tc(new_color)
        self._color = new_color
        if new_color is not None:
            self._palette[1] = new_color
            self._palette.make_opaque(1)
        else:
            self._palette[1] = 0
            self._palette.make_transparent(1)


class RoundRect(_RoundRect):
    """RoundRect drawn as the skin's card or pill (also when its fill changes later)."""

    def __init__(self, x, y, width, height, r, *, fill=None, outline=None, stroke=1):
        if SKIN:
            if TERM:
                r = min(r, 2)                           # boxy, like a text-mode window
            fill, edge = skin_card(fill, outline)
            outline = edge if edge is not None else outline
        _RoundRect.__init__(self, x, y, width, height, r, fill=fill, outline=outline, stroke=stroke)

    @property
    def fill(self):
        return self._palette[2]

    @fill.setter
    def fill(self, color):
        edge = None
        if SKIN:
            color, edge = skin_card(color, None)
        if color is None:
            self._palette[2] = 0
            self._palette.make_transparent(2)
        else:
            self._palette[2] = color
            self._palette.make_opaque(2)
        if edge is not None:
            self._palette[1] = edge


class Ghost:
    """Stands in for a label that a theme doesn't show."""

    def __init__(self):
        self.text = ""
        self.color = 0
        self.hidden = True
        self.anchored_position = (0, 0)


_DITHER = (0.0, 0.5, 0.25, 0.75)


class Backdrop:
    """Full-screen vertical gradient with frosted 'glass' cards, drawn once.
    Recolouring only rewrites the palette, so a new sky or mood is instant.
    Skins also draw an edge round each card (index 2N), a glow outside it (2N+1, neon), a
    perspective grid on the background (2N+2, neon) and scanlines (terminal)."""

    N = 16

    def __init__(self, group, cards=(), stripes=0):
        n = self.N
        self.bmp = displayio.Bitmap(320, 170, 2 * n + 3)
        self.pal = displayio.Palette(2 * n + 3)
        scan = SKIN and SK.get("scan")
        if SKIN and THEME != "glass":
            stripes = 0
        for y in range(170):
            v = y / 169 * (n - 1)
            lv = int(v)
            if v - lv > _DITHER[y % 4] and lv < n - 1:   # ordered dither: no banding
                lv += 1
            if scan and y % 3 == 2:
                lv = 0                                    # a dark scanline
            bitmaptools.fill_region(self.bmp, 0, y, 320, y + 1, lv)
            if stripes and lv < n - 1:                    # mown-pitch stripes
                for sx in range(stripes, 320, 2 * stripes):
                    bitmaptools.fill_region(self.bmp, sx, y, min(320, sx + stripes), y + 1, lv + 1)
            for cx, cy, cw, ch, r in cards:
                if cy <= y < cy + ch:
                    dy = cy + r - y if y < cy + r else (y - (cy + ch - r - 1) if y >= cy + ch - r else 0)
                    inset = r - int((r * r - dy * dy) ** 0.5) if dy > 0 else 0
                    bitmaptools.fill_region(self.bmp, cx + inset, y, cx + cw - inset, y + 1, n + lv)
        if SKIN:
            if THEME == "neon":
                self._grid(n)
            for cx, cy, cw, ch, r in cards:
                if THEME == "neon":
                    self._edge(cx - 1, cy - 1, cw + 2, ch + 2, r + 1, 2 * n + 1, n)
                self._edge(cx, cy, cw, ch, r, 2 * n, None)
        group.append(displayio.TileGrid(self.bmp, pixel_shader=self.pal))

    def _edge(self, cx, cy, cw, ch, r, idx, below):
        """A 1 px rounded outline; with `below`, only over background pixels."""
        b = self.bmp
        prev = None
        for y in range(max(0, cy), min(170, cy + ch)):
            dy = cy + r - y if y < cy + r else (y - (cy + ch - r - 1) if y >= cy + ch - r else 0)
            inset = r - int((r * r - dy * dy) ** 0.5) if dy > 0 else 0
            x0, x1 = cx + inset, cx + cw - inset - 1
            if y in (cy, cy + ch - 1):
                spans = ((x0, x1),)
            else:
                a = inset if prev is None else min(inset, prev)
                bb = inset if prev is None else max(inset, prev)
                spans = ((cx + a, cx + bb), (cx + cw - bb - 1, cx + cw - a - 1))
            for xa, xb in spans:
                for x in range(max(0, xa), min(319, xb) + 1):
                    if below is None or b[x, y] < below:
                        b[x, y] = idx
            prev = inset

    def _grid(self, n):
        """A synthwave floor: lines running to a vanishing point, only on the background."""
        b = self.bmp
        idx = 2 * n + 2
        for y in (142, 146, 151, 157, 164):
            for x in range(320):
                if b[x, y] < n:
                    b[x, y] = idx
        vx, vy = 160, 124
        for bx in range(-480, 801, 80):
            for y in range(140, 170):
                x = int(vx + (bx - vx) * (y - vy) / (169 - vy))
                if 0 <= x < 320 and b[x, y] < n:
                    b[x, y] = idx

    def colours(self, stops, glass=0x000000, amount=0.32):
        if SKIN:
            stops, glass, amount, edge, glow, grid = skin_backdrop(stops)
            self.pal[2 * self.N] = edge
            self.pal[2 * self.N + 1] = glow if glow is not None else edge
            self.pal[2 * self.N + 2] = grid if grid is not None else stops[-1]
        for i, c in enumerate(ramp(stops, self.N)):
            self.pal[i] = c
            self.pal[self.N + i] = mix(c, glass, amount)

    def glass_at(self, y):
        return self.pal[self.N + min(self.N - 1, int(y / 169 * (self.N - 1) + 0.5))]

    def colour_at(self, y):
        return self.pal[min(self.N - 1, int(y / 169 * (self.N - 1) + 0.5))]


_SKIN_BG = []


def skin_screen_bg():
    """The skin's background for screens without their own: one shared bitmap, a TileGrid each."""
    if not SKIN or THEME == "eink":
        return None
    if not _SKIN_BG:
        bd = Backdrop(displayio.Group())
        bd.colours((0x182A70, 0x3A1F7A) if THEME == "glass" else (0x000000, 0x000000))
        _SKIN_BG.append(bd)
    bd = _SKIN_BG[0]
    return displayio.TileGrid(bd.bmp, pixel_shader=bd.pal)


def ring(group, x, y, r, colour, width=2):
    """A small hollow circle (the degree sign for big numbers)."""
    bmp = displayio.Bitmap(2 * r + 1, 2 * r + 1, 2)
    p = displayio.Palette(2)
    p.make_transparent(0)
    p[1] = tf(colour)
    _circle(bmp, r, r, r, 1)
    _circle(bmp, r, r, r - width, 0)
    tg = displayio.TileGrid(bmp, pixel_shader=p, x=x, y=y)
    group.append(tg)
    return tg


class WeatherIcon:
    """Weather symbol drawn with circles and lines (sun, moon, cloud, rain...)."""

    W, H = 60, 50
    COLS = (0, 0xFFC23D, 0xFFE08A, 0xF4F6F8, 0xA9B5C2, 0x7CC8FF, 0xFFE14D, 0xF3EBCF)

    def __init__(self, group, x, y):
        self.bmp = displayio.Bitmap(self.W, self.H, len(self.COLS))
        p = displayio.Palette(len(self.COLS))
        for i, c in enumerate(self.COLS):
            p[i] = tf(c)
        p.make_transparent(0)
        group.append(displayio.TileGrid(self.bmp, pixel_shader=p, x=x, y=y))
        self.kind = None

    def _thick(self, x0, y0, x1, y1, v, w=2):
        mx, my = self.W - 1, self.H - 1
        for o in range(w):                    # clamp: the board rejects off-bitmap lines
            bitmaptools.draw_line(self.bmp, max(0, min(mx, int(x0 + o))), max(0, min(my, int(y0))),
                                  max(0, min(mx, int(x1 + o))), max(0, min(my, int(y1))), v)

    def _sun(self, cx, cy, r):
        for k in range(8):
            a = k * math.pi / 4
            dx, dy = math.cos(a), math.sin(a)
            self._thick(cx + dx * (r + 4), cy + dy * (r + 4), cx + dx * (r + 9), cy + dy * (r + 9), 2)
        _circle(self.bmp, cx, cy, r, 1)

    def _moon(self, cx, cy, r):
        _circle(self.bmp, cx, cy, r, 7)
        _circle(self.bmp, int(cx + r * 0.55), int(cy - r * 0.45), int(r * 0.8), 0)

    def _cloud(self, cx, cy, s, col=3, shade=4):
        for dx, dy, v in ((3, 3, shade), (0, 0, col)):
            for ox, oy, rr in ((-0.55, 0.12, 0.42), (-0.05, -0.2, 0.56), (0.5, 0.06, 0.4)):
                _circle(self.bmp, int(cx + ox * s + dx), int(cy + oy * s + dy), int(rr * s), v)
            bitmaptools.fill_region(self.bmp, int(cx - 0.55 * s + dx), int(cy + 0.12 * s + dy),
                                    int(cx + 0.5 * s + dx), int(cy + 0.5 * s + dy), v)

    def show(self, kind, day=True):
        if (kind, day) == self.kind:
            return
        self.kind = (kind, day)
        shown, self.bmp = self.bmp, displayio.Bitmap(self.W, self.H, len(self.COLS))   # draw off-screen
        b = self.bmp
        if kind in ("clear", "partly"):
            if day:
                self._sun(22 if kind == "partly" else 30, 20 if kind == "partly" else 24, 10 if kind == "partly" else 11)
            else:
                self._moon(24 if kind == "partly" else 30, 18 if kind == "partly" else 24, 13)
            if kind == "partly":
                self._cloud(36, 32, 17)
        elif kind == "fog":
            for i, w in enumerate((44, 52, 40)):
                y = 14 + i * 9
                bitmaptools.fill_region(b, 30 - w // 2, y, 30 + w // 2, y + 4, 3 if i != 1 else 4)
        else:
            self._cloud(31, 18, 20, 3 if kind == "cloudy" else 4, 4 if kind == "cloudy" else 3)
            if kind in ("drizzle", "rain"):
                for k in range(4 if kind == "rain" else 3):
                    x0 = 16 + k * 9 + (0 if kind == "rain" else 4)
                    self._thick(x0, 36, x0 - 4, 36 + (10 if kind == "rain" else 6), 5)
            elif kind == "snow":
                for x, y in ((16, 38), (28, 44), (40, 38), (22, 47), (46, 46)):
                    _circle(b, x, y, 2, 3)
            elif kind == "storm":
                for o in range(3):
                    bitmaptools.draw_line(b, 34 + o, 32, 26 + o, 41, 6)
                    bitmaptools.draw_line(b, 26 + o, 41, 35 + o, 41, 6)
                    bitmaptools.draw_line(b, 35 + o, 41, 27 + o, 49, 6)
        bitmaptools.blit(shown, b, 0, 0)
        self.bmp = shown


class Gauge:
    """Semicircle dial (red -> green) with a needle that eases to its target."""

    BANDS = (0xD83B3B, 0xE5674A, 0xE7A04F, 0x8A9099, 0x8CCB5E, 0x4CC66B, 0x23A55A)

    def __init__(self, group, cx, cy, r, span=3.0, ring_w=9):
        self.cx, self.cy, self.r, self.span = cx, cy, r, span
        nb = len(self.BANDS)
        bmp = displayio.Bitmap(2 * r + 1, r + 2, nb + 3)
        p = displayio.Palette(nb + 3)
        p.make_transparent(0)
        for i, c in enumerate(self.BANDS):
            p[i + 1] = tf(c)
        p[nb + 1] = tf(0xE8E8E8)                     # ticks
        p[nb + 2] = tf(0x2A2E33)
        ri = r - ring_w
        for yy in range(r + 1):
            dy = r - yy
            xo = int((r * r - dy * dy) ** 0.5)
            xi = int((ri * ri - dy * dy) ** 0.5) if dy < ri else 0
            for xx in list(range(r - xo, r - xi + 1)) + list(range(r + xi, r + xo + 1)):
                a = math.atan2(dy, xx - r)                         # 0 right .. pi left
                band = int((1 - a / math.pi) * nb * 0.9999)
                bmp[xx, yy] = 1 + max(0, min(nb - 1, band))
        steps = int(span)
        for k in range(-steps, steps + 1):                         # a tick every 1 %
            a = math.pi * (1 - (k + span) / (2 * span))
            dx, dy = math.cos(a), -math.sin(a)
            for o in (0, 0.6):
                bitmaptools.draw_line(bmp, int(r + dx * (ri - 7) + o), int(r + dy * (ri - 7)),
                                      int(r + dx * (ri - 2) + o), int(r + dy * (ri - 2)), nb + 1)
        group.append(displayio.TileGrid(bmp, pixel_shader=p, x=cx - r, y=cy - r))
        self.npal = displayio.Palette(2)
        self.npal[0] = tf(0xFFFFFF)
        self.npal[1] = tf(0x16191D)
        self.needle = vectorio.Polygon(pixel_shader=self.npal, points=[(0, 0), (1, 0), (0, 1)],
                                       x=cx, y=cy, color_index=0)
        group.append(self.needle)
        group.append(vectorio.Circle(pixel_shader=self.npal, radius=6, x=cx, y=cy, color_index=0))
        group.append(vectorio.Circle(pixel_shader=self.npal, radius=2, x=cx, y=cy, color_index=1))
        self.v = 0.0
        self.target = 0.0
        self._pts = None
        self._draw()

    def set(self, value):
        self.target = max(-self.span * 1.04, min(self.span * 1.04, value))

    def _draw(self):
        a = math.pi * (1 - (self.v + self.span) / (2 * self.span))
        dx, dy = math.cos(a), -math.sin(a)
        px, py = -dy, dx
        L, tail = self.r - 13, 8
        pts = [(round(-dx * tail + px * 3), round(-dy * tail + py * 3)),
               (round(dx * L), round(dy * L)),
               (round(-dx * tail - px * 3), round(-dy * tail - py * 3))]
        if pts != self._pts:
            self._pts = pts
            self.needle.points = pts

    def step(self):
        d = self.target - self.v
        if abs(d) > 0.002:
            self.v += d * 0.12 if abs(d) > 0.02 else d
            self._draw()


# broadcast-style team colours (country sides and IPL franchises)
TEAM_COLOURS = {
    "chennai super kings": 0xF9CD05, "mumbai indians": 0x004BA0, "royal challengers": 0xD1121B,
    "kolkata knight riders": 0x3A225D, "sunrisers hyderabad": 0xF26522, "delhi capitals": 0x17449B,
    "rajasthan royals": 0xEA1A85, "punjab kings": 0xDD1F2D, "gujarat titans": 0x2C3E66,
    "lucknow super giants": 0x00AEEF, "south africa": 0x007A4D, "new zealand": 0x3A3A3A,
    "sri lanka": 0x1B3F8B, "west indies": 0x7B1E3A, "afghanistan": 0x1559B7,
    "bangladesh": 0x006A4E, "netherlands": 0xF36C21, "zimbabwe": 0xD40000, "australia": 0xF2C200,
    "pakistan": 0x0B6B3A, "scotland": 0x2A3F8F, "ireland": 0x169B62, "england": 0x1B3A73,
    "india": 0x1F5FBF, "nepal": 0xDC143C, "oman": 0xC8102E, "uae": 0x00843D, "usa": 0x1C3F94,
    "csk": 0xF9CD05, "mi": 0x004BA0, "rcb": 0xD1121B, "kkr": 0x3A225D, "srh": 0xF26522,
    "dc": 0x17449B, "rr": 0xEA1A85, "pbks": 0xDD1F2D, "gt": 0x2C3E66, "lsg": 0x00AEEF,
    "ind": 0x1F5FBF, "aus": 0xF2C200, "eng": 0x1B3A73, "pak": 0x0B6B3A, "sa": 0x007A4D,
    "rsa": 0x007A4D, "nz": 0x3A3A3A, "sl": 0x1B3F8B, "wi": 0x7B1E3A, "afg": 0x1559B7,
    "ban": 0x006A4E, "ned": 0xF36C21, "zim": 0xD40000, "ire": 0x169B62, "sco": 0x2A3F8F,
}
_SPARE = (0x7A3E9D, 0x0E7C86, 0xB5532A, 0x3B6E22, 0x8C1C4A, 0x2D5DA8)


def team_colour(name):
    n = (name or "").lower().strip()
    if not n:
        return 0x2A2F36
    if n in TEAM_COLOURS:
        return TEAM_COLOURS[n]
    for key in sorted(TEAM_COLOURS, key=len, reverse=True):     # "India Women" -> india
        if len(key) > 3 and key in n:
            return TEAM_COLOURS[key]
    return _SPARE[sum(ord(ch) for ch in n) % len(_SPARE)]


def _nop(*_a):
    pass


# screen hooks: the classic theme needs none of these, aura fills them in below
th_weather = th_air = th_port = th_index = th_team = th_minute = th_second = th_frame = _nop
NEWS_X = 5
SEG_COLS = (1, 7, 10)          # news progress: current, other headlines, unused


def show_index_error(i, msg):
    DATA.setdefault("mkt", {})[i] = msg
    mkt_chg[i].text = msg
    mkt_chg[i].color = GREYS[6]


# ============================================================= WEATHER SCREEN
if CLASSIC:
    weather_grp = displayio.Group()
    root = weather_grp

    rect(138, 8, 1, 156, 6)
    rect(98, 106, 36, 1, 6)
    text(F_TITLE, "WEATHER", 5, 4, GREYS[1])
    text(F_SMALL, "INTERNET", 90, 4, GREYS[5])
    text(F_SMALL, "STATION", 90, 15, GREYS[5])
    root.append(vectorio.Circle(pixel_shader=pal, radius=2, x=8, y=40, color_index=2))
    text(F_MED, "C", 12, 34, GREYS[2])
    lbl_temp = text(F_BIG, "--.-", 72, 72, GREYS[0], center=True)
    text(F_MED, "TOWN:", 5, 108, GREYS[7])
    text(F_MED, TOWN[:6].upper(), 58, 108, GREYS[3])
    lbl_feels = text(F_MED, "", 5, 128, GREYS[4])
    lbl_range = text(F_SMALL, "Low --  High --", 5, 151, GREYS[6])

    # clock panel (replaces the old "last 24h" graph and digital clock)
    rrect(144, 6, 174, 86, 6, 10)
    wx_clock = AnalogClock(root, 188, 49, 40)
    wx_clock.colours(0x0C0C0C, 0x3A3A3A, 0x5A5A5A, 0xD0D0D0, 0xD8D8D8, 0xF4F4F4, 0xE84040)
    lbl_wday = text(F_TITLE, "---", 238, 12, GREYS[1])
    lbl_wdate = text(F_MED, "", 238, 36, GREYS[3])
    lbl_wdaypct = text(F_SMALL, "", 238, 62, GREYS[6])
    wx_daybar = displayio.Bitmap(72, 3, 3)
    wx_daypal = displayio.Palette(3)
    wx_daypal[0], wx_daypal[1], wx_daypal[2] = tf(GREYS[8]), tf(GREEN), tf(GREYS[10])
    root.append(displayio.TileGrid(wx_daybar, pixel_shader=wx_daypal, x=238, y=78))

    tile_vals = []
    for i, name in enumerate(("HUM %", "WIND m/s", "PM2.5")):
        x = 144 + i * 60
        rrect(x, 97, 54, 34, 4, 9)
        text(F_SMALL, name, x + 27, 104, GREYS[3], center=True)
        tile_vals.append(text(F_MED, "--", x + 27, 117, GREYS[2], center=True))
    text(F_SMALL, "CURRENT WEATHER", 168, 135, GREYS[4])
    lbl_counter = text(F_SMALL, "0", 308, 135, GREYS[9])
    weather_ticker = Ticker(148, 150)
else:
    # Living sky: the background is the weather report (time of day + conditions),
    # frosted-glass cards, a big symbol and a Swiss station clock.
    weather_grp = displayio.Group()
    root = weather_grp
    wx_bg = Backdrop(root, cards=((164, 6, 150, 88, 9), (164, 100, 47, 40, 7),
                                  (215, 100, 47, 40, 7), (266, 100, 48, 40, 7),
                                  (4, 146, 312, 21, 7)))
    text(F_TITLE, TOWN[:13].upper(), 8, 6, WHITE)
    wx_icon = WeatherIcon(root, 2, 28)
    lbl_temp = text(F_BIG, "--", 66, 27, WHITE)
    wx_deg = ring(root, 120, 30, 5, WHITE, 2)
    lbl_cond = text(F_MED, "", 8, 82, WHITE)
    lbl_feels = text(F_MED, "", 8, 103, 0xE6EDF5)
    lbl_range = text(F_MED, "", 8, 123, 0xE6EDF5)
    wx_clock = AnalogClock(root, 206, 50, 38, tip=True, blunt=True)
    wx_clock.colours(0xF6F6F2, 0xC9CED4, 0x55595E, 0x141414, 0x141414, 0x141414, 0xD22630)
    lbl_wday = text(F_TITLE, "---", 252, 13, WHITE)
    lbl_wdate = text(F_MED, "", 252, 35, 0xEEF3F8)
    lbl_wdaypct = text(F_SMALL, "", 252, 60, 0xD5DEE8)
    wx_daybar = displayio.Bitmap(56, 3, 3)
    wx_daypal = displayio.Palette(3)
    wx_daypal[0], wx_daypal[1], wx_daypal[2] = tf(0x5C6B7A), tf(0xFFD27A), tf(0)
    root.append(displayio.TileGrid(wx_daybar, pixel_shader=wx_daypal, x=252, y=78))
    tile_vals = []
    for i, name in enumerate(("HUM %", "WIND", "PM2.5")):
        x = 164 + i * 51
        text(F_SMALL, name, x + 23, 107, 0xD5DEE8, center=True)
        tile_vals.append(text(F_MED, "--", x + 23, 121, WHITE, center=True))
    lbl_counter = Ghost()
    weather_ticker = Ticker(10, 149, 300, bg=0x203040, fg=WHITE, box=None)
    wx_code, wx_isday = 0, 1

    SKY = {   # top, middle, bottom of the sky for clear weather
        "day": (0x0A47A3, 0x2C7BD6, 0x63A8E8), "dawn": (0x22285C, 0x784886, 0xEE946A),
        "dusk": (0x15153E, 0x672C6C, 0xE2663D), "night": (0x03060F, 0x0A1430, 0x1A2952)}
    COND = {  # (day, night) skies for other weather
        "cloudy": ((0x3B4859, 0x667586, 0x8F9CAB), (0x0B0E14, 0x1A202B, 0x2C3442)),
        "fog": ((0x535C68, 0x79828E, 0x9DA5AE), (0x14171C, 0x262A31, 0x3A3F47)),
        "rain": ((0x1D2A3A, 0x33465B, 0x4E647C), (0x05080D, 0x0F1622, 0x1D2838)),
        "storm": ((0x14111F, 0x2B2440, 0x4A3F66), (0x05040A, 0x120F1D, 0x241E36)),
        "snow": ((0x46607D, 0x7790AB, 0xA6B8CC), (0x0E1420, 0x22304A, 0x3B4D6B))}

    def wx_kind(code):
        if code in (0, 1):
            return "clear"
        if code == 2:
            return "partly"
        if code == 3:
            return "cloudy"
        if code in (45, 48):
            return "fog"
        if 51 <= code <= 57:
            return "drizzle"
        if 61 <= code <= 67 or 80 <= code <= 82:
            return "rain"
        if 71 <= code <= 77 or code in (85, 86):
            return "snow"
        return "storm" if code >= 95 else "cloudy"

    def wx_sky():
        h = time.localtime().tm_hour
        phase = ("dawn" if h < 8 else "dusk" if h >= 17 else "day") if wx_isday else "night"
        kind = wx_kind(wx_code)
        cond = {"drizzle": "rain"}.get(kind, kind)
        if cond in COND:
            day, night = COND[cond]
            stops = night if phase == "night" else day
            if phase in ("dawn", "dusk"):          # a hint of sunrise/sunset behind the clouds
                stops = tuple(mix(a, b, 0.35) for a, b in zip(stops, SKY[phase]))
        else:
            stops = SKY[phase]
        wx_bg.colours(stops, 0x000000, 0.34)
        weather_ticker.pal[0] = wx_bg.glass_at(156)
        wx_icon.show(kind, phase != "night")

    def th_weather(cur, d):
        global wx_code, wx_isday
        wx_code = cur.get("weather_code", 0)
        wx_isday = cur.get("is_day", 1)
        lbl_temp.text = "%d" % round(cur["temperature_2m"])
        wx_deg.x = 66 + px_width(F_BIG, lbl_temp.text) + 4
        lbl_cond.text = WMO.get(wx_code, "")[:17]
        lbl_feels.text = "Feels like %d°" % round(cur["apparent_temperature"])
        vals = [t for t in d["hourly"]["temperature_2m"] if t is not None][-24:]
        if vals:
            lbl_range.text = "Low %d°  High %d°" % (round(min(vals)), round(max(vals)))
        wx_sky()

    def th_air(cur):
        pm = cur["pm2_5"]
        tile_vals[2].color = (0x7CE38B if pm <= 30 else 0xC6E36B if pm <= 60 else 0xFFD84D
                              if pm <= 90 else 0xFF9F43 if pm <= 120 else 0xFF6B6B
                              if pm <= 250 else 0xD08CFF)

    wx_sky()


# ============================================================= PORTFOLIO SCREEN
if CLASSIC:
    port_grp = displayio.Group()
    root = port_grp

    text(F_TITLE, "PORTFOLIO", 5, 4, GREYS[1])
    text(F_SMALL, "ZERODHA", 98, 4, GREYS[5])
    text(F_SMALL, "HOLDINGS", 98, 15, GREYS[5])
    lbl_pclock = text(F_TITLE, "--:--", 315, 4, GREYS[4], right=True)
    rect(5, 30, 310, 1, 8)
    rect(160, 38, 1, 64, 6)

    text(F_SMALL, "TODAY'S P&L", 6, 38, GREYS[5])
    lbl_day = text(F_MONEY, "--", 6, 54, GREYS[0])
    lbl_day_pct = text(F_MED, "", 6, 86, GREYS[3])
    text(F_SMALL, "TOTAL P&L", 168, 38, GREYS[5])
    lbl_tot = text(F_MONEY, "--", 168, 54, GREYS[0])
    lbl_tot_pct = text(F_MED, "", 168, 86, GREYS[3])

    port_tiles = []
    for i, name in enumerate(("INVESTED", "CURRENT", "STOCKS")):
        x = 5 + i * 105
        w = 100
        rrect(x, 110, w, 34, 4, 9)
        text(F_SMALL, name, x + w // 2, 117, GREYS[3], center=True)
        port_tiles.append(text(F_MED, "--", x + w // 2, 128, GREYS[2], center=True))

    text(F_SMALL, "MOVERS", 6, 151, GREYS[4])
    port_ticker = Ticker(54, 150, 260)
else:
    # Mood: the backdrop glows green or red with the day, and a dial (a preview of
    # the servo gauge project) swings to today's % move.
    port_grp = displayio.Group()
    root = port_grp
    port_bg = Backdrop(root, cards=((5, 29, 152, 114, 9), (4, 146, 312, 21, 7)))
    text(F_TITLE, "PORTFOLIO", 8, 5, WHITE)
    lbl_pstocks = text(F_SMALL, "ZERODHA", 104, 9, 0x9AA3AD)
    lbl_pclock = text(F_TITLE, "--:--", 314, 5, 0xB8C0C8, right=True)
    port_gauge = Gauge(root, 81, 112, 66, span=3.0)
    text(F_SMALL, "-3%", 13, 118, 0xB0B7BF)
    text(F_SMALL, "+3%", 149, 118, 0xB0B7BF, right=True)
    text(F_SMALL, "TODAY", 81, 36, 0xB0B7BF, center=True)
    lbl_day_pct = text(F_MED, "", 81, 126, WHITE, center=True)
    text(F_SMALL, "TODAY'S P&L", 166, 32, 0x9AA3AD)
    lbl_day = text(F_MONEY, "--", 165, 44, WHITE)
    text(F_SMALL, "TOTAL P&L", 166, 77, 0x9AA3AD)
    lbl_tot = text(F_TITLE, "--", 166, 88, WHITE)
    lbl_tot_pct = text(F_SMALL, "", 314, 92, WHITE, right=True)
    rect(166, 111, 148, 1, 9)
    text(F_SMALL, "INVESTED", 166, 117, 0x9AA3AD)
    text(F_SMALL, "CURRENT", 166, 131, 0x9AA3AD)
    port_tiles = [text(F_MED, "--", 314, 113, 0xE6EAEE, right=True),
                  text(F_MED, "--", 314, 127, 0xE6EAEE, right=True), Ghost()]
    port_ticker = Ticker(10, 149, 300, bg=0x101418, fg=WHITE, box=None)

    def port_mood(sign):
        glow = {1: 0x0F5A2C, -1: 0x6A1218}.get(sign, 0x22272D)
        port_bg.colours((0x07090B, mix(0x07090B, glow, 0.35), glow), 0xFFFFFF, 0.07)
        port_ticker.pal[0] = port_bg.glass_at(156)

    def th_port(v):
        if v is None:                                   # logged out
            port_mood(0)
            port_gauge.set(0)
            lbl_pstocks.text = "ZERODHA"
            return
        day, day_pct, total, total_pct, invested, current, n = v
        port_mood(1 if day >= 0 else -1)
        port_gauge.set(day_pct)
        lbl_tot_pct.text = "%+.2f%%" % total_pct
        npos = pos_cache[2] if pos_cache else 0
        lbl_pstocks.text = "ZERODHA - %d STOCKS%s" % (n, (", %d POS" % npos) if npos else "")

    def th_frame(showing):
        if showing == "portfolio":
            port_gauge.step()
        elif showing == "cricket":
            cric_sync()

    port_mood(0)


# ============================================================= CRICKET SCREEN
if CLASSIC:
    cric_grp = displayio.Group()
    root = cric_grp

    text(F_TITLE, "CRICKET", 5, 4, GREYS[1])
    lbl_ctype = text(F_SMALL, "", 82, 4, GREYS[5])
    lbl_clive = text(F_SMALL, "", 82, 15, GREYS[5])
    lbl_cclock = text(F_TITLE, "--:--", 315, 4, GREYS[4], right=True)
    lbl_cpage = text(F_SMALL, "", 262, 10, GREYS[5], right=True)       # "1/3": followed matches
    rect(5, 30, 310, 1, 8)
    lbl_cname = text(F_SMALL, "No match selected", 6, 34, GREYS[3])
    cric_team, cric_overs, cric_score = [], [], []
    for i in range(2):
        y0 = 52 + i * 46
        rrect(5, y0, 310, 42, 4, 10)
        cric_team.append(text(F_TITLE, "---", 14, y0 + 2, GREYS[2]))
        cric_overs.append(text(F_SMALL, "", 14, y0 + 26, GREYS[5]))
        cric_score.append(text(F_TIME, "", 306, y0 + 4, GREYS[2], right=True))
    cric_ticker = Ticker(10, 150, 300)
else:
    # Broadcast scorebug: team-colour blocks, big score, mown-pitch backdrop.
    cric_grp = displayio.Group()
    root = cric_grp
    cric_bg = Backdrop(root, cards=((5, 45, 310, 44, 6), (5, 93, 310, 44, 6), (4, 146, 312, 21, 7)),
                       stripes=20)
    cric_bg.colours((0x0A2414, 0x0F3A1F, 0x15502B), 0x000000, 0.55)
    text(F_TITLE, "CRICKET", 8, 5, WHITE)
    cric_pill = RoundRect(84, 6, 58, 16, 4, fill=0xE0242F)
    root.append(cric_pill)
    lbl_clive = text(F_SMALL, "", 113, 14, WHITE, center=True)
    lbl_ctype = Ghost()
    lbl_cclock = text(F_TITLE, "--:--", 314, 5, 0xCFE3D6, right=True)
    lbl_cpage = text(F_SMALL, "", 262, 10, 0xCFE3D6, right=True)       # "1/3": followed matches
    lbl_cname = text(F_SMALL, "No match selected", 8, 30, 0xE8F2EB)
    cric_team, cric_overs, cric_score, cric_block, cric_bat = [], [], [], [], []
    for i in range(2):
        y0 = 45 + i * 48
        bp = displayio.Palette(1)
        bp[0] = tf(0x2A2F36)
        blk = vectorio.Rectangle(pixel_shader=bp, width=64, height=44, x=5, y=y0)
        root.append(blk)
        cric_block.append(bp)
        cric_team.append(text(F_TITLE, "", 37, y0 + 19, WHITE, center=True))
        cric_overs.append(text(F_SMALL, "", 78, y0 + 26, 0xBFD3C6))
        cric_score.append(text(F_TIME, "", 306, y0 + 9, WHITE, right=True))
        dot_pal = displayio.Palette(1)
        dot_pal[0] = tf(0xE0242F)
        dot = vectorio.Circle(pixel_shader=dot_pal, radius=4, x=84, y=y0 + 14)
        dot.hidden = True
        root.append(dot)
        cric_bat.append(dot)
    cric_names = [text(F_MED, "", 78, 51 + i * 48, WHITE) for i in range(2)]
    cric_ticker = Ticker(10, 149, 300, bg=cric_bg.glass_at(156), fg=WHITE, box=None)

    def th_team(i, name, batting):
        c = team_colour(name if name else "")
        cric_block[i][0] = c
        cric_team[i].color = 0x111111 if luma(c) > 150 else WHITE
        cric_bat[i].hidden = not batting
        x = 96 if batting else 78
        room = 306 - px_width(F_TIME, cric_score[i].text) - 8 - x      # Test scores get long
        nm = _fit(F_MED, (name or "")[:14], room) if room > 24 else ""
        cric_names[i].text = nm
        cric_names[i].anchored_position = (x, 51 + i * 48)
        cric_names[i].color = WHITE if batting else 0xA9BDB0
        cric_score[i].color = WHITE if batting else 0xA9BDB0
        info = cric_overs[i].text.replace("  BATTING", "")
        cric_overs[i].text = "" if info.strip().lower() == (name or "").strip().lower()[:24] else info

    cric_pill_state = [None]

    def cric_sync():
        """Keep the LIVE/RESULT pill in step with the status label."""
        live = lbl_clive.text
        if live == cric_pill_state[0]:
            return
        cric_pill_state[0] = live
        cric_pill.hidden = not live
        lbl_clive.color = WHITE
        if live:
            cric_pill.fill = 0xE0242F if live == "LIVE" else 0x3A4A40


# ============================================================= MARKETS SCREEN
if CLASSIC:
    mkt_grp = displayio.Group()
    root = mkt_grp

    text(F_TITLE, "MARKETS", 5, 4, GREYS[1])
    text(F_SMALL, "INDIA", 92, 4, GREYS[5])
    text(F_SMALL, "USA", 92, 15, GREYS[5])
    lbl_mclock = text(F_TITLE, "--:--", 315, 4, GREYS[4], right=True)
    rect(5, 30, 310, 1, 8)
    INDICES = (
        {"name": "SENSEX", "yahoo": "%5EBSESN", "mkt": "in"},
        {"name": "NIFTY 50", "yahoo": "%5ENSEI", "mkt": "in"},
        {"name": "NASDAQ", "fmp": "^IXIC", "mkt": "us"},
        {"name": "S&P 500", "fmp": "^GSPC", "mkt": "us"},
    )
    mkt_val, mkt_chg, mkt_state = [], [], []
    for i, ix in enumerate(INDICES):
        x = 5 + (i % 2) * 157
        y = 35 + (i // 2) * 56
        rrect(x, y, 153, 52, 4, 10)
        text(F_SMALL, ix["name"], x + 7, y + 3, GREYS[4])
        mkt_state.append(text(F_SMALL, "", x + 147, y + 3, GREYS[6], right=True))
        mkt_val.append(text(F_TITLE, "--", x + 7, y + 14, GREYS[0]))
        mkt_chg.append(text(F_MED, "", x + 7, y + 32, GREYS[3]))
    mkt_ticker = Ticker(10, 150, 300)
else:
    # Trading terminal: amber on black, one row per index with a change bar.
    mkt_grp = displayio.Group()
    root = mkt_grp
    _bg = skin_screen_bg()
    if _bg is not None:
        root.append(_bg)
    AMBER = 0xFFA028
    mkt_band_pal = displayio.Palette(1)
    mkt_band_pal[0] = tf(AMBER)
    root.append(vectorio.Rectangle(pixel_shader=mkt_band_pal, width=320, height=25, x=0, y=0))
    text(F_TITLE, "MARKETS", 7, 2, 0x000000)
    text(F_SMALL, "INDIA  USA", 92, 7, 0x4A2A00)
    lbl_mclock = text(F_TITLE, "--:--", 314, 2, 0x000000, right=True)
    INDICES = (
        {"name": "SENSEX", "yahoo": "%5EBSESN", "mkt": "in"},
        {"name": "NIFTY 50", "yahoo": "%5ENSEI", "mkt": "in"},
        {"name": "NASDAQ", "fmp": "^IXIC", "mkt": "us"},
        {"name": "S&P 500", "fmp": "^GSPC", "mkt": "us"},
    )
    mkt_val, mkt_chg, mkt_abs, mkt_dot, mkt_bar, mkt_barpal = [], [], [], [], [], []
    mkt_state = [Ghost() for _ in INDICES]       # open/closed is the dot's colour
    for i, ix in enumerate(INDICES):
        y = 29 + i * 29
        if i:
            rect(6, y, 308, 1, 9)
        dp = displayio.Palette(1)
        dp[0] = tf(0x3A3A3A)
        root.append(vectorio.Circle(pixel_shader=dp, radius=4, x=11, y=y + 14))
        mkt_dot.append(dp)
        text(F_MED, ix["name"], 20, y + 6, AMBER)
        mkt_val.append(text(F_TITLE, "--", 196, y + 5, 0xF2F2F2, right=True))
        mkt_chg.append(text(F_MED, "", 262, y + 6, 0xB0B0B0, right=True))
        mkt_abs.append(text(F_SMALL, "", 314, y + 3, 0x8C8C8C, right=True))
        rect(268, y + 21, 46, 1, 8)
        rect(290, y + 17, 1, 9, 6)
        bp = displayio.Palette(1)
        bp[0] = tf(GREEN)
        bar = vectorio.Rectangle(pixel_shader=bp, width=1, height=5, x=290, y=y + 19)
        bar.hidden = True
        root.append(bar)
        mkt_bar.append(bar)
        mkt_barpal.append(bp)
    rect(6, 146, 308, 1, 8)
    mkt_ticker = Ticker(10, 151, 300, bg=_SKIN_BG[0].colour_at(151) if _SKIN_BG else 0x000000,
                        fg=AMBER, box=None)

    def th_index(i, last, change, pct, is_open):
        mkt_chg[i].text = "%+.2f%%" % pct
        mkt_abs[i].text = "%+.2f" % change
        mkt_dot[i][0] = GREEN if is_open else 0x4A4A4A
        w = min(23, max(1, int(abs(pct) / 2.0 * 23 + 0.5)))      # full bar = 2 %
        mkt_barpal[i][0] = GREEN if change >= 0 else RED
        mkt_bar[i].width = w
        mkt_bar[i].x = 291 if change >= 0 else 290 - w
        mkt_bar[i].hidden = False

    def show_index_error(i, msg):
        mkt_chg[i].text = ""
        mkt_abs[i].text = msg
        mkt_abs[i].color = 0x8C8C8C
        mkt_bar[i].hidden = True


# ============================================================= NEWS SCREEN
if CLASSIC:
    news_grp = displayio.Group()
    root = news_grp

    text(F_TITLE, "NEWS", 5, 4, GREYS[1])
    lbl_ncount = text(F_TITLE, "", 62, 4, GREYS[5])           # "3/10"
    lbl_nclock = text(F_TITLE, "--:--", 315, 4, GREYS[4], right=True)
    # progress bar: one segment per headline, the current one lit
    NEWS_COUNT = max(1, min(15, int(cfg("NEWS_COUNT") or "10")))
    news_seg = []
    _sw = (310 - (NEWS_COUNT - 1) * 2) // NEWS_COUNT
    for i in range(NEWS_COUNT):
        news_seg.append(vectorio.Rectangle(pixel_shader=pal, width=_sw, height=3,
                                           x=5 + i * (_sw + 2), y=28, color_index=9))
        root.append(news_seg[i])
    # headline: 4 lines at 24 px, or 5 lines at 20 px when it is long
    NEWS_TOP, NEWS_BOT, NEWS_W = 36, 147, 310
    news_big = [text(F_NEWS, "", 5, 0, GREYS[0]) for _ in range(4)]
    news_med = [text(F_NEWS2, "", 5, 0, GREYS[0]) for _ in range(5)]
    lbl_nsrc = text(F_SMALL, "", 5, 158, GREYS[4])
    lbl_nfoot = text(F_SMALL, "", 315, 158, GREYS[6], right=True)
else:
    # Lower third: red story tag, big white headline, progress dots.
    news_grp = displayio.Group()
    root = news_grp
    news_bg = Backdrop(root)
    news_bg.colours((0x0C1A3A, 0x08122A, 0x04070F))
    tag = displayio.Palette(1)
    tag[0] = tband(0xD7192A)
    root.append(vectorio.Rectangle(pixel_shader=tag, width=104, height=23, x=0, y=0))
    root.append(vectorio.Rectangle(pixel_shader=tag, width=3, height=106, x=7, y=38))
    text(F_TITLE, "TOP STORY", 7, 4, WHITE)
    lbl_ncount = text(F_TITLE, "", 112, 4, 0x8FA3C7)
    lbl_nclock = text(F_TITLE, "--:--", 314, 4, 0x8FA3C7, right=True)
    NEWS_COUNT = max(1, min(15, int(cfg("NEWS_COUNT") or "10")))
    news_seg = []
    for i in range(NEWS_COUNT):
        dot = vectorio.Circle(pixel_shader=pal, radius=2, x=314 - (NEWS_COUNT - 1 - i) * 9, y=161,
                              color_index=9)
        root.append(dot)
        news_seg.append(dot)
    SEG_COLS = (I_WHITE, 6, 9)
    NEWS_TOP, NEWS_BOT, NEWS_W, NEWS_X = 30, 150, 298, 17
    news_big = [text(F_NEWS, "", NEWS_X, 0, WHITE) for _ in range(4)]
    news_med = [text(F_NEWS2, "", NEWS_X, 0, WHITE) for _ in range(5)]
    lbl_nsrc = text(F_SMALL, "", 8, 156, 0xFF5A66)
    lbl_nfoot = Ghost()


# ============================================================= ANALOG CLOCK SCREEN
# Big analog clock; also used (dark and dimmed) as the night screen.
if CLASSIC:
    clock_grp = displayio.Group()
    root = clock_grp

    big_clock = AnalogClock(root, 86, 85, 80, numbers=True)
    lbl_cday = text(F_TITLE, "", 180, 8, GREYS[1])
    lbl_cdate = text(F_TIME, "", 180, 28, GREYS[0])
    lbl_cyear = text(F_SMALL, "", 182, 64, GREYS[5])
    lbl_ctemp = text(F_MED, "", 180, 84, GREYS[2])
    lbl_cdesc = text(F_SMALL, "", 182, 106, GREYS[5])
    lbl_cpct = text(F_SMALL, "", 182, 128, GREYS[6])
    day_bar = displayio.Bitmap(130, 5, 3)
    day_pal = displayio.Palette(3)
    day_pal[0], day_pal[1], day_pal[2] = tf(GREYS[9]), tf(GREEN), tf(GREYS[10])
    root.append(displayio.TileGrid(day_bar, pixel_shader=day_pal, x=182, y=146))
    CLK_TEXT = (lbl_cday, lbl_cdate, lbl_cyear, lbl_ctemp, lbl_cdesc, lbl_cpct)
    CLK_DAY_COL = (GREYS[1], GREYS[0], GREYS[5], GREYS[2], GREYS[5], GREYS[6])
    night_mode = False


    def clock_theme(night):
        if night:
            big_clock.colours(0x000000, 0x1A1A1A, 0x262626, 0x5A5A5A, 0x6A6A6A, 0x7A7A7A, 0x6A1A1A,
                              numbers=0x444444)
            for lbl in CLK_TEXT:
                lbl.color = 0x4A4A4A
            day_pal[0], day_pal[1] = tf(0x141414), tf(0x1E4A2E)
        else:
            big_clock.colours(0x0C0C0C, 0x4A4A4A, 0x6A6A6A, 0xE6E6E6, 0xE0E0E0, 0xFFFFFF, 0xFF4848,
                              numbers=0xB4B4B4)
            for lbl, col in zip(CLK_TEXT, CLK_DAY_COL):
                lbl.color = col
            day_pal[0], day_pal[1] = tf(GREYS[9]), tf(GREEN)
else:
    # Station clock by day (white Swiss face, red "lollipop" seconds hand);
    # warm amber at night so the bedroom isn't lit blue.
    clock_grp = displayio.Group()
    root = clock_grp
    _bg = skin_screen_bg()
    if _bg is not None:
        root.append(_bg)
    big_clock = AnalogClock(root, 86, 85, 80, numbers=True, tip=True, blunt=True)
    lbl_cday = text(F_TITLE, "", 180, 8, GREYS[1])
    lbl_cdate = text(F_TIME, "", 180, 28, GREYS[0])
    lbl_cyear = text(F_SMALL, "", 182, 64, GREYS[5])
    lbl_ctemp = text(F_MED, "", 180, 84, GREYS[2])
    lbl_cdesc = text(F_SMALL, "", 182, 106, GREYS[5])
    lbl_cpct = text(F_SMALL, "", 182, 128, GREYS[6])
    day_bar = displayio.Bitmap(130, 5, 3)
    day_pal = displayio.Palette(3)
    day_pal[0], day_pal[1], day_pal[2] = tf(GREYS[9]), tf(GREEN), tf(GREYS[10])
    root.append(displayio.TileGrid(day_bar, pixel_shader=day_pal, x=182, y=146))
    CLK_TEXT = (lbl_cday, lbl_cdate, lbl_cyear, lbl_ctemp, lbl_cdesc, lbl_cpct)
    CLK_DAY_COL = (0xFFFFFF, 0xFFFFFF, 0x9A9A9A, 0xE0E0E0, 0x9A9A9A, 0x8A8A8A)
    night_mode = False

    def clock_theme(night):
        if night:
            big_clock.colours(0x000000, 0x1C1000, 0x2A1A04, 0x6A4208, 0x8A5A12, 0xA0691A, 0x6A1A08,
                              numbers=0x5A3A0A)
            for lbl in CLK_TEXT:
                lbl.color = 0x6A4612
            day_pal[0], day_pal[1] = tf(0x140C02), tf(0x5A3A0A)
        else:
            big_clock.colours(0xF6F6F2, 0x8A8F96, 0x3A3D42, 0x111111, 0x111111, 0x111111, 0xD22630,
                              numbers=0x111111)
            for lbl, col in zip(CLK_TEXT, CLK_DAY_COL):
                lbl.color = col
            day_pal[0], day_pal[1] = tf(0x2A2A2A), tf(0xD22630)

DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def desk_text():                 # replaced by the presence sensor code further down
    return ""


def clock_minute(t):
    lbl_cday.text = DAYS[t.tm_wday]
    lbl_cdate.text = "%02d %s" % (t.tm_mday, MONTHS[t.tm_mon - 1])
    lbl_cyear.text = desk_text() or str(t.tm_year)
    lbl_wday.text = DAYS[t.tm_wday][:3]
    lbl_wdate.text = "%02d %s" % (t.tm_mday, MONTHS[t.tm_mon - 1])
    frac = (t.tm_hour * 60 + t.tm_min) / 1440
    lbl_cpct.text = "%d%% OF THE DAY GONE" % int(frac * 100)
    lbl_wdaypct.text = "DAY %d%%" % int(frac * 100)
    day_bar.fill(0)
    if int(130 * frac):
        bitmaptools.fill_region(day_bar, 0, 0, int(130 * frac), 5, 1)
    wx_daybar.fill(0)
    if int(wx_daybar.width * frac):
        bitmaptools.fill_region(wx_daybar, 0, 0, int(wx_daybar.width * frac), 3, 1)
    th_minute(t)


clock_theme(False)

# ============================================================= EXTRA SCREENS
# Stat of the day, holdings heatmap, internet health, trivia, a virtual pet and three
# night screensavers (matrix, fire, stars). Each one is a Screen: the main loop calls
# tick() every pass (background refresh), enter() when it appears, frame() while it is
# showing, boot() for the BOOT button and second() once a second.

class Screen:
    dwell = None                    # seconds on screen when auto-rotating (None = SCREEN_SECONDS)

    PLAIN = False                   # True: no skin background (the animations draw their own)

    def __init__(self):
        self.grp = displayio.Group()
        bg = None if self.PLAIN else skin_screen_bg()
        if bg is not None:
            self.grp.append(bg)

    def tick(self, now):
        pass

    def enter(self, now):
        pass

    def frame(self, now):
        pass

    def boot(self, now):
        pass

    def second(self, hhmm):
        if self.clock is not None:
            self.clock.text = hhmm

    def skip(self):
        return False

    def refresh(self):
        pass

    clock = None


def _head(title, accent, sub=""):
    """Common header: an accent bar, the title, an optional subtitle and the clock."""
    p = displayio.Palette(1)
    p[0] = tf(accent)
    root.append(vectorio.Rectangle(pixel_shader=p, width=3, height=18, x=0, y=3))
    text(F_TITLE, title, 8, 3, WHITE)
    s = text(F_SMALL, sub, 8 + px_width(F_TITLE, title) + 8, 8, 0x8A9099)
    c = text(F_TITLE, "--:--", 314, 3, 0x9AA3AD, right=True)
    return s, c


def _tile(x, y, w, h, label, fill=0x1A1E23, both=False):
    root.append(RoundRect(x, y, w, h, 5, fill=fill))
    lab = text(F_SMALL, label, x + 6, y + 4, 0x8A9099)
    val = text(F_MED, "--", x + 6, y + 17, WHITE)
    return (lab, val) if both else val


def _shuffle(items):
    for i in range(len(items) - 1, 0, -1):
        j = random.randint(0, i)
        items[i], items[j] = items[j], items[i]
    return items


def _tagless(h):
    """Text of an HTML fragment: tags removed, a few entities decoded, trimmed."""
    while True:
        a = h.find("<")
        if a < 0:
            break
        b = h.find(">", a)
        if b < 0:
            h = h[:a]
            break
        h = h[:a] + h[b + 1:]
    return h.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#39;", "'").strip()


def _cells(row, tag="<td"):
    return [_tagless(c[c.find(">") + 1:]) for c in row.split(tag)[1:]]


def _ago(secs):
    secs = int(max(0, secs))
    if secs < 90:
        return "%ds" % secs
    if secs < 3600:
        return "%dm" % (secs // 60)
    if secs < 172800:
        return "%dh %dm" % (secs // 3600, secs // 60 % 60)
    return "%dd %dh" % (secs // 86400, secs // 3600 % 24)


EXTRA = {}
port_day_pct = None             # today's portfolio move, set by get_portfolio (None = no data)


# ------------------------------------------------------------- stat of the day
# A player's international numbers for this year, from ESPNcricinfo Statsguru.
# STAT_PLAYERS = "253802:Virat Kohli,625383:Jasprit Bumrah:bowl"  (Cricinfo player id:name[:bowl])
# The BOOT button moves to the next player. Without data it shows a cricket fact instead.
STAT_DEFAULT = ("253802:Virat Kohli,34102:Rohit Sharma,625383:Jasprit Bumrah:bowl,"
                "1070173:Shubman Gill")


def parse_players(text_):
    out = []
    for p in (text_ or STAT_DEFAULT).split(","):
        f = [x.strip() for x in p.split(":")]
        if len(f) >= 2 and f[0].isdigit():
            out.append((f[0], f[1], len(f) > 2 and f[2].lower().startswith("bowl")))
    return out


STAT_PLAYERS = parse_players(cfg("STAT_PLAYERS"))
STAT_CLASS = cfg("STAT_CLASS") or "11"          # 11 all internationals, 1 Tests, 2 ODIs, 3 T20Is
STAT_URL = ("https://stats.espncricinfo.com/ci/engine/player/%s.html"
            "?class=%s;template=results;type=%s;view=year")
STAT_FORMAT = {"1": "Tests", "2": "ODIs", "3": "T20Is", "11": "internationals"}.get(STAT_CLASS, "matches")
CRICKET_FACTS = (
    ("100", "international hundreds", "Sachin Tendulkar is the only player with 100 international centuries."),
    ("264", "highest ODI score", "Rohit Sharma against Sri Lanka at Eden Gardens, Kolkata, 2014."),
    ("99.94", "Test batting average", "Don Bradman's career average - nobody else is close."),
    ("800", "Test wickets", "Muttiah Muralidaran, the most in Test history."),
    ("15,921", "Test runs", "Sachin Tendulkar, the most in Test history."),
    ("18,426", "ODI runs", "Sachin Tendulkar, the most in ODI history."),
    ("619", "Test wickets", "Anil Kumble, India's leading Test wicket-taker."),
    ("10", "wickets in an innings", "Anil Kumble took all ten against Pakistan in Delhi, 1999."),
    ("6", "sixes in an over", "Yuvraj Singh off Stuart Broad, T20 World Cup, Durban, 2007."),
    ("3", "ODI double hundreds", "Rohit Sharma is the only player with three."),
    ("50", "ODI hundreds", "Virat Kohli passed Sachin's 49 in the 2023 World Cup semi-final."),
    ("400", "highest Test score", "Brian Lara, 400 not out against England, Antigua, 2004."),
    ("175", "runs from 17 for 5", "Kapil Dev against Zimbabwe, 1983 World Cup, Tunbridge Wells."),
    ("1983", "first World Cup", "Kapil Dev's India beat West Indies in the final at Lord's."),
    ("2007", "first T20 World Cup", "India beat Pakistan in the final in Johannesburg."),
    ("2011", "World Cup at home", "MS Dhoni finished the final with a six at the Wankhede."),
    ("2024", "T20 World Cup", "India beat South Africa in the final in Barbados."),
    ("36", "all out", "India's lowest Test total, against Australia in Adelaide, 2020."),
)


class StatScreen(Screen):
    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("STAT OF THE DAY", 0x1F5FBF)
        self.name = text(F_TITLE, "", 8, 30, WHITE)
        self.big = text(F_MONEY, "", 8, 52, 0xFFD27A)
        self.unit = text(F_MED, "", 120, 63, 0xE6EAEE)
        self.tile_grp = displayio.Group()
        root.append(self.tile_grp)
        root = self.tile_grp
        self.tiles = []
        self.tile_lbls = []
        for i in range(5):
            x = 4 + i * 63
            root.append(RoundRect(x, 92, 60, 38, 5, fill=0x1A1E23))
            self.tile_lbls.append(text(F_SMALL, "", x + 30, 99, 0x8A9099, center=True))
            self.tiles.append(text(F_MED, "", x + 30, 118, WHITE, center=True))
        root = self.grp
        self.fact_lbls = [text(F_MED, "", 8, 96, 0xE6EAEE), text(F_MED, "", 8, 116, 0xE6EAEE)]
        self.note = text(F_SMALL, "", 8, 140, 0xB8C0C8)
        self.foot = text(F_SMALL, "", 8, 157, 0x6A727B)
        self.cache = {}             # player id -> (time fetched, data dict or None, error)
        self.offset = 0
        self.last_try = -1e6
        self.debug = "not fetched yet"

    def player(self):
        if not STAT_PLAYERS:
            return None
        day = time.localtime().tm_yday
        return STAT_PLAYERS[(day + self.offset) % len(STAT_PLAYERS)]

    def refresh(self):
        self.cache = {}
        self.last_try = -1e6

    def tick(self, now):
        p = self.player()
        if not p:
            return
        got = self.cache.get(p[0])
        stale = got is None or now - got[0] > (6 * 3600 if got[1] else 1800)
        if stale and now - self.last_try > 60:
            self.last_try = now
            safe(lambda: self.fetch(p, now), "stat")
            self.show()

    def fetch(self, p, now):
        pid, name, bowl = p
        url = STAT_URL % (pid, STAT_CLASS, "bowling" if bowl else "batting")
        status = None
        body = bytearray()
        try:
            with requests.get(url, headers=YAHOO_HDR, timeout=NET_TIMEOUT) as r:
                status = r.status_code
                for chunk in r.iter_content(chunk_size=2048):
                    body.extend(chunk)
                    dog()
                    if len(body) > 700000:
                        break
        except Exception as e:  # noqa: BLE001
            self.cache[pid] = (now, None, "network: %r" % e)
            self.debug = "%s: %r" % (url, e)
            raise
        html = _text(bytes(body))
        data = self.parse(html, bowl)
        self.debug = "%s\nHTTP %s, %d bytes\nparsed: %r" % (url, status, len(body), data)
        self.cache[pid] = (now, data, None if data else "HTTP %s, no table found" % status)

    def parse(self, html, bowl):
        yr = time.localtime().tm_year
        out = {"year": yr}
        for key, label in (("now", "year %d" % yr), ("career", "unfiltered")):
            i = html.find(label)
            if i < 0:
                continue
            rs = html.rfind("<tr", 0, i)
            re_ = html.find("</tr>", i)
            vals = _cells(html[rs:re_])
            th = html.rfind("<thead", 0, rs)
            names = _cells(html[th:html.find("</thead>", th)], "<th") if th >= 0 else []
            if len(names) != len(vals):          # unexpected layout: assume the usual columns
                names = (["", "Span", "Mat", "Inns", "Overs", "Mdns", "Runs", "Wkts", "BBI", "Ave",
                          "Econ", "SR", "4", "5"] if bowl else
                         ["", "Span", "Mat", "Inns", "NO", "Runs", "HS", "Ave", "BF", "SR",
                          "100", "50", "0", "4s", "6s"])
            out[key] = dict(zip(names, vals))
        return out if ("now" in out or "career" in out) else None

    def enter(self, now):
        self.show()

    def boot(self, now):
        self.offset += 1
        self.last_try = -1e6            # fetch the next player's numbers straight away
        self.show()

    def show(self):
        p = self.player()
        got = self.cache.get(p[0]) if p else None
        data = got[1] if got else None
        if not data:
            self.fact()
            if p and got and got[2]:
                self.foot.text = ("%s: no stats (%s)" % (p[1], got[2]))[:52]
            return
        pid, name, bowl = p
        now_d = data.get("now") or {}
        car = data.get("career") or {}
        self.sub.text = STAT_FORMAT.upper()
        self.name.text = name
        self.tile_grp.hidden = False
        self.fact_lbls[0].text = self.fact_lbls[1].text = ""
        main = "Wkts" if bowl else "Runs"
        if now_d:
            self.big.text = commas(now_d.get(main, "0"))
            self.unit.text = "%s in %d" % ("wickets" if bowl else "runs", data["year"])
        else:
            self.big.text = "0"
            self.unit.text = "%s yet in %d" % (STAT_FORMAT, data["year"])
        self.unit.anchored_position = (8 + px_width(F_MONEY, self.big.text) + 8, 63)
        cols = (("MAT", "Mat"), ("AVE", "Ave"), ("ECON", "Econ"), ("BEST", "BBI"), ("5W", "5")) if bowl \
            else (("MAT", "Mat"), ("INNS", "Inns"), ("AVE", "Ave"), ("SR", "SR"), ("100/50", None))
        for i, (lab, key) in enumerate(cols):
            self.tile_lbls[i].text = lab
            if key is None:
                v = "%s/%s" % (now_d.get("100", "-"), now_d.get("50", "-")) if now_d else "-"
            else:
                v = now_d.get(key, "-") if now_d else "-"
            self.tiles[i].text = v[:7]
        if car:
            line = ("Career: %s wickets at %s, best %s" % (car.get("Wkts", "?"), car.get("Ave", "?"),
                                                          car.get("BBI", "?")) if bowl else
                    "Career: %s runs at %s, %s hundreds" % (commas(car.get("Runs", "?")),
                                                           car.get("Ave", "?"), car.get("100", "?")))
        else:
            line = ""
        self.note.text = line[:52]
        t = time.localtime()
        self.foot.text = "Statsguru  -  player %d/%d  -  BOOT for next" % (
            (t.tm_yday + self.offset) % len(STAT_PLAYERS) + 1, len(STAT_PLAYERS))

    def fact(self):
        t = time.localtime()
        big, unit, detail = CRICKET_FACTS[(t.tm_yday + self.offset) % len(CRICKET_FACTS)]
        self.sub.text = "CRICKET FACT"
        self.name.text = ""
        self.big.text = big
        self.unit.text = unit
        self.unit.anchored_position = (8 + px_width(F_MONEY, big) + 8, 63)
        self.tile_grp.hidden = True          # the detail sits where the tiles would be
        rows, _ = wrap_px(F_MED, detail, 304, 2)
        self.note.text = ""
        self.fact_lbls[0].text = rows[0] if rows else ""
        self.fact_lbls[1].text = rows[1] if len(rows) > 1 else ""
        self.foot.text = "BOOT for another"


def commas(s):
    """'12345' -> '12,345' (leaves anything else alone)."""
    s = str(s).strip()
    if not s.isdigit() or len(s) < 4:
        return s
    out = ""
    while len(s) > 3:
        out = "," + s[-3:] + out
        s = s[:-3]
    return s + out


stat_screen = StatScreen()
EXTRA["stat"] = stat_screen


# ------------------------------------------------------------- holdings heatmap
# One tile per stock, sized by its value and coloured by today's move (squarified treemap).
def squarify(vals, x, y, w, h):
    """Rectangles (x, y, w, h) for values sorted largest first, as square as possible."""
    total = float(sum(vals)) or 1.0
    areas = [v * w * h / total for v in vals]
    out = []

    def worst(row, side):
        s = sum(row)
        return max(side * side * max(row) / (s * s), s * s / (side * side * min(row)))

    i = 0
    while i < len(areas):
        side = min(w, h) or 1
        row = [areas[i]]
        i += 1
        while i < len(areas) and worst(row + [areas[i]], side) <= worst(row, side):
            row.append(areas[i])
            i += 1
        s = sum(row)
        if w >= h:                          # a column on the left
            cw = s / h if h else 0
            yy = y
            for a in row:
                rh = a / cw if cw else 0
                out.append((x, yy, cw, rh))
                yy += rh
            x += cw
            w -= cw
        else:                               # a row along the top
            rh = s / w if w else 0
            xx = x
            for a in row:
                rw = a / rh if rh else 0
                out.append((xx, y, rw, rh))
                xx += rw
            y += rh
            h -= rh
    return out


def move_colour(pct):
    t = min(1.0, abs(pct) / 3.0) ** 0.7
    return mix(0x2B3037, 0x1E9E50 if pct >= 0 else 0xD23A3A, 0.25 + 0.75 * t if pct else 0)


class HeatScreen(Screen):
    MAX = 16

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("HOLDINGS", 0x1E9E50, "TODAY")
        self.tiles = []
        for _ in range(self.MAX):
            p = displayio.Palette(1)
            p[0] = tf(0x2B3037)
            r = vectorio.Rectangle(pixel_shader=p, width=1, height=1, x=0, y=0)
            r.hidden = True
            root.append(r)
            self.tiles.append((r, p, text(F_MED, "", 0, 0, WHITE), text(F_SMALL, "", 0, 0, WHITE),
                               text(F_SMALL, "", 0, 0, 0xE6EAEE)))
        self.msg = text(F_MED, "Log in to Kite to see your holdings", 160, 95, 0x8A9099, center=True)
        self.rows = None

    def update(self, rows):
        """rows: [(symbol, value, day %)] or None when logged out."""
        self.rows = rows
        if self.grp is display.root_group:
            self.draw()

    def enter(self, now):
        self.draw()

    def skip(self):
        return not self.rows

    def draw(self):
        rows = sorted(self.rows or [], key=lambda r: -r[1])
        for r, p, big, small, pct in self.tiles:
            r.hidden = True
            big.text = small.text = pct.text = ""
        if not rows:
            self.msg.text = "Log in to Kite to see your holdings"
            self.sub.text = "TODAY"
            return
        self.msg.text = ""
        total = sum(v for _, v, _ in rows) or 1
        day = sum(v * p / (100 + p) for _, v, p in rows)          # rupees moved today
        self.sub.text = "%d STOCKS  %+.2f%% TODAY" % (len(rows), day / (total - day) * 100)
        if len(rows) > self.MAX:                                  # fold the tail into one tile
            rest = rows[self.MAX - 1:]
            rv = sum(v for _, v, _ in rest)
            rows = rows[:self.MAX - 1] + [("+%d MORE" % len(rest), rv,
                                           sum(v * p for _, v, p in rest) / rv if rv else 0)]
        rects = squarify([max(v, total * 0.002) for _, v, _ in rows], 2, 25, 316, 143)
        for (sym, v, pct), (x, y, w, h), (r, p, big, small, plab) in zip(rows, rects, self.tiles):
            x0, y0 = int(x + 0.5), int(y + 0.5)
            x1, y1 = int(x + w + 0.5), int(y + h + 0.5)
            r.x, r.y = x0 + 1, y0 + 1
            r.width, r.height = max(1, x1 - x0 - 2), max(1, y1 - y0 - 2)
            p[0] = tband(move_colour(pct)) if TERM else tf(move_colour(pct))   # green text needs a dim tile
            r.hidden = False
            tw, th = x1 - x0, y1 - y0
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            if tw >= 62 and th >= 38 and px_width(F_MED, sym) <= tw - 6:
                big.text = sym
                big.anchor_point = (0.5, 0.5)
                big.anchored_position = (cx, cy - 9)
                plab.text = "%+.1f%%" % pct
                plab.anchor_point = (0.5, 0.5)
                plab.anchored_position = (cx, cy + 12)
            elif tw >= 24 and th >= 14:
                n = max(2, (tw - 4) // 6)
                small.text = sym[:n]
                small.anchor_point = (0.5, 0.5)
                small.anchored_position = (cx, cy - (6 if th >= 28 else 0))
                if th >= 28 and tw >= 36:
                    plab.text = "%+.1f%%" % pct
                    plab.anchor_point = (0.5, 0.5)
                    plab.anchored_position = (cx, cy + 7)


heat_screen = HeatScreen()
EXTRA["heatmap"] = heat_screen


# ------------------------------------------------------------- internet health
# Ping to the internet and the router, Wi-Fi signal, a speed test of the board's own
# download speed, router uptime over UPnP (if the router allows it) and the outage log.
PING_HOST = cfg("PING_HOST") or "1.1.1.1"
# speed test servers, tried in order: plain HTTP first (TLS is slow and memory-hungry on the
# board), a CDN close to India, then fallbacks
SPEED_URLS = ("http://cachefly.cachefly.net/1mb.test",
              "https://speed.cloudflare.com/__down?bytes=1000000",
              "http://speedtest.tele2.net/1MB.zip")
SPEED_HDR = {"User-Agent": "Mozilla/5.0 (T-Display-S3 desk dashboard)"}
net_log = []          # (wall time it went down, wall time it came back)
net_down_at = None


def net_note(state):
    """Called by the outage code: remembers when the connection dropped and came back."""
    global net_down_at
    if state == "down" and net_down_at is None:
        net_down_at = time.time()
    elif state == "up" and net_down_at is not None:
        net_log.append((net_down_at, time.time()))
        del net_log[:-5]
        net_down_at = None


class NetScreen(Screen):
    N = 52                                  # ping samples in the graph

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("INTERNET", 0x2FA7E0)
        self.pill = RoundRect(112, 5, 70, 15, 4, fill=0x1E9E50)
        root.append(self.pill)
        self.pill_lbl = text(F_SMALL, "ONLINE", 147, 12, WHITE, center=True)
        self.ping_lbl = text(F_SMALL, "PING " + PING_HOST, 8, 26, 0x8A9099)
        self.ping = text(F_NEWS, "--", 8, 36, WHITE)
        self.ping_sub = text(F_SMALL, "", 8, 68, 0x8A9099)
        self.g = displayio.Bitmap(self.N * 3, 46, 5)
        self.g_back = displayio.Bitmap(self.N * 3, 46, 5)
        gp = displayio.Palette(5)
        gp[0], gp[1], gp[2], gp[3], gp[4] = tf(0x12161A), tf(0x2FA7E0), tf(0xFFB020), tf(0xE0443A), tf(0x2A3038)
        root.append(displayio.TileGrid(self.g, pixel_shader=gp, x=316 - self.N * 3, y=28))
        self.samples = []
        self.t_router = _tile(4, 82, 101, 38, "ROUTER PING")
        self.t_wifi_lab, self.t_wifi = _tile(109, 82, 101, 38, "WI-FI SIGNAL", both=True)
        self.t_speed = _tile(214, 82, 102, 38, "SPEED (BOARD)")
        self.t_rup = _tile(4, 126, 101, 38, "ROUTER UP")
        self.t_on = _tile(109, 126, 101, 38, "ONLINE FOR")
        self.t_out = _tile(214, 126, 102, 38, "LAST OUTAGE")
        self.last_ping = self.last_speed = self.last_upnp = -1e6
        self.speed_now = False
        self.speed_ok = False
        self.speed_log = "not run yet"
        self.upnp_log = "not tried yet"
        self.upnp_ctl = None
        self.upnp_tries = 0
        self.router_up = None           # (uptime seconds, monotonic when read)
        self.started = time.monotonic()

    def refresh(self):
        self.last_ping = -1e6

    def tick(self, now):
        showing_me = self.grp is display.root_group
        if now - self.last_ping > (5 if showing_me else 60):
            self.last_ping = now
            self.do_ping()
        wait = 1800 if self.speed_ok else 120             # after a failure, try again soon
        if net_state == "ok" and (self.speed_now or now - self.last_speed > wait):
            if showing_me or self.speed_now or self.last_speed < 0:
                self.speed_now = False
                self.last_speed = now
                self.t_speed.text = "testing..."
                if not safe(self.speed_test, "speed test"):
                    self.t_speed.text = "failed"
                    self.speed_ok = False
        if net_state == "ok" and showing_me and now - self.last_upnp > 600 and self.upnp_tries < 3:
            self.last_upnp = now
            try:
                self.upnp()
            except Exception as e:  # noqa: BLE001 - many routers have UPnP switched off
                self.upnp_log = "router uptime (UPnP): %r" % e
                print(self.upnp_log)
                self.upnp_tries += 1
                if not self.router_up:
                    self.t_rup.text = "n/a"
                self.upnp_ctl = None
            free_sockets()

    def do_ping(self):
        ms = gw = None
        if wifi_up():
            dog()
            try:
                t = wifi.radio.ping(ipaddress.ip_address(PING_HOST), timeout=1)
                ms = None if t is None else t * 1000
            except Exception as e:  # noqa: BLE001
                print("ping:", repr(e))
            try:
                t = wifi.radio.ping(wifi.radio.ipv4_gateway, timeout=1)
                gw = None if t is None else t * 1000
            except Exception:  # noqa: BLE001
                pass
        self.samples.append(ms)
        del self.samples[:-self.N]
        self.t_router.text = "--" if gw is None else "%d ms" % gw
        try:
            rssi = wifi.radio.ap_info.rssi
            word = "GREAT" if rssi > -55 else "GOOD" if rssi > -67 else "FAIR" if rssi > -75 else "WEAK"
            self.t_wifi.text = "%d dBm" % rssi
            self.t_wifi_lab.text = "WI-FI: " + word
        except Exception:  # noqa: BLE001
            self.t_wifi.text = "--"
        self.draw()

    def draw(self):
        ok = [s for s in self.samples if s is not None]
        last = self.samples[-1] if self.samples else None
        self.ping.text = "timeout" if (self.samples and last is None) else ("--" if last is None
                                                                           else "%d ms" % last)
        self.ping.color = 0xE0443A if last is None else (WHITE if last < 100 else 0xFFB020)
        if self.samples:
            loss = 100 * (len(self.samples) - len(ok)) // len(self.samples)
            self.ping_sub.text = ("avg %d ms  loss %d%%" % (sum(ok) / len(ok), loss)) if ok \
                else "no replies"
        g = self.g_back                              # draw off-screen, then copy in one go
        g.fill(0)
        for y in (11, 22, 33):                       # grid lines every 50 ms
            bitmaptools.fill_region(g, 0, y, g.width, y + 1, 4)
        x = g.width - 3 * len(self.samples)
        for s in self.samples:
            if s is None:
                bitmaptools.fill_region(g, x, 0, x + 2, g.height, 3)
            else:
                h = max(2, min(g.height, int(s / 150 * g.height)))
                bitmaptools.fill_region(g, x, g.height - h, x + 2, g.height, 1 if s < 100 else 2)
            x += 3
        bitmaptools.blit(self.g, g, 0, 0)
        self.status()

    def status(self):
        st = {"ok": ("ONLINE", 0x1E9E50), "noinet": ("OFFLINE", 0xC62828),
              "nowifi": ("NO WI-FI", 0xC62828)}[net_state]
        self.pill_lbl.text, self.pill.fill = st
        wall = time.time()
        if net_down_at is not None:
            self.t_on.text = "down " + _ago(wall - net_down_at)
        else:
            since = net_log[-1][1] if net_log else None
            self.t_on.text = _ago(wall - since) if since else _ago(time.monotonic() - self.started)
        if net_log:
            a, b = net_log[-1]
            t = time.localtime(int(a))
            self.t_out.text = "%02d:%02d %s" % (t.tm_hour, t.tm_min, _ago(b - a))
        else:
            self.t_out.text = "none"
        if self.router_up:
            up, at = self.router_up
            self.t_rup.text = _ago(up + time.monotonic() - at)
        elif self.upnp_tries >= 3:
            self.t_rup.text = "n/a"

    def second(self, hhmm):
        Screen.second(self, hhmm)
        if self.grp is display.root_group:
            self.status()

    def boot(self, now):
        self.speed_now = True               # BOOT on this screen: run a speed test now

    def _download(self, url):
        """Bytes received and seconds taken (up to 1 MB or 8 s, timed from the first byte)."""
        n = 0
        with requests.get(url, headers=SPEED_HDR, timeout=NET_TIMEOUT) as r:
            if r.status_code != 200:
                raise RuntimeError("HTTP %s" % r.status_code)
            t0 = time.monotonic()
            for chunk in r.iter_content(chunk_size=4096):
                n += len(chunk)
                dog()
                if n >= 1000000 or time.monotonic() - t0 > 8:
                    break
            secs = time.monotonic() - t0
        free_sockets()                  # a half-read connection must never be reused
        return n, max(0.001, secs)

    def speed_test(self):
        tried = []
        for url in SPEED_URLS:
            host = url.split("/")[2]
            self.t_speed.text = "testing..."
            try:
                n, secs = self._download(url)
            except Exception as e:  # noqa: BLE001 - try the next server
                free_sockets()
                tried.append("%s: %r" % (host, e))
                continue
            if n < 100000:
                tried.append("%s: only %d bytes" % (host, n))
                continue
            mbps = n * 8 / secs / 1e6
            self.t_speed.text = "%.1f Mbps" % mbps if mbps < 100 else "%d Mbps" % mbps
            self.speed_ok = True
            t = time.localtime()
            self.speed_log = "%02d:%02d  %s: %d KB in %.1f s = %.2f Mbps%s" % (
                t.tm_hour, t.tm_min, host, n // 1024, secs, mbps,
                ("  (failed first: %s)" % "; ".join(tried)) if tried else "")
            return
        self.speed_ok = False
        self.t_speed.text = "failed"
        self.speed_log = "all servers failed: " + "; ".join(tried)
        log_err("speed test: " + "; ".join(tried))

    def upnp(self):
        """Ask the router how long its internet link has been up (UPnP GetStatusInfo)."""
        if not self.upnp_ctl:
            msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
                   "MX: 2\r\nST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n")
            buf = bytearray(1024)
            with pool.socket(pool.AF_INET, pool.SOCK_DGRAM) as s:
                s.settimeout(3)
                s.sendto(msg.encode(), ("239.255.255.250", 1900))
                n, _ = s.recvfrom_into(buf)
            reply = _text(bytes(buf[:n]))
            loc = None
            for line in reply.split("\r\n"):
                if line.lower().startswith("location:"):
                    loc = line.split(":", 1)[1].strip()
            if not loc:
                raise RuntimeError("no LOCATION in reply")
            with requests.get(loc, timeout=NET_TIMEOUT) as r:
                desc = r.text
            for svc in ("WANIPConnection:1", "WANPPPConnection:1", "WANIPConnection:2"):
                i = desc.find("urn:schemas-upnp-org:service:" + svc)
                if i >= 0:
                    a = desc.find("<controlURL>", i) + 12
                    ctl = desc[a:desc.find("</controlURL>", a)].strip()
                    base = loc[:loc.find("/", 8)]
                    self.upnp_ctl = (ctl if ctl.startswith("http") else base + ctl, svc)
                    break
            if not self.upnp_ctl:
                raise RuntimeError("router has no WAN connection service")
        url, svc = self.upnp_ctl
        st = "urn:schemas-upnp-org:service:" + svc
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"'
                ' s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                '<u:GetStatusInfo xmlns:u="%s"></u:GetStatusInfo></s:Body></s:Envelope>' % st)
        with requests.post(url, data=body, timeout=NET_TIMEOUT,
                           headers={"Content-Type": 'text/xml; charset="utf-8"',
                                    "SOAPAction": '"%s#GetStatusInfo"' % st}) as r:
            xml = r.text
        a = xml.find("<NewUptime>")
        if a < 0:
            raise RuntimeError("no uptime in reply")
        up = int(xml[a + 11:xml.find("</NewUptime>")].strip())
        self.router_up = (up, time.monotonic())
        self.upnp_tries = 0
        self.upnp_log = "router answered: up %s (%s)" % (_ago(up), url)


net_screen = NetScreen()
EXTRA["net"] = net_screen


# ------------------------------------------------------------- trivia
# A multiple-choice question; the answer lights up after TRIVIA_SECONDS. BOOT reveals it
# early, then moves on. Questions come from trivia_india.txt on the board (about 240 India
# questions - add your own lines). TRIVIA_SOURCE="world" uses Open Trivia DB instead,
# "mix" alternates the two.
TRIVIA_SECONDS = max(5, int(cfg("TRIVIA_SECONDS") or "30"))
TRIVIA_REVEAL = 8
TRIVIA_SOURCE = (cfg("TRIVIA_SOURCE") or "india").strip().lower()
TRIVIA_FILE = os.getenv("TRIVIA_FILE") or "/trivia_india.txt"
TRIVIA_CATEGORY = os.getenv("TRIVIA_CATEGORY") or ""     # Open Trivia DB id, for "world"/"mix"
TRIVIA_FALLBACK = (
    ("Which planet is known as the Red Planet?", "Mars", "Venus", "Jupiter", "Mercury"),
    ("What is the capital of Australia?", "Canberra", "Sydney", "Melbourne", "Perth"),
    ("Which gas do plants absorb from the air for photosynthesis?", "Carbon dioxide", "Oxygen",
     "Nitrogen", "Hydrogen"),
    ("Who wrote the Indian national anthem 'Jana Gana Mana'?", "Rabindranath Tagore",
     "Bankim Chandra Chatterjee", "Sarojini Naidu", "Muhammad Iqbal"),
    ("How many players are on the field for one team in a cricket match?", "11", "9", "10", "12"),
    ("What is the chemical symbol for gold?", "Au", "Ag", "Gd", "Go"),
    ("Which is the longest river in India?", "Ganga", "Godavari", "Yamuna", "Narmada"),
    ("In which year did India launch Chandrayaan-3?", "2023", "2019", "2021", "2008"),
    ("What does 'CPU' stand for?", "Central Processing Unit", "Computer Personal Unit",
     "Central Program Utility", "Core Processing Unit"),
    ("Which is the largest ocean on Earth?", "Pacific", "Atlantic", "Indian", "Arctic"),
    ("Who was the first Indian to go to space?", "Rakesh Sharma", "Kalpana Chawla",
     "Sunita Williams", "Ravish Malhotra"),
    ("What is the hardest natural substance?", "Diamond", "Quartz", "Graphite", "Topaz"),
    ("Which instrument is Ustad Zakir Hussain famous for?", "Tabla", "Sitar", "Sarod", "Santoor"),
    ("How many bits are in a byte?", "8", "4", "16", "10"),
    ("Which city is called the Pink City of India?", "Jaipur", "Udaipur", "Jodhpur", "Bhopal"),
)


def load_trivia(path):
    """CATEGORY|Question|Right|Wrong|Wrong|Wrong lines -> [(question, options, category)]."""
    out = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                p = [x.strip() for x in line.split("|")]
                if len(p) == 6 and all(p):
                    out.append((p[1], p[2:], p[0]))
    except OSError as e:
        print("trivia file:", repr(e))
    return out


class TriviaScreen(Screen):
    dwell = TRIVIA_SECONDS + TRIVIA_REVEAL + 1

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("TRIVIA", 0xFFB020)
        self.bar_pal = displayio.Palette(1)
        self.bar_pal[0] = tf(0xFFB020)
        self.bar = vectorio.Rectangle(pixel_shader=self.bar_pal, width=312, height=3, x=4, y=24)
        root.append(self.bar)
        self.q_med = [text(F_MED, "", 6, 31 + i * 18, WHITE) for i in range(4)]
        self.q_small = [text(F_SMALL, "", 6, 31 + i * 12, WHITE) for i in range(6)]
        self.cells = []
        for i in range(4):
            x, y = 4 + (i % 2) * 158, 108 + (i // 2) * 31
            box = RoundRect(x, y, 154, 28, 5, fill=0x1C2128)
            root.append(box)
            letter = text(F_TITLE, "ABCD"[i], x + 8, y + 4, 0xFFB020)
            med = text(F_MED, "", x + 26, y + 5, 0xE6EAEE)
            small = text(F_SMALL, "", x + 26, y + 8, 0xE6EAEE)
            small.line_spacing = 1.0
            self.cells.append((box, letter, med, small, x, y))
        self.queue = []
        self.bank = load_trivia(TRIVIA_FILE) if TRIVIA_SOURCE != "world" else []
        if not self.bank and TRIVIA_SOURCE != "world":
            self.bank = [(f[0], list(f[1:]), "INDIA") for f in TRIVIA_FALLBACK]
        self.deck = []
        self.turn = 0
        self.q = None
        self.t0 = 0.0
        self.revealed = False
        self.token = None
        self.last_fetch = -1e6
        self.fallback_i = random.randint(0, len(TRIVIA_FALLBACK) - 1)

    def tick(self, now):
        if TRIVIA_SOURCE == "india":
            return
        if len(self.queue) < 3 and now - self.last_fetch > 60 and net_state == "ok":
            self.last_fetch = now
            safe(self.fetch, "trivia")

    def fetch(self):
        if not self.token:
            with requests.get("https://opentdb.com/api_token.php?command=request",
                              timeout=NET_TIMEOUT) as r:
                self.token = r.json().get("token")
        url = "https://opentdb.com/api.php?amount=15&type=multiple&encode=url3986"
        if TRIVIA_CATEGORY:
            url += "&category=" + TRIVIA_CATEGORY
        if self.token:
            url += "&token=" + self.token
        with requests.get(url, timeout=NET_TIMEOUT) as r:
            d = r.json()
        if d.get("response_code") in (3, 4):        # token expired or used up: start a new one
            self.token = None
        for it in d.get("results", []):
            opts = [unquote(it["correct_answer"])] + [unquote(x) for x in it["incorrect_answers"]]
            self.queue.append((unquote(it["question"]), opts, unquote(it.get("category", "")),
                               it.get("difficulty", "")))

    def next(self, now):
        self.turn += 1
        use_bank = self.bank and (TRIVIA_SOURCE == "india" or not self.queue or
                                  (TRIVIA_SOURCE == "mix" and self.turn % 2))
        if use_bank:
            if not self.deck:                        # a fresh shuffled pass through the file
                self.deck = _shuffle(list(range(len(self.bank))))
            q, opts, cat = self.bank[self.deck.pop()]
            diff = ""
        elif self.queue:
            q, opts, cat, diff = self.queue.pop(0)
        else:                                        # offline: the built-in questions
            f = TRIVIA_FALLBACK[self.fallback_i % len(TRIVIA_FALLBACK)]
            self.fallback_i += 1
            q, opts, cat, diff = f[0], list(f[1:]), "India", ""
        right = opts[0]
        opts = _shuffle(list(opts))
        self.q = (q, opts, opts.index(right))
        self.sub.text = ("%s %s" % (cat.split(":")[-1].strip(), diff)).strip().upper()[:26]
        rows, fits = wrap_px(F_MED, q, 306, 4)
        if fits:
            for i, lbl in enumerate(self.q_med):
                lbl.text = rows[i] if i < len(rows) else ""
            for lbl in self.q_small:
                lbl.text = ""
        else:
            rows, _ = wrap_px(F_SMALL, q, 306, 6)
            for i, lbl in enumerate(self.q_small):
                lbl.text = rows[i] if i < len(rows) else ""
            for lbl in self.q_med:
                lbl.text = ""
        for i, (box, letter, med, small, x, y) in enumerate(self.cells):
            o = opts[i]
            box.fill = 0x1C2128
            letter.color = 0xFFB020
            if px_width(F_MED, o) <= 124:
                med.text, small.text = o, ""
            else:                                    # long answer: two lines of small text
                rows, _ = wrap_px(F_SMALL, o, 124, 2)
                med.text = ""
                small.text = "\n".join(rows)
                small.anchored_position = (x + 26, y + (2 if len(rows) > 1 else 8))
            med.color = small.color = 0xE6EAEE
        self.t0 = now
        self.revealed = False
        self.bar_pal[0] = tf(0xFFB020)

    def reveal(self, now):
        self.revealed = True
        self.t0 = now
        self.bar.width = 312
        self.bar_pal[0] = tf(0x1E9E50)
        for i, (box, letter, med, small, x, y) in enumerate(self.cells):
            if i == self.q[2]:
                box.fill = 0x1E9E50
                letter.color = med.color = small.color = WHITE
            else:
                letter.color = med.color = small.color = 0x5A6068

    def enter(self, now):
        if self.q is None or self.revealed:
            self.next(now)
        else:
            self.t0 = now                            # a fresh 30 s for an unanswered question

    def frame(self, now):
        if self.q is None:
            self.next(now)
        el = now - self.t0
        if not self.revealed:
            self.bar.width = max(1, int(312 * (1 - el / TRIVIA_SECONDS)))
            if el >= TRIVIA_SECONDS:
                self.reveal(now)
        elif el >= TRIVIA_REVEAL:
            self.next(now)

    def boot(self, now):
        if self.revealed:
            self.next(now)
        else:
            self.reveal(now)


trivia_screen = TriviaScreen()
EXTRA["trivia"] = trivia_screen


# ------------------------------------------------------------- virtual pet
# Sheru, an Indian indie dog. His tail, ears and face follow today's portfolio move,
# he gets hungry if nobody presses BOOT (feed) for a while, and he sleeps curled up at night.
# Kept in NVM: birthday, last meal and number of meals.
PET_NAME = (cfg("PET_NAME") or "Sheru")[:10]
PET_NVM = 64          # nvm[64] "P", [65:69] born, [69:73] last fed, [73:75] meals
PCOL = (0, 0xD9A066, 0xA8713E, 0xF4DDB3, 0x4A2E1A, 0x1B1B1B, 0xFFFFFF, 0xF2A0A8, 0xFF6F7F,
        0xD23A3A, 0xFFD24A, 0x6EC6FF, 0xB8C0C8, 0x6A737C, 0xC98A3A)
D_FUR, D_SHADE, D_CREAM, D_LINE, D_EYE, D_SHINE, D_PINK, D_TONGUE, D_COLLAR, D_TAG, \
    D_TEAR, D_BOWL, D_BOWL2, D_FOOD = range(1, 15)


def _tri(bmp, p1, p2, p3, v):
    """Filled triangle (scanline)."""
    pts = sorted((p1, p2, p3), key=lambda p: p[1])
    (x1, y1), (x2, y2), (x3, y3) = pts
    for y in range(max(0, y1), min(bmp.height, y3 + 1)):
        xs = []
        for (ax, ay), (bx, by) in (((x1, y1), (x3, y3)), ((x1, y1), (x2, y2)), ((x2, y2), (x3, y3))):
            if ay != by and min(ay, by) <= y <= max(ay, by):
                xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
        if xs:
            l, r = int(min(xs) + 0.5), int(max(xs) + 0.5)
            bitmaptools.fill_region(bmp, max(0, l), y, min(bmp.width, r + 1), y + 1, v)


def _rope(bmp, pts, r, v):
    """A thick curve through points (the tail)."""
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        n = max(abs(bx - ax), abs(by - ay), 1)
        for i in range(n + 1):
            _circle(bmp, int(ax + (bx - ax) * i / n + 0.5), int(ay + (by - ay) * i / n + 0.5), r, v)


def _ellipse(bmp, cx, cy, rx, ry, v):
    # clipped to the bitmap: CircuitPython raises on a fill outside it (the desktop simulator doesn't)
    for dy in range(-ry, ry + 1):
        y = cy + dy
        if not 0 <= y < bmp.height:
            continue
        half = int(rx * (1 - (dy / ry) ** 2) ** 0.5 + 0.5) if ry else rx
        x1, x2 = max(0, cx - half), min(bmp.width, cx + half + 1)
        if x1 < x2:
            bitmaptools.fill_region(bmp, x1, y, x2, y + 1, v)


class PetScreen(Screen):
    W, H = 60, 50

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head(PET_NAME.upper(), 0xD9A066, "YOUR PORTFOLIO DOG")
        sh = displayio.Palette(1)
        sh[0] = tf(0x1C2026)
        root.append(vectorio.Polygon(pixel_shader=sh, x=66, y=136, points=[
            (int(32 * math.cos(a * math.pi / 8)), int(5 * math.sin(a * math.pi / 8))) for a in range(16)]))
        self.bmp = displayio.Bitmap(self.W, self.H, len(PCOL))
        pp = displayio.Palette(len(PCOL))
        for i, c in enumerate(PCOL):
            pp[i] = tm(c)
        pp.make_transparent(0)
        self.pal = pp
        self.sprite = displayio.Group(scale=2, x=8, y=36)
        self.sprite.append(displayio.TileGrid(self.bmp, pixel_shader=pp))
        root.append(self.sprite)
        hp = displayio.Palette(1)
        hp[0] = tf(0xFF4D6D)
        self.heart = vectorio.Polygon(pixel_shader=hp, points=[(0, 2), (2, 0), (4, 2), (6, 0), (8, 2),
                                                               (4, 7)], x=0, y=0)
        self.heart.hidden = True
        root.append(self.heart)
        tp = displayio.Palette(1)
        tp[0] = tf(0x6EC6FF)
        self.tear = vectorio.Circle(pixel_shader=tp, radius=3, x=0, y=0)
        self.tear.hidden = True
        root.append(self.tear)
        self.zzz = text(F_TITLE, "", 100, 46, 0xB0C4FF)
        root.append(RoundRect(134, 30, 182, 64, 8, fill=0x1C2128))
        self.say = [text(F_MED, "", 142, 36 + i * 18, WHITE) for i in range(3)]
        text(F_SMALL, "FULL", 134, 102, 0x8A9099)
        text(F_SMALL, "MOOD", 134, 120, 0x8A9099)
        self.bars = []
        for y in (103, 121):
            bp = displayio.Palette(2)
            bp[0], bp[1] = tf(0x2A3038), tf(0x5BD16B)
            b = displayio.Bitmap(140, 8, 2)
            root.append(displayio.TileGrid(b, pixel_shader=bp, x=170, y=y))
            self.bars.append((b, bp))
        self.info = text(F_SMALL, "", 134, 140, 0x8A9099)
        self.hint = text(F_SMALL, "BOOT = feed", 134, 154, 0x5A6068)
        self.born, self.fed, self.meals = self.load()
        self.state = None
        self.face = None
        self.poses = {}
        self.eat_until = 0.0
        self.thanks_until = 0.0
        self.greet_until = 0.0       # presence sensor: "welcome back" / "stretch break" message
        self.greet_msg = ""
        self.next_blink = 0.0
        self.blink_until = 0.0
        self.anim_t = 0.0
        self.said = None

    # -- persistence
    def load(self):
        try:
            nv = microcontroller.nvm
            if nv[PET_NVM] == ord("P"):
                born, fed, meals = struct.unpack("<IIH", bytes(nv[PET_NVM + 1:PET_NVM + 11]))
                return born, fed, meals
        except Exception:  # noqa: BLE001
            pass
        return 0, 0, 0

    def save(self):
        try:
            microcontroller.nvm[PET_NVM:PET_NVM + 11] = b"P" + struct.pack(
                "<IIH", int(self.born), int(self.fed), self.meals)
        except Exception as e:  # noqa: BLE001
            print("pet save failed:", repr(e))

    def feed(self, now):
        wall = int(time.time())
        if time.localtime().tm_year < 2024:   # clock not set yet: can't keep time
            return
        if not self.born:
            self.born = wall
        self.fed = wall
        self.meals = min(65535, self.meals + 1)
        self.save()
        self.eat_until = now + 3
        self.thanks_until = now + 12

    # -- what it feels
    def hours_hungry(self):
        if not self.fed or time.localtime().tm_year < 2024:
            return 0 if not self.fed and not self.born else 99
        return (time.time() - self.fed) / 3600

    def mood(self, now):
        t = time.localtime()
        if not self.born:
            return "happy" if not (is_night(t) or t.tm_hour < 6) else "sleep"
        if is_night(t) or t.tm_hour < 6:
            return "sleep"
        if now < self.greet_until:
            return "ecstatic"
        if now < self.eat_until:
            return "eat"
        if self.born and self.hours_hungry() > 8:
            return "hungry"
        pct = port_day_pct
        if pct is None:
            return "meh"
        if pct >= 1.5:
            return "ecstatic"
        if pct >= 0:
            return "happy"
        return "sad" if pct > -1.5 else "worried"

    def words(self, mood, now):
        pct = port_day_pct
        if now < self.greet_until and mood != "sleep":
            return self.greet_msg
        if now < self.thanks_until and mood != "eat":
            return "Woof! Thank you, that roti was yummy."
        if not self.born:
            return "Woof! I'm %s. Press BOOT to give me my first roti!" % PET_NAME
        closed = not market_open()
        if mood == "sleep":
            return "Zzz... (dreaming of biscuits)"
        if mood == "eat":
            return "Nom nom nom!"
        if mood == "hungry":
            return ("I haven't eaten all day... *whimper*" if self.hours_hungry() > 24
                    else "My bowl is empty! Press BOOT to feed me.")
        if mood == "meh" or pct is None:
            return "Log in to Kite so I know whether to wag!"
        if mood == "ecstatic":
            return "%+.1f%% today! Zoomies time! Woof woof!" % pct
        if mood == "happy":
            return ("Market's shut. We ended %+.1f%%. Good day!" % pct) if closed \
                else "We're up %+.1f%% today. *wags*" % pct
        if mood == "sad":
            return ("Market's shut. We ended %+.1f%%." % pct) if closed \
                else "Down %+.1f%%... can I have a cuddle?" % pct
        return "Ouch, %+.1f%% today. I'll guard the portfolio!" % pct

    # -- drawing: a sitting desi dog, facing right, or curled up asleep
    def pose(self, face):
        """The finished picture for a pose, drawn off-screen once and then reused.
        (Drawing straight onto the visible bitmap let the screen refresh catch it half-done.)"""
        bmp = self.poses.get(face)
        if bmp is None:
            if len(self.poses) > 16:
                self.poses = {}
            bmp = displayio.Bitmap(self.W, self.H, len(PCOL))
            self.draw(bmp, *face)
            self.poses[face] = bmp
        return bmp

    def draw(self, b, mood, blink, mouth_open, wag):

        def blob(cx, cy, rx, ry, v):           # outlined oval
            _ellipse(b, cx, cy, rx + 1, ry + 1, D_LINE)
            _ellipse(b, cx, cy, rx, ry, v)

        if mood == "sleep":
            _rope(b, [(12, 39), (8, 43), (12, 46), (20, 46)], 3, D_LINE)
            _rope(b, [(12, 39), (8, 43), (12, 46), (20, 46)], 2, D_FUR)
            blob(28, 40, 19, 7, D_FUR)
            _ellipse(b, 28, 43, 15, 3, D_SHADE)
            blob(46, 38, 9, 7, D_FUR)
            _tri(b, (40, 33), (35, 30), (44, 31), D_LINE)
            _tri(b, (40, 33), (37, 31), (43, 32), D_SHADE)
            blob(53, 41, 4, 3, D_CREAM)
            b[56, 39] = b[57, 39] = D_EYE
            bitmaptools.draw_line(b, 44, 37, 48, 37, D_LINE)          # closed eye
            blob(50, 46, 5, 2, D_CREAM)                               # paws under the chin
            return
        down = mood in ("sad", "worried")
        # tail: curled over the back and wagging, or tucked low when sad
        if down:
            tail = [(16, 37), (11, 41), (9, 44), (13, 46), (18, 46)]
        elif wag:
            tail = [(16, 31), (11, 28), (8, 23), (9, 18), (13, 15), (16, 17)]
        else:
            tail = [(16, 31), (10, 30), (6, 26), (5, 21), (7, 17), (11, 16)]
        _rope(b, tail, 3, D_LINE)
        _rope(b, tail, 2, D_FUR)
        _circle(b, tail[-1][0], tail[-1][1], 2, D_CREAM)
        # haunch, body, legs, chest
        blob(21, 38, 10, 9, D_SHADE)
        blob(28, 33, 9, 12, D_FUR)
        _ellipse(b, 21, 38, 8, 7, D_FUR)
        for x in (29, 35):                                  # front legs and paws
            bitmaptools.fill_region(b, x - 1, 33, x + 6, 46, D_LINE)
            bitmaptools.fill_region(b, x, 33, x + 5, 45, D_FUR)
            blob(x + 3, 46, 3, 2, D_CREAM)
        blob(22, 46, 5, 2, D_CREAM)
        _ellipse(b, 34, 31, 5, 8, D_CREAM)
        # ears: pointy and up, or folded back
        if down:
            ears = (((29, 12), (21, 7), (32, 7)), ((37, 9), (31, 3), (42, 6)))
        else:
            ears = (((28, 12), (30, 0), (35, 8)), ((38, 8), (43, 0), (46, 9)))
        for p1, p2, p3 in ears:
            _tri(b, (p1[0] - 1, p1[1] + 1), (p2[0], p2[1] - 1), (p3[0] + 1, p3[1]), D_LINE)
            _tri(b, p1, p2, p3, D_FUR)
            if not down:
                cx, cy = (p1[0] + p2[0] + p3[0]) // 3, (p1[1] + p2[1] + p3[1]) // 3
                _tri(b, (cx - 1, cy + 2), (p2[0], p2[1] + 3), (cx + 2, cy + 1), D_PINK)
        # head, muzzle, nose
        blob(38, 17, 10, 8, D_FUR)
        blob(47, 21, 7, 4, D_CREAM)                          # a proper long desi snout
        bitmaptools.fill_region(b, 52, 18, 56, 21, D_EYE)
        b[53, 18] = D_SHINE
        # eyes
        for ex in (35, 41):
            ey = 15
            if blink:
                bitmaptools.draw_line(b, ex - 1, ey, ex + 1, ey, D_EYE)
            elif mood in ("ecstatic", "happy", "eat"):
                b[ex - 1, ey] = b[ex, ey - 1] = b[ex + 1, ey] = D_EYE      # happy ^ ^
            else:
                bitmaptools.fill_region(b, ex - 1, ey - 1, ex + 1, ey + 2, D_EYE)
                b[ex - 1, ey - 1] = D_SHINE
                if mood in ("worried", "sad", "hungry"):                 # puppy-dog brows
                    d = 1 if ex < 38 else -1
                    bitmaptools.draw_line(b, ex - 2, ey - 3 - d, ex + 1, ey - 3 + d, D_LINE)
        # mouth and tongue
        if mood == "eat" and mouth_open:
            _ellipse(b, 49, 25, 3, 2, D_LINE)
            _ellipse(b, 49, 25, 2, 1, D_TONGUE)
        else:
            if mood in ("ecstatic", "happy"):
                bitmaptools.fill_region(b, 47, 24, 51, 30, D_LINE)
                bitmaptools.fill_region(b, 48, 24, 50, 29, D_TONGUE)
            if down:
                bitmaptools.draw_line(b, 45, 25, 50, 24, D_LINE)
            else:
                bitmaptools.draw_line(b, 43, 24, 46, 25, D_LINE)
                bitmaptools.draw_line(b, 46, 25, 52, 23, D_LINE)
        if mood in ("ecstatic", "happy", "eat"):
            _ellipse(b, 33, 20, 2, 1, D_PINK)                            # blush
        # red collar with a little tag: someone's adopted indie
        for o in range(3):
            bitmaptools.draw_line(b, 30, 24 + o, 40, 26 + o, D_COLLAR)
        _circle(b, 36, 29, 1, D_TAG)
        # the steel bowl
        if mood in ("eat", "hungry"):
            _ellipse(b, 53, 46, 6, 3, D_BOWL2)
            bitmaptools.fill_region(b, 47, 43, 60, 45, D_BOWL)
            if mood == "eat":
                _ellipse(b, 53, 43, 4, 1, D_FOOD)

    def bar(self, i, frac, colour):
        b, p = self.bars[i]
        p[1] = tf(colour)
        b.fill(0)
        w = int(max(0.0, min(1.0, frac)) * b.width)
        if w:
            bitmaptools.fill_region(b, 0, 0, w, b.height, 1)

    def enter(self, now):
        self.face = None
        self.said = None

    def boot(self, now):
        if self.mood(now) != "sleep":
            self.feed(now)

    def frame(self, now):
        mood = self.mood(now)
        if now > self.next_blink:
            self.blink_until = now + 0.15
            self.next_blink = now + 2.5 + random.random() * 3
        blink = now < self.blink_until and mood != "sleep"
        mouth = mood == "eat" and int(now * 4) % 2 == 0
        speed = {"ecstatic": 0.12, "happy": 0.25, "eat": 0.2, "meh": 0.6, "hungry": 0.9}.get(mood)
        wag = bool(speed) and int(now / speed) % 2 == 0
        face = (mood, blink, mouth, wag)
        if face != self.face:
            self.face = face
            try:
                bitmaptools.blit(self.bmp, self.pose(face), 0, 0)     # one quick copy, no half-drawn frames
            except Exception as e:  # noqa: BLE001 - keep the last good picture, say why on /debug
                log_err("pet %s pose failed: %r" % (mood, e))
        # body language
        phase = now % 3.0
        y = 36
        if mood == "ecstatic" and phase < 0.35:
            y = 26                                           # a happy hop
        elif mood not in ("sleep",):
            y = 36 + (1 if int(now * 2) % 2 else 0)          # breathing
        x = 8 + (1 if mood == "hungry" and int(now * 8) % 16 == 0 else 0)
        if (self.sprite.x, self.sprite.y) != (x, y):
            self.sprite.x, self.sprite.y = x, y
        # hearts, tears, z's
        self.heart.hidden = mood != "ecstatic" and now >= self.thanks_until
        if not self.heart.hidden:
            k = (now % 1.6) / 1.6
            self.heart.x, self.heart.y = 112, int(46 - 30 * k)
        self.tear.hidden = mood not in ("sad", "worried")
        if not self.tear.hidden:
            k = (now % 1.8) / 1.8
            self.tear.x, self.tear.y = 73, int(y + 34 + 14 * k)
        if mood == "sleep":
            self.zzz.text = ("z", "z Z", "z Z z")[int(now) % 3]
        elif self.zzz.text:
            self.zzz.text = ""
        if int(now) != self.said:                            # words and bars once a second
            self.said = int(now)
            rows, _ = wrap_px(F_MED, self.words(mood, now), 168, 3)
            for i, lbl in enumerate(self.say):
                lbl.text = rows[i] if i < len(rows) else ""
            full = 1 - min(12, self.hours_hungry()) / 12 if self.born else 0
            self.bar(0, full, 0x5BD16B if full > 0.4 else 0xFFB020 if full > 0.15 else 0xE0443A)
            pct = port_day_pct
            m = 0.5 if pct is None else 0.5 + max(-3, min(3, pct)) / 6
            self.bar(1, m, 0x5BD16B if m >= 0.5 else 0xE0443A)
            if self.born and time.localtime().tm_year >= 2024:
                age = int((time.time() - self.born) // 86400)
                self.info.text = "Age %d day%s, %d meal%s" % (
                    age, "" if age == 1 else "s", self.meals, "" if self.meals == 1 else "s")
                self.hint.text = "Fed %s ago - BOOT feeds" % _ago(time.time() - self.fed)
            else:
                self.info.text = "Just adopted!"
                self.hint.text = "BOOT = first roti"


pet_screen = PetScreen()
EXTRA["pet"] = pet_screen


# ------------------------------------------------------------- to-do board
# Tasks you manage at http://<board>:8080/todo, shown on the board. Kept in NVM.
# Each task: [id, text, done, high priority, due "YYYY-MM-DD" or ""].
TODO_NVM = 3200
# Desk timeline (presence sensor): 35 days x 44 bytes, just before the Ask AI answer
TL_DAYS = 35
TL_REC = 44          # 2 bytes day number, 36 bytes at-the-desk bits (288 x 5 min), 6 bytes sensor-on bits (48 x 30 min)
TL_NVM = len(microcontroller.nvm) - 1200 - TL_DAYS * TL_REC
TEJI_NVM = TL_NVM - 1000      # today's Teji Mandi call verdicts: the last 1000 bytes of the to-do area
TODO_ROWS = 5
TODO_PAGE_SECONDS = 6


def _todo_load():
    try:
        nv = microcontroller.nvm
        n = nv[TODO_NVM] | (nv[TODO_NVM + 1] << 8)
        if 2 <= n <= len(nv) - TODO_NVM - 2:
            return [list(t) for t in json.loads(bytes(nv[TODO_NVM + 2:TODO_NVM + 2 + n]).decode())]
    except Exception as e:  # noqa: BLE001
        print("to-do list unreadable:", repr(e))
    return []


def todo_save(items):
    b = json.dumps(items).encode()
    room = TEJI_NVM - TODO_NVM - 2    # after it: Teji verdicts, the desk timeline, the Ask AI answer
    if len(b) > room:
        raise ValueError("the list is full (%d of %d bytes) - clear some done tasks" % (len(b), room))
    microcontroller.nvm[TODO_NVM:TODO_NVM + 2 + len(b)] = bytes([len(b) & 255, len(b) >> 8]) + b


def _days_until(due):
    """Days from today to 'YYYY-MM-DD' (negative = overdue); None if unknown."""
    try:
        y, m, d = (int(x) for x in due.split("-"))
        t = time.localtime()
        if t.tm_year < 2024:
            return None
        a = time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
        b = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 12, 0, 0, 0, 0, -1))
        return int(round((a - b) / 86400))
    except Exception:  # noqa: BLE001
        return None


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def due_label(due):
    """('Today', colour) style label for a due date."""
    if not due:
        return "", 0
    n = _days_until(due)
    if n is None:
        return due[5:], 0x8A9099
    if n < 0:
        return ("%dd late" % -n) if n < -1 else "Yesterday", 0xFF5A5A
    if n == 0:
        return "Today", 0xFFB020
    if n == 1:
        return "Tomorrow", 0xFFD27A
    if n < 7:
        y, m, d = (int(x) for x in due.split("-"))
        return WDAYS[time.localtime(time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))).tm_wday], 0xB8C0C8
    return "%s %s" % (due[8:10].lstrip("0"), MONTHS[int(due[5:7]) - 1]), 0x8A9099


def _screen_text(s):
    """The screen fonts are ASCII (plus the rupee sign): replace anything else."""
    return "".join(c if 32 <= ord(c) < 127 or c == "₹" else "?" for c in s)


class TodoScreen(Screen):
    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("TO-DO", 0x8B7CF6)
        self.rows = []
        for i in range(TODO_ROWS):
            y = 29 + i * 27
            box = RoundRect(6, y + 3, 14, 14, 3, fill=None, outline=0x8B7CF6, stroke=2)
            root.append(box)
            tp = displayio.Palette(1)
            tp[0] = tf(0x8B7CF6)
            tick = vectorio.Polygon(pixel_shader=tp, x=6, y=y + 3,
                                    points=[(2, 7), (5, 10), (12, 3), (12, 6), (5, 13), (2, 10)])
            root.append(tick)
            pp = displayio.Palette(1)
            pp[0] = tf(0xFF5A5A)
            pri = vectorio.Rectangle(pixel_shader=pp, x=0, y=y + 2, width=3, height=16)
            root.append(pri)
            sp = displayio.Palette(1)
            sp[0] = tf(0x6A727B)
            strike = vectorio.Rectangle(pixel_shader=sp, x=26, y=y + 10, width=1, height=1)
            root.append(strike)
            lbl = text(F_MED, "", 26, y + 1, WHITE)
            due = text(F_SMALL, "", 314, y + 5, 0xB8C0C8, right=True)
            sep = vectorio.Rectangle(pixel_shader=pal, width=288, height=1, x=26, y=y - 1,
                                     color_index=10)
            sep.hidden = True
            if i:
                root.append(sep)
            self.rows.append((box, tick, pri, strike, lbl, due, sep))
        self.empty = [text(F_MED, "", 160, 80, 0xB8C0C8, center=True),
                      text(F_SMALL, "", 160, 104, 0x8A9099, center=True)]
        self.foot = text(F_SMALL, "", 314, 158, 0x6A727B, right=True)
        self.items = _todo_load()
        self.page = 0
        self.last_page = 0.0
        self.dirty = True

    @property
    def dwell(self):
        return max(SCREEN_SECONDS, self.pages() * TODO_PAGE_SECONDS)

    def shown(self):
        """Open tasks first (in your order), then done ones."""
        return [t for t in self.items if not t[2]] + [t for t in self.items if t[2]]

    def pages(self):
        return max(1, (len(self.items) + TODO_ROWS - 1) // TODO_ROWS)

    def changed(self):
        todo_save(self.items)
        self.dirty = True

    def enter(self, now):
        self.page = 0
        self.last_page = now
        self.draw()

    def boot(self, now):
        self.page = (self.page + 1) % self.pages()
        self.last_page = now
        self.draw()

    def frame(self, now):
        if self.dirty:
            self.draw()
        if self.pages() > 1 and now - self.last_page > TODO_PAGE_SECONDS:
            self.last_page = now
            self.page = (self.page + 1) % self.pages()
            self.draw()

    def second(self, hhmm):
        Screen.second(self, hhmm)
        if hhmm.endswith(":00") and self.grp is display.root_group:
            self.dirty = True            # due labels change at midnight

    def draw(self):
        self.dirty = False
        items = self.shown()
        open_n = sum(1 for t in items if not t[2])
        self.sub.text = ("%d OPEN" % open_n if open_n else "ALL DONE") if items else ""
        self.page = min(self.page, self.pages() - 1)
        chunk = items[self.page * TODO_ROWS:(self.page + 1) * TODO_ROWS]
        for i, (box, tick, pri, strike, lbl, due, sep) in enumerate(self.rows):
            if i >= len(chunk):
                box.hidden = tick.hidden = pri.hidden = strike.hidden = sep.hidden = True
                lbl.text = due.text = ""
                continue
            _id, txt, done, high, dd = chunk[i][:5]
            box.hidden = sep.hidden = False
            tick.hidden = not done
            pri.hidden = not high or done
            d_txt, d_col = due_label(dd) if not done else ("", 0)
            due.text, due.color = d_txt, d_col
            room = 284 - (px_width(F_SMALL, d_txt) + 8 if d_txt else 0)
            t = _screen_text(txt)
            if px_width(F_MED, t) > room:
                while t and px_width(F_MED, t + "...") > room:
                    t = t[:-1]
                t = t.rstrip() + "..."
            lbl.text = t
            lbl.color = 0x6A727B if done else WHITE
            strike.hidden = not done
            if done:
                strike.width = max(1, px_width(F_MED, t))
        if not items:
            self.empty[0].text = "Nothing to do!"
            self.empty[1].text = "Add tasks at http://%s:%d/todo" % (MY_IP, LOGIN_PORT)
        else:
            self.empty[0].text = self.empty[1].text = ""
        self.foot.text = ("page %d/%d" % (self.page + 1, self.pages())) if self.pages() > 1 else ""


todo_screen = TodoScreen()
EXTRA["todo"] = todo_screen


# ------------------------------------------------------------- my stocks
# Holdings and open positions you pick at http://<board>:8080/stocks: price (LTP),
# today's move and your P&L, five to a page (more go on page 2, 3...).  The picks
# are saved as STOCK_PICKS, which can also be set in settings.toml: holdings by
# symbol, positions as SYMBOL:PRODUCT ("RELIANCE,M&M,NIFTY25NOV24000CE:NRML").
STOCK_ROWS = 3                  # big type: three to a page
STOCK_PAGE_SECONDS = 6
STOCK_MAX = 30


def stock_picks(text_=None):
    out = []
    for s in ((cfg("STOCK_PICKS") if text_ is None else text_) or "").upper().split(","):
        s = s.strip()
        if s and s not in out:
            out.append(s)
    return out[:STOCK_MAX]


def group_in(n):
    """1234567 -> '12,34,567' (Indian digit grouping, whole number)."""
    s = "%d" % n
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def price(v, signed=False):
    """2912.4 -> '2,912.40'.  Whole rupees from 1 lakh up (and for moves of 1,000+)."""
    sign = ("+" if v >= 0 else "-") if signed else ("-" if v < 0 else "")
    a = abs(v)
    if a >= (1000 if signed else 1e5):
        return sign + group_in(int(a + 0.5))
    paise = int(a * 100 + 0.5)
    return "%s%s.%02d" % (sign, group_in(paise // 100), paise % 100)


def _fit(font, t, room):
    """Cut `t` (adding '..') until it fits `room` pixels."""
    if px_width(font, t) <= room:
        return t
    while t and px_width(font, t + "..") > room:
        t = t[:-1]
    return t + ".."


FO_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def fo_short(sym):
    """Kite F&O symbols without the expiry, for when the full one doesn't fit:
    NIFTY25NOV24000CE / NIFTY2511824000CE -> 'NIFTY 24000 CE', BANKNIFTY25NOVFUT -> 'BANKNIFTY FUT'.
    Anything else comes back unchanged."""
    for kind in ("CE", "PE", "FUT"):
        if sym.endswith(kind):
            break
    else:
        return sym
    body = sym[:-len(kind)]
    i = 0
    while i < len(body) and not body[i].isdigit():
        i += 1
    name, rest = body[:i], body[i + 2:]          # skip the 2-digit year
    if not name or len(body) < i + 2 or not body[i:i + 2].isdigit():
        return sym
    if rest[:3] in FO_MONTHS:                    # monthly: 25NOV...
        rest = rest[3:]
    elif len(rest) >= 3 and rest[0] in "123456789OND" and rest[1:3].isdigit():
        rest = rest[3:]                          # weekly: 25 1 18 ... (year, month, day)
    else:
        return sym
    if kind == "FUT":
        return name + " FUT" if not rest else sym
    if not rest or not rest.replace(".", "").isdigit():
        return sym
    return "%s %s %s" % (name, rest, kind)


def _set(lbl, t, colour=None):
    if lbl.text != t:
        lbl.text = t
    if colour is not None and lbl.color != colour:
        lbl.color = colour


# ---- stop-loss / target alerts for My stocks (set at /stocks), sent to your phone through ntfy.
# CFG["STOCK_ALERTS"] = {key: [stop-loss, target, hit]}; hit is "" or [kind, price, when] once it
# has triggered (it triggers once, until you set it again).  NTFY_TOPIC is your ntfy topic.
ntfy_status = ""                # how the last notification went, for the /stocks page
ntfy_retry_at = 0.0


def stock_alerts():
    a = CFG.get("STOCK_ALERTS")
    if not isinstance(a, dict):
        a = CFG["STOCK_ALERTS"] = {}
    return a


def _lvl(v):
    """2800.0 -> '2800', 412.5 -> '412.5'."""
    return ("%d" % v) if v == int(v) else ("%.2f" % v).rstrip("0")


def _hhmm():
    t = time.localtime()
    return "%02d:%02d" % (t.tm_hour, t.tm_min)


def ntfy_send(title, msg, tags="bell", priority="high"):
    """Push a notification to the ntfy topic. Raises if it didn't go."""
    global ntfy_status
    topic = (cfg("NTFY_TOPIC") or "").strip()
    if not topic:
        raise RuntimeError("no ntfy topic set")
    url = (cfg("NTFY_SERVER") or "https://ntfy.sh").rstrip("/") + "/" + topic
    try:
        with requests.post(url, data=msg.encode("utf-8"), timeout=NET_TIMEOUT,
                           headers={"Title": title, "Priority": priority, "Tags": tags}) as r:
            status = r.status_code
        if status != 200:
            raise RuntimeError("ntfy answered HTTP %d" % status)
    except Exception as e:
        ntfy_status = "failed at %s: %s" % (_hhmm(), repr(e)[:80])
        raise
    ntfy_status = "sent at %s: %s" % (_hhmm(), title)


def check_alerts(rows):
    """Called with fresh prices: notify once when a stop-loss or target is crossed."""
    global ntfy_retry_at
    alerts = CFG.get("STOCK_ALERTS")
    if not alerts or not rows:
        return
    now = time.monotonic()
    changed = False
    sounds = []
    for r in rows:
        a = alerts.get(r[0])
        if not a or a[2]:
            continue
        _key, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _day = r
        if not ltp:
            continue
        short = qty < 0                 # a short loses when the price rises
        if a[0] and (ltp >= a[0] if short else ltp <= a[0]):
            kind, word, level, tag = "sl", "stop-loss", a[0], "rotating_light"
        elif a[1] and (ltp <= a[1] if short else ltp >= a[1]):
            kind, word, level, tag = "tgt", "target", a[1], "dart"
        else:
            continue
        if (cfg("NTFY_TOPIC") or "").strip():
            if now < ntfy_retry_at:
                continue                # the last send failed: wait a minute before trying again
            msg = "%s%s is at %s - %s your %s of %s.\nToday %+.2f%%. Your P&L %s (%+.1f%%)." % (
                sym, (" (" + prod + ")") if prod else "", price(ltp),
                "at or past", word, _lvl(level),
                (ltp - close) / close * 100 if close else 0.0, inr(pnl, signed=True), pnl_pct)
            try:
                ntfy_send("%s: %s hit" % (sym, word), msg, tag)
            except Exception as e:  # noqa: BLE001 - stays armed, tried again in a minute
                log_err("ntfy failed: %r" % (e,))
                free_sockets()
                ntfy_retry_at = now + 60
                continue
        t = time.localtime()
        a[2] = [kind, ltp, "%d %s %02d:%02d" % (t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_hour, t.tm_min)]
        changed = True
        sounds.append(kind)
    if changed:
        stocks_screen.dirty = True
        try:
            save_cfg()
        except Exception as e:  # noqa: BLE001
            log_err("saving alerts failed: %r" % (e,))
    if "sl" in sounds or "tgt" in sounds:
        led_event("sl" if "sl" in sounds else "target")
    if "sl" in sounds and buzz_on("BUZZ_SL"):        # one sound per kind, stop-loss first
        beep("sl")
    if "tgt" in sounds and buzz_on("BUZZ_TGT"):
        beep("target")


# ---- profit bell: the buzzer rings once when a stock in My stocks goes above PROFIT_BEEP rupees
# of profit (default 1000). It rings again only after the profit has dropped below 90% of that,
# so a P&L hovering around the line doesn't keep ringing. Stocks already above it when the board
# starts don't ring.
profit_over = {}             # key -> True once above the line (rung or already above at start)
profit_pending = {}          # key -> (title, message) still to send through ntfy (retried each refresh)


def profit_line():
    v = str(cfg("PROFIT_BEEP") or "1000").strip().replace(",", "")
    return int(v) if v.isdigit() and int(v) > 0 else None


def check_profit(rows):
    line = profit_line()
    if not line or not rows:
        return
    picks = stock_picks()
    rang = []
    for r in rows:
        key, sym, prod, ltp, close, pnl, pnl_pct = r[0], r[1], r[2], r[5], r[6], r[7], r[8]
        if key.upper() not in picks or pnl is None:
            continue
        was = profit_over.get(key)
        if pnl > line:
            if was is False:                  # crossed the line since we last looked
                rang.append(sym)
                if (cfg("NTFY_PROFIT") or "on") != "off":
                    profit_pending[key] = (
                        "%s: profit above Rs %s" % (sym, group_in(line)),   # headers must be plain ASCII
                        "%s%s is at %s. Your P&L %s (%+.1f%%). Today %+.2f%%." % (
                            sym, (" (" + prod + ")") if prod else "", price(ltp), inr(pnl, signed=True),
                            pnl_pct or 0.0, (ltp - close) / close * 100 if close and ltp else 0.0))
            profit_over[key] = True
        elif pnl < line * 0.9:
            profit_over[key] = False          # far enough below: ready to ring again
        elif was is None:
            profit_over[key] = True           # first look, just under the line: don't ring yet
    if rang:
        log_err("profit above %d: %s" % (line, ", ".join(rang)))
        led_event("profit")
        if buzz_on("BUZZ_PROFIT"):
            beep("profit")
    profit_notify()


def profit_notify():
    """Send waiting profit notifications; a failed one is tried again at the next refresh."""
    if not profit_pending or not (cfg("NTFY_TOPIC") or "").strip():
        return
    for key in list(profit_pending):
        title, msg = profit_pending[key]
        try:
            ntfy_send(title, msg, "moneybag")
        except Exception as e:  # noqa: BLE001
            log_err("profit ntfy failed: %r" % (e,))
            free_sockets()
            return
        del profit_pending[key]


# ---- Teji Mandi: a new buy / sell recommendation mail rings the buzzer and flashes the LED ring.
# A Google Apps Script in your Gmail account (teji_mandi_watch.gs) checks for new mails from
# team@mail.tejimandi.com every 5 minutes and adds each one to a private Adafruit IO feed ("teji");
# the board reads that feed every minute. (The board can't open Google's servers itself - its TLS
# library rejects their certificate - and ntfy.sh's free quota is used up from Google's servers.)
# Set it up at http://<board>:8080/teji.
# CFG: AIO_USER / AIO_KEY (Adafruit IO), TEJI_SEEN (feed entries already rung for),
# TEJI_NTFY ("on" = the board also pushes it to your phone through your ntfy topic).
# A "Portfolio Rebalance" mail is a critical alert: see RebalScreen below.
TEJI_EVERY = 60
teji_next = 30.0             # first check shortly after start
teji_status = "not checked yet"
teji_items = []              # the feed's latest entries: dicts with k (buy/sell) and s (text), newest first
teji_last_new = []           # what rang last time: [(when, kind, text)]


def _aio_user():
    return "".join(c for c in str(cfg("AIO_USER") or "") if c.isalpha() or c.isdigit() or c in "-_")[:40]


def _aio_key():
    return "".join(c for c in str(cfg("AIO_KEY") or "") if c.isalpha() or c.isdigit() or c in "-_")[:64]


def teji_on():
    return bool(_aio_user() and _aio_key())


def teji_check():
    """Read the Adafruit IO feed; ring for entries not seen before."""
    global teji_status
    try:
        _teji_check()
    except Exception as e:
        if not teji_status.startswith("failed at %s" % _hhmm()):
            teji_status = "failed at %s: %s" % (_hhmm(), repr(e)[:70])
        raise


def _teji_check():
    global teji_status, teji_items
    if not teji_on():
        teji_status = "not set up"
        return
    url = "https://io.adafruit.com/api/v2/%s/feeds/teji/data?limit=8" % _aio_user()
    with requests.get(url, headers={"X-AIO-Key": _aio_key()}, timeout=NET_TIMEOUT + 7) as r:
        st = r.status_code
        rows = r.json() if st == 200 else None
    if st != 200:
        why = {401: "wrong username or key", 403: "wrong username or key",
               404: "no 'teji' feed yet - run setup in the script"}.get(st, "HTTP %d" % st)
        teji_status = "failed at %s: Adafruit IO %s" % (_hhmm(), why)
        raise RuntimeError("teji: Adafruit IO " + why)
    rows = [x for x in (rows or []) if isinstance(x, dict) and x.get("id")]      # newest first
    items = []
    for x in rows:
        k, _, txt = str(x.get("value") or "").partition("|")
        if k == "calls":            # today's new calls: "SYM~Name~terms~upside~time;..."
            calls = teji_parse_calls(txt)
            items.append({"id": str(x["id"]), "k": "calls", "calls": calls,
                          "s": "%d new call%s: %s" % (len(calls), "" if len(calls) == 1 else "s",
                                                      ", ".join(c["sym"] for c in calls))[:200]})
        elif k == "rebal":          # a portfolio rebalance mail: "rebal|<mail subject>"
            items.append({"id": str(x["id"]), "k": "rebal", "s": txt[:200] or "Portfolio rebalance"})
        else:
            items.append({"id": str(x["id"]), "k": "sell" if k == "sell" else "buy", "s": txt[:200] or k})
    teji_items = items
    seen = CFG.get("TEJI_SEEN")
    if not isinstance(seen, list):
        # first check: whatever is already in the feed counts as seen
        CFG["TEJI_SEEN"] = [i["id"] for i in items]
        save_cfg()
        teji_status = "ok at %s - watching" % _hhmm()
        return
    new = [i for i in items if i["id"] not in seen]
    teji_status = "ok at %s - %s" % (_hhmm(), ("%d new!" % len(new)) if new else "nothing new")
    if not new:
        return
    CFG["TEJI_SEEN"] = ([i["id"] for i in items] + [x for x in seen if x not in [i["id"] for i in items]])[:12]
    save_cfg()
    new.reverse()
    teji_ring(new)
    teji_take_calls(new)


def teji_ring(new):
    """Buzzer and LED ring for new mails."""
    global teji_last_new
    reb = [i for i in new if i.get("k") == "rebal"]
    if reb:                         # critical: the rebalance screen rings, flashes and pushes it
        teji_last_new = [(_hhmm(), "rebalance", reb[-1].get("s") or "")]
        log_err("Teji Mandi REBALANCE: " + (reb[-1].get("s") or ""))
        rebal_screen.start(reb[-1].get("s") or "")
        new = [i for i in new if i.get("k") != "rebal"]
        if not new:
            return
    sell = any(i.get("k") == "sell" for i in new)
    if all(i.get("k") == "calls" and not i.get("calls") for i in new):
        return                      # (an empty calls message: nothing to ring for)
    buy = any(i.get("k") != "sell" for i in new)
    teji_last_new = [(_hhmm(), i.get("k") or "", i.get("s") or "") for i in new]
    log_err("Teji Mandi: " + "; ".join("%s %s" % (k, s) for _, k, s in teji_last_new))
    led_event("teji_sell" if sell else "teji_buy")
    if buzz_on("BUZZ_TEJI"):
        if buy:
            beep("buy")
        if sell:
            beep("sell")
    if (cfg("TEJI_NTFY") or "off") == "on" and (cfg("NTFY_TOPIC") or "").strip():
        for i in new:
            try:
                ntfy_send("Teji Mandi: new %s" % (i.get("k") or "mail").upper(), i.get("s") or "",
                          "chart_with_downwards_trend" if i.get("k") == "sell" else "chart_with_upwards_trend")
            except Exception as e:  # noqa: BLE001 - the buzzer already rang
                log_err("teji ntfy failed: %r" % (e,))
                free_sockets()
                break


class StocksScreen(Screen):
    ROW_H = 47                      # three big rows a page
    F1, F2 = F_NEWS2, F_MED         # first and second line of a row

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("MY STOCKS", 0x387ED1)
        self.pg = text(F_SMALL, "", 262, 8, 0x8A9099, right=True)
        self.rows = []
        for i in range(STOCK_ROWS):
            y = 30 + i * self.ROW_H
            shapes = []
            for colour, pts, dy in ((GREEN, [(0, 11), (7, 0), (14, 11)], 5),   # up
                                    (RED, [(0, 0), (14, 0), (7, 11)], 5)):    # down
                p = displayio.Palette(1)
                p[0] = tf(colour)
                shapes.append(vectorio.Polygon(pixel_shader=p, x=3, y=y + dy, points=pts))
            fp = displayio.Palette(1)
            fp[0] = tf(0x6A727B)
            shapes.append(vectorio.Rectangle(pixel_shader=fp, x=3, y=y + 9, width=14, height=3))
            for s in shapes:
                s.hidden = True
                root.append(s)
            sep = vectorio.Rectangle(pixel_shader=pal, width=310, height=1, x=4, y=y - 4,
                                     color_index=10)
            sep.hidden = True
            if i:
                root.append(sep)
            self.rows.append(shapes + [
                text(self.F1, "", 22, y - 3, WHITE),                    # symbol
                text(self.F1, "", 316, y - 3, WHITE, right=True),       # P&L
                text(self.F2, "", 316, y + 22, WHITE, right=True),      # LTP
                text(self.F2, "", 22, y + 22, 0xC9A227),                # stop-loss / target
                text(self.F2, "", 240, y + 22, WHITE, right=True),      # today's change
                text(F_SMALL, "", 0, 0, WHITE),                         # (not used)
                text(self.F2, "", 22, y + 22, 0xFFB020),                # MIS / NRML / CNC
                sep])
        self.empty = [text(F_MED, "", 160, 80, 0xB8C0C8, center=True),
                      text(F_SMALL, "", 160, 104, 0x8A9099, center=True)]
        # every holding and open position, or None when logged out:
        # (key, symbol, product, qty, avg, ltp, close, P&L, P&L %, today's P&L); product is "" for holdings
        self.data = None
        self.picks = stock_picks()
        self.shown = []
        self.page = 0
        self.last_page = 0.0
        self.dirty = True

    def update(self, rows):
        """Every holding and open position from Kite, or None when logged out."""
        if rows != self.data:
            self.data = rows
            self.rebuild()

    def set_picks(self, picks):
        CFG["STOCK_PICKS"] = ",".join(picks)
        self.picks = stock_picks()
        self.rebuild()

    def rebuild(self):
        by = {}
        for r in self.data or ():
            if r[0] not in by:
                by[r[0]] = r
        self.shown = [by[s] for s in self.picks if s in by]
        self.dirty = True

    @property
    def dwell(self):
        return max(SCREEN_SECONDS, self.pages() * STOCK_PAGE_SECONDS)

    def pages(self):
        return max(1, (len(self.shown) + STOCK_ROWS - 1) // STOCK_ROWS)

    def skip(self):
        return not self.shown

    def enter(self, now):
        self.page = 0
        self.last_page = now
        self.draw()

    def boot(self, now):
        self.page = (self.page + 1) % self.pages()
        self.last_page = now
        self.draw()

    def frame(self, now):
        if self.dirty:
            self.draw()
        if self.pages() > 1 and now - self.last_page > STOCK_PAGE_SECONDS:
            self.last_page = now
            self.page = (self.page + 1) % self.pages()
            self.draw()


    def draw(self):
        self.dirty = False
        rows = self.shown
        pages = self.pages()
        self.page = min(self.page, pages - 1)
        chunk = rows[self.page * STOCK_ROWS:(self.page + 1) * STOCK_ROWS]
        if rows:
            day = sum(r[9] for r in rows)
            _set(self.sub, "TODAY " + inr(day, signed=True).replace("₹", ""), GREEN if day >= 0 else RED)
        else:
            _set(self.sub, "")
        _set(self.pg, ("%d/%d" % (self.page + 1, pages)) if pages > 1 else "")
        for i, (up, dn, flat, sym_l, ltp_l, pnl_l, held_l, chg_l, pct_l, tag_l, sep) in enumerate(self.rows):
            if i >= len(chunk):
                up.hidden = dn.hidden = flat.hidden = sep.hidden = True
                for lbl in (sym_l, ltp_l, pnl_l, held_l, chg_l, pct_l, tag_l):
                    _set(lbl, "")
                continue
            _key, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _day = chunk[i]
            chg = ltp - close if close else 0.0
            c_col = GREEN if chg > 0 else (RED if chg < 0 else 0x8A9099)
            p_col = GREEN if pnl >= 0 else RED
            up.hidden = not chg > 0
            dn.hidden = not chg < 0
            flat.hidden = chg != 0
            sep.hidden = False
            # line 1: symbol ........ P&L        line 2: stop-loss / target .... today's change   LTP
            F1, F2 = self.F1, self.F2
            _set(ltp_l, inr(pnl, signed=True), p_col)       # (the big label on line 1)
            room = 316 - px_width(F1, ltp_l.text) - 34
            name = _screen_text(sym)
            if px_width(F1, name) > room:
                name = fo_short(name)            # options/futures: drop the expiry before cutting
            _set(sym_l, _fit(F1, name, room))
            _set(tag_l, prod)                    # positions: the product, in amber
            hx = 22 + (px_width(F2, prod) + 6 if prod else 0)
            if held_l.anchored_position[0] != hx:
                held_l.anchored_position = (hx, held_l.anchored_position[1])
            al = (CFG.get("STOCK_ALERTS") or {}).get(_key)
            if al and al[2]:                     # triggered: say so until it's set again
                held, h_col = ("SL HIT " if al[2][0] == "sl" else "TGT HIT ") + _lvl(al[2][1]), \
                    (RED if al[2][0] == "sl" else GREEN)
            elif al:                             # armed: the levels
                held, h_col = "  ".join(x for x in (("SL " + _lvl(al[0])) if al[0] else "",
                                                    ("T " + _lvl(al[1])) if al[1] else "") if x), 0xC9A227
            else:
                held, h_col = "", 0x8A9099
            pnl_t = price(ltp)                              # (the right-hand label on line 2)
            pct_t = "%+.2f%%" % (chg / close * 100 if close else 0.0)
            day_t = price(chg, True) + " " + pct_t
            day_x = 316 - px_width(F2, pnl_t) - 14
            # make it fit: first today's change as % only, then the levels without spaces
            if hx + px_width(F2, held) + 10 + px_width(F2, day_t) > day_x:
                day_t = pct_t
            if hx + px_width(F2, held) + 10 + px_width(F2, day_t) > day_x:
                held = held.replace("SL ", "SL").replace("T ", "T").replace("  ", " ")
            _set(pnl_l, pnl_t, WHITE)
            if chg_l.anchored_position[0] != day_x:
                chg_l.anchored_position = (day_x, chg_l.anchored_position[1])
            _set(chg_l, day_t, c_col)
            _set(held_l, _fit(F2, held, day_x - px_width(F2, day_t) - 10 - hx), h_col)
        if rows:
            a = b = ""
        elif not self.picks:
            a, b = "No stocks picked yet", "Pick them at http://%s:%d/stocks" % (MY_IP, LOGIN_PORT)
        elif self.data is None:
            a, b = "Log in to Kite to see your stocks", "http://%s:%d" % (MY_IP, LOGIN_PORT)
        else:
            a, b = "None of your picks are held now", "Change them at http://%s:%d/stocks" % (MY_IP, LOGIN_PORT)
        _set(self.empty[0], a)
        _set(self.empty[1], b)


stocks_screen = StocksScreen()
EXTRA["stocks"] = stocks_screen


# ------------------------------------------------------------- Claude (Ask AI + Stock advisor)
# Ask a question at http://<board>:8080/ask, or have stocks researched at /advisor; the answer stays
# on its screen until you ask again (and survives restarts). Needs ANTHROPIC_API_KEY in settings.toml
# (CLAUDE_MODEL changes the model) and /anthropic_roots.pem next to code.py: api.anthropic.com is
# signed by Google Trust Services, which the board's built-in certificate list rejects.
CLAUDE_KEY = os.getenv("ANTHROPIC_API_KEY") or ""
CLAUDE_URL = "https://api.anthropic.com/v1/messages"
ASK_NVM = len(microcontroller.nvm) - 1200      # the last Ask AI answer lives after the to-do list...
ADV_NVM = len(microcontroller.nvm) - 500       # ...and the last stock verdicts after that
ASK_CHARS = 420                                # what the screen holds in its smallest type
ASK_RULES = ("You are answering on a tiny 320x170 pixel desk display. Reply in plain text only, "
             "at most %d characters, shorter when you can. No markdown, no bullet symbols, no "
             "emojis, no line breaks, ASCII characters only. Give the answer itself, no preamble. "
             "Search the web only when the question needs current information." % ASK_CHARS)
ADV_RULES = """You are an equity research analyst for an individual investor in India. The investor lists one or more stocks, sometimes with a target price, a time frame or the price they bought at. For each stock decide RECOMMEND (worth buying or holding toward the target) or REJECT.

The message includes fresh market data from Yahoo Finance for each stock: current price, 52-week range and monthly closes. Treat those numbers as current and correct; never replace them with remembered prices. For the business itself (earnings trend, valuation, debt, management, sector) use what you know, and say briefly when that may be out of date. %s If a stock has no market data, the verdict is NODATA.

If no target is given, set your own 12-month target and judge the stock against it. If no time frame is given, assume 12 months. RECOMMEND only when the target is reachable on reasonable assumptions, the business is sound and the reward clearly beats the risk; REJECT when the target needs heroic assumptions, the price is already at or above it, the business is weak or the risk outweighs the upside. Be decisive and willing to reject.

Keep it short: for each stock, two or three plain sentences with the verdict, the main reason and the main risk. No tables, no headings.

Then, as the very last lines of your reply, one line per stock in exactly this format, ASCII only, numbers without commas or currency signs:
VERDICT|<symbol>|<RECOMMEND or REJECT or NODATA>|<current price>|<target>|<upside percent as a signed integer>|<High or Medium or Low>|<the main reason in at most 70 characters>
Example: VERDICT|TATAMOTORS|RECOMMEND|712|850|+19|Medium|JLR margins recovering, EV volumes up, valuation below peers"""
ADV_NEWS = ("Use web search at most once per stock, only to check the latest quarterly results and news "
            "from the last few weeks.")
ADV_NO_NEWS = "You have no web access, so don't mention searching."
CLAUDE_PRICES = {"claude-sonnet-5-5": (2.0, 10.0), "claude-sonnet-5": (2.0, 10.0), "claude-haiku-5-5": (0.1, 0.5),
                 "claude-opus-5-5": (4.0, 20.0)}       # $ per million tokens in / out (estimate)


def claude_model():
    return cfg("CLAUDE_MODEL") or "claude-sonnet-5-5"


claude_sess = None          # a requests session that trusts /anthropic_roots.pem
claude_roots = ""           # which file it uses ("" = the board's built-in list)


def claude_requests():
    global claude_sess, claude_roots
    if claude_sess is None:
        claude_sess = requests
        for fn in ("/anthropic_roots.pem", "/google_roots.pem"):
            try:
                with open(fn) as f:
                    pem = f.read()
                import ssl
                ctx = ssl.create_default_context()
                ctx.load_verify_locations(cadata=pem)
                claude_sess, claude_roots = adafruit_requests.Session(pool, ctx), fn
                break
            except Exception as e:  # noqa: BLE001 - try the next file
                if not isinstance(e, OSError):
                    log_err("%s not used: %r" % (fn, e))
    return claude_sess


def claude_stream(system, question, effort, searches, max_tokens, progress=None):
    """One streamed Claude request -> (answer text, stop reason, usage). Only the answer text is kept:
    web-search results (tens of KB) stream past without being stored. progress(n, query) is told
    about each web search. searches=0: no web search at all (much cheaper)."""
    req = {"model": claude_model(), "max_tokens": max_tokens, "stream": True, "system": system,
           "output_config": {"effort": effort}, "messages": [{"role": "user", "content": question}]}
    if searches:
        req["tools"] = [{"type": "web_search_20260209", "name": "web_search", "max_uses": searches,
                         "user_location": {"type": "approximate", "country": "IN"}}]
    body = json.dumps(req)
    hdr = {"x-api-key": CLAUDE_KEY, "anthropic-version": "2026-10-21", "content-type": "application/json"}
    if claude_model().startswith(("claude-sonnet-5-5", "claude-opus-5", "claude-fable-5")):
        # if the model declines, the API answers with another model instead of stopping
        body = body[:-1] + ', "fallbacks": "default"}'
        hdr["anthropic-beta"] = "server-side-fallback-2026-07-01"
    out, stop, nsearch, tool_i, qbuf = [], None, 0, -1, ""
    use = {"in": 0, "out": 0, "search": 0}
    ticked = time.monotonic()
    with claude_requests().post(CLAUDE_URL, data=body, headers=hdr, timeout=50) as r:   # < the watchdog
        if r.status_code != 200:
            try:
                msg = (r.json().get("error") or {}).get("message") or ""
            except Exception:  # noqa: BLE001
                msg = ""
            raise RuntimeError("Claude HTTP %d: %s" % (r.status_code, msg[:160]))
        buf, skip = b"", False
        for chunk in r.iter_content(chunk_size=1024):
            dog()
            if progress and time.monotonic() - ticked > 2:
                ticked = time.monotonic()
                progress(nsearch, None)              # keeps the elapsed time on screen moving
            start = 0
            while True:
                i = chunk.find(b"\n", start)
                if i < 0:
                    if not skip:
                        buf += chunk[start:]
                        if len(buf) > 6000:         # a search-result block: let it stream past
                            buf, skip = b"", True
                    break
                line, start = buf + chunk[start:i], i + 1
                buf = b""
                if skip:
                    skip = False
                    continue
                if not line.startswith(b"data: "):
                    continue
                try:
                    d = json.loads(line[6:].decode())
                except ValueError:
                    continue
                t = d.get("type")
                if t == "content_block_delta":
                    dl = d.get("delta") or {}
                    if dl.get("type") == "text_delta":
                        out.append(dl.get("text") or "")
                    elif dl.get("type") == "input_json_delta" and d.get("index") == tool_i:
                        qbuf += dl.get("partial_json") or ""
                elif t == "content_block_start":
                    cb = d.get("content_block") or {}
                    if cb.get("type") == "server_tool_use" and cb.get("name") == "web_search":
                        nsearch, tool_i, qbuf = nsearch + 1, d.get("index"), ""
                        if progress:
                            progress(nsearch, None)
                elif t == "content_block_stop" and d.get("index") == tool_i:
                    tool_i = -1
                    if progress:
                        try:
                            progress(nsearch, json.loads(qbuf).get("query"))
                        except (ValueError, AttributeError):
                            pass
                elif t in ("message_start", "message_delta"):
                    if t == "message_delta":
                        stop = (d.get("delta") or {}).get("stop_reason") or stop
                    u = (d.get("message") or {}).get("usage") if t == "message_start" else d.get("usage")
                    if u:
                        use["in"] = max(use["in"], (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                                        + (u.get("cache_creation_input_tokens") or 0))
                        use["out"] = max(use["out"], u.get("output_tokens") or 0)
                        use["search"] = max(use["search"], (u.get("server_tool_use") or {}).get("web_search_requests") or 0)
                elif t == "error":
                    raise RuntimeError("Claude: %s" % ((d.get("error") or {}).get("message") or "error")[:160])
    ai_spend(use)
    if stop == "refusal":
        raise RuntimeError("Claude declined to answer that")
    return "".join(out), stop, use


ai_last_cost = {}            # kind -> (dollars, usage) of the last request


def ai_spend(use):
    """Estimated dollars for one request; added to this month's running total in CFG["AI_SPEND"]."""
    pin, pout = CLAUDE_PRICES.get(claude_model(), (2.0, 10.0))
    usd = use["in"] * pin / 1e6 + use["out"] * pout / 1e6 + use["search"] * 0.01
    use["usd"] = usd
    t = time.localtime()
    month = "%d-%02d" % (t.tm_year, t.tm_mon)
    sp = CFG.get("AI_SPEND")
    if not isinstance(sp, list) or len(sp) != 3 or sp[0] != month:
        sp = [month, 0.0, 0]
    CFG["AI_SPEND"] = [month, round(sp[1] + usd, 4), sp[2] + 1]
    try:
        save_cfg()
    except Exception:  # noqa: BLE001
        pass
    return usd


def claude_plain(txt):
    """Markdown-free ASCII for the screen fonts."""
    for uni, asc in (("—", "-"), ("–", "-"), ("‘", "'"), ("’", "'"), ("“", '"'),
                     ("”", '"'), ("…", "..."), ("×", "x"), ("•", "-"), ("°", " deg "),
                     ("₹", "Rs ")):
        txt = txt.replace(uni, asc)
    return txt.replace("*", "").replace("`", "").replace("#", "")


def ask_claude(prompt):
    """One question -> a short plain-text answer."""
    txt, stop, use = claude_stream(ASK_RULES, prompt, "low", 2, 2000)
    ai_last_cost["ask"] = use
    txt = " ".join(claude_plain(txt).split())
    if not txt:
        raise RuntimeError("Claude gave no answer (%s)" % stop)
    return txt


class AskScreen(Screen):
    TOP, BOTTOM, WIDTH = 43, 168, 308
    SIZES = ((F_NEWS, 29), (F_NEWS2, 25), (F_MED, 18), (F_SMALL, 12))   # font, line height

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head("ASK AI", 0xD97757)
        self.q_lbl = text(F_SMALL, "", 6, 26, 0xF0B49A)
        self.lines = [text(F_SMALL, "", 6, self.TOP, WHITE) for _ in range(10)]
        self.q = self.a = self.when = ""
        try:
            nv = microcontroller.nvm
            n = nv[ASK_NVM] | (nv[ASK_NVM + 1] << 8)
            if 2 <= n <= ADV_NVM - ASK_NVM - 2:
                d = json.loads(bytes(nv[ASK_NVM + 2:ASK_NVM + 2 + n]).decode())
                self.q, self.a, self.when = d.get("q", ""), d.get("a", ""), d.get("t", "")
        except Exception as e:  # noqa: BLE001
            print("saved answer unreadable:", repr(e))
        self.dirty = True

    def skip(self):
        return not self.a

    def set(self, q, a, keep=True):
        self.q, self.a = q, a
        t = time.localtime()
        self.when = "%d %s %02d:%02d" % (t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_hour, t.tm_min)
        self.dirty = True
        if not keep:
            return
        nv = microcontroller.nvm
        n = nv[TODO_NVM] | (nv[TODO_NVM + 1] << 8)
        if ASK_NVM - TODO_NVM - 2 < n <= len(nv) - TODO_NVM - 2:
            return                              # an old, very long to-do list still sits there
        room = ADV_NVM - ASK_NVM - 2
        b = json.dumps({"q": q, "a": a, "t": self.when}).encode()
        if len(b) > room:
            b = json.dumps({"q": q[:100], "a": a[:ASK_CHARS], "t": self.when}).encode()[:room]
        nv[ASK_NVM:ASK_NVM + 2 + len(b)] = bytes([len(b) & 255, len(b) >> 8]) + b

    def enter(self, now):
        self.draw()

    def frame(self, now):
        if self.dirty:
            self.draw()

    def draw(self):
        self.dirty = False
        _set(self.sub, self.when.upper())
        _set(self.q_lbl, _fit(F_SMALL, "> " + _screen_text(self.q), self.WIDTH) if self.q else "")
        a = _screen_text(self.a) or "Ask something at http://%s:%d/ask" % (MY_IP, LOGIN_PORT)
        room = self.BOTTOM - self.TOP
        for font, lh in self.SIZES:             # the biggest type the whole answer fits in
            rows, fits = wrap_px(font, a, self.WIDTH, room // lh)
            if fits:
                break
        if not fits and rows:                   # even the smallest is too small: end with ...
            rows[-1] = _fit(F_SMALL, rows[-1] + " ...", self.WIDTH - 12).rstrip(".") + "..."
        y0 = self.TOP + max(0, (room - len(rows) * lh) // 2) if len(rows) <= 2 else self.TOP
        for i, lbl in enumerate(self.lines):
            if i < len(rows):
                if lbl.font is not font:
                    lbl.font = font
                lbl.anchored_position = (6, y0 + i * lh)
                _set(lbl, rows[i])
            else:
                _set(lbl, "")


ask_screen = AskScreen()
EXTRA["ask"] = ask_screen


# ---- Stock advisor: the verdicts are [symbol, RECOMMEND/REJECT/NODATA, price, target, upside %, confidence, reason]
def adv_parse(txt):
    """Claude's reply -> (verdict rows, the report without the VERDICT lines)."""
    rows, report = [], []
    for ln in txt.split("\n"):
        s = ln.strip().strip("`* ")
        if s.startswith("VERDICT|"):
            p = s.split("|", 7)
            if len(p) == 8:
                v = p[2].strip().upper().replace(" ", "")
                rows.append([_screen_text(p[1].strip())[:14], v if v in ("RECOMMEND", "REJECT") else "NODATA",
                             p[3].strip()[:9], p[4].strip()[:9], p[5].strip()[:5], p[6].strip()[:6],
                             _screen_text(claude_plain(p[7]).strip())[:80]])
        else:
            report.append(ln)
    return rows, "\n".join(report).strip()


ADV_STOP = ("TARGET", "BOUGHT", "IN", "AT", "BUY", "SELL", "HOLD", "FOR", "WITH", "AND", "BY", "MY", "AVG",
            "AVERAGE", "SL", "STOP", "STOPLOSS", "TIME", "PRICE", "TGT", "HORIZON", "MONTHS", "YEAR", "YEARS")


def adv_split(q):
    """'TATAMOTORS 850; JKCEMENT, COROMANDEL target 2100 in 6 months, bought at 1650'
    -> ['TATAMOTORS 850', 'JKCEMENT', 'COROMANDEL target 2100 in 6 months, bought at 1650']"""
    out = []
    for part in q.replace("\n", ";").split(";"):
        for piece in part.split(","):
            piece = piece.strip()
            if not piece:
                continue
            w = piece.split()[0].upper()
            if out and (w in ADV_STOP or not w[:1].isalpha()):
                out[-1] += ", " + piece             # "bought at 1650" belongs to the stock before
            else:
                out.append(piece)
    return out[:8]


def adv_symbol(item):
    """First word of an item -> NSE symbol (Yahoo adds .NS)."""
    w = item.split()[0].upper()
    return "".join(c for c in w if c.isalpha() or c.isdigit() or c in "&-.^")


def yahoo_snapshot(sym):
    """Price, 52-week range and monthly closes for one stock, as a line of text for Claude."""
    ysym = sym if "." in sym or sym.startswith("^") else sym + ".NS"
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1mo"
           % ysym.replace("&", "%26").replace("^", "%5E"))
    with requests.get(url, headers=YAHOO_HDR, timeout=NET_TIMEOUT) as r:
        st = r.status_code
        d = r.json() if st == 200 else None
    if st != 200 or not d:
        return "%s: no market data (Yahoo HTTP %d - check the NSE symbol)" % (sym, st)
    res = (d.get("chart") or {}).get("result") or []
    if not res:
        return "%s: no market data (unknown symbol)" % sym
    m = res[0].get("meta") or {}
    px = m.get("regularMarketPrice")
    if not px:
        return "%s: no market data" % sym
    closes = [c for c in (((res[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []) if c]
    hi, lo = m.get("fiftyTwoWeekHigh"), m.get("fiftyTwoWeekLow")
    parts = ["%s (%s): price %.2f %s" % (sym, m.get("longName") or m.get("shortName") or ysym, px, m.get("currency") or "")]
    if hi and lo and hi > lo:
        parts.append("52-week low %.2f, high %.2f (price at %d%% of that range)" % (lo, hi, (px - lo) * 100 / (hi - lo)))
    for n, label in ((12, "1 year"), (6, "6 months"), (3, "3 months")):
        if len(closes) > n:
            parts.append("%s %+.1f%%" % (label, (px - closes[-1 - n]) / closes[-1 - n] * 100))
    if closes:
        parts.append("monthly closes, oldest first: " + ", ".join("%.0f" % c for c in closes[-13:]))
    return "; ".join(parts)


def adv_question(q, progress=None):
    """The stocks asked about plus Yahoo data for each, as the message for Claude."""
    items = adv_split(q)
    lines = []
    for i, it in enumerate(items):
        sym = adv_symbol(it)
        if progress:
            progress(0, "prices for %s (%d of %d)" % (sym, i + 1, len(items)))
        dog()
        try:
            lines.append(yahoo_snapshot(sym))
        except Exception as e:  # noqa: BLE001
            if _net_error(e):
                raise
            lines.append("%s: no market data (%s)" % (sym, repr(e)[:40]))
    t = time.localtime()
    return ("Stocks to review (with my targets / details where I gave them):\n" + "\n".join("- " + x for x in items) +
            "\n\nMarket data from Yahoo Finance, fetched %d %s %d %02d:%02d:\n" % (
                t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_year, t.tm_hour, t.tm_min) +
            "\n".join("- " + x for x in lines)), len(items)


class AdvisorScreen(Screen):
    PAGE_SECS = 7
    TITLE = "STOCK ADVISOR"
    ROW = 7                          # fields per verdict row
    COLS = {"RECOMMEND": (0x1E8E4E, 0x4CD964), "REJECT": (0xB03A3A, 0xFF6B6B), "NODATA": (0x555B63, 0xB0B6BE)}

    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.sub, self.clock = _head(self.TITLE, 0xD97757)
        self.sym = text(F_NEWS, "", 6, 28, WHITE)
        self.pill = RoundRect(196, 28, 118, 26, 8, fill=0x555B63)
        root.append(self.pill)
        self.verdict = text(F_MED, "", 255, 41, WHITE, center=True)
        self.prices = text(F_MED, "", 6, 62, 0xDDE3EA)
        self.upside = text(F_MED, "", 314, 62, WHITE, right=True)
        self.meta = text(F_SMALL, "", 6, 86, 0x8A9099)
        self.page_lbl = text(F_SMALL, "", 314, 86, 0x8A9099, right=True)
        self.lines = [text(F_NEWS2, "", 6, 100, WHITE) for _ in range(4)]
        self.items, self.q, self.when = [], "", ""
        self.page, self.page_at = 0, 0.0
        self.busy = None             # while researching: [stocks asked, started, searches, last query]
        self.rs = "₹" if F_MED.get_glyph(0x20B9) else "Rs "
        try:
            d = self.load()
            if d:
                self.items = [[str(c) for c in x] for x in d["v"] if isinstance(x, list) and len(x) == self.ROW]
                self.q, self.when = str(d.get("q", "")), str(d.get("t", ""))
        except Exception as e:  # noqa: BLE001 - nothing saved yet (or the old, longer Ask AI answer)
            print("saved verdicts unreadable:", repr(e))
        self.dirty = True

    def load(self):
        nv = microcontroller.nvm
        n = nv[ADV_NVM] | (nv[ADV_NVM + 1] << 8)
        if 2 <= n <= len(nv) - ADV_NVM - 2:
            return json.loads(bytes(nv[ADV_NVM + 2:ADV_NVM + 2 + n]).decode())
        return None

    def empty_text(self):
        return "Enter stocks at http://%s:%d/advisor" % (MY_IP, LOGIN_PORT)

    def meta_text(self, row):
        return "Confidence: %s" % row[5] if row[5] else ""

    @property
    def dwell(self):                 # long enough to page through every stock once
        return max(SCREEN_SECONDS, self.PAGE_SECS * len(self.items)) if self.items else None

    def skip(self):
        return not self.items and self.busy is None

    def start(self, q):
        self.busy = [q, time.monotonic(), 0, ""]
        self.dirty = True
        self.draw()

    def progress(self, n, query):
        if self.busy is not None:
            self.busy[2] = n
            if query:
                self.busy[3] = query
            self.draw()

    def set(self, q, items):
        self.busy = None
        self.items, self.q, self.page, self.page_at = items, q, 0, time.monotonic()
        t = time.localtime()
        self.when = "%d %s %02d:%02d" % (t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_hour, t.tm_min)
        self.dirty = True
        nv = microcontroller.nvm
        room = len(nv) - ADV_NVM - 2
        keep = [list(x) for x in items[:8]]
        b = json.dumps({"q": q[:60], "t": self.when, "v": keep}).encode()
        cut = 80
        while len(b) > room and cut > 0:         # shorten the reasons until it fits
            cut -= 10
            for x in keep:
                x[6] = x[6][:cut]
            b = json.dumps({"q": q[:40], "t": self.when, "v": keep}).encode()
        if len(b) <= room:
            nv[ADV_NVM:ADV_NVM + 2 + len(b)] = bytes([len(b) & 255, len(b) >> 8]) + b

    def failed(self):
        self.busy = None
        self.dirty = True

    def enter(self, now):
        self.page, self.page_at = 0, now
        self.draw()

    def boot(self, now):             # BOOT button: next stock
        if self.items:
            self.page, self.page_at = (self.page + 1) % len(self.items), now
            self.draw()

    def frame(self, now):
        if self.busy is None and len(self.items) > 1 and now - self.page_at > self.PAGE_SECS:
            self.page, self.page_at = (self.page + 1) % len(self.items), now
            self.dirty = True
        if self.dirty:
            self.draw()

    def second(self, hhmm):
        Screen.second(self, hhmm)
        if self.busy is not None:
            self.draw()

    def _body(self, t, colour=WHITE):
        self.body_text = t                      # (the terminal look wraps it its own way)
        for font in (F_NEWS2, F_MED, F_SMALL):
            rows, fits = wrap_px(font, t, 308, 3 if font is F_NEWS2 else (4 if font is F_MED else 5))
            if fits:
                break
        lh = {F_NEWS2: 23, F_MED: 17}.get(font, 12)
        for i, lbl in enumerate(self.lines):
            if lbl.font is not font:
                lbl.font = font
            lbl.anchored_position = (6, 102 + i * lh)
            _set(lbl, rows[i] if i < len(rows) else "", colour)

    def draw(self):
        self.dirty = False
        if self.busy is not None:
            q, t0, n, last = self.busy
            _set(self.sub, "RESEARCHING")
            _set(self.sym, _fit(F_NEWS, _screen_text(q).upper(), 308))
            self.pill.hidden = True
            _set(self.verdict, "")
            _set(self.prices, ("%d web search%s so far" % (n, "" if n == 1 else "es")) if n else "Claude is on it")
            _set(self.upside, "")
            _set(self.meta, "%d s" % (time.monotonic() - t0))
            _set(self.page_lbl, "")
            self._body(("Looking up: " + _screen_text(last)) if last else "Asking Claude...", 0xF0B49A)
            return
        _set(self.sub, self.when.upper())
        if not self.items:
            _set(self.sym, "No verdicts yet")
            self.pill.hidden = True
            for lbl in (self.verdict, self.prices, self.upside, self.meta, self.page_lbl):
                _set(lbl, "")
            self._body(self.empty_text(), 0x8A9099)
            return
        row = self.items[self.page % len(self.items)]
        sym, v, price_, target, up, conf, why = row[:7]
        fill, fg = self.COLS.get(v, self.COLS["NODATA"])
        _set(self.sym, _fit(F_NEWS, sym, 186))
        self.pill.hidden = False
        self.pill.fill = fill
        _set(self.verdict, "NO DATA" if v == "NODATA" else v)
        _set(self.prices, ("%s%s  >  %s%s" % (self.rs, price_, self.rs, target)) if price_ and target else "")
        neg = up.startswith("-")
        _set(self.upside, (up if up[:1] in "+-" else "+" + up) + "%" if up else "", RED if neg else GREEN)
        _set(self.meta, self.meta_text(row))
        _set(self.page_lbl, "%d/%d" % (self.page % len(self.items) + 1, len(self.items)) if len(self.items) > 1 else "")
        self._body(why, fg if v == "NODATA" else WHITE)


adv_screen = AdvisorScreen()
EXTRA["advisor"] = adv_screen
adv_report = ""              # the last full research report (RAM only: lost on a restart)
ai_job = None                # waiting request: {"kind": "ask"/"adv", "q": text}
ai_err = {"ask": "", "adv": ""}
ai_busy = ""                 # kind of the request running now (for the web pages)


def ai_run():
    """Run the waiting Claude request (called from the main loop; blocks for its length)."""
    global ai_job, ai_busy, adv_report, force_show
    job, ai_job = ai_job, None
    kind, q = job["kind"], job["q"]
    ai_busy, ai_err[kind] = kind, ""
    free_sockets()               # the secure connection needs the memory other connections hold
    gc.collect()
    t0 = time.monotonic()
    old = (ask_screen.q, ask_screen.a, ask_screen.when)
    try:
        if kind == "ask":
            ask_screen.set(q, "Thinking...", keep=False)
            display.root_group = ask_screen.grp
            ask_screen.draw()
            a = ask_claude(q)
            ask_screen.set(q, a)
            added = _screen_on("ask", "weather")
        else:
            adv_screen.start(q)
            display.root_group = adv_screen.grp
            question, n = adv_question(q, adv_screen.progress)
            news = job.get("news")
            txt, stop, use = claude_stream(ADV_RULES % (ADV_NEWS if news else ADV_NO_NEWS), question, "low",
                                           min(n, 5) if news else 0, 4000, adv_screen.progress)
            ai_last_cost["adv"] = use
            rows, adv_report = adv_parse(txt)
            if stop in ("max_tokens", "pause_turn"):
                adv_report += "\n\n[The answer was cut short (%s) - try fewer stocks at a time.]" % stop
            if not rows:
                raise RuntimeError("Claude's answer had no verdict lines (%s) - see the report" % stop)
            adv_screen.set(q, rows)
            added = _screen_on("advisor", "ask")
        if added:
            try:
                save_cfg()
            except Exception:  # noqa: BLE001
                pass
        force_show = "ask" if kind == "ask" else "advisor"
        log_err("%s done in %d s" % (kind, time.monotonic() - t0))
    except Exception as e:  # noqa: BLE001
        log_err("%s failed after %d s: %r" % (kind, time.monotonic() - t0, e))
        msg = str(e) or repr(e)
        if "X509" in msg or "-12288" in msg:
            msg += (" - upload anthropic_roots.pem next to code.py and restart the board" if not claude_roots
                    else " - %s doesn't cover Anthropic's certificate any more" % claude_roots)
        ai_err[kind] = msg[:300]
        if kind == "ask":
            ask_screen.q, ask_screen.a, ask_screen.when = old
            ask_screen.dirty = True
        else:
            adv_screen.failed()
        force_show = "ask" if kind == "ask" else "advisor"
    finally:
        ai_busy = ""
        free_sockets()


# ---- Teji Mandi calls: the Apps Script sends today's new calls (stocks it hasn't sent before today);
# the board fetches Yahoo prices and has Claude judge each one (5 a request, 1 web search per stock), then
# shows the day's verdicts on the TEJI CALLS screen. A new day starts a fresh list.
TEJI_RULES = """You review stock calls from Teji Mandi, a research-based advisory service, for an individual investor in India. Each call comes with a holding period and the upside the service claims. For each call decide RECOMMEND (worth acting on) or REJECT.

The message includes fresh market data from Yahoo Finance for each stock: current price, 52-week range and monthly closes. Treat those numbers as current and correct. Use web search once per stock to check the latest quarterly results and any news from the last few weeks, ideally including why the stock is being recommended now. If a stock has no market data, the verdict is NODATA.

The target is the claimed upside applied to the current price; the time frame is the holding period. Judge each call on its own terms:
- Long term (12 months): business quality, earnings growth and whether the valuation is justified by that growth.
- Mid term (1 to 3 months): a near-term catalyst (results, orders, sector tailwind) and the price trend.
- Short term (1 to 14 days): a trading call. Judge the trend, momentum and whether the move fits the stock's usual swings (use the monthly closes as a guide to how much it moves). Don't judge it on long-term valuation, and don't call a few percent in two weeks unrealistic for a liquid stock.

A price near or above its 52-week high is not a reason to reject on its own: many good calls buy strength or a breakout. Count it against the call only when the run looks exhausted or isn't backed by earnings.

These calls were already screened by an analyst team, so start neutral rather than sceptical. RECOMMEND when the case holds up and the reward is at least comparable to the risk over the holding period. REJECT only for a concrete problem: weakening results, a governance or debt worry, a valuation far ahead of growth for a long-term call, a broken trend for a short-term call, or news that undercuts the thesis. When the evidence is mixed, pick the side it leans to and give Low confidence. Expect a mix of verdicts across a list; don't default to either one.

Keep it short: for each stock, two or three plain sentences with the verdict, the main reason and the main risk. No tables, no headings.

Then, as the very last lines of your reply, one line per stock in exactly this format, ASCII only, numbers without commas or currency signs:
VERDICT|<symbol>|<RECOMMEND or REJECT or NODATA>|<current price>|<target>|<upside percent as a signed integer>|<High or Medium or Low>|<the main reason in at most 70 characters>
Example: VERDICT|TATAMOTORS|RECOMMEND|712|850|+19|Medium|JLR margins recovering, EV volumes up, valuation below peers"""
TEJI_TERMS = {"L": ("Long term", "12-month holding"), "M": ("Mid term", "1 to 3 month holding"),
              "S": ("Short term", "1 to 14 day holding")}
TEJI_BATCH = 5
teji_queue = []              # calls waiting for Claude: dicts sym, name, t (terms L/M/S), up (claimed upside %), at
teji_ai_err = ""
teji_retry_at = 0.0
teji_report = ""             # Claude's notes on the last batch (RAM only)


def _today():
    t = time.localtime()
    return "%d-%02d-%02d" % (t.tm_year, t.tm_mon, t.tm_mday)


def teji_parse_calls(txt):
    """'TI~Tilaknagar Inds.~L~+39.49~09:22;CDSL~C D S L~MS~+16.37~11:21' -> list of dicts."""
    out = []
    for part in txt.split(";"):
        f = part.split("~")
        sym = "".join(ch for ch in f[0].strip().upper() if ch.isalpha() or ch.isdigit() or ch in "&-")[:20]
        if sym and len(f) >= 4 and sym not in [c["sym"] for c in out]:
            out.append({"sym": sym, "name": _screen_text(f[1].strip())[:30],
                        "t": "".join(ch for ch in f[2] if ch in "LMS")[:3], "up": f[3].strip()[:8],
                        "at": f[4].strip()[:8] if len(f) > 4 else ""})
    return out[:20]


def teji_nvm_free():
    """False while an old, long to-do list still runs into the Teji slot."""
    nv = microcontroller.nvm
    n = nv[TODO_NVM] | (nv[TODO_NVM + 1] << 8)
    return not 2 <= n <= len(nv) - TODO_NVM - 2 or TODO_NVM + 2 + n <= TEJI_NVM


class TejiScreen(AdvisorScreen):
    TITLE = "TEJI CALLS"
    ROW = 8                          # the advisor's 7 fields + holding terms (L/M/S)
    PAGE_SECS = 6
    MAX = 12
    V = {"R": "RECOMMEND", "J": "REJECT", "N": "NODATA"}

    def __init__(self):
        self.day = ""
        AdvisorScreen.__init__(self)

    def load(self):
        if not teji_nvm_free():
            return None
        nv = microcontroller.nvm
        n = nv[TEJI_NVM] | (nv[TEJI_NVM + 1] << 8)
        if not 2 <= n <= TL_NVM - TEJI_NVM - 2:
            return None
        d = json.loads(bytes(nv[TEJI_NVM + 2:TEJI_NVM + 2 + n]).decode())
        self.day = str(d.get("d", ""))
        rows = []
        for r in d.get("v") or []:            # rows are kept as "SYM|R|price|target|up|conf|terms|reason"
            f = str(r).split("|", 7)
            if len(f) == 8:
                rows.append([f[0], self.V.get(f[1], "NODATA"), f[2], f[3], f[4], f[5], f[7], f[6]])
        return {"v": rows, "t": d.get("t", ""), "q": ""}

    def save(self):
        if not teji_nvm_free():
            return
        room = TL_NVM - TEJI_NVM - 2
        keep, cut = list(self.items), 80

        def pack():
            return json.dumps({"d": self.day, "t": self.when, "v": ["|".join((
                x[0], x[1][:1] if x[1] != "REJECT" else "J", x[2], x[3], x[4], x[5], x[7],
                x[6][:cut].replace("|", "/"))) for x in keep]}).encode()
        b = pack()
        while len(b) > room and cut > 20:       # shorten the reasons, then drop the oldest calls
            cut -= 10
            b = pack()
        while len(b) > room and keep:
            keep.pop()
            b = pack()
        nv = microcontroller.nvm
        nv[TEJI_NVM:TEJI_NVM + 2 + len(b)] = bytes([len(b) & 255, len(b) >> 8]) + b

    def add(self, rows):
        today = _today()
        if self.day != today:
            self.items, self.day = [], today
        new = [r[0] for r in rows]
        self.items = (rows + [x for x in self.items if x[0] not in new])[:self.MAX]
        self.busy = None
        self.page, self.page_at = 0, time.monotonic()
        t = time.localtime()
        self.when = "%d %s %02d:%02d" % (t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_hour, t.tm_min)
        self.dirty = True
        self.save()

    def empty_text(self):
        return ("Today's Teji Mandi calls show up here once Claude has checked them" if CLAUDE_KEY
                else "Add ANTHROPIC_API_KEY to settings.toml to have Teji calls checked")

    def meta_text(self, row):
        terms = " + ".join(TEJI_TERMS[t][0].split()[0] for t in row[7] if t in TEJI_TERMS)
        bits = [b for b in ((terms + " term") if terms else "", ("%s confidence" % row[5]) if row[5] else "") if b]
        return "  -  ".join(bits)


teji_screen = TejiScreen()
EXTRA["teji"] = teji_screen


# ---- Teji Mandi portfolio rebalance: a critical alert. When a mail with "Teji Mandi" and "Rebalance" in
# its subject arrives, the Apps Script adds "rebal|<subject>" to the feed. The board then sounds an alarm
# (also at night and when you're away), strobes the LED ring red and white, wakes the screen and shows a
# flashing red REBALANCE screen, and pushes an urgent ntfy notification to your phone (whenever an ntfy
# topic is set). The alarm repeats every 2 minutes, 5 times in all, and the red screen stays until you
# press a board button or tap the touch pad, or press "Stop the alarm" on http://<board>:8080/teji.
# CFG: BUZZ_REBAL / LED_REBAL (on unless "off").
REBAL_RINGS = 5
REBAL_GAP = 120
REBAL_HOLD = 6 * 3600       # the red screen gives up after 6 hours without a press


def rebal_name(s):
    """'Teji Mandi Flagship Portfolio Rebalance Available - Execute Now' -> 'Flagship Portfolio'."""
    low = s.lower()
    a, b = low.find("teji mandi"), low.find("rebalanc")
    n = s[a + 10:b].strip(" -:|,") if 0 <= a < b else ""
    return n or "Portfolio"


class RebalScreen(Screen):
    def __init__(self):
        global root
        Screen.__init__(self)
        root = self.grp
        self.bg = displayio.Palette(1)
        self.bg[0] = tband(0xB00020)
        root.append(vectorio.Rectangle(pixel_shader=self.bg, width=320, height=170, x=0, y=0))
        text(F_TITLE, "TEJI MANDI", 8, 4, WHITE)
        self.clock = text(F_TITLE, "--:--", 314, 4, WHITE, right=True)
        self.name = text(F_MED, "", 160, 42, 0xFFE0E0, center=True)
        text(F_NEWS, "REBALANCE", 160, 72, 0xFF4040 if THEME in ("terminal", "neon") else WHITE, center=True)
        text(F_MED, "Execute now", 160, 102, 0xFFF176, center=True)
        self.foot = text(F_SMALL, "", 160, 130, WHITE, center=True)
        self.foot2 = text(F_SMALL, "Press a button or tap the pad to stop", 160, 148, 0xFFD0D0, center=True)
        self.alert = None            # while active: s, hhmm, at, rings, next, push, tries, push_at, test
        self.last = None             # the last alert: (time, subject, how it ended, phone push)

    @property
    def dwell(self):                 # stays on screen while the alert is active
        return 10 ** 9 if self.alert is not None else None

    def skip(self):
        return self.alert is None

    def start(self, subject, test=False):
        now = time.monotonic()
        self.alert = {"s": subject or "Teji Mandi portfolio rebalance", "hhmm": _hhmm(), "at": now,
                      "rings": 0, "next": now, "push": "", "tries": 0, "push_at": now, "test": test}
        self.name.text = _screen_text(rebal_name(subject or ""))[:30]
        self.foot.text = "%sMail at %s" % ("TEST  -  " if test else "", self.alert["hhmm"])

    def stop(self, how):
        global force_show, led_fx
        a = self.alert
        if a is None:
            return
        self.alert = None
        self.last = (a["hhmm"], a["s"], how, a["push"] or "not sent")
        log_err("Teji rebalance alert ended: %s" % how)
        if led_fx is not None and led_fx[0] == "teji_rebal":
            led_fx = None
        if showing == "rebal":
            force_show = ORDER[screen % len(ORDER)]

    def ring(self):
        global force_show, led_fx
        a = self.alert
        pres_wake(time.monotonic())
        force_show = "rebal"
        if (cfg("LED_REBAL") or "on") != "off":
            led_fx = ("teji_rebal", time.monotonic())    # also at night: this one matters
        if buzz_on("BUZZER") and buzz_on("BUZZ_REBAL"):
            beep("rebal", force=True)                     # also at night and when you're away
        self.foot.text = "%sMail at %s  -  alarm %d of %d" % (
            "TEST  -  " if a["test"] else "", a["hhmm"], a["rings"], REBAL_RINGS)

    def push(self):
        a = self.alert
        a["tries"] += 1
        a["push_at"] = time.monotonic() + 60
        try:
            ntfy_send(("TEST: " if a["test"] else "") + "Teji Mandi: REBALANCE - execute now",
                      "%s (mail at %s)" % (a["s"], a["hhmm"]), "rotating_light", "urgent")
            a["push"] = "sent at %s" % _hhmm()
        except Exception as e:  # noqa: BLE001 - tried again in a minute
            a["push"] = "failed: %s" % repr(e)[:60]
            log_err("rebalance ntfy failed: %r" % (e,))
            free_sockets()

    def tick(self, now):
        a = self.alert
        if a is None:
            return
        if now - a["at"] > REBAL_HOLD:
            self.stop("nobody pressed anything for 6 hours")
            return
        self.bg[0] = tband(0xB00020) if int(now * 2) % 2 == 0 else tf(0x4A000D)     # flashing red
        if a["rings"] < REBAL_RINGS and now >= a["next"]:
            a["rings"] += 1
            a["next"] = now + REBAL_GAP
            self.ring()
        if (cfg("NTFY_TOPIC") or "").strip() and not a["push"].startswith("sent") and a["tries"] < 6 \
                and now >= a["push_at"] and net_state == "ok":
            self.push()

    def status(self):
        """One line for the /teji page."""
        a = self.alert
        if a is not None:
            return "ACTIVE since %s (%s): alarm %d of %d; phone: %s" % (
                a["hhmm"], a["s"], a["rings"], REBAL_RINGS,
                a["push"] or ("waiting" if (cfg("NTFY_TOPIC") or "").strip() else "no ntfy topic set"))
        if self.last:
            return "%s (%s): stopped by %s; phone: %s" % self.last
        return ""


rebal_screen = RebalScreen()
EXTRA["rebal"] = rebal_screen


def teji_take_calls(new):
    """Calls from new feed entries -> the queue, skipping stocks already checked today or waiting."""
    if not CLAUDE_KEY:
        return
    have = [x[0] for x in teji_screen.items] if teji_screen.day == _today() else []
    have += [c["sym"] for c in teji_queue]
    for i in new:
        for c in i.get("calls") or []:
            if c["sym"] not in have and len(teji_queue) < 24:
                have.append(c["sym"])
                teji_queue.append(c)


def teji_question(batch, progress=None):
    """Today's calls plus Yahoo data for each, as the message for Claude."""
    calls, data = [], []
    for i, c in enumerate(batch):
        if progress:
            progress(0, "prices for %s (%d of %d)" % (c["sym"], i + 1, len(batch)))
        dog()
        try:
            data.append(yahoo_snapshot(c["sym"]))
        except Exception as e:  # noqa: BLE001
            if _net_error(e):
                raise
            data.append("%s: no market data (%s)" % (c["sym"], repr(e)[:40]))
        terms = " and ".join("%s (%s)" % TEJI_TERMS[t] for t in c["t"] if t in TEJI_TERMS) or "holding period not given"
        up = c["up"].lstrip("+")
        calls.append("%s (%s): %s call made today%s; claims %s%% %s from the call price" % (
            c["sym"], c["name"] or c["sym"], terms, (" at " + c["at"]) if c["at"] else "",
            up.lstrip("-"), "downside" if up.startswith("-") else "upside"))
    t = time.localtime()
    return ("Today's calls from Teji Mandi (if a stock has two holding periods, judge it on the longer one):\n" +
            "\n".join("- " + x for x in calls) +
            "\n\nMarket data from Yahoo Finance, fetched %d %s %d %02d:%02d:\n" % (
                t.tm_mday, MONTHS[t.tm_mon - 1], t.tm_year, t.tm_hour, t.tm_min) +
            "\n".join("- " + x for x in data))


def teji_run():
    """Have Claude check the next few waiting calls (called from the main loop; blocks while it runs)."""
    global ai_busy, force_show, teji_ai_err, teji_retry_at, teji_report
    batch = teji_queue[:TEJI_BATCH]
    ai_busy = "teji"
    free_sockets()
    gc.collect()
    t0 = time.monotonic()
    try:
        teji_screen.start(", ".join(c["sym"] for c in batch))
        display.root_group = teji_screen.grp
        question = teji_question(batch, teji_screen.progress)
        txt, stop, use = claude_stream(TEJI_RULES, question, "low", len(batch), 8000,
                                       teji_screen.progress)
        ai_last_cost["teji"] = use
        rows, teji_report = adv_parse(txt)
        if not rows:
            raise RuntimeError("Claude's answer had no verdict lines (%s)" % stop)
        terms = {c["sym"]: c["t"] for c in batch}
        rows = [r + [terms.get(r[0].upper(), "")] for r in rows]
        del teji_queue[:len(batch)]
        teji_screen.add(rows)
        if _screen_on("teji", "advisor"):
            try:
                save_cfg()
            except Exception:  # noqa: BLE001
                pass
        teji_ai_err = ""
        force_show = "teji"
        log_err("teji calls checked in %d s: %s" % (time.monotonic() - t0, ", ".join(r[0] for r in rows)))
    except Exception as e:  # noqa: BLE001
        log_err("teji calls failed after %d s: %r" % (time.monotonic() - t0, e))
        msg = str(e) or repr(e)
        if "X509" in msg or "-12288" in msg:
            msg += " - upload anthropic_roots.pem next to code.py and restart the board"
        teji_ai_err = "%s: %s" % (_hhmm(), msg[:250])
        teji_screen.failed()
        for c in batch:                         # try again in 10 minutes; give up on a call after 3 tries
            c["n"] = c.get("n", 0) + 1
        teji_queue[:] = [c for c in teji_queue if c.get("n", 0) < 3]
        teji_retry_at = time.monotonic() + 600
    finally:
        ai_busy = ""
        free_sockets()


# ------------------------------------------------------------- night screensavers
# NIGHT_SCREEN = "clock" (default), one of SAVERS below, or "cycle" (a different one every 20 minutes).
# They can also go in SCREEN_ORDER for the daytime rotation, and be played on demand:
# from http://<board>:8080/anim, or with the BOOT button (see play_next).
PLAY_SECONDS = 300
play_name = None                # animation being played on demand
play_until = 0.0


def play(name, secs=PLAY_SECONDS):
    """Show an animation now, for `secs` seconds (0 = until stopped)."""
    global play_name, play_until
    play_name = name
    play_until = time.monotonic() + (secs if secs > 0 else 10 * 365 * 86400)


def play_next(cur=None):
    """Start the animation after `cur` (a random one if `cur` isn't an animation)."""
    left = play_until - time.monotonic() if play_name else 0
    i = SAVERS.index(cur) + 1 if cur in SAVERS else random.randint(0, len(SAVERS) - 1)
    play(SAVERS[i % len(SAVERS)], max(left, PLAY_SECONDS))


class Saver(Screen):
    PLAIN = True

    def __init__(self, clock_xy, colour):
        global root
        Screen.__init__(self)
        root = self.grp
        self.build()
        root = self.grp
        self.clock = text(F_TITLE, "--:--", clock_xy[0], clock_xy[1], colour, right=True)
        self.last = 0.0

    def build(self):
        pass

    def boot(self, now):                         # BOOT on an animation: the next one
        for name, scr in EXTRA.items():
            if scr is self:
                play_next(name)

    def frame(self, now):
        if now - self.last >= 0.05:              # ~20 frames a second at most
            self.last = now
            self.step()

    def step(self):
        pass


class MatrixRain(Saver):
    COLS, ROWS = 53, 14
    CHARS = "0123456789ABCDEFHKLMNPRTUVXZ$+-*=<>:#"

    def build(self):
        # glyph sheet: every character mirrored, 6x12 each, tile 0 blank
        sheet = displayio.Bitmap(6 * (len(self.CHARS) + 1), 12, 2)
        strip = render_strip(terminalio.FONT, self.CHARS, 12, 10)
        for i in range(len(self.CHARS)):
            for xx in range(6):
                for yy in range(12):
                    if strip[i * 6 + xx, yy]:
                        sheet[(i + 1) * 6 + (5 - xx), yy] = 1
        self.layers = []
        for colour in (0x0B4A1C, 0x1FBF4A, 0xC8FFD0):          # tail, body, head
            p = displayio.Palette(2)
            p[0], p[1] = 0, colour
            p.make_transparent(0)
            tg = displayio.TileGrid(sheet, pixel_shader=p, width=self.COLS, height=self.ROWS,
                                    tile_width=6, tile_height=12, default_tile=0, x=1, y=1)
            self.grp.append(tg)
            self.layers.append(tg)
        n = len(self.CHARS)
        self.rnd = lambda: random.randint(1, n)
        self.drops = [[-1.0, 0.0, 0, random.randint(0, 60)] for _ in range(self.COLS)]

    def _set(self, layer, c, r, v):
        if 0 <= r < self.ROWS:
            self.layers[layer][c, r] = v

    def step(self):
        tail, body, head = 0, 1, 2
        for c, d in enumerate(self.drops):
            pos, speed, ln, wait = d
            if speed == 0:
                if wait > 0:
                    d[3] = wait - 1
                    continue
                d[0], d[1], d[2] = -1.0, 0.3 + random.random() * 0.6, random.randint(4, 11)
                continue
            old = int(pos)
            pos += speed
            d[0] = pos
            for r in range(old + 1, int(pos) + 1):
                self._set(head, c, r, self.rnd())
                self._set(head, c, r - 1, 0)
                self._set(body, c, r - 1, self.rnd())
                self._set(body, c, r - 1 - ln, 0)
                self._set(tail, c, r - 1 - ln, self.rnd())
                self._set(tail, c, r - 4 - ln, 0)
                if r - 4 - ln >= self.ROWS:
                    d[1], d[3] = 0.0, random.randint(0, 40)
        for _ in range(4):                                     # a few glyphs flicker
            c, r = random.randint(0, self.COLS - 1), random.randint(0, self.ROWS - 1)
            if self.layers[body][c, r]:
                self.layers[body][c, r] = self.rnd()


class Fire(Saver):
    W, H = 64, 34

    def build(self):
        n = 37
        self.bmp = displayio.Bitmap(self.W, self.H, n)
        p = displayio.Palette(n)
        for i, c in enumerate(ramp((0x000000, 0x1F0707, 0x8F2707, 0xDF4F07, 0xCF7F0F,
                                    0xBFA727, 0xEFEFC7, 0xFFFFFF), n)):
            p[i] = c
        self.grp.append(displayio.Group(scale=5))
        self.grp[0].append(displayio.TileGrid(self.bmp, pixel_shader=p))
        self.buf = bytearray(self.W * self.H)
        for x in range(self.W):
            self.buf[(self.H - 1) * self.W + x] = n - 1
        self.rnd = bytes(random.randint(0, 3) for _ in range(997))
        self.ri = 0
        self.n = n

    def step(self):
        W, buf, rnd = self.W, self.buf, self.rnd
        ri = self.ri
        bottom = (self.H - 1) * W
        for x in range(W):                                     # the fuel line flickers a little
            if rnd[(ri + x) % 997] == 0:
                buf[bottom + x] = self.n - 1 - rnd[(ri + 3 * x) % 997] * 3
        for src in range(W, W * self.H):
            p = buf[src]
            if p == 0:
                buf[src - W] = 0
            else:
                r = rnd[ri]
                ri += 1
                if ri >= 997:
                    ri = 0
                dst = src - r + 1 - W
                if dst >= 0:
                    buf[dst] = p - r if p > r else 0    # cools as it rises: ~2/3 of the screen
        self.ri = ri
        bitmaptools.arrayblit(self.bmp, buf)


class Stars(Saver):
    N = 70

    def build(self):
        self.bmp = displayio.Bitmap(320, 170, 4)
        p = displayio.Palette(4)
        p[0], p[1], p[2], p[3] = 0x000000, 0x3A3F55, 0x9AA3C7, 0xFFFFFF
        self.grp.append(displayio.TileGrid(self.bmp, pixel_shader=p))
        self.stars = [self.new(True) for _ in range(self.N)]

    def new(self, anywhere=False):
        return [random.uniform(-1, 1), random.uniform(-1, 1),
                random.uniform(0.15, 1.0) if anywhere else 1.0, -1, -1, 0]

    def step(self):
        b = self.bmp
        for i, s in enumerate(self.stars):
            x, y, z, px, py, size = s
            if px >= 0:                                        # erase where it was
                b[px, py] = 0
                if size and px + 1 < 320 and py + 1 < 170:
                    b[px + 1, py] = b[px, py + 1] = b[px + 1, py + 1] = 0
            z -= 0.008
            if z > 0.02:
                sx, sy = int(160 + x / z * 130), int(85 + y / z * 70)
            if z <= 0.02 or not (0 <= sx < 319 and 0 <= sy < 169):
                self.stars[i] = self.new()
                continue
            c = 3 if z < 0.35 else 2 if z < 0.7 else 1
            big = 1 if z < 0.25 else 0
            b[sx, sy] = c
            if big:
                b[sx + 1, sy] = b[sx, sy + 1] = b[sx + 1, sy + 1] = c
            s[2], s[3], s[4], s[5] = z, sx, sy, big


def hue(h, v=1.0):
    """A fully saturated colour: h 0..1 around the colour wheel, v = brightness."""
    h = (h % 1.0) * 6
    i = int(h)
    f = h - i
    m, t, q = int(255 * v), int(255 * v * f), int(255 * v * (1 - f))
    r, g, b = ((m, t, 0), (q, m, 0), (0, m, t), (0, q, m), (t, 0, m), (m, 0, q))[i % 6]
    return (r << 16) | (g << 8) | b


class Plasma(Saver):
    """Slow aurora: a fixed wave pattern whose colours drift (only the palette changes)."""
    W, H, N = 64, 34, 48

    def build(self):
        W, H, N = self.W, self.H, self.N
        self.bmp = displayio.Bitmap(W, H, N)
        self.pal = displayio.Palette(N)
        self.cols = ramp((0x020818, 0x0A3A6A, 0x12B5A0, 0x7CF29C, 0x1C6FB8, 0x5A2FA0,
                          0xC04A9A, 0x1A1040, 0x020818), N)
        sin = math.sin
        for y in range(H):
            for x in range(W):
                v = (sin(x * 0.19) + sin(y * 0.23 + 1.0) + sin((x + y) * 0.11) +
                     sin(math.sqrt((x - 32) * (x - 32) + (y - 17) * (y - 17)) * 0.21))
                self.bmp[x, y] = int((v + 4.0) / 8.0 * N * 2) % N
        self.grp.append(displayio.Group(scale=5))
        self.grp[0].append(displayio.TileGrid(self.bmp, pixel_shader=self.pal))
        self.off = self.n = 0
        self.paint()

    def paint(self):
        pal, cols, N, off = self.pal, self.cols, self.N, self.off
        for i in range(N):
            pal[i] = cols[(i + off) % N]

    def step(self):
        self.n += 1
        if self.n % 3 == 0:
            self.off = (self.off + 1) % self.N
            self.paint()


class Fireworks(Saver):
    """Rockets climb and burst into falling sparks."""

    def build(self):
        self.bmp = displayio.Bitmap(320, 170, 8)
        p = displayio.Palette(8)
        for i, c in enumerate((0x000000, 0xFF4040, 0xFFB020, 0xFFF060, 0x50E070, 0x40C8FF, 0xC070FF, 0xFFFFFF)):
            p[i] = c
        self.grp.append(displayio.TileGrid(self.bmp, pixel_shader=p))
        self.parts = []                 # [x, y, vx, vy, life, colour]
        self.rockets = []               # [x, y, vy, burst height, colour]
        self.trail = [[] for _ in range(4)]
        self.ti = 0
        self.wait = 5

    def step(self):
        b = self.bmp
        self.ti = (self.ti + 1) % 4
        lit = self.trail[self.ti]       # what was drawn 4 frames ago: put it out
        fill = bitmaptools.fill_region
        for x, y in lit:
            fill(b, x, y, x + 2, y + 2, 0)
        lit.clear()
        if self.wait > 0:
            self.wait -= 1
        elif len(self.rockets) < 2 and len(self.parts) < 80:
            self.rockets.append([float(random.randint(40, 280)), 168.0, -random.uniform(3.0, 4.2),
                                 random.randint(25, 85), random.randint(1, 6)])
            self.wait = random.randint(6, 28)
        for r in self.rockets[:]:
            r[1] += r[2]
            if r[1] <= r[3]:
                for _ in range(random.randint(22, 32)):
                    a, sp = random.uniform(0, 6.283), random.uniform(0.5, 2.6)
                    self.parts.append([r[0], r[1], math.cos(a) * sp, math.sin(a) * sp * 0.85,
                                       random.randint(16, 32), r[4] if random.random() < 0.85 else 7])
                self.rockets.remove(r)
            else:
                x, y = int(r[0]), int(r[1])
                fill(b, x, y, x + 2, y + 2, 7)
                lit.append((x, y))
        keep = []
        for p in self.parts:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.06                # gravity
            p[2] *= 0.97
            p[4] -= 1
            x, y = int(p[0]), int(p[1])
            if p[4] > 0 and 0 <= x < 319 and 0 <= y < 169:
                if p[4] > 6 or p[4] & 1:   # the last sparks twinkle
                    fill(b, x, y, x + 2, y + 2, p[5])
                    lit.append((x, y))
                keep.append(p)
        self.parts = keep


class Mystify(Saver):
    """Two bouncing four-cornered shapes leaving trails, colours drifting."""
    TRAIL = 7

    def build(self):
        self.bmp = displayio.Bitmap(320, 170, 4)
        self.pal = displayio.Palette(4)
        self.pal[0] = 0
        self.grp.append(displayio.TileGrid(self.bmp, pixel_shader=self.pal))
        self.shapes = []
        for c in (1, 2):
            pts = [[float(random.randint(10, 309)), float(random.randint(10, 159)),
                    random.choice((-1, 1)) * random.uniform(1.5, 3.8),
                    random.choice((-1, 1)) * random.uniform(1.2, 3.2)] for _ in range(4)]
            self.shapes.append((c, pts, []))
        self.h = random.random()

    def poly(self, pts, v):
        b = self.bmp
        for i in range(4):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % 4]
            bitmaptools.draw_line(b, x0, y0, x1, y1, v)

    def step(self):
        for c, pts, hist in self.shapes:
            for p in pts:
                p[0] += p[2]
                if p[0] < 0:
                    p[0], p[2] = -p[0], -p[2]
                elif p[0] > 319:
                    p[0], p[2] = 638 - p[0], -p[2]
                p[1] += p[3]
                if p[1] < 0:
                    p[1], p[3] = -p[1], -p[3]
                elif p[1] > 169:
                    p[1], p[3] = 338 - p[1], -p[3]
            hist.append(tuple((int(p[0]), int(p[1])) for p in pts))
            if len(hist) > self.TRAIL:
                self.poly(hist.pop(0), 0)
            for old in hist[-3:]:       # redraw the newest few: erasing cuts gaps where lines cross
                self.poly(old, c)
        self.h += 0.002
        self.pal[1] = hue(self.h)
        self.pal[2] = hue(self.h + 0.45)


class Pipes(Saver):
    """Pipes grow across the screen, turn at random and start over when it fills up."""
    CELL, GW, GH, TOP = 16, 20, 10, 5
    DX, DY = (1, 0, -1, 0), (0, 1, 0, -1)

    def build(self):
        self.bmp = displayio.Bitmap(320, 170, 16)
        p = displayio.Palette(16)
        p[0] = 0
        for k, (dark, light) in enumerate(((0x0E6FA8, 0x7FD4FF), (0xA83A2A, 0xFF9C8A), (0x2E8A3A, 0x9CF0A4),
                                           (0xA8861A, 0xFFE27A), (0x7040A8, 0xD0A8FF))):
            p[1 + 2 * k], p[2 + 2 * k] = dark, light
        self.grp.append(displayio.TileGrid(self.bmp, pixel_shader=p))
        self.n = 0
        self.reset()

    def reset(self):
        self.bmp.fill(0)
        self.used = bytearray(self.GW * self.GH)
        self.count = self.pause = 0
        self.new_pipe()

    def centre(self, x, y):
        return x * self.CELL + 8, self.TOP + y * self.CELL + 8

    def joint(self):
        cx, cy = self.centre(self.x, self.y)
        bitmaptools.fill_region(self.bmp, cx - 5, cy - 5, cx + 5, cy + 5, 1 + 2 * self.c)
        bitmaptools.fill_region(self.bmp, cx - 2, cy - 2, cx + 2, cy + 2, 2 + 2 * self.c)

    def new_pipe(self):
        for _ in range(30):
            x, y = random.randint(0, self.GW - 1), random.randint(0, self.GH - 1)
            if not self.used[y * self.GW + x]:
                break
        else:
            self.pause = 30
            return
        self.x, self.y = x, y
        self.d, self.c, self.left = random.randint(0, 3), random.randint(0, 4), random.randint(14, 60)
        self.used[y * self.GW + x] = 1
        self.count += 1
        self.joint()

    def step(self):
        self.n += 1
        if self.n % 2:
            return
        if self.pause:                  # full: hold the picture a moment, then start again
            self.pause -= 1
            if not self.pause:
                self.reset()
            return
        opts = []
        for d in range(4):
            nx, ny = self.x + self.DX[d], self.y + self.DY[d]
            if d != (self.d + 2) % 4 and 0 <= nx < self.GW and 0 <= ny < self.GH and \
                    not self.used[ny * self.GW + nx]:
                opts.append(d)
        self.left -= 1
        if not opts or self.left <= 0:
            if self.count > self.GW * self.GH * 0.6:
                self.pause = 40
            else:
                self.new_pipe()
            return
        d = self.d if (self.d in opts and random.random() < 0.65) else random.choice(opts)
        if d != self.d:
            self.joint()
        x0, y0 = self.centre(self.x, self.y)
        self.x += self.DX[d]
        self.y += self.DY[d]
        self.d = d
        x1, y1 = self.centre(self.x, self.y)
        lo_x, hi_x, lo_y, hi_y = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        bitmaptools.fill_region(self.bmp, lo_x - 3, lo_y - 3, hi_x + 3, hi_y + 3, 1 + 2 * self.c)
        bitmaptools.fill_region(self.bmp, lo_x - 1, lo_y - 1, hi_x + 1, hi_y + 1, 2 + 2 * self.c)
        self.used[self.y * self.GW + self.x] = 1
        self.count += 1


class Life(Saver):
    """Conway's Game of Life on a 40x21 grid; reseeds when it settles down."""
    W, H = 40, 21

    def build(self):
        self.bmp = displayio.Bitmap(self.W, self.H, 4)
        p = displayio.Palette(4)
        p[0], p[1], p[2], p[3] = 0x000000, 0x23B85C, 0xC8FFD8, 0x0C3018    # empty, alive, newborn, just died
        self.grp.append(displayio.Group(scale=8))
        self.grp[0].append(displayio.TileGrid(self.bmp, pixel_shader=p, y=0))
        self.n = 0
        self.seed()

    def seed(self):
        self.g = [bytearray(1 if random.random() < 0.3 else 0 for _ in range(self.W)) for _ in range(self.H)]
        for y in range(self.H):
            row = self.g[y]
            for x in range(self.W):
                self.bmp[x, y] = 2 if row[x] else 0
        self.gen = self.same = 0
        self.pop = -1

    def step(self):
        self.n += 1
        if self.n % 6:                  # a generation about every third of a second
            return
        g, b, W, H = self.g, self.bmp, self.W, self.H
        new, pop = [], 0
        for y in range(H):
            up, mid, dn = g[y - 1], g[y], g[(y + 1) % H]
            row = bytearray(W)
            for x in range(W):
                xl = x - 1
                xr = x + 1 if x + 1 < W else 0
                n = up[xl] + up[x] + up[xr] + mid[xl] + mid[xr] + dn[xl] + dn[x] + dn[xr]
                if n == 3 or (n == 2 and mid[x]):
                    row[x] = 1
                    pop += 1
                    v = 1 if mid[x] else 2
                else:
                    v = 3 if mid[x] else 0
                if b[x, y] != v:
                    b[x, y] = v
            new.append(row)
        self.g = new
        self.gen += 1
        self.same = self.same + 1 if pop == self.pop else 0
        self.pop = pop
        if self.same > 25 or self.gen > 600 or pop < 8:
            self.seed()


class Bounce(Saver):
    """The time drifts around the screen and changes colour each time it hits an edge."""

    def build(self):
        self.lbl = text(F_TIME, "--:--", 40, 30, 0x40C8FF)
        self.lbl.scale = 2                          # twice the size: readable from across the room
        self.date = text(F_SMALL, "", 42, 80, 0x8A9099)
        self.w = px_width(F_TIME, "00:00") * 2 + 2
        self.h = F_TIME.get_bounding_box()[1] * 2
        self.x, self.y = float(random.randint(10, 100)), float(random.randint(10, 60))
        self.vx, self.vy = 1.1, 0.7
        self.day = -1

    def second(self, hhmm):
        if self.lbl.text != hhmm:
            self.lbl.text = hhmm
        t = time.localtime()
        if t.tm_mday != self.day:
            self.day = t.tm_mday
            self.date.text = "%s %d %s" % (("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")[t.tm_wday],
                                           t.tm_mday, MONTHS[t.tm_mon - 1].upper())

    def step(self):
        hit = False
        self.x += self.vx
        self.y += self.vy
        if self.x < 2 or self.x > 318 - self.w:
            self.vx = -self.vx
            self.x += 2 * self.vx
            hit = True
        if self.y < 2 or self.y > 168 - self.h - 14:
            self.vy = -self.vy
            self.y += 2 * self.vy
            hit = True
        if hit:
            self.lbl.color = hue(random.random())
        x, y = int(self.x), int(self.y)
        self.lbl.anchored_position = (x, y)
        self.date.anchored_position = (x + 2, y + self.h + 3)


EXTRA["matrix"] = MatrixRain((314, 150), 0x1A6A30)
EXTRA["fire"] = Fire((314, 4), 0x5A3A2A)
EXTRA["stars"] = Stars((314, 150), 0x4A5068)
EXTRA["plasma"] = Plasma((314, 150), 0xC8D8E8)
EXTRA["fireworks"] = Fireworks((314, 150), 0x4A5068)
EXTRA["mystify"] = Mystify((314, 150), 0x4A5068)
EXTRA["pipes"] = Pipes((314, 150), 0x8A9099)
EXTRA["life"] = Life((314, 150), 0x1A6A30)
EXTRA["bounce"] = Bounce((314, 150), 0x000000)
EXTRA["bounce"].clock.hidden = True          # the bouncing time is the clock
SAVERS = ("matrix", "fire", "stars", "plasma", "fireworks", "mystify", "pipes", "life", "bounce")
NIGHT_SCREEN = (cfg("NIGHT_SCREEN") or "clock").strip().lower()
EXTRA_LIST = list(EXTRA.values())


def night_name(t):
    """Which screen shows at night."""
    if NIGHT_SCREEN == "cycle":                 # a different one every 20 minutes
        return (SAVERS + ("clock",))[(t.tm_hour * 3 + t.tm_min // 20) % (len(SAVERS) + 1)]
    return NIGHT_SCREEN if NIGHT_SCREEN in EXTRA else "clock"



# ============================================================= state + helpers
# screens, in the order set by SCREEN_ORDER (comma separated names)
ALL_SCREENS = {"weather": weather_grp, "portfolio": port_grp, "markets": mkt_grp,
               "cricket": cric_grp, "news": news_grp, "clock": clock_grp}
for _n, _s in EXTRA.items():
    ALL_SCREENS[_n] = _s.grp
TICKERS = {"weather": weather_ticker, "portfolio": port_ticker, "markets": mkt_ticker,
           "cricket": cric_ticker}
DEFAULT_ORDER = "weather,ask,todo,portfolio,stocks,heatmap,markets,cricket,stat,news,trivia,net,pet"


# ============================================================= RETRO TERMINAL UI
# THEME = "terminal" gets its own screens, not a recolour: a text-mode terminal of 53 x 13 cells
# (6 x 12 px, the board's own pixel font) under an inverse-video status bar, with big blocky pixel
# numbers where they matter, ASCII bars, phosphor line graphs, a blinking cursor and typed-out text.
# Each screen reads the same data the other looks use (DATA below, or the original screen objects,
# which keep fetching and ticking in the background), and there's a new DESK screen with everything
# at a glance. The animations and the rebalance alert keep their own look.
T_FG, T_DIM, T_HI = 0x46FF78, 0x1C7A38, 0xC4FFD2           # phosphor green: text, dim, bright
T_AMB, T_RED, T_CYAN, T_INK = 0xFFB31A, 0xFF5A48, 0x5CF0DC, 0x000000
T_ROW0 = 14                         # y of the first text row under the status bar
T_COLS = 53


def _tfit(s, n):
    s = _screen_text(str(s)).replace("₹", "")
    return s if len(s) <= n else (s[:max(0, n - 1)] + "~")


def _twrap(s, width, lines):
    """Word-wrap to at most `lines` lines of `width` characters (the last one cut with ~)."""
    words, out, cur = _screen_text(str(s)).replace("₹", "Rs").split(), [], ""
    for w in words:
        if len(w) > width:
            w = w[:width]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            out.append(cur)
            cur = w
            if len(out) == lines:
                break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and len(" ".join(words)) > len(" ".join(out)):
        out[-1] = _tfit(out[-1] + "~~", width)
    return out


def _tbar(frac, n, on="#", off="."):
    k = int(max(0.0, min(1.0, frac)) * n + 0.5)
    return on * k + off * (n - k)


def _tsign(v):
    return T_HI if v > 0 else (T_RED if v < 0 else T_DIM)


def _tmoney(v, signed=False):
    return inr(v, signed).replace("₹", "")


class TermView(Screen):
    """A text-mode screen. render(now) draws it with put() / big(); the engine reuses labels between
    frames and only touches the ones whose text, colour or place changed."""

    FPS = 2                         # redraws per second while showing (typing screens ask for more)
    CMD = ""                        # the command shown on the first line

    def __init__(self, title, orig=None):
        Screen.__init__(self)       # (the skin background: dark green with scanlines)
        self.title, self.orig = title, orig
        self.pools, self.used = {}, {}
        self.layer = displayio.Group()
        self.bar_pal = displayio.Palette(1)
        self.bar_pal[0] = T_FG
        self.grp.append(vectorio.Rectangle(pixel_shader=self.bar_pal, width=320, height=12, x=0, y=0))
        self.grp.append(self.layer)
        self.t_title = _Label(terminalio.FONT, text=" %s " % title, color=T_INK, anchor_point=(0, 0),
                              anchored_position=(2, 0))
        self.t_clock = _Label(terminalio.FONT, text="--:--", color=T_INK, anchor_point=(1, 0),
                              anchored_position=(318, 0))
        self.t_info = _Label(terminalio.FONT, text="", color=T_INK, anchor_point=(1, 0),
                             anchored_position=(282, 0))
        for lab in (self.t_title, self.t_clock, self.t_info):
            self.grp.append(lab)
        self.next_draw = 0.0
        self.t_enter = 0.0

    # ---- drawing
    def _label(self, font, scale, anchor, text_):
        key = (id(font), scale)
        pool = self.pools.setdefault(key, [])
        i = self.used.get(key, 0)
        self.used[key] = i + 1
        if i < len(pool):
            lab = pool[i]
            if lab.hidden:
                lab.hidden = False
        else:
            lab = _Label(font, text=text_, color=T_FG, scale=scale, anchor_point=anchor)
            lab._t_col = T_FG
            pool.append(lab)
            self.layer.append(lab)
        if lab.anchor_point != anchor:
            lab.anchor_point = anchor
        return lab

    def at(self, x, y, text_, colour=T_FG, font=None, scale=1, right=False):
        """Text at pixel x, y (top-left, or top-right with right=True)."""
        if not text_:
            return
        lab = self._label(font or terminalio.FONT, scale, (1, 0) if right else (0, 0), text_)
        if lab.text != text_:
            lab.text = text_
        if lab._t_col != colour:
            lab.color = colour
            lab._t_col = colour
        if lab.anchored_position != (x, y):
            lab.anchored_position = (x, y)

    def put(self, col, row, text_, colour=T_FG, scale=1, right=False):
        """Text in the cell grid: col 0-52, row 1-13 (row 0 is the status bar)."""
        self.at(col * 6 + 1, T_ROW0 + (row - 1) * 12, text_, colour, None, scale, right)

    def big(self, x, y, text_, colour=T_FG, font=None, right=False, scale=1):
        self.at(x, y, text_, colour, font or F_MONEY, scale, right)

    def prompt(self, row, cmd="", now=0.0):
        """'desk:~$ cmd_' with a blinking block cursor."""
        self.put(0, row, "desk:~$", T_DIM)
        self.put(8, row, cmd + ("_" if int(now * 2) % 2 == 0 else " "), T_FG)

    def rule(self, row, label=""):
        s = ("-- %s " % label if label else "") + "-" * T_COLS
        self.put(0, row, s[:T_COLS], T_DIM)

    # ---- the screen protocol
    def enter(self, now):
        if self.orig is not None:
            self.orig.enter(now)
        self.t_enter = now
        self.next_draw = 0.0

    def tick(self, now):
        if self.orig is not None:
            self.orig.tick(now)

    def boot(self, now):
        if self.orig is not None:
            self.orig.boot(now)
            self.next_draw = 0.0

    def skip(self):
        return self.orig.skip() if self.orig is not None else False

    @property
    def dwell(self):
        return self.orig.dwell if self.orig is not None else None

    def second(self, hhmm):
        if self.orig is not None:
            self.orig.second(hhmm)
        if self.t_clock.text != hhmm:
            self.t_clock.text = hhmm

    def frame(self, now):
        if self.orig is not None:
            self.orig.frame(now)
        if now < self.next_draw:
            return
        self.next_draw = now + 1.0 / self.FPS
        bar = _cscale(T_AMB, 0.35) if night_now else T_FG          # no bright bar in a dark room
        if self.bar_pal[0] != bar:
            self.bar_pal[0] = bar
        self.used = {}
        try:
            self.render(now)
        except Exception as e:  # noqa: BLE001 - a bad value must not blank the screen
            self.put(0, 13, _tfit("render error: %r" % (e,), T_COLS), T_RED)
        for key, pool in self.pools.items():
            for lab in pool[self.used.get(key, 0):]:
                if not lab.hidden:
                    lab.hidden = True

    def info(self, s):
        if self.t_info.text != s:
            self.t_info.text = s

    def render(self, now):
        pass


class TSpark:
    """A phosphor line graph: a 2-colour bitmap redrawn from a list of values."""

    def __init__(self, grp, x, y, w, h, colour=T_FG):
        self.bmp = displayio.Bitmap(w, h, 3)
        p = displayio.Palette(3)
        p[0] = 0
        p.make_transparent(0)
        p[1], p[2] = colour, T_DIM
        grp.append(displayio.TileGrid(self.bmp, pixel_shader=p, x=x, y=y))
        self.w, self.h, self.last = w, h, None

    def plot(self, vals, lo=None, hi=None, base=None):
        key = (tuple(vals), lo, hi, base)
        if key == self.last:
            return
        self.last = key
        b = self.bmp
        b.fill(0)
        for x in range(0, self.w, 4):                 # dotted floor and ceiling
            b[x, 0] = 2
            b[x, self.h - 1] = 2
        pts = [v for v in vals if v is not None]
        if not pts:
            return
        lo = min(pts) if lo is None else lo
        hi = max(pts) if hi is None else hi
        span = (hi - lo) or 1
        n = len(vals)
        prev = None
        for i, v in enumerate(vals):
            if v is None:
                prev = None
                continue
            x = int(i * (self.w - 1) / max(1, n - 1))
            y = self.h - 2 - int((min(hi, max(lo, v)) - lo) / span * (self.h - 3))
            if prev is not None:
                bitmaptools.draw_line(b, prev[0], prev[1], x, y, 1)
            else:
                b[x, y] = 1
            prev = (x, y)


DATA = {}           # latest values for the terminal screens: wx, air, port, login, mkt, cb


class THome(TermView):
    """DESK: one line per thing on your desk, and today's at-desk strip."""

    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "status --all", T_FG)
        rows = []
        wx, air = DATA.get("wx"), DATA.get("air")
        if wx:
            cur = wx[0]
            a = air.get("us_aqi") if air else None
            rows.append(("WX", [("%.0fC %s" % (cur["temperature_2m"], WMO.get(cur["weather_code"], "")[:14]), T_FG),
                                (("  AQI %d" % a) if a is not None else "", _taqi(a)),
                                (("  room %.1fC" % room["t"]) if room and room.get("t") is not None else "", T_DIM)]))
        else:
            rows.append(("WX", [("waiting for the forecast...", T_DIM)]))
        p = DATA.get("port")
        if p:
            rows.append(("PNL", [(_tmoney(p[0], True), _tsign(p[0])), ("  %+.2f%%" % p[1], _tsign(p[1])),
                                 ("  total " + _tmoney(p[2], True), _tsign(p[2]))]))
        else:
            rows.append(("PNL", [("kite: log in at %s:%d" % (MY_IP, LOGIN_PORT), T_AMB)]))
        m = DATA.get("mkt") or {}
        segs = []
        for i in (1, 0, 3):
            v = m.get(i)
            if isinstance(v, tuple):
                segs.append(("%s %+.2f%%  " % (INDICES[i]["name"].replace(" 50", ""), v[2]), _tsign(v[2])))
        rows.append(("MKT", segs or [("no index data yet", T_DIM)]))
        rows.append(("CRIC", [_tcric_line()]))
        items = todo_screen.shown()
        opn = [t for t in items if not t[2]]
        late = sum(1 for t in opn if t[4] and (_days_until(t[4]) or 0) < 0)
        if opn:
            rows.append(("TODO", [("%d open" % len(opn), T_FG), (("  %d late" % late) if late else "", T_RED),
                                  ("  > " + _tfit(opn[0][1], 26), T_DIM)]))
        else:
            rows.append(("TODO", [("all done", T_DIM)]))
        if news_items:
            h = news_items[news_page % len(news_items)][0]
            rows.append(("NEWS", [(_tfit(h, 46), T_FG)]))
        st = {"ok": ("online", T_FG), "noinet": ("OFFLINE", T_RED), "nowifi": ("NO WI-FI", T_RED)}.get(net_state)
        ns = net_screen.samples[-1] if net_screen.samples else None
        rows.append(("NET", [st or ("?", T_DIM), (("  %d ms" % ns) if ns is not None else "", T_DIM),
                             ("  up " + _ago(time.monotonic()), T_DIM)]))
        for i, (key, segs) in enumerate(rows):
            r = 3 + i
            self.put(0, r, key, T_DIM)
            col = 6
            for s, c in segs:
                if s:
                    self.put(col, r, s, c)
                    col += len(s)
        # today at the desk: one cell per 30 minutes from 06:00 to midnight
        h = tl_history(1)
        if h:
            pres, known = h[-1][1], h[-1][2]
            cells = []
            for b in range(36):
                sl = range(72 + b * 6, 72 + b * 6 + 6)
                cells.append("#" if any(pres[s] for s in sl) else ("." if any(known[s] for s in sl) else " "))
            mins = sum(1 for s in range(288) if pres[s]) * 5
            self.put(0, 11, "DESK", T_DIM)
            self.put(6, 11, "%dh%02dm" % (mins // 60, mins % 60), T_FG)
            self.put(14, 11, "[%s]" % "".join(cells), T_FG)
            self.put(14, 12, "6    9    12    15    18    21   24"[:38], T_DIM)
        else:
            self.put(0, 11, "DESK", T_DIM)
            self.put(6, 11, "presence sensor: no data yet", T_DIM)
        self.prompt(13, "", now)


def _taqi(a):
    if a is None:
        return T_DIM
    return T_FG if a <= 50 else (T_AMB if a <= 150 else T_RED)


def _tcric_line():
    d = DATA.get("cb")
    if d and d.get("teams"):
        parts = []
        for tid, name, short in d["teams"]:
            mine = [x for x in d["inns"] if x[1] == tid]
            sc = mine[-1][2] if mine else "-"
            parts.append("%s %s" % (short, sc))
        live = (d.get("state") or "").lower() == "in progress"
        return (_tfit(" v ".join(parts) + ("  LIVE" if live else ""), 46), T_HI if live else T_FG)
    if cric_ids:
        return (_tfit("%s %s v %s %s" % (cric_team[0].text, cric_score[0].text, cric_team[1].text,
                                         cric_score[1].text), 46), T_FG)
    return ("no match followed", T_DIM)


class TWeather(TermView):
    def __init__(self):
        TermView.__init__(self, "WEATHER")
        self.spark = TSpark(self.grp, 4, T_ROW0 + 8 * 12 + 1, 312, 34)

    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "weather --town " + _tfit(TOWN.lower(), 20), T_FG)
        wx = DATA.get("wx")
        if not wx:
            self.put(0, 3, "fetching forecast from open-meteo.com ...", T_DIM)
            self.prompt(13, "", now)
            return
        cur, hourly = wx
        t_ = "%.0f" % cur["temperature_2m"]
        self.big(4, 30, t_, T_HI, F_BIG)
        self.at(4 + px_width(F_BIG, t_) + 4, 32, "C", T_FG, None, 2)
        self.put(18, 3, _tfit(WMO.get(cur["weather_code"], "?").upper(), 17), T_HI, scale=2)
        vals = [t for t in hourly if t is not None][-24:]
        lo, hi = (min(vals), max(vals)) if vals else (None, None)
        self.put(18, 5, "feels %.0fC" % cur["apparent_temperature"], T_FG)
        if vals:
            self.put(31, 5, "lo %.0f  hi %.0f" % (lo, hi), T_FG)
        self.put(18, 6, "hum %d%%  wind %.1f m/s" % (cur["relative_humidity_2m"], cur["wind_speed_10m"]), T_FG)
        self.put(42, 6, "%d hPa" % cur["pressure_msl"], T_DIM)
        air = DATA.get("air")
        if air:
            a = air.get("us_aqi")
            band = "good" if a <= 50 else ("moderate" if a <= 100 else ("unhealthy*" if a <= 150 else (
                "UNHEALTHY" if a <= 200 else "HAZARDOUS")))
            self.put(18, 7, "aqi %d %s" % (a, band), _taqi(a))
            self.put(40, 7, "pm2.5 %d" % air.get("pm2_5", 0), T_DIM)
        self.rule(8, "last 24h  %s" % (("%.0f..%.0fC" % (lo, hi)) if vals else ""))
        self.spark.plot(vals, lo, hi)
        if room and room.get("t") is not None:
            self.put(0, 12, "room %.1fC %s%s" % (room["t"], ("%d%%" % room["h"]) if room.get("h") is not None else "",
                                                 "  dark" if room.get("dark") else ""), T_FG)
        self.put(T_COLS, 12, "sun: %s" % ("up" if cur.get("is_day") else "down"), T_DIM, right=True)
        self.prompt(13, "", now)


class TPort(TermView):
    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "kite pnl --today", T_FG)
        p = DATA.get("port")
        if not p:
            self.put(0, 3, "kite: not logged in", T_AMB, scale=2)
            self.put(0, 6, _tfit(DATA.get("login") or kite_status or "", T_COLS), T_DIM)
            self.put(0, 8, "open http://%s:%d on your phone" % (MY_IP, LOGIN_PORT), T_FG)
            self.put(0, 9, "and log in to Kite to see today's P&L", T_FG)
            self.prompt(13, "kite login", now)
            return
        day, pct, total, tpct, inv, curv, n, pos_day, pos_open = p
        self.big(4, 27, inr(day, signed=True), _tsign(day))
        self.put(T_COLS, 3, "%+.2f%%" % pct, _tsign(pct), right=True)
        self.put(T_COLS, 4, "today", T_DIM, right=True)
        self.put(0, 5, "total", T_DIM)
        self.put(6, 5, "%s (%+.2f%%)" % (_tmoney(total, True), tpct), _tsign(total))
        self.put(T_COLS, 5, "inv %s  now %s" % (_tmoney(inv), _tmoney(curv)), T_DIM, right=True)
        self.rule(6, "movers")
        rows = sorted(heat_screen.rows or [], key=lambda r: -abs(r[2]))[:5]
        for i, (sym, val, mv) in enumerate(rows):
            r = 7 + i
            self.put(0, r, _tfit(sym, 12), T_FG)
            self.put(19, r, "%+.1f%%" % mv, _tsign(mv), right=True)
            k = int(min(1.0, abs(mv) / 3.0) * 12 + 0.5)
            self.put(21, r, ("." * (12 - k) + "#" * k) if mv < 0 else "." * 12, T_RED if mv < 0 else T_DIM)
            self.put(33, r, "|", T_DIM)
            self.put(34, r, ("#" * k + "." * (12 - k)) if mv > 0 else "." * 12, T_HI if mv > 0 else T_DIM)
            self.put(T_COLS, r, _tmoney(val), T_DIM, right=True)
        if pos_day or pos_open:
            self.put(0, 12, "positions %s today%s" % (_tmoney(pos_day, True), (", %d open" % pos_open) if pos_open
                                                       else ""), _tsign(pos_day))
        self.put(T_COLS, 12, "%d stocks" % n, T_DIM, right=True)
        self.prompt(13, "", now)


class TMarkets(TermView):
    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "quote --indices", T_FG)
        self.put(T_COLS, 1, "IN %s  US %s" % ("open" if market_open() else "shut",
                                              "open" if us_market_open() else "shut"), T_DIM, right=True)
        m = DATA.get("mkt") or {}
        for i, ix in enumerate(INDICES):
            r = 2 + i * 3
            v = m.get(i)
            self.put(0, r, ix["name"], T_AMB)
            if isinstance(v, tuple):
                last, chg, pct, op = v
                self.put(T_COLS, r, "%+.2f  %s" % (chg, "OPEN" if op else "CLOSED"), T_FG if op else T_DIM,
                         right=True)
                self.put(0, r + 1, group_num(last), T_FG, scale=2)
                self.put(T_COLS, r + 1, "%+.2f%%" % pct, _tsign(pct), scale=2, right=True)
            elif ix["mkt"] == "us" and not FMP_KEY:
                self.put(0, r + 1, "no key: add FMP_API_KEY to settings.toml", T_DIM)
            else:
                self.put(0, r + 1, _tfit(v or "waiting...", 26), T_DIM, scale=2)


class TCricket(TermView):
    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "score --live", T_FG)
        d = DATA.get("cb")
        if not cric_ids:
            self.put(0, 4, "no match followed", T_AMB, scale=2)
            self.put(0, 7, "pick matches at http://%s:%d/cricket" % (MY_IP, LOGIN_PORT), T_FG)
            return
        if not d:
            self.put(T_COLS, 1, _tfit(lbl_clive.text, 10), T_HI, right=True)
            for i in range(2):
                self.put(0, 3 + 2 * i, _tfit("%s %s" % (cric_team[i].text, cric_score[i].text), 26), T_FG, scale=2)
            self.put(0, 8, _tfit(lbl_cname.text, T_COLS), T_FG)
            return
        st = (d.get("state") or "").lower()
        live = st == "in progress" and not d.get("matchEnded")
        tag = "RESULT" if d.get("matchEnded") else ("LIVE" if live else (d.get("state") or "").upper()[:9])
        if live and int(now) % 2:
            tag = "    "
        self.put(T_COLS, 1, "%s  %s" % (_tfit(d.get("format") or "", 8), tag), T_RED if live else T_DIM, right=True)
        for i, (tid, name, short) in enumerate(d["teams"][:2]):
            mine = [x for x in d["inns"] if x[1] == tid]
            bat = tid is not None and tid == d.get("bat") and live
            r = 2 + 2 * i
            self.put(0, r, (">" if bat else " ") + _tfit(short, 5), T_HI if bat else T_FG, scale=2)
            self.put(14, r, _tfit(" & ".join(x[2] for x in mine) or "-", 12), T_HI if bat else T_FG, scale=2)
            if mine and mine[-1][3]:
                self.put(T_COLS, r + 1, "(%s ov)" % mine[-1][3], T_DIM, right=True)
        self.rule(6)
        lines = (("bat", d.get("batters")), ("bowl", d.get("bowler")), ("rate", d.get("rates")),
                 ("last", d.get("recent")), ("wkt", d.get("last")))
        r = 7
        for k, v in lines:
            if v:
                self.put(0, r, k, T_DIM)
                self.put(5, r, _tfit(v, T_COLS - 5), T_FG)
                r += 1
        for ln in _twrap(d.get("status") or "", T_COLS, 13 - r):
            self.put(0, r, ln, T_AMB)
            r += 1


class TNews(TermView):
    FPS = 12

    def __init__(self):
        TermView.__init__(self, "NEWS")
        self.shown_page, self.t_page = -1, 0.0

    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "tail -f /var/log/news", T_FG)
        if not news_items:
            self.put(0, 3, _tfit(news_msg, T_COLS), T_DIM)
            return
        n = len(news_items)
        pg = news_page % n
        if pg != self.shown_page:
            self.shown_page, self.t_page = pg, now
        head, src = news_items[pg]
        self.put(T_COLS, 1, "[%02d/%02d]" % (pg + 1, n), T_DIM, right=True)
        self.put(0, 2, _tfit("%s  %s" % (news_at, src), T_COLS), T_DIM)
        lines = _twrap(head, 26, 4)
        k = int((now - self.t_page) * 40)               # typed out, 40 characters a second
        r = 3
        for ln in lines:
            part = ln[:max(0, k)]
            k -= len(ln) + 1
            if part:
                self.put(0, r, part, T_HI, scale=2)
            if 0 <= k + len(ln) + 1 <= len(ln) and int(now * 3) % 2 == 0:
                self.put(len(part) * 2, r, "_", T_HI, scale=2)
            r += 2
        self.rule(11)
        for j in (1, 2):
            if n > j:
                self.put(0, 11 + j, _tfit("> " + news_items[(pg + j) % n][0], T_COLS), T_DIM)


class TClock(TermView):
    def render(self, now):
        t = time.localtime()
        col = _cscale(T_AMB, 0.45) if night_now else T_HI
        dim = _cscale(T_AMB, 0.3) if night_now else T_DIM
        self.big(8, 22, "%02d:%02d" % (t.tm_hour, t.tm_min), col, F_TIME, scale=2)
        self.put(T_COLS, 5, ":%02d" % t.tm_sec, dim, scale=2, right=True)
        self.put(0, 9, "%s %d %s %d" % (WDAYS[t.tm_wday].upper(), t.tm_mday, MONTHS[t.tm_mon - 1].upper(),
                                        t.tm_year), col, scale=2)
        wx = DATA.get("wx")
        if wx:
            self.put(0, 12, "%.0fC %s" % (wx[0]["temperature_2m"], _tfit(WMO.get(wx[0]["weather_code"], ""), 16)),
                     dim)
        done = (t.tm_hour * 60 + t.tm_min) / 1440
        self.put(T_COLS, 12, "day [%s] %d%%" % (_tbar(done, 14), done * 100), dim, right=True)
        self.put(0, 13, "desk:~$ uptime  up %s" % _ago(time.monotonic()), dim)


class TStocks(TermView):
    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "kite ls --picked", T_FG)
        rows = o.shown
        if not rows:
            self.put(0, 3, "no stocks picked" if o.data else "kite: not logged in", T_AMB, scale=2)
            self.put(0, 6, "choose them at http://%s:%d/stocks" % (MY_IP, LOGIN_PORT), T_FG)
            return
        day = sum(r[9] for r in rows)
        self.put(T_COLS, 1, "today " + _tmoney(day, True), _tsign(day), right=True)
        self.put(0, 2, "SYMBOL", T_DIM)
        self.put(22, 2, "LTP", T_DIM, right=True)
        self.put(30, 2, "DAY", T_DIM, right=True)
        self.put(41, 2, "P&L", T_DIM, right=True)
        self.put(T_COLS, 2, "SL/TGT", T_DIM, right=True)
        per = 10
        pages = max(1, (len(rows) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        if pages > 1:
            self.info("%d/%d" % (pg + 1, pages))
        alerts = CFG.get("STOCK_ALERTS") or {}
        for i, r in enumerate(rows[pg * per:(pg + 1) * per]):
            key, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _day = r
            chg = (ltp - close) / close * 100 if close else 0.0
            y = 3 + i
            self.put(0, y, _tfit(fo_short(sym) if len(sym) > 13 else sym, 13), T_FG)
            self.put(22, y, "%.2f" % ltp, T_FG, right=True)
            self.put(30, y, "%+.1f%%" % chg, _tsign(chg), right=True)
            self.put(41, y, _tmoney(pnl, True), _tsign(pnl), right=True)
            al = alerts.get(key)
            if al and al[2]:
                tag, c = ("SL HIT" if al[2][0] == "sl" else "TGT HIT"), (T_RED if al[2][0] == "sl" else T_HI)
            elif al:
                tag, c = "/".join(_lvl(x) if x else "-" for x in al[:2]), T_AMB
            else:
                tag, c = "", T_DIM
            self.put(T_COLS, y, _tfit(tag, 11), c, right=True)


class THeat(TermView):
    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "du -h ~/holdings | sort -h", T_FG)
        rows = sorted(self.orig.rows or [], key=lambda r: -r[1])
        if not rows:
            self.put(0, 3, "kite: not logged in", T_AMB, scale=2)
            return
        tot = sum(r[1] for r in rows) or 1
        self.put(0, 2, "SYMBOL", T_DIM)
        self.put(24, 2, "VALUE", T_DIM, right=True)
        self.put(26, 2, "WEIGHT", T_DIM)
        self.put(T_COLS, 2, "DAY", T_DIM, right=True)
        for i, (sym, val, mv) in enumerate(rows[:11]):
            y = 3 + i
            self.put(0, y, _tfit(sym, 13), T_FG)
            self.put(24, y, _tmoney(val), T_FG, right=True)
            self.put(26, y, _tbar(val / tot / max(r[1] / tot for r in rows), 18, "#", " "), _tsign(mv))
            self.put(T_COLS, y, "%+.1f%%" % mv, _tsign(mv), right=True)
        if len(rows) > 11:
            self.put(0, 13, "... %d more" % (len(rows) - 11), T_DIM)


class TNet(TermView):
    def __init__(self, orig):
        TermView.__init__(self, "INTERNET", orig)
        self.spark = TSpark(self.grp, 4, T_ROW0 + 4 * 12 + 2, 312, 44)

    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "ping %s" % PING_HOST, T_FG)
        st = {"ok": ("ONLINE", T_HI), "noinet": ("OFFLINE", T_RED), "nowifi": ("NO WI-FI", T_RED)}.get(
            net_state, ("?", T_DIM))
        self.big(4, 27, _tfit(o.ping.text, 10), T_HI if st[0] == "ONLINE" else T_RED)
        self.put(T_COLS, 3, st[0], st[1], scale=2, right=True)
        self.spark.plot(list(o.samples), 0, max([s for s in o.samples if s] or [50]) * 1.2)
        ok = [s for s in o.samples if s is not None]
        loss = 100 * (len(o.samples) - len(ok)) // len(o.samples) if o.samples else 0
        self.put(0, 9, "loss %d%%" % loss, T_RED if loss else T_FG)
        self.put(12, 9, "wifi " + _tfit(o.t_wifi.text, 10), T_FG)
        self.put(30, 9, "speed " + _tfit(o.t_speed.text, 14), T_FG)
        self.put(0, 10, "router " + _tfit(o.t_router.text, 10), T_FG)
        self.put(20, 10, "router up " + _tfit(o.t_rup.text, 12), T_DIM)
        self.put(0, 11, "online for " + _tfit(o.t_on.text, 12), T_FG)
        self.put(26, 11, "last outage " + _tfit(o.t_out.text, 14), T_DIM)
        self.prompt(13, "", now)


class TTodo(TermView):
    def render(self, now):
        o = self.orig
        items = o.shown()
        opn = sum(1 for t in items if not t[2])
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "todo ls", T_FG)
        self.put(T_COLS, 1, ("%d open" % opn) if items else "", T_FG, right=True)
        if not items:
            self.put(0, 3, "nothing to do.", T_HI, scale=2)
            self.put(0, 6, "add tasks at http://%s:%d/todo" % (MY_IP, LOGIN_PORT), T_FG)
            self.prompt(13, "", now)
            return
        per = 11
        pages = max(1, (len(items) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        self.info("%d/%d" % (pg + 1, pages) if pages > 1 else "")
        for i, (_id, txt, done, high, dd) in enumerate(t[:5] for t in items[pg * per:(pg + 1) * per]):
            y = 2 + i
            d_txt, d_col = due_label(dd) if not done else ("", 0)
            late = d_col == 0xFF5A5A
            self.put(0, y, "[x]" if done else "[ ]", T_DIM if done else T_FG)
            self.put(4, y, "!" if high and not done else " ", T_AMB)
            self.put(6, y, _tfit(txt, 34 if d_txt else T_COLS - 6), T_DIM if done else (T_RED if late else T_FG))
            if d_txt:
                self.put(T_COLS, y, d_txt.lower(), T_RED if late else (T_AMB if d_txt == "Today" else T_DIM),
                         right=True)


class TTrivia(TermView):
    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "quiz --india", T_FG)
        if not o.q:
            return
        q, opts, right = o.q
        el = now - o.t0
        if not o.revealed:
            self.put(T_COLS, 1, "[%s] %2ds" % (_tbar(1 - el / TRIVIA_SECONDS, 10), max(0, TRIVIA_SECONDS - el)),
                     T_AMB, right=True)
        big = len(q) <= 26 * 3
        lines = _twrap(q, 26 if big else T_COLS, 3 if big else 5)
        r = 2
        for ln in lines:
            self.put(0, r, ln, T_HI, scale=2 if big else 1)
            r += 2 if big else 1
        r = max(r + 1, 9)
        for i, op in enumerate(opts[:4]):
            ok = o.revealed and i == right
            colour = T_HI if ok else (T_DIM if o.revealed else T_FG)
            self.put(0, r + i, "%s) %s" % ("abcd"[i], _tfit(op, 40)), colour)
            if ok:
                self.put(T_COLS, r + i, "<- correct", T_HI, right=True)


_TDOG = (("  __      _", "o'')}____//", " `_/      )", " (_(_/-(_/"),       # tail up
         ("  __       ", "o'')}_____\\", " `_/      )", " (_(_/-(_/"))       # tail down


class TPet(TermView):
    def render(self, now):
        o = self.orig
        mood = o.mood(now)
        wag = mood in ("happy", "ecstatic", "eat") and int(now * (6 if mood == "ecstatic" else 3)) % 2
        eye = {"sleep": "-", "sad": ".", "worried": ".", "hungry": "."}.get(mood, "o")
        art = [ln.replace("o''", eye + "''") for ln in _TDOG[1 if wag else 0]]
        if mood in ("sad", "worried", "sleep", "hungry"):
            art[0] = art[0][:10] + " "
            art[1] = art[1][:9] + "__"
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "cat ~/%s" % PET_NAME.lower(), T_FG)
        colour = T_AMB if mood in ("hungry", "worried", "sad") else T_HI
        for i, ln in enumerate(art):
            self.put(0, 2 + 2 * i, ln, colour, scale=2)
        if mood == "sleep":
            self.put(4 + int(now) % 3, 2, "z Z z"[:1 + int(now * 2) % 5], T_DIM, scale=2)
        if mood in ("hungry", "eat"):
            self.put(23, 8, "\\___/", T_AMB)
        self.put(26, 2, "mood:", T_DIM)
        self.put(32, 2, mood, colour)
        for i, ln in enumerate(_twrap(o.words(mood, now), 26, 5)):
            self.put(27, 4 + i, ln, T_FG)
        self.put(0, 10, _tfit(o.info.text.lower(), T_COLS), T_DIM)
        hh = o.hours_hungry()
        full = max(0.0, 1 - min(hh, 24) / 24) if o.born else 0.0
        self.put(0, 11, "belly [%s]" % _tbar(full, 20), T_FG if full > 0.3 else T_AMB)
        self.prompt(13, "feed %s   (press BOOT)" % PET_NAME.lower(), now)


class TStat(TermView):
    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "statsguru --player", T_FG)
        self.put(0, 2, _tfit(o.name.text, 26), T_HI, scale=2)
        if o.big.text:
            self.big(4, 42, _tfit(o.big.text, 10), T_HI)
            self.put(T_COLS, 4, _tfit(o.unit.text, 24), T_FG, right=True)
        r = 7
        tiles = [(getattr(a, "text", ""), getattr(b, "text", "")) for a, b in zip(o.tile_lbls, o.tiles)] \
            if isinstance(o.tiles, list) else []
        if tiles:
            for i, (k, v) in enumerate(tiles):
                self.put((i % 3) * 18, r + i // 3, "%s %s" % (_tfit(k.lower(), 8), _tfit(getattr(v, "text", v), 8)),
                         T_FG)
            r += (len(tiles) + 2) // 3 + 1
        for f in o.fact_lbls:
            if f.text and r <= 12:
                self.put(0, r, _tfit(f.text, T_COLS), T_FG)
                r += 1
        self.put(0, 13, _tfit(o.foot.text or o.note.text, T_COLS), T_DIM)


class TAsk(TermView):
    FPS = 12

    def __init__(self, orig):
        TermView.__init__(self, "ASK AI", orig)
        self.seen, self.t_a = None, 0.0

    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "ask gemini", T_FG)
        self.put(T_COLS, 1, _tfit(o.when, 16), T_DIM, right=True)
        if not o.q:
            self.put(0, 3, "ask me anything at", T_FG)
            self.put(0, 4, "http://%s:%d/ask" % (MY_IP, LOGIN_PORT), T_HI)
            self.prompt(13, "", now)
            return
        r = 2
        for ln in _twrap("> " + o.q, T_COLS, 2):
            self.put(0, r, ln, T_AMB)
            r += 1
        if (o.q, o.a) != self.seen:
            self.seen, self.t_a = (o.q, o.a), now
        a = o.a or "thinking..."
        big = len(a) <= 26 * 5
        lines = _twrap(a, 26 if big else T_COLS, 5 if big else 13 - r)
        k = int((now - self.t_a) * 60)
        r += 1
        for ln in lines:
            part = ln[:max(0, k)]
            k -= len(ln) + 1
            if part:
                self.put(0, r, part, T_HI if big else T_FG, scale=2 if big else 1)
            r += 2 if big else 1


class TAdvisor(TermView):
    def __init__(self, title, cmd, orig):
        TermView.__init__(self, title, orig)
        self.cmd = cmd

    def render(self, now):
        o = self.orig
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, self.cmd, T_FG)
        self.put(T_COLS, 1, _tfit(o.page_lbl.text, 12), T_DIM, right=True)
        v = o.verdict.text.upper()
        if len(o.sym.text) <= 14:
            self.put(0, 2, o.sym.text, T_HI, scale=2)
        else:
            for i, ln in enumerate(_twrap(o.sym.text, T_COLS, 2)):
                self.put(0, 2 + i, ln, T_HI)
        if v:
            good = "REC" in v or "BUY" in v
            self.put(T_COLS, 2, "[%s]" % _tfit(v, 11), T_HI if good else (T_RED if "REJ" in v or "SELL" in v
                                                                          else T_AMB), scale=2, right=True)
        self.put(0, 4, _tfit(o.prices.text, 34), T_FG)
        self.put(T_COLS, 4, _tfit(o.upside.text, 18), T_HI, right=True)
        self.put(0, 5, _tfit(o.meta.text, T_COLS), T_DIM)
        r = 6
        text_ = getattr(o, "body_text", "") or " ".join(lab.text for lab in o.lines if lab.text)
        for ln in _twrap(text_, T_COLS, 7):
            self.put(0, r, ln, T_FG)
            r += 1


def term_build():
    """Swap the screens for their terminal versions (the originals keep fetching and ticking)."""
    views = {"home": THome("DESK"), "weather": TWeather(), "portfolio": TPort("PORTFOLIO"),
             "markets": TMarkets("MARKETS"), "cricket": TCricket("CRICKET"), "news": TNews(),
             "clock": TClock("CLOCK")}
    wrap = {"stocks": lambda o: TStocks("MY STOCKS", o), "heatmap": lambda o: THeat("HOLDINGS", o),
            "net": TNet, "todo": lambda o: TTodo("TO-DO", o), "trivia": lambda o: TTrivia("TRIVIA", o),
            "pet": lambda o: TPet(PET_NAME.upper(), o), "stat": lambda o: TStat("STAT OF THE DAY", o),
            "ask": TAsk, "advisor": lambda o: TAdvisor("ADVISOR", "advisor --pick", o),
            "teji": lambda o: TAdvisor("TEJI MANDI", "teji --calls", o)}
    for name, make in wrap.items():
        o = EXTRA.get(name)
        if o is not None:
            v = make(o)
            v._old_grp = o.grp              # keep the original's (now hidden) labels alive
            o.grp = v.grp                   # so its "am I on screen?" checks still work
            views[name] = v
    for name, v in views.items():
        ALL_SCREENS[name] = v.grp
        if name in EXTRA or name == "home":
            EXTRA[name] = v
    for name in ("weather", "portfolio", "markets", "cricket", "news", "clock"):
        TVIEWS[name] = views[name]
    if views["home"] not in EXTRA_LIST:
        EXTRA_LIST.append(views["home"])
    for name in wrap:
        if name in EXTRA:
            i = [k for k, s in enumerate(EXTRA_LIST) if s is views[name].orig]
            if i:
                EXTRA_LIST[i[0]] = views[name]


TVIEWS = {}             # terminal views of the built-in screens (drawn from the main loop)


_TLAST = [None]


def term_frame(showing_, now):
    v = TVIEWS.get(showing_)
    if v is not None:
        if showing_ != _TLAST[0]:
            v.enter(now)
        v.frame(now)
    _TLAST[0] = showing_


def term_second(hhmm):
    for v in TVIEWS.values():
        v.second(hhmm)


if TERM:
    term_build()
    DEFAULT_ORDER = "home," + DEFAULT_ORDER


def parse_order(text_):
    out = []
    for n in (text_ or DEFAULT_ORDER).split(","):
        n = n.strip()
        if n in ALL_SCREENS and n not in out:
            out.append(n)
    return out or ["weather"]


def parse_night(text_):
    """'23-7' -> (23, 7); '' -> None (night mode off)."""
    p = ("23-7" if text_ is None else text_).split("-")
    try:
        return (int(p[0]) % 24, int(p[1]) % 24) if len(p) == 2 and p[0].strip() else None
    except ValueError:
        return None


ORDER = parse_order(cfg("SCREEN_ORDER"))
if TERM and "home" not in ORDER and not CFG.get("TERM_HOME"):
    ORDER.insert(0, "home")                  # the terminal's DESK screen, added once (Settings can drop it)
    CFG["TERM_HOME"] = "1"
    if CFG.get("SCREEN_ORDER"):
        CFG["SCREEN_ORDER"] = ",".join(ORDER)
    try:
        save_cfg()
    except Exception:  # noqa: BLE001
        pass
screen = 0
display.root_group = ALL_SCREENS[ORDER[0]]

# night mode: only the dimmed dark clock between NIGHT_HOURS (e.g. "23-7"; "" = off)
NIGHT = parse_night(cfg("NIGHT_HOURS"))
DAY_BRIGHT = float(cfg("DAY_BRIGHTNESS") or "0.6")
NIGHT_BRIGHT = float(cfg("NIGHT_BRIGHTNESS") or "0.05")


want_bright = DAY_BRIGHT     # what the screen should be at (day or night level)
screen_asleep = False        # backlight off because nobody is at the desk (presence sensor)


def set_brightness(v):
    global want_bright
    want_bright = v
    try:
        display.brightness = 0 if screen_asleep else v
    except Exception:  # noqa: BLE001
        pass


set_brightness(DAY_BRIGHT)


def is_night(t):
    if not NIGHT:
        return False
    a, b = NIGHT
    h = t.tm_hour
    return (a <= h or h < b) if a > b else (a <= h < b)
weather_ticker.set("Connecting...")
port_ticker.set("Waiting for Kite login...")

utc_offset = 19800   # IST, replaced by Open-Meteo's value
counter = 0
weather_msg = ""
air_msg = ""
kite_token = None
movers_msg, movers_at = "", 0.0
kite_status = "Kite not set up - add KITE_API_KEY and KITE_API_SECRET to settings.toml"


def inr(v, signed=False):
    """Indian-style rupee text: 12,345 / 1.23L / 4.56Cr."""
    sign = ("+" if v >= 0 else "-") if signed else ("-" if v < 0 else "")
    a = abs(v)
    if a >= 1e7:
        body = "%.2fCr" % (a / 1e7)
    elif a >= 1e5:
        body = "%.2fL" % (a / 1e5)
    else:
        s = "%d" % round(a)
        if len(s) > 3:
            head, tail = s[:-3], s[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            if head:
                parts.insert(0, head)
            s = ",".join(parts) + "," + tail
        body = s
    return sign + "₹" + body


def draw_graph(temps):
    vals = [t for t in temps if t is not None][-24:]
    if vals:
        lbl_range.text = "Low %.1f  High %.1f" % (min(vals), max(vals))


# ------------------------------------------------------------- watchdog
# If the loop ever hangs for 2 minutes, the chip resets itself.
WATCHDOG = (os.getenv("WATCHDOG") or "on").strip().lower() != "off"
if WATCHDOG:
    try:
        from watchdog import WatchDogMode
        try:
            microcontroller.watchdog.timeout = 120
        except ValueError:
            microcontroller.watchdog.timeout = 60
        microcontroller.watchdog.mode = WatchDogMode.RESET
    except Exception as e:  # noqa: BLE001
        print("watchdog unavailable:", repr(e))
        WATCHDOG = False


def dog():
    if WATCHDOG:
        try:
            microcontroller.watchdog.feed()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------- network
SSID = os.getenv("CIRCUITPY_WIFI_SSID")
WIFI_PW = os.getenv("CIRCUITPY_WIFI_PASSWORD")
NET_TIMEOUT = 8                  # seconds; short so an outage can't freeze the screen for long
PROBE_URL = "http://connectivitycheck.gstatic.com/generate_204"


def wifi_up():
    try:
        return bool(wifi.radio.connected and wifi.radio.ipv4_address)
    except Exception:  # noqa: BLE001
        return False


def wifi_try(timeout=8):
    dog()
    try:
        wifi.radio.connect(SSID, WIFI_PW, timeout=timeout)
    except Exception as e:  # noqa: BLE001 - router not up yet, wrong channel...
        print("wifi connect failed:", repr(e))
    dog()
    return wifi_up()


# after a power cut the board boots long before the router: wait (and say so) instead of crashing
if not wifi_up():
    wait_grp = displayio.Group()
    root = wait_grp
    text(F_TITLE, "Waiting for Wi-Fi", 160, 62, WHITE, center=True)
    wait_lbl = text(F_SMALL, SSID or "your Wi-Fi", 160, 92, GREYS[3], center=True)
    text(F_SMALL, "The dashboard starts as soon as it connects", 160, 140, GREYS[6], center=True)
    display.root_group = wait_grp
    tries = 0
    while not wifi_try(10):
        tries += 1
        wait_lbl.text = "%s  -  tried %d times" % (SSID or "your Wi-Fi", tries)
        for _ in range(10):      # ~5 s between attempts, watchdog fed
            dog()
            time.sleep(0.5)
    display.root_group = ALL_SCREENS[ORDER[0]]
MY_IP = str(wifi.radio.ipv4_address)
pool = adafruit_connection_manager.get_radio_socketpool(wifi.radio)
ssl_ctx = adafruit_connection_manager.get_radio_ssl_context(wifi.radio)
requests = adafruit_requests.Session(pool, ssl_ctx)


def ntp_sync():
    addr = pool.getaddrinfo("pool.ntp.org", 123)[0][4]
    pkt = bytearray(48)
    pkt[0] = 0x1B
    with pool.socket(pool.AF_INET, pool.SOCK_DGRAM) as sock:
        sock.settimeout(5)
        sock.sendto(pkt, addr)
        sock.recv_into(pkt)
    utc = struct.unpack_from("!I", pkt, 40)[0] - 2208988800
    rtc.RTC().datetime = time.localtime(utc + utc_offset)


def get_weather():
    global utc_offset, weather_msg
    with requests.get(WEATHER_URL, timeout=NET_TIMEOUT) as r:
        d = r.json()
    utc_offset = d.get("utc_offset_seconds", utc_offset)
    cur = d["current"]
    lbl_temp.text = "%.1f" % cur["temperature_2m"]
    tile_vals[0].text = "%d" % cur["relative_humidity_2m"]
    tile_vals[1].text = "%.1f" % cur["wind_speed_10m"]
    draw_graph(d["hourly"]["temperature_2m"])
    lbl_feels.text = "FEELS %.1f C" % cur["apparent_temperature"]
    lbl_ctemp.text = "%.1f C  %s" % (cur["temperature_2m"], TOWN[:8].upper())
    lbl_cdesc.text = WMO.get(cur["weather_code"], "")[:22].upper()
    weather_msg = "%s  #Feels like %.1f C  #Pressure %d hPa" % (
        WMO.get(cur["weather_code"], "Weather"), cur["apparent_temperature"],
        cur["pressure_msl"])
    th_weather(cur, d)
    DATA["wx"] = (cur, d["hourly"]["temperature_2m"])
    global wx_base, wx_nums
    vals = [t for t in d["hourly"]["temperature_2m"] if t is not None][-24:]
    wx_nums = (cur["apparent_temperature"], min(vals) if vals else None, max(vals) if vals else None)
    wx_base = (lbl_feels.text, lbl_range.text)
    wx_text()


# ---- room sensors: a second ESP32 on the network (DHT22 temperature/humidity, LDR, touch).
# The weather screen shows the room's temperature and humidity; a dark room turns the LED
# ring into a night light. Page: http://<board>:8080/room
ROOM_EVERY = 5                 # seconds between readings
ROOM_PATHS = ("/data", "/api", "/json", "/sensors", "/api/sensors", "/api/data", "/status", "/readings", "/sensor")
wx_base = None               # (feels line, low/high line) as the weather update wrote them
wx_nums = None               # (feels like, low, high)
room = None                  # {"t", "h", "dark", "light", "touch", "at"}
room_path = None             # where the readings were found
room_err = ""
room_fails = 0
room_next = 0.0
room_taps_new = 0            # taps seen since the LilyGO started
# Touch gestures from the room board: it sends each one the moment it happens (/room/tap), and
# the 5-second reading of /data catches any that got lost (same number = already handled).
ROOM_GESTURES = {"single": "Single tap", "double": "Double tap", "long": "Long press"}
room_gseq = None             # number of the last gesture handled
room_glast = None            # (gesture, monotonic time, "instant" / "check")
room_gcount = {"single": 0, "double": 0, "long": 0}


ROOM_ACTIONS = {"single": "Next screen", "double": "Previous screen", "long": "Auto-rotate on / off"}
room_nav = None              # "next" / "prev": picked up by the main loop, like a KEY press


def set_auto_rotate(on):
    """Turn automatic screen changes on or off (same as the /rotate page), and remember it."""
    global auto_rotate, last_switch
    CFG["AUTO_ROTATE"] = "on" if on else "off"
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        log_err("auto-rotate save: %r" % (e,))
    auto_rotate = bool(on) and SCREEN_SECONDS > 0
    last_switch = time.monotonic()


def room_gesture(g, seq, how):
    """A touch gesture from the room board: single = next screen, double = previous screen,
    long = auto-rotate on/off. The LED ring blinks to confirm."""
    global room_gseq, room_glast, led_fx, room_nav
    if seq is not None and seq == room_gseq:
        return                                   # already handled
    room_gseq = seq
    room_glast = (g, time.monotonic(), how)
    if rebal_screen.alert is not None:          # any touch stops the rebalance alarm (and does nothing else)
        rebal_screen.stop("the touch pad")
        led_fx = ("tap_long", time.monotonic())
        return
    room_gcount[g] = room_gcount.get(g, 0) + 1
    log_err("room touch: %s (%s)" % (ROOM_GESTURES.get(g, g), how))
    fx = "tap_" + g
    if g == "single":
        room_nav = "next"
    elif g == "double":
        room_nav = "prev"
    elif g == "long":
        set_auto_rotate(not auto_rotate)
        fx = "rot_on" if auto_rotate else "rot_off"     # green glow = on, red glow = off
    if (cfg("LED_TAPFX") or "on") != "off":
        led_fx = (fx, time.monotonic())           # quick blink(s) on the ring so you see it arrived


def room_url():
    return (str(cfg("ROOM_URL") or "http://192.168.1.16").strip() or "").rstrip("/")


def room_fresh():
    return room is not None and time.monotonic() - room["at"] < 60


def room_dark():
    """True when the room sensor says it's dark (and the reading is recent)."""
    return room_fresh() and room.get("dark") is True


def _num_or_none(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _flatten(d, pre="", out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            _flatten(v, (pre + "." if pre else "") + str(k).lower(), out)
    else:
        out[pre] = d
    return out


def _dark_from(key, v):
    """Work out dark / not dark from one reading."""
    if isinstance(v, bool):
        return v if "dark" in key else not v
    if isinstance(v, str):
        w = v.lower()
        if "dark" in w or w in ("night", "low", "off"):
            return True if "not" not in w else False
        if "bright" in w or "light" in w or w in ("day", "high", "on"):
            return False
        return None
    n = _num_or_none(v)
    rule = str(cfg("ROOM_DARK_RULE") or "").replace(" ", "")      # e.g. ">3000" or "<20"
    if n is None or len(rule) < 2 or rule[0] not in "<>":
        return None
    lim = _num_or_none(rule[1:])
    if lim is None:
        return None
    return n > lim if rule[0] == ">" else n < lim


def _room_from_json(d):
    f = _flatten(d)
    r = {"t": None, "h": None, "dark": None, "light": None, "touch": None, "taps": None,
         "gesture": None, "seq": None}
    for k, v in f.items():
        leaf = k.split(".")[-1]
        if leaf == "gesture" and isinstance(v, str):
            r["gesture"] = v
            continue
        if leaf == "seq" and _num_or_none(v) is not None:
            r["seq"] = int(_num_or_none(v))
            continue
        if leaf in ("gesture_age", "singles", "doubles", "longs", "sent", "rssi", "uptime", "led"):
            continue
        if r["taps"] is None and leaf in ("taps", "tap_count", "touch_count", "touches", "count") \
                and _num_or_none(v) is not None:
            r["taps"] = int(_num_or_none(v))
            continue
        if r["t"] is None and "temp" in leaf and _num_or_none(v) is not None and "unit" not in leaf \
                and not leaf.endswith("_f") and "fahr" not in leaf:
            r["t"] = _num_or_none(v)
        elif r["h"] is None and "hum" in leaf and _num_or_none(v) is not None:
            r["h"] = _num_or_none(v)
        elif any(w in leaf for w in ("dark", "light", "ldr", "lux", "bright")):
            d = _dark_from(leaf, v)
            if r["light"] is None or (r["dark"] is None and d is not None):    # prefer a clear Dark/Bright
                r["light"], r["dark"] = v, d
        elif r["touch"] is None and "touch" in leaf:
            r["touch"] = v
    return r


def _num_before(text, i):
    """The number written just before position i ('21.2 °C' -> 21.2)."""
    j = i
    while j > 0 and text[j - 1] in " \t":
        j -= 1
    k = j
    while k > 0 and (text[k - 1].isdigit() or text[k - 1] in ".-"):
        k -= 1
    return _num_or_none(text[k:j])


def _room_from_html(html):
    """Read the values straight off the board's page (when it doesn't offer JSON)."""
    r = {"t": None, "h": None, "dark": None, "light": None, "touch": None}
    i = html.find("\u00b0C")
    if i < 0:
        i = html.find("&deg;C")
    if i >= 0:
        r["t"] = _num_before(html, i)
    j = html.lower().find("humidity")
    if j >= 0:
        k = html.find("%", j)
        if k > 0:
            r["h"] = _num_before(html, k)
    low = html.lower()
    j = low.find("light")
    if j >= 0:
        seg = low[j:j + 200]
        if ">dark" in seg:
            r["dark"], r["light"] = True, "Dark"
        elif ">bright" in seg or ">light<" in seg:
            r["dark"], r["light"] = False, "Bright"
    return r


def _room_get(path):
    with requests.get(room_url() + path, timeout=2) as resp:       # same Wi-Fi: answers in well under a second
        if resp.status_code != 200:
            return None
        body = resp.text[:6000]
    b = body.lstrip()
    if b[:1] in "{[":
        try:
            r = _room_from_json(json.loads(b))
        except ValueError:
            return None
    elif path == "/":
        r = _room_from_html(body)
    else:
        return None
    return r if (r["t"] is not None or r["h"] is not None or r["dark"] is not None) else None


def get_room():
    """Fetch the readings: from the path that worked last time, else look for one."""
    global room, room_path, room_err, room_fails, room_next
    url = room_url()
    if not url or url.lower() == "off":
        room_err = "switched off"
        return
    tries = [room_path] if room_path else []
    if "/" in url.split("//", 1)[-1]:
        tries = [""]                                 # the address already includes the path
    else:
        tries += [p for p in ROOM_PATHS + ("/",) if p != room_path]
    last = "no readings found"
    for p in tries:
        dog()
        try:
            r = _room_get(p)
        except Exception as e:  # noqa: BLE001
            last = "%s%s: %r" % (url, p, e)
            break                                    # the board itself isn't answering: no point trying more
        if r:
            r["at"] = time.monotonic()
            global room_taps_new
            if r.get("taps") is not None and room is not None and room.get("taps") is not None:
                d = r["taps"] - room["taps"]
                room_taps_new += d if d > 0 else (r["taps"] if d < 0 else 0)   # < 0: the board restarted
            room, room_path, room_err, room_fails = r, p, "", 0
            if r.get("seq") is not None:                 # a gesture the instant message didn't deliver
                if room_gseq is None:
                    globals()["room_gseq"] = r["seq"]    # first look after start: don't replay old taps
                elif r["seq"] != room_gseq and r.get("gesture") in ROOM_GESTURES:
                    room_gesture(r["gesture"], r["seq"], "check")
            room_next = time.monotonic() + ROOM_EVERY
            return
    room_err = last
    room_fails += 1
    room_path = None
    room_next = time.monotonic() + min(300, ROOM_EVERY * 2 ** min(room_fails, 6))   # back off while it's away


def wx_text():
    """Weather screen: with room readings, the second line shows the room instead of low/high."""
    if wx_base is None:
        return
    if not room_fresh() or (room["t"] is None and room["h"] is None):
        lbl_feels.text, lbl_range.text = wx_base
        return
    feels, lo, hi = wx_nums
    t = "--" if room["t"] is None else "%.1f" % room["t"]
    h = "--" if room["h"] is None else "%d" % round(room["h"])
    if CLASSIC:
        lbl_feels.text = ("FEELS %.1f C" % feels) if lo is None else "FEELS %d  %d-%d" % (
            round(feels), round(lo), round(hi))
        lbl_range.text = "ROOM %s C   HUM %s%%" % (t, h)
    else:
        lbl_feels.text = ("Feels like %d°" % round(feels)) if lo is None else "Feels %d°  %d-%d°" % (
            round(feels), round(lo), round(hi))
        lbl_range.text = "Room %s°  %s%%" % (t, h)


def get_air():
    global air_msg
    with requests.get(AIR_URL, timeout=NET_TIMEOUT) as r:
        cur = r.json()["current"]
    tile_vals[2].text = "%d" % cur["pm2_5"]
    air_msg = "#PM2.5 %d  #PM10 %d  #AQI %d (US)" % (
        cur["pm2_5"], cur["pm10"], cur["us_aqi"])
    th_air(cur)
    DATA["air"] = cur


# ------------------------------------------------------------- Kite
def kite_headers():
    return {"X-Kite-Version": "3",
            "Authorization": "token %s:%s" % (KITE_KEY, kite_token)}


def kite_login(request_token):
    """Swap the one-time request_token for today's access_token."""
    global kite_token, kite_status
    checksum = hashlib.sha256(
        (KITE_KEY + request_token + KITE_SECRET).encode()).hexdigest()
    body = "api_key=%s&request_token=%s&checksum=%s" % (KITE_KEY, request_token, checksum)
    with requests.post(KITE_API + "/session/token", data=body, timeout=NET_TIMEOUT,
                       headers={"X-Kite-Version": "3",
                                "Content-Type": "application/x-www-form-urlencoded"}) as r:
        d = r.json()
    if d.get("status") != "success":
        raise RuntimeError(d.get("message", "login failed"))
    kite_token = d["data"]["access_token"]
    kite_status = "Logged in"
    kite_save(kite_token)


# the day's Kite login survives restarts: kept in NVM until it expires (~07:30 next morning)
KITE_NVM = 8      # nvm[8] "K", [9:13] expiry (local epoch), [13] length, [14:] token


def kite_save(tok):
    try:
        now = int(time.time())
        lt = time.localtime(now)
        exp = now - (lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec) + 7 * 3600 + 1800
        if now >= exp:
            exp += 86400
        b = tok.encode()[:48]
        microcontroller.nvm[KITE_NVM:KITE_NVM + 6 + len(b)] = (
            b"K" + struct.pack("<I", exp) + bytes([len(b)]) + b)
    except Exception as e:  # noqa: BLE001
        print("couldn't save Kite login:", repr(e))


def kite_forget():
    try:
        if microcontroller.nvm[KITE_NVM] == ord("K"):
            microcontroller.nvm[KITE_NVM] = 0
    except Exception:  # noqa: BLE001
        pass


def kite_load():
    try:
        nv = microcontroller.nvm
        if nv[KITE_NVM] != ord("K"):
            return None
        exp = struct.unpack("<I", bytes(nv[KITE_NVM + 1:KITE_NVM + 5]))[0]
        tok = bytes(nv[KITE_NVM + 6:KITE_NVM + 6 + nv[KITE_NVM + 5]]).decode()
        if time.localtime().tm_year >= 2024 and time.time() >= exp:   # clock is right and it's stale
            kite_forget()
            return None
        return tok
    except Exception:  # noqa: BLE001
        return None


kite_was_in = False         # logged in until now: a chime when the session runs out


def show_login_needed(reason):
    global kite_token, kite_status, port_day_pct, pos_cache, kite_was_in
    if kite_was_in and buzz_on("BUZZ_KITE"):
        kite_was_in = False
        beep("chime")
    kite_was_in = False
    kite_token = None
    kite_forget()
    port_day_pct = None
    heat_screen.update(None)
    stocks_screen.update(None)
    pos_cache = None
    kite_status = reason
    lbl_day.text = "--"
    lbl_tot.text = "--"
    lbl_day.color = lbl_tot.color = GREYS[0]
    lbl_day_pct.text = "LOG IN AT  >"
    lbl_day_pct.color = GREYS[2]
    lbl_tot_pct.text = "%s:%d" % (MY_IP, LOGIN_PORT)
    lbl_tot_pct.color = GREYS[1]
    port_ticker.set("#%s  #Open http://%s:%d on your phone to log in to Kite"
                    % (reason, MY_IP, LOGIN_PORT))
    th_port(None)
    DATA["port"] = None
    DATA["login"] = reason


pos_cache = None            # (rows, today's P&L, open count) from the last good positions read


def get_positions():
    """Kite positions (the Positions page): rows for the open ones, today's P&L on all of them.
    P&L is worked out from the last price like Kite does, as the API's pnl field can lag."""
    with requests.get(KITE_API + "/portfolio/positions", headers=kite_headers(),
                      timeout=NET_TIMEOUT) as r:
        d = r.json()
    if d.get("status") != "success":
        raise RuntimeError(d.get("message", "positions failed"))
    rows, day = [], 0.0
    for p in (d.get("data") or {}).get("net") or ():
        qty = p.get("quantity") or 0
        last = p.get("last_price") or 0
        mult = p.get("multiplier") or 1
        now_val = qty * last * mult
        if "buy_value" in p and "sell_value" in p:
            pnl = (p["sell_value"] or 0) - (p["buy_value"] or 0) + now_val
        else:
            pnl = p.get("pnl") or 0
        if "buy_m2m" in p and "sell_m2m" in p:
            m2m = (p["sell_m2m"] or 0) - (p["buy_m2m"] or 0) + now_val
        else:
            m2m = p.get("m2m") or 0
        day += m2m              # closed trades count towards today too
        if not qty:
            continue
        sym, prod = p.get("tradingsymbol", "?"), (p.get("product") or "POS").upper()
        avg = p.get("average_price") or 0
        cost = abs(qty) * avg * mult
        rows.append((sym + ":" + prod, sym, prod, qty, avg, last, p.get("close_price") or 0,
                     pnl, pnl / cost * 100 if cost else 0.0, m2m))
    return rows, day, len(rows)


def carry_cnc_picks(rows):
    """A delivery (CNC) buy picked as a position becomes a holding the next day: swap the
    'SYM:CNC' pick (and its alert) for 'SYM', in the same place. Only once positions have loaded,
    so a failed positions call doesn't look like a sold position."""
    if pos_cache is None:
        return
    keys = set(r[0] for r in rows)
    holdings = set(r[0] for r in rows if not r[2])
    picks, alerts = stock_picks(), stock_alerts()
    out, moved = [], []
    for k in picks:
        sym, _, prod = k.partition(":")
        if prod == "CNC" and k not in keys and sym in holdings:
            moved.append(sym)
            if sym in alerts and k in alerts:
                alerts.pop(k)                      # the holding already had its own alert: keep that one
            elif k in alerts:
                alerts[sym] = alerts.pop(k)
            k = sym
        if k not in out:
            out.append(k)
    if not moved:
        return
    CFG["STOCK_ALERTS"] = alerts
    stocks_screen.set_picks(out)
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        log_err("saving picks failed: %r" % (e,))
    log_err("My stocks: yesterday's delivery buys now follow the holding: " + ", ".join(moved))


def get_portfolio():
    with requests.get(KITE_API + "/portfolio/holdings", headers=kite_headers(),
                      timeout=NET_TIMEOUT) as r:
        status = r.status_code
        d = r.json()
    if status == 403 or d.get("error_type") == "TokenException":
        show_login_needed("Kite session expired")
        return
    if d.get("status") != "success":
        raise RuntimeError(d.get("message", "holdings failed"))

    global port_day_pct
    invested = current = day = 0.0
    movers = []
    heat_rows = []
    stock_rows = []
    for h in d["data"]:
        qty = (h.get("quantity") or 0) + (h.get("t1_quantity") or 0)
        if qty <= 0:
            continue
        last = h.get("last_price") or 0
        close = h.get("close_price") or 0
        invested += (h.get("average_price") or 0) * qty
        current += last * qty
        if close:
            day += (last - close) * qty
            movers.append(((last - close) / close * 100, h.get("tradingsymbol", "?")))
        heat_rows.append((h.get("tradingsymbol", "?"), last * qty,
                          (last - close) / close * 100 if close else 0.0))
        sym, avg = h.get("tradingsymbol", "?"), h.get("average_price") or 0
        stock_rows.append((sym, sym, "", qty, avg, last, close, (last - avg) * qty,
                           (last - avg) / avg * 100 if avg else 0.0, (last - close) * qty if close else 0.0))
    d = None                    # free the holdings JSON before the next request
    total = current - invested
    base = current - day        # holdings value at yesterday's close

    # open positions (intraday, F&O, today's delivery buys) and today's trading P&L
    global pos_cache
    try:
        pos_cache = get_positions()
    except Exception as e:  # noqa: BLE001 - holdings still update
        log_err("positions failed: %r" % (e,))
        free_sockets()
    pos_rows, pos_day, pos_open = pos_cache or ([], 0.0, 0)
    day += pos_day

    lbl_day.text = inr(day, signed=True)
    lbl_day.color = GREEN if day >= 0 else RED
    day_pct = day / base * 100 if base else 0
    port_day_pct = day_pct
    heat_screen.update(heat_rows)
    carry_cnc_picks(stock_rows + pos_rows)
    stocks_screen.update(stock_rows + pos_rows)
    global kite_was_in
    kite_was_in = True
    check_alerts(stock_rows + pos_rows)
    check_profit(stock_rows + pos_rows)
    lbl_day_pct.text = "%+.2f%%" % day_pct
    lbl_day_pct.color = lbl_day.color
    lbl_tot.text = inr(total, signed=True)
    lbl_tot.color = GREEN if total >= 0 else RED
    lbl_tot_pct.text = "%+.2f%%" % (total / invested * 100 if invested else 0)
    lbl_tot_pct.color = lbl_tot.color
    port_tiles[0].text = inr(invested)
    port_tiles[1].text = inr(current)
    port_tiles[2].text = "%d" % len(movers)
    th_port((day, day_pct, total, total / invested * 100 if invested else 0,
             invested, current, len(movers)))
    DATA["port"] = (day, day_pct, total, total / invested * 100 if invested else 0, invested, current,
                    len(movers), pos_day, pos_open)

    movers.sort()
    parts = ["%s %+.1f%%" % (s, p) for p, s in reversed(movers[-3:]) if p > 0]
    parts += ["%s %+.1f%%" % (s, p) for p, s in movers[:3] if p < 0]
    if pos_cache and (pos_open or pos_day):
        parts.append("Positions %s today%s" % (inr(pos_day, signed=True).replace("₹", ""),
                                               (", %d open" % pos_open) if pos_open else ""))
    msg = "#" + "  #".join(parts or ["No movers yet"])
    global movers_msg, movers_at
    # only restart the scrolling line when movers change (or once a minute),
    # otherwise 5-second refreshes would keep resetting it
    if msg != movers_msg or time.monotonic() - movers_at > 60:
        movers_msg, movers_at = msg, time.monotonic()
        port_ticker.set(msg + stamp())


# ------------------------------------------------------------- markets
# NASDAQ / S&P 500: FMP (financialmodelingprep.com), public API, free key, 250 calls/day.
# SENSEX / NIFTY 50: read from Yahoo Finance's chart data feed (unofficial - it can
# change or start refusing requests). Nothing here uses your Kite account.
FMP_KEY = os.getenv("FMP_API_KEY") or ""
FMP_URL = "https://financialmodelingprep.com/stable/quote?symbol=%s&apikey=%s"
mkt_notes = {}                # source -> latest problem, shown on the ticker


def group_num(v):
    s = "%.2f" % abs(v)
    whole, frac = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    return ("-" if v < 0 else "") + whole + "." + frac


def show_index(i, last, change, pct, is_open):
    mkt_val[i].text = group_num(last)
    mkt_chg[i].text = "%+.2f  %+.2f%%" % (change, pct)
    mkt_chg[i].color = GREEN if change >= 0 else RED
    mkt_state[i].text = "OPEN" if is_open else "CLOSED"
    mkt_state[i].color = GREEN if is_open else GREYS[6]
    th_index(i, last, change, pct, is_open)
    DATA.setdefault("mkt", {})[i] = (last, change, pct, is_open)


def mkt_ticker_refresh():
    notes = ["#" + n for n in mkt_notes.values() if n]
    mkt_ticker.set("  ".join(notes or ["#India: Yahoo Finance  #USA: Financial Modeling Prep"]) + stamp())


def get_fmp(which):
    """which: 'in' or 'us' - one request per index (works on the free plan)."""
    if not FMP_KEY:
        mkt_notes["fmp"] = "Add FMP_API_KEY to settings.toml (free key from financialmodelingprep.com)"
        mkt_ticker_refresh()
        return
    problems = []
    is_open = market_open() if which == "in" else us_market_open()
    for i, ix in enumerate(INDICES):
        if ix["mkt"] != which:
            continue
        with requests.get(FMP_URL % (ix["fmp"].replace("^", "%5E"), FMP_KEY), timeout=NET_TIMEOUT) as r:
            d = r.json()
        q = d[0] if isinstance(d, list) and d else None
        if not q or "price" not in q:
            msg = d.get("Error Message") if isinstance(d, dict) else "no data"
            problems.append("%s: %s" % (ix["name"], (msg or "no data")[:70]))
            show_index_error(i, "no data from FMP")
            continue
        pct = q.get("changePercentage", q.get("changesPercentage", 0)) or 0
        show_index(i, q["price"], q.get("change", 0) or 0, pct, is_open)
    mkt_notes["fmp_" + which] = "  #".join(problems)
    mkt_ticker_refresh()


YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=1d"
YAHOO_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
             "Accept": "application/json"}


def get_yahoo_india():
    problems = []
    is_open = market_open()
    for i, ix in enumerate(INDICES):
        if "yahoo" not in ix:
            continue
        status = None
        try:
            with requests.get(YAHOO_URL % ix["yahoo"], headers=YAHOO_HDR, timeout=NET_TIMEOUT) as r:
                status = r.status_code
                d = r.json() if status == 200 else {}
            meta = d["chart"]["result"][0]["meta"]
            last = meta["regularMarketPrice"]
            prev = meta.get("chartPreviousClose") or meta.get("previousClose") or last
        except Exception as e:  # noqa: BLE001
            if status is None and _net_error(e):
                raise                  # network trouble: keep the last values, let safe() notice
            why = ("HTTP %s" % status) if status not in (None, 200) else repr(e)[:40]
            problems.append("%s: Yahoo %s" % (ix["name"], why))
            show_index_error(i, "no data (Yahoo)")
            continue
        show_index(i, last, last - prev, (last - prev) / prev * 100 if prev else 0, is_open)
    mkt_notes["yahoo"] = "  #".join(problems)
    mkt_ticker_refresh()


def us_market_open():
    """NYSE hours, approximately (13:30-21:00 UTC covers summer and winter)."""
    t = time.localtime(time.time() - utc_offset)
    mins = t.tm_hour * 60 + t.tm_min
    return t.tm_wday < 5 and 13 * 60 + 30 <= mins <= 21 * 60


# ------------------------------------------------------------- cricket
# You can follow several matches (picked at /cricket, or CRICKET_TEAM, comma separated);
# the cricket screen cycles through the ones in the live feed, CRICKET_MATCH_SECONDS each.
CRIC_MAX = 6
CRIC_MATCH_SECONDS = max(3, int(os.getenv("CRICKET_MATCH_SECONDS") or "8"))
CRIC_GONE_SECS = 30 * 60    # a followed match out of the feed this long has finished: forget it
CRIC_CFG = "CRICKET_MATCHES" if CRIC_RSS else "CRICKET_MATCHES_" + CRIC_SOURCE.upper()   # ids differ per source
cric_ids = [i.strip() for i in (cfg(CRIC_CFG) or "").split(",") if i.strip()][:CRIC_MAX]
cric_id = cric_ids[0] if cric_ids else None     # the one on screen now
cric_items = {}         # id -> latest feed item (RSS), match (cricapi) or followed match read (Cricbuzz)
cric_details = {}       # id -> overs/batters from Cricinfo (RSS source)
cric_detail_at = {}     # id -> when those were fetched
cric_gone = {}          # id -> when a followed match was first missing from the feed
cric_dropped = set()    # matches you stopped following: CRICKET_TEAM won't add them back
cric_ended = False
cric_hits = ""


def cric_get(path):
    global cric_hits
    url = CRIC_API + path + ("&" if "?" in path else "?") + "apikey=" + CRIC_KEY
    with requests.get(url, timeout=NET_TIMEOUT) as r:
        d = r.json()
    info = d.get("info") or {}
    if "hitsToday" in info:
        cric_hits = "%s/%s" % (info.get("hitsToday"), info.get("hitsLimit", "?"))
    if d.get("status") != "success":
        raise RuntimeError(d.get("reason") or d.get("status") or "cricket API error")
    return d["data"]


def short_name(m, team):
    for ti in m.get("teamInfo") or []:
        if ti.get("name") == team and ti.get("shortname"):
            return ti["shortname"].upper()[:5]
    return team[:3].upper()


def show_match(m):
    global cric_ended
    DATA["cb"] = None
    cric_ended = bool(m.get("matchEnded"))
    started = bool(m.get("matchStarted"))
    lbl_cname.text = (m.get("name") or "")[:52]
    lbl_ctype.text = (m.get("matchType") or "").upper()
    if cric_ended:
        lbl_clive.text, lbl_clive.color = "RESULT", GREYS[5]
    elif started:
        lbl_clive.text, lbl_clive.color = "LIVE", RED
    else:
        lbl_clive.text, lbl_clive.color = "UPCOMING", GREYS[5]

    teams = (m.get("teams") or ["Team 1", "Team 2"])[:2]
    scores = m.get("score") or []
    batting = None
    for i, team in enumerate(teams):
        inns = []
        for sc in scores:
            if (sc.get("inning") or "").lower().startswith(team.lower()):
                inns.append(sc)
                batting = i if sc is scores[-1] else batting
        txt = []
        for sc in inns:
            r, w = sc.get("r", 0), sc.get("w", 0)
            txt.append("%d" % r if w >= 10 else "%d/%d" % (r, w))
        cric_team[i].text = short_name(m, team)
        cric_score[i].text = " & ".join(txt) if txt else "-"
        last = inns[-1] if inns else None
        cric_overs[i].text = ("%s ov" % last.get("o")) if last else team[:24]
    for i in range(len(teams)):
        live = (batting == i) and started and not cric_ended
        cric_team[i].color = GREYS[0] if live else GREYS[3]
        cric_score[i].color = GREYS[0] if live else GREYS[3]
        if live:
            cric_overs[i].text += "  BATTING"
        th_team(i, teams[i], live)
    cric_ticker.set("#%s  #%s  #API hits today %s" % (
        m.get("status") or "", m.get("venue") or "", cric_hits) + stamp())


cb_list_cache = [0.0, None]     # (when, matches): Cricbuzz's list page is big, keep it a while


def cric_feed():
    """Every current match: the Cricinfo live feed, Cricbuzz's live-scores page or one cricapi call."""
    if CRIC_CB:
        now = time.monotonic()
        if cb_list_cache[1] is None or now - cb_list_cache[0] > 120:
            cb_list_cache[:] = [now, cb_list()]
        return cb_list_cache[1]
    return rss_items() if CRIC_RSS else cric_get("currentMatches?offset=0")


def get_cricket():
    if CRIC_CB:                 # Cricbuzz: one followed match at a time
        mid = cb_due(time.monotonic(), True) or cric_id
        if mid:
            cb_fetch(mid)
    else:
        cric_update(cric_feed())


def cric_save():
    CFG[CRIC_CFG] = ",".join(cric_ids)
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        log_err("saving cricket matches failed: %r" % (e,))


def cric_shown_ids():
    """Followed matches that are in the feed, in the order you picked them."""
    return [i for i in cric_ids if i in cric_items]


def cric_any_live():
    return any(not cric_items[i].get("matchEnded") for i in cric_shown_ids())


def cric_dwell():
    """Long enough on the cricket screen to show every followed match once."""
    n = len(cric_shown_ids())
    return max(SCREEN_SECONDS, n * CRIC_MATCH_SECONDS) if n > 1 else None


def cric_title(m):
    return m.get("title") or m.get("name") or "?"


def cric_add(mid, show=False):
    global cric_id
    if mid not in cric_ids:
        if len(cric_ids) >= CRIC_MAX:
            return False
        cric_ids.append(mid)
    cric_dropped.discard(mid)
    cric_gone.pop(mid, None)
    if show or cric_id not in cric_shown_ids():
        cric_id = mid
    return True


def cric_remove(mid):
    global cric_id
    if mid in cric_ids:
        cric_ids.remove(mid)
    cric_dropped.add(mid)
    for d in (cric_details, cric_detail_at, cric_gone):
        d.pop(mid, None)
    if cric_id == mid:
        cric_id = None


def cric_update(items):
    """A fresh feed: keep it, forget followed matches that left it long ago, redraw."""
    global cric_others
    now = time.monotonic()
    if CRIC_CB:                 # the list is only for picking; scores come from cb_fetch()
        cric_render()
        return
    cric_items.clear()
    for it in items:
        if it.get("id"):
            cric_items[it["id"]] = it
    gone = False
    for mid in list(cric_ids):
        if mid in cric_items:
            cric_gone.pop(mid, None)
        elif now - cric_gone.setdefault(mid, now) > CRIC_GONE_SECS:
            cric_ids.remove(mid)
            for d in (cric_details, cric_detail_at, cric_gone):
                d.pop(mid, None)
            gone = True
    if gone:
        cric_save()
    if CRIC_RSS:
        cric_others = "  ".join(["#" + it["title"].replace(" *", "*")
                                 for it in items if it.get("id") not in cric_ids][:6])
    cric_render()


def cric_render():
    """Draw the followed match that's on screen (or the first one still in the feed)."""
    global cric_id, cric_item, cric_detail, cric_ended
    ids = cric_shown_ids()
    waiting = CRIC_CB and cric_id in cric_ids and cric_id not in cric_items and cric_id not in cric_gone
    if cric_id not in ids and not waiting:
        cric_id = ids[0] if ids else (cric_ids[0] if cric_ids else None)
    lbl_cpage.text = ("%d/%d" % (ids.index(cric_id) + 1, len(ids))) if len(ids) > 1 and cric_id in ids else ""
    if not cric_id:
        cric_item, cric_detail = None, {}
        lbl_cname.text = "No match selected"
        lbl_clive.text = ""
        cric_ticker.set("#Pick matches at http://%s:%d/cricket" % (MY_IP, LOGIN_PORT))
        return
    m = cric_items.get(cric_id)
    if m is None and CRIC_CB and cric_id not in cric_gone:
        err = cb_err.get(cric_id)
        lbl_cname.text = ("Cricbuzz: %s - retrying" % err) if err else "Loading the score from Cricbuzz..."
        if err:
            cric_ticker.set("#Couldn't read the score from Cricbuzz (%s) - retrying  #Details: http://%s:%d/cricket/debug"
                            % (err, MY_IP, LOGIN_PORT))
        return
    if m is None:                       # every followed match has left the feed
        cric_item, cric_ended = None, True
        lbl_clive.text, lbl_clive.color = "FINISHED", GREYS[5]
        cric_ticker.set("#%s left the live feed (finished?)  %s" % (
            "Your matches have" if len(cric_ids) > 1 else "This match has", cric_others))
        return
    if CRIC_CB:
        show_cb(m)
    elif CRIC_RSS:
        cric_item = m
        cric_detail = cric_details.get(cric_id) or {}
        show_rss(m)
        cric_tick()
    else:
        show_match(m)


def cric_next():
    """Next followed match (the screen does this every CRIC_MATCH_SECONDS, BOOT does it now)."""
    global cric_id
    ids = cric_shown_ids()
    if len(ids) < 2:
        return
    cric_id = ids[(ids.index(cric_id) + 1) % len(ids)] if cric_id in ids else ids[0]
    cric_render()


def auto_pick():
    """CRICKET_TEAM (one team or several, comma separated): follow their current matches."""
    teams = [t.strip() for t in CRIC_TEAM.split(",") if t.strip()]
    items = cric_feed()
    added = False
    for m in items:
        names = (m.get("title") or " ".join(m.get("teams") or [])).lower() + " " + m.get("link", "")
        mid = m.get("id")
        if (mid and mid not in cric_ids and mid not in cric_dropped and not m.get("matchEnded")
                and any(t in names for t in teams) and len(cric_ids) < CRIC_MAX):
            cric_ids.append(mid)
            added = True
    if added:
        cric_save()
    cric_update(items)


# ---- ESPNcricinfo RSS source
def _tag(chunk, name):
    a = chunk.find("<" + name)
    if a < 0:
        return ""
    a = chunk.find(">", a) + 1
    b = chunk.find("</" + name + ">", a)
    v = chunk[a:b].strip()
    if v.startswith("<![CDATA["):
        v = v[9:-3]
    for x, y in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'),
                 ("&#39;", "'"), ("&apos;", "'")):
        v = v.replace(x, y)
    return v.strip()


def _match_id(link):
    """Numeric match id from a Cricinfo link (last run of digits)."""
    digits, best = "", ""
    for ch in link:
        if ch.isdigit():
            digits += ch
        else:
            if len(digits) >= 4:
                best = digits
            digits = ""
    if len(digits) >= 4:
        best = digits
    return best or link


def rss_items():
    hdr = {"User-Agent": "Mozilla/5.0 (T-Display-S3 desk scoreboard; RSS reader)"}
    with requests.get(RSS_URL, headers=hdr, timeout=NET_TIMEOUT) as r:
        xml = r.text
    items = []
    for chunk in xml.split("<item")[1:]:
        title = _tag(chunk, "title") or _tag(chunk, "description")
        link = _tag(chunk, "link") or _tag(chunk, "guid")
        if title:
            items.append({"id": _match_id(link), "title": title, "link": link,
                          "desc": _tag(chunk, "description")})
    return items


def abbrev(team):
    words = [w for w in team.replace("-", " ").split() if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:3].upper()
    return "".join(w[0] for w in words if w[0].isalpha()).upper()[:4]


def split_overs(side):
    """'India 187/5 (18.3 ov) *' -> ('India 187/5 *', '18.3 ov')"""
    a = side.find("(")
    b = side.find(")", a + 1)
    if a >= 0 and b > a and "ov" in side[a:b]:
        return side[:a] + side[b + 1:], side[a + 1:b].strip()
    return side, ""


def parse_side(side):
    """'India 187/5 *' -> ('India', '187/5', True)"""
    batting = "*" in side
    toks = side.replace("*", " ").split()
    idx = len(toks)
    for i, t in enumerate(toks):
        core = t.replace("/", "").replace("d", "").replace("&", "")
        if i > 0 and core.isdigit():
            idx = i
            break
    return " ".join(toks[:idx]), " ".join(toks[idx:]), batting


def show_rss(item):
    global cric_ended
    cric_ended = False
    title = item["title"]
    sides = None
    for sep in (" v ", " vs ", " V "):
        if sep in title:
            sides = title.split(sep, 1)
            break
    lbl_ctype.text = "CRICINFO"
    lbl_cname.text = title[:52]
    if not sides:
        for i in range(2):
            cric_team[i].text, cric_score[i].text, cric_overs[i].text = "", "", ""
        cric_team[0].text = "?"
        lbl_clive.text = ""
        th_team(0, "", False)
        th_team(1, "", False)
        return
    any_bat = False
    names = []
    for i in range(2):
        side, overs = split_overs(sides[i])
        team, score, bat = parse_side(side)
        names.append(team)
        any_bat = any_bat or bat
        cric_team[i].text = abbrev(team)
        cric_score[i].text = score or "-"
        known = cric_detail.get("info") or {}
        info = known.get(team.lower()) or known.get(abbrev(team).lower()) or overs or team[:24]
        cric_overs[i].text = info + ("  BATTING" if bat else "")
        cric_team[i].color = cric_score[i].color = GREYS[0] if bat else GREYS[3]
        th_team(i, team, bat)
    lbl_clive.text, lbl_clive.color = ("LIVE", RED) if any_bat else ("", GREYS[5])
    lbl_cname.text = cric_detail.get("batters") or (names[0] + " v " + names[1])[:52]


cric_others = ""


def cric_tick():
    t = time.localtime()
    head = ("#" + cric_detail["status"] + "  ") if cric_detail.get("status") else ""
    cric_ticker.set("%s#Updated %02d:%02d:%02d  %s  #Data: ESPNcricinfo" % (
        head, t.tm_hour, t.tm_min, t.tm_sec, cric_others))


# ---- per-match details (overs, batters) from Cricinfo's JSON pages
CI_API = "https://hs-consumer-api.espncricinfo.com/v1/pages/match/home?lang=en&matchId=%s%s"
CI_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
          "Accept": "application/json", "Origin": "https://www.espncricinfo.com",
          "Referer": "https://www.espncricinfo.com/"}
cric_item = None
cric_detail = {}          # {"info": {0: "18.3/20 ov", 1: ...}, "batters": "...", "status": "..."}
cric_debug = {}           # what the last attempt saw, for /cricket/debug


def _series_id(link):
    """.../series/some-name-1445348/... -> '1445348' (None if the link has no series)."""
    i = link.find("/series/")
    if i < 0:
        return None
    seg = link[i + 8:].split("/")[0]
    tail = seg.split("-")[-1]
    return tail if tail.isdigit() else None


def _balanced(body, key, start=0):
    """Return the JSON object/array that follows `key` in body (as text), or None."""
    i = body.find(key, start)
    if i < 0:
        return None
    j = i + len(key)
    while j < len(body) and body[j] in " :\r\n\t":
        j += 1
    if j >= len(body) or body[j] not in "{[":
        return None
    depth, in_str, esc = 0, False, False
    for k in range(j, min(len(body), j + 60000)):
        ch = body[k]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return body[j:k + 1]
    return None


def _string_after(body, key):
    i = body.find(key)
    if i < 0:
        return ""
    a = body.find('"', i + len(key))
    b = body.find('"', a + 1)
    return body[a + 1:b] if a >= 0 and b > a else ""


def get_cricket_detail(item):
    """Fetch overs + batters for the chosen match. Leaves cric_detail empty on failure."""
    import json
    global cric_detail
    cric_detail_at[item["id"]] = time.monotonic()      # tried now (even if it fails)
    sid = _series_id(item["link"])
    url = CI_API % (item["id"], ("&seriesId=" + sid) if sid else "")
    cric_debug.clear()
    cric_debug.update({"url": url, "rss_title": item["title"], "rss_desc": item.get("desc", ""),
                       "rss_link": item["link"]})
    body_parts, size = [], 0
    with requests.get(url, headers=CI_HDR, timeout=NET_TIMEOUT) as r:
        cric_debug["status"] = r.status_code
        if r.status_code != 200:
            return                     # keep what we had for this match
        for chunk in r.iter_content(chunk_size=4096):
            body_parts.append(chunk)
            size += len(chunk)
            if size > 700000:              # safety cap
                break
    body = _text(b"".join(body_parts))
    del body_parts
    cric_debug["bytes"] = size
    found = {}
    # team scores + overs ("scoreInfo") from the match object
    m = body.find('"match":')
    teams_txt = _balanced(body, '"teams":', m if m >= 0 else 0)
    info = {}
    if teams_txt:
        found["teams"] = teams_txt[:300]
        try:
            for t in json.loads(teams_txt)[:2]:
                si = t.get("scoreInfo") or ""
                if not si:
                    continue
                si = si if "ov" in si else si + " ov"
                tm = t.get("team") or {}
                for key in ("name", "longName", "abbreviation", "shortName"):
                    if tm.get(key):
                        info[tm[key].lower()] = si
        except Exception as e:  # noqa: BLE001
            found["teams_err"] = repr(e)
    # batters at the crease
    batters = ""
    lp = _balanced(body, '"livePerformance":')
    if lp:
        found["livePerformance"] = lp[:300]
        try:
            bats = json.loads(lp).get("batsmen") or []
            parts = []
            for b in bats[:2]:
                pl = b.get("player") or {}
                name = pl.get("name") or pl.get("longName") or "?"
                star = "*" if b.get("currentType") == 1 or b.get("isStriker") else ""
                parts.append("%s %s%s(%s)" % (name.split()[-1], b.get("runs", "?"), star,
                                               b.get("balls", "?")))
            batters = "   ".join(parts)
        except Exception as e:  # noqa: BLE001
            found["livePerformance_err"] = repr(e)
    status = _string_after(body, '"statusText":')
    cric_debug["found"] = found
    del body
    cric_details[item["id"]] = {"info": info, "batters": batters, "status": status}
    if item["id"] == cric_id:
        cric_detail = cric_details[item["id"]]
        show_rss(item)                 # redraw now with overs + batters
        cric_tick()


# ---- Cricbuzz source (CRICKET_SOURCE = "cricbuzz", the default)
# Each followed match is read from the JSON behind Cricbuzz's own match page:
# score, overs, both batters, the bowler, run rates, recent balls, status.
# The list of matches to pick from comes from the links on its live-scores page.
# match data: the newer mcenter addresses first ("hcomm" serves some leagues "comm" doesn't);
# the old commentary address now often answers with the web page instead of data
CB_MATCH_URLS = ("https://www.cricbuzz.com/api/mcenter/comm/%s",
                 "https://www.cricbuzz.com/api/mcenter/hcomm/%s",
                 "https://www.cricbuzz.com/api/cricket-match/commentary/%s")
CB_LIST_URL = "https://www.cricbuzz.com/cricket-match/live-scores"
CB_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
          "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
          "Referer": "https://www.cricbuzz.com/"}


def _cb_get(url, cap):
    """Body of a Cricbuzz page as text (at most `cap` bytes), and the HTTP status."""
    parts, size = [], 0
    with requests.get(url, headers=CB_HDR, timeout=NET_TIMEOUT) as r:
        status = r.status_code
        if status == 200:
            for chunk in r.iter_content(chunk_size=4096):
                parts.append(chunk)
                size += len(chunk)
                if size >= cap:
                    break
    body = _text(b"".join(parts))
    del parts
    return status, body


def _cb_slug_title(slug):
    """'ind-vs-aus-3rd-t20i-australia-tour-of-india-2026' -> 'IND vs AUS 3rd T20I Australia tour of India 2026'."""
    words = [w for w in slug.split("-") if w]
    out = []
    for n, w in enumerate(words):
        near_vs = "vs" in words[max(0, n - 1):n + 2] and w != "vs"
        if w == "vs" or w in ("of", "the", "and", "in"):
            out.append(w)
        elif near_vs or w in ("odi", "t20i", "t20", "t10", "wt20i", "wodi"):
            out.append(w.upper())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)[:90]


def _cb_links(buf, items, seen):
    """Pick /live-cricket-scores/<id>/<slug> links out of `buf` into `items`.
    Returns where to keep reading from (an unfinished link stays for the next chunk)."""
    key = "/live-cricket-scores/"
    i, done = 0, 0
    while len(items) < 40:
        i = buf.find(key, i)
        if i < 0:
            break
        j = i + len(key)
        gt = buf.find(">", j)
        if gt < 0:                       # the tag goes on in the next chunk
            return max(0, i - 1500)
        k = j
        while k < len(buf) and buf[k].isdigit():
            k += 1
        mid, slug = buf[j:k], ""
        if buf[k:k + 1] == "/":
            e = k + 1
            while e < gt and buf[e] not in "\"'?#< >\\":
                e += 1
            slug = buf[k + 1:e]
        i, done = gt, gt
        if not mid or mid in seen:
            continue
        seen.add(mid)
        a = buf.rfind("<a", 0, j)        # the link's title="..." if it has one
        title = ""
        if a >= 0 and gt - a < 1500:
            t = buf.find('title="', a, gt)
            if t >= 0:
                title = buf[t + 7:buf.find('"', t + 7, gt)]
        title = _tagless(title).replace(" - Live Cricket Score, Commentary", "").strip()
        items.append({"id": mid, "title": title or _cb_slug_title(slug) or ("Match " + mid),
                      "link": "https://www.cricbuzz.com/live-cricket-scores/%s/%s" % (mid, slug)})
    return max(done, len(buf) - 1600)


def cb_list():
    """Matches on Cricbuzz's live-scores page (live, recent and coming up):
    [{"id", "title", "link"}]. The page is read in small pieces, never whole."""
    items, seen, tail, size = [], set(), "", 0
    with requests.get(CB_LIST_URL, headers=CB_HDR, timeout=NET_TIMEOUT) as r:
        status = r.status_code
        cric_debug["list_status"] = status
        if status != 200:
            raise RuntimeError("Cricbuzz list HTTP %d" % status)
        t0 = time.monotonic()
        for chunk in r.iter_content(chunk_size=4096):
            dog()
            size += len(chunk)
            buf = tail + _text(chunk)
            tail = buf[_cb_links(buf, items, seen):]
            if size > 1200000 or len(items) >= 40 or time.monotonic() - t0 > 15:
                break
    cric_debug["list_bytes"] = size
    cric_debug["list_found"] = len(items)
    return items


def _cb_overs(o):
    """Cricbuzz overs 18.3 -> '18.3', 19.6 -> '20' (it uses .6 for a finished over)."""
    try:
        o = float(o)
    except (TypeError, ValueError):
        return ""
    whole = int(o)
    balls = int(round((o - whole) * 10))
    if balls >= 6:
        whole, balls = whole + 1, 0
    return ("%d.%d" % (whole, balls)) if balls else ("%d" % whole)


def _cb_bat(b):
    if not b or not b.get("batName"):
        return ""
    return "%s %s(%s)" % (b["batName"].split()[-1], b.get("batRuns", 0), b.get("batBalls", 0))


def _cb_json(url):
    """Read one Cricbuzz data address in small pieces and pull out its "matchHeader" and
    "miniscore" objects (as text), stopping as soon as both are in - the long commentary
    list that comes with them is never kept. Anything that isn't JSON isn't read at all."""
    want = {'"matchHeader":': None, '"miniscore":': None}
    buf, size, first = "", 0, ""
    t0 = time.monotonic()
    with requests.get(url, headers=CB_HDR, timeout=NET_TIMEOUT) as r:
        status = r.status_code
        ctype = (r.headers.get("content-type") or "").lower()
        if status != 200 or "json" not in ctype:
            return status, ctype, None, None, 0, ""
        for chunk in r.iter_content(chunk_size=4096):
            dog()
            size += len(chunk)
            buf += _text(chunk)
            if not first:
                first = buf[:120]
            keep = len(buf) - 40                     # a key cut in two waits for the next piece
            for key in want:
                if want[key] is not None:
                    continue
                at = buf.find(key)
                if at < 0:
                    continue
                j = at + len(key)
                while j < len(buf) and buf[j] in " \r\n\t":
                    j += 1
                if j < len(buf) and buf[j] not in "{[":
                    want[key] = "{}"                 # null: not there for this match
                    continue
                obj = _balanced(buf, key, at)
                if obj is not None:
                    want[key] = obj
                elif len(buf) - at > 150000:
                    want[key] = "{}"                 # far too big: give up on it
                else:
                    keep = min(keep, at)             # not finished yet: keep it
            if (want['"matchHeader":'] is not None and want['"miniscore":'] is not None) or \
                    size > 600000 or time.monotonic() - t0 > 12:
                break                                # got both, or too big / too slow: stop here
            buf = buf[max(0, keep):]
    return status, ctype, want['"matchHeader":'], want['"miniscore":'], size, first


def cb_parse(mid, head_txt, mini_txt):
    """The bits of Cricbuzz's match data the screen needs."""
    import json
    head = json.loads(head_txt or "{}") or {}
    mini = json.loads(mini_txt or "{}") or {}
    teams = []
    for k in ("team1", "team2"):
        t = head.get(k) or {}
        teams.append((t.get("id"), t.get("name") or "?", (t.get("shortName") or t.get("name") or "?")[:5].upper()))
    state = head.get("state") or (mini.get("matchScoreDetails") or {}).get("state") or ""
    inns = []
    wkts = 0
    for s in (mini.get("matchScoreDetails") or {}).get("inningsScoreList") or []:
        w = s.get("wickets", 0) or 0
        wkts += min(w, 10)
        txt = ("%s" % s.get("score", 0)) if w >= 10 else "%s/%s%s" % (s.get("score", 0), w,
                                                                     "d" if s.get("isDeclared") else "")
        inns.append((s.get("inningsId", 0), s.get("batTeamId"), txt, _cb_overs(s.get("overs"))))
    inns.sort(key=lambda x: x[0] or 0)
    bat = (mini.get("batTeam") or {}).get("teamId")
    if not inns and bat is not None and (mini.get("batTeam") or {}).get("teamScore") is not None:
        bt = mini["batTeam"]
        w = bt.get("teamWkts", 0) or 0
        wkts = min(w, 10)
        inns.append((mini.get("inningsId", 1), bat, ("%s" % bt["teamScore"]) if w >= 10 else
                     "%s/%s" % (bt["teamScore"], w), _cb_overs(mini.get("overs"))))
    striker = _cb_bat(mini.get("batsmanStriker"))
    other = _cb_bat(mini.get("batsmanNonStriker"))
    batters = "   ".join([p for p in (striker.replace("(", "*(", 1) if striker else "", other) if p])
    b = mini.get("bowlerStriker") or {}
    bowler = ("%s %s-%s-%s-%s" % (b["bowlName"].split()[-1], _cb_overs(b.get("bowlOvs")), b.get("bowlMaidens", 0),
                                  b.get("bowlRuns", 0), b.get("bowlWkts", 0))) if b.get("bowlName") else ""
    rates = []
    if mini.get("currentRunRate"):
        rates.append("CRR %.2f" % float(mini["currentRunRate"]))
    if mini.get("requiredRunRate"):
        rates.append("RRR %.2f" % float(mini["requiredRunRate"]))
    st = state.lower()
    return {"id": mid, "state": state, "matchEnded": st in ("complete", "abandon", "abandoned", "no result"),
            "started": st not in ("preview", "upcoming", "toss", ""),
            "title": "%s v %s, %s" % (teams[0][1], teams[1][1], head.get("matchDescription") or ""),
            "format": (head.get("matchFormat") or "").upper(), "status": head.get("status") or mini.get("status") or "",
            "teams": teams, "inns": inns, "bat": bat, "batters": batters, "bowler": bowler,
            "rates": "  ".join(rates), "wkts": wkts, "recent": (mini.get("recentOvsStats") or "").strip(),
            "last": mini.get("lastWicket") or ""}


cb_err = {}             # id -> why the last Cricbuzz read failed
cric_wkts = {}          # id -> wickets fallen so far, for the wicket siren
cb_src = {}             # id -> which of CB_MATCH_URLS last had its data


def cb_fetch(mid):
    """Read one followed match from Cricbuzz and redraw."""
    now = time.monotonic()
    cric_detail_at[mid] = now                      # tried now, even if it fails
    order = list(range(len(CB_MATCH_URLS)))
    if mid in cb_src:                              # the address that worked last time first
        order.remove(cb_src[mid])
        order.insert(0, cb_src[mid])
    tried, d, why = [], None, ""
    for k in order:
        url = CB_MATCH_URLS[k] % mid
        status, ctype, head_t, mini_t, size, first = _cb_json(url)
        note = {"url": url, "status": status, "type": ctype, "bytes": size, "start": first,
                "matchHeader": bool(head_t and head_t != "{}"), "miniscore": bool(mini_t and mini_t != "{}")}
        tried.append(note)
        if head_t and head_t != "{}":
            try:
                d = cb_parse(mid, head_t, mini_t)
            except Exception as e:  # noqa: BLE001
                note["parse_error"] = repr(e)
            if d:
                cb_src[mid] = k
                break
        why = ("HTTP %d" % status) if status != 200 else ("a web page, not data" if "json" not in ctype
                                                           else "no score in the reply")
    cric_debug.clear()
    cric_debug["tried"] = tried
    cb_err.pop(mid, None)
    if d:
        cric_items[mid] = d
        cric_debug["parsed"] = d
        seen = cric_wkts.get(mid)                # wickets so far (the most ever seen: a glitch can't re-trigger)
        cric_wkts[mid] = max(seen or 0, d["wkts"])
        if seen is not None and d["wkts"] > seen and d["started"] and not d["matchEnded"]:
            led_event("wicket")
            if buzz_on("BUZZ_WICKET"):
                beep("wicket")
        if d["matchEnded"]:
            cric_gone.setdefault(mid, now)
        else:
            cric_gone.pop(mid, None)
    else:                       # blocked, down or changed: keep the match, say why, retry
        cb_err[mid] = why or "no answer"
    if now - cric_gone.get(mid, now) > CRIC_GONE_SECS and mid in cric_ids:
        cric_ids.remove(mid)
        for dct in (cric_details, cric_detail_at, cric_gone, cric_items):
            dct.pop(mid, None)
        cric_save()
    cric_render()
    if not d:
        raise RuntimeError("Cricbuzz match %s: %s" % (mid, cb_err[mid]))


def cb_due(now, on_screen):
    """The followed match most in need of a refresh (None if none is due).
    The one on screen goes first when it has never been read."""
    if cric_id in cric_ids and cric_id not in cric_detail_at:
        return cric_id
    best, best_age = None, 0.0
    for mid in cric_ids:
        d = cric_items.get(mid)
        age = now - cric_detail_at.get(mid, -1e9)
        if mid in cb_err:
            need = 45
        elif d and d["matchEnded"]:
            need = 600
        elif d and not d["started"]:
            need = 300
        elif on_screen:
            need = 20 if mid == cric_id else 30
        else:
            need = CRIC_EVERY * 4
        if age > need and age > best_age:
            best, best_age = mid, age
    return best


def show_cb(d):
    """Draw a Cricbuzz match on the cricket screen (both looks)."""
    global cric_ended
    DATA["cb"] = d
    cric_ended = d["matchEnded"]
    st = d["state"].lower()
    lbl_ctype.text = d["format"] or "CRICBUZZ"
    if cric_ended:
        lbl_clive.text, lbl_clive.color = "RESULT", GREYS[5]
    elif st == "in progress":
        lbl_clive.text, lbl_clive.color = "LIVE", RED
    elif d["started"]:
        lbl_clive.text, lbl_clive.color = d["state"].upper()[:9], GREYS[5]   # STUMPS, TEA, INNINGS...
    else:
        lbl_clive.text, lbl_clive.color = "UPCOMING", GREYS[5]
    for i, (tid, name, short) in enumerate(d["teams"]):
        mine = [x for x in d["inns"] if x[1] == tid]
        batting = tid is not None and tid == d["bat"] and not cric_ended and d["started"]
        cric_team[i].text = short
        cric_score[i].text = " & ".join(x[2] for x in mine) or "-"
        cric_overs[i].text = (("%s ov" % mine[-1][3]) if mine and mine[-1][3] else name[:24]) + \
            ("  BATTING" if batting else "")
        cric_team[i].color = cric_score[i].color = GREYS[0] if batting else GREYS[3]
        th_team(i, name, batting)
    lbl_cname.text = (d["batters"] or d["title"])[:52]
    parts = [d["status"], d["rates"], ("Bowler " + d["bowler"]) if d["bowler"] else "",
             ("Recent " + d["recent"]) if d["recent"] else "", ("Last wkt " + d["last"]) if d["last"] else ""]
    t = time.localtime()
    cric_ticker.set("#" + "  #".join(p for p in parts if p) +
                    "  #Updated %02d:%02d:%02d  #Data: Cricbuzz" % (t.tm_hour, t.tm_min, t.tm_sec))



# ------------------------------------------------------------- news
NEWS_URL = os.getenv("NEWS_FEED") or "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
NEWS_EVERY = 15 * 60
news_items = []           # [(headline, source)]
news_page = 0
news_at = ""
news_from = "Google News"
news_msg = "Loading headlines..."
NEWS_SECONDS = max(2, int(cfg("NEWS_SECONDS") or "6"))
NEWS_PER_VISIT = max(1, int(cfg("NEWS_PER_VISIT") or "10"))
_ASCII = (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'), ("–", "-"),
          ("—", "-"), ("…", "..."), ("₹", "Rs "), (" ", " "), ("&#39;", "'"),
          ("&quot;", '"'), ("&amp;", "&"))


def plain(t):
    for a, b in _ASCII:
        t = t.replace(a, b)
    return "".join(ch for ch in t if 32 <= ord(ch) < 127)


def wrap2(t, width=48):
    """Split a headline into at most two lines of `width` characters."""
    if len(t) <= width:
        return t, ""
    cut = t.rfind(" ", 0, width + 1)
    cut = cut if cut > 10 else width
    first, rest = t[:cut], t[cut:].strip()
    if len(rest) > width:
        rest = rest[:width - 3].rstrip() + "..."
    return first, rest


NEWS_FALLBACKS = (
    "https://www.thehindu.com/news/national/feeder/default.rss",
    "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
)


def _text(bs):
    """Decode bytes as UTF-8 without ever raising."""
    try:
        return bs.decode("utf-8")
    except Exception:  # noqa: BLE001 - fall back to plain ASCII
        return "".join(chr(c) if c < 128 else " " for c in bs)


def _read_items(url, limit=20):
    """Stream an RSS feed in small chunks and stop after `limit` items,
    so a big feed never has to fit in memory at once."""
    hdr = {"User-Agent": "Mozilla/5.0 (T-Display-S3 desk dashboard; RSS reader)",
           "Accept": "application/rss+xml, application/xml, text/xml"}
    items, buf = [], b""
    with requests.get(url, headers=hdr, timeout=NET_TIMEOUT) as r:
        if r.status_code != 200:
            raise RuntimeError("HTTP %d" % r.status_code)
        for chunk in r.iter_content(chunk_size=2048):
            buf += chunk if isinstance(chunk, bytes) else chunk.encode()
            while True:
                a = buf.find(b"<item")
                b = buf.find(b"</item>", a + 1) if a >= 0 else -1
                if b < 0:
                    if a > 0:
                        buf = buf[a:]          # drop everything before the next item
                    elif a < 0 and len(buf) > 4096:
                        buf = buf[-200:]       # channel header etc.
                    break
                part, buf = _text(buf[a:b]), buf[b + 7:]
                title = plain(_tag(part, "title"))
                src = plain(_tag(part, "source"))
                if src and title.endswith(" - " + src):
                    title = title[:-(len(src) + 3)]
                elif not src and " - " in title and "google" in url:
                    title, src = title.rsplit(" - ", 1)
                if not src:
                    src = "The Hindu" if "thehindu" in url else (
                        "Times of India" if "indiatimes" in url else "")
                if title:
                    items.append((title.strip(), src.strip()))
            if len(items) >= limit:
                break
    return items


def get_news():
    global news_items, news_at, news_page, news_from, news_msg
    errors = []
    net_err = None
    for url in (NEWS_URL,) + NEWS_FALLBACKS:
        try:
            items = _read_items(url, NEWS_COUNT)[:NEWS_COUNT]
        except Exception as e:  # noqa: BLE001
            if _net_error(e):
                net_err = e
            errors.append("%s: %s" % (url.split("/")[2], repr(e)[:40]))
            print("news failed:", errors[-1])
            free_sockets()
            continue
        if items:
            news_items, news_page = items, 0
            news_from = ("Google News" if "google" in url else
                         "The Hindu" if "thehindu" in url else
                         "Times of India" if "indiatimes" in url else url.split("/")[2])
            t = time.localtime()
            news_at = "%02d:%02d" % (t.tm_hour, t.tm_min)
            show_news()
            return
        errors.append("%s: no headlines" % url.split("/")[2])
    if not news_items:
        news_msg = ("News failed: " + errors[0])[:60] if errors else "No headlines right now"
        show_news()
    print("news errors:", errors)
    if net_err is not None:
        raise net_err                  # every source failed and the network looks down


def _put_lines(labels, font, rows, pitch):
    top = NEWS_TOP + (NEWS_BOT - NEWS_TOP - pitch * len(rows)) // 2
    for i, lbl in enumerate(labels):
        lbl.text = rows[i] if i < len(rows) else ""
        lbl.anchored_position = (NEWS_X, top + i * pitch)


def show_news():
    """One big headline at a time, with a progress bar of all of them."""
    n = len(news_items)
    k = news_page % n if n else 0
    for i, seg in enumerate(news_seg):
        seg.color_index = SEG_COLS[0] if (n and i == k) else (SEG_COLS[1] if i < n else SEG_COLS[2])
    if not n:
        lbl_ncount.text = ""
        _put_lines(news_med, F_NEWS2, [], 22)
        _put_lines(news_big, F_NEWS, wrap_px(F_NEWS, news_msg, NEWS_W, 4)[0], 27)
        lbl_nsrc.text = lbl_nfoot.text = ""
        return
    title, src = news_items[k]
    rows, fits = wrap_px(F_NEWS, title, NEWS_W, 4)
    if fits:
        _put_lines(news_med, F_NEWS2, [], 22)
        _put_lines(news_big, F_NEWS, rows, 27)
    else:
        rows, _ = wrap_px(F_NEWS2, title, NEWS_W, 5)
        _put_lines(news_big, F_NEWS, [], 27)
        _put_lines(news_med, F_NEWS2, rows, 22)
    lbl_ncount.text = "%d/%d" % (k + 1, n)
    lbl_nsrc.text = src[:28].upper()
    lbl_nfoot.text = "%s, updated %s" % (news_from, news_at)


def market_open():
    t = time.localtime()
    mins = t.tm_hour * 60 + t.tm_min
    return t.tm_wday < 5 and 9 * 60 + 10 <= mins <= 15 * 60 + 35


def free_sockets():
    """Close finished HTTPS connections so the login page has sockets/RAM."""
    try:
        adafruit_connection_manager.connection_manager_close_all(pool)
    except Exception:  # noqa: BLE001
        pass


net_state = "ok"           # "ok", "nowifi" (Wi-Fi lost) or "noinet" (Wi-Fi fine, internet down)
fail_streak = 0
need_probe = False
refresh_all = False


def _net_error(e):
    """True for errors that smell like 'no network' rather than a bad reply."""
    if isinstance(e, (OSError, getattr(adafruit_requests, "OutOfRetries", OSError))):
        return True
    n = type(e).__name__.lower()
    return "timeout" in n or "connection" in n or "gaierror" in n


ERRLOG = []                 # recent problems, shown on http://<board>:8080/debug


def log_err(msg):
    t = time.localtime()
    line = "%02d:%02d:%02d %s" % (t.tm_hour, t.tm_min, t.tm_sec, msg)
    print(line)
    ERRLOG.append(line[:300])
    del ERRLOG[:-30]


def safe(fn, name, free=True):
    global fail_streak, need_probe
    if net_state != "ok":       # offline: skip instead of freezing on a doomed request
        return False
    dog()
    try:
        fn()
        fail_streak = 0
        return True
    except Exception as e:  # noqa: BLE001 - keep the dashboard running
        log_err("%s failed: %r" % (name, e))
        free_sockets()          # a broken connection: start fresh next time
        if _net_error(e):
            fail_streak += 1
            if fail_streak >= 2:
                need_probe = True   # two network errors in a row: is the internet down?
        return False
    finally:
        dog()
        if free:
            free_sockets()


def internet_ok():
    dog()
    try:
        with requests.get(PROBE_URL, timeout=5) as r:
            return r.status_code in (200, 204)
    except Exception as e:  # noqa: BLE001
        print("internet check failed:", repr(e))
        return False
    finally:
        free_sockets()
        dog()


# offline badge, one per screen (bottom-left; on the clock screen under the day bar)
net_badges = []
for _name, _grp in ALL_SCREENS.items():
    _bx, _by = (182, 153) if _name == "clock" else (6, 148)
    _g = displayio.Group()
    _g.append(RoundRect(_bx, _by, 62, 16, 4, fill=0xC62828))
    _l = Label(terminalio.FONT, text="OFFLINE", color=0xFFFFFF, anchor_point=(0.5, 0.5),
               anchored_position=(_bx + 31, _by + 8))
    _g.append(_l)
    _g.hidden = True
    _grp.append(_g)
    net_badges.append((_g, _l))


def show_badge(msg):
    for g, lbl in net_badges:
        lbl.text = msg or "OFFLINE"
        g.hidden = not msg


offline_since = 0.0
last_reconnect = last_probe = 0.0
reconnect_wait = 10


def set_offline(state, now_m):
    global net_state, offline_since, reconnect_wait
    if net_state == "ok":
        offline_since = now_m
    net_state = state
    reconnect_wait = 10
    show_badge("NO WI-FI" if state == "nowifi" else "OFFLINE")
    net_note("down")
    print("network:", state)


def back_online():
    """Wi-Fi/internet is back: restart the web page if needed and refresh everything."""
    global net_state, fail_streak, refresh_all, MY_IP
    ip = str(wifi.radio.ipv4_address)
    try:                        # the old listening socket died with the Wi-Fi link
        server.stop()
    except Exception:  # noqa: BLE001
        pass
    try:
        server.start(ip, port=LOGIN_PORT)
    except Exception as e:  # noqa: BLE001
        print("web page restart failed:", repr(e))
    if ip != MY_IP:
        print("new IP address:", ip)
        MY_IP = ip
    free_sockets()
    net_state = "ok"
    fail_streak = 0
    refresh_all = True
    show_badge(None)
    net_note("up")
    print("network: back online at", ip)


def net_tick(now_m):
    """Every few seconds: notice outages, reconnect Wi-Fi, check the internet."""
    global need_probe, last_probe, last_reconnect, reconnect_wait, fail_streak
    if not wifi_up():
        if net_state != "nowifi":
            set_offline("nowifi", now_m)
        if now_m - last_reconnect > reconnect_wait:
            last_reconnect = now_m
            reconnect_wait = min(60, reconnect_wait * 2)    # 10 s, 20 s, 40 s, then every minute
            if wifi_try(8):
                back_online()
                return
        if now_m - offline_since > 20 * 60:     # Wi-Fi stack stuck? a clean restart fixes it
            print("no Wi-Fi for 20 min - restarting")
            microcontroller.reset()
        return
    if net_state == "nowifi":                   # Wi-Fi came back by itself
        back_online()
        return
    if need_probe or (net_state == "noinet" and now_m - last_probe > 30):
        need_probe = False
        last_probe = now_m
        if internet_ok():
            fail_streak = 0
            if net_state != "ok":
                back_online()
        elif net_state != "noinet":
            set_offline("noinet", now_m)


# ------------------------------------------------------------- login web page
# Fix for adafruit_httpserver: if a browser opens a connection and closes it
# without sending anything (Chrome "preconnects" do this), recv returns 0 bytes
# and the library loops forever, freezing the whole board. Stop on 0 bytes.
def _recv_headers(self, sock):
    got = b""
    while b"\r\n\r\n" not in got and len(got) < 8192:
        try:
            n = sock.recv_into(self._buffer, len(self._buffer))
        except Exception:  # noqa: BLE001 - timeout or reset
            break
        if not n:
            break
        got += self._buffer[:n]
    return got


def _recv_body(self, sock, got, length):
    while len(got) < length:
        try:
            n = sock.recv_into(self._buffer, len(self._buffer))
        except Exception:  # noqa: BLE001
            break
        if not n:
            break
        got += self._buffer[:n]
    return got[:length]


Server._receive_header_bytes = _recv_headers
Server._receive_body_bytes = _recv_body

server = Server(pool, debug=False)

PAGE = """<!doctype html><html><head><meta name=viewport content="width=device-width">
<title>T-Display</title><style>body{font-family:sans-serif;background:#111;color:#ddd;
padding:24px}a{display:inline-block;background:#387ed1;color:#fff;padding:14px 22px;
border-radius:8px;text-decoration:none;font-size:18px}</style></head><body>
<h2>Zerodha login</h2><p>%s</p>%s</body></html>"""


def unquote(s):
    """Decode %xx escapes and '+' from a URL query value."""
    b = s.replace("+", " ").encode()
    out = bytearray()
    i = 0
    while i < len(b):
        if b[i] == 37 and i + 2 < len(b):
            try:
                out.append(int(b[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(b[i])
        i += 1
    return out.decode()


def find_token(url):
    """Pull request_token out of a pasted Kite redirect address."""
    key = "request_token="
    i = url.find(key)
    if i < 0:
        return None
    tok = url[i + len(key):].split("&")[0].split("#")[0].strip()
    return tok or None


@server.route("/")
def home(request: Request):
    if not KITE_KEY or not KITE_SECRET:
        body = PAGE % ("Add KITE_API_KEY and KITE_API_SECRET to settings.toml first.", "")
    else:
        # Kite hands redirect_params back to the redirect page, which uses
        # "board" to send the login straight back to this board.
        link = ('<a href="https://kite.zerodha.com/connect/login?v=3&api_key=%s'
                '&redirect_params=board%%3D%s%%3A%d">Log in to Kite</a>'
                % (KITE_KEY, MY_IP, LOGIN_PORT))
        form = ('<p style="margin-top:32px">Redirect page didn\'t bring you back? '
                'Copy the full address from the page Kite sent you to and paste it here:</p>'
                '<form action="/kite"><input name=url style="width:100%%;padding:10px">'
                '<p><button style="padding:10px 18px">Send to board</button></p></form>')
        body = PAGE % ("Status: " + kite_status, link + form)
    body = body.replace("</body>", '<p style="margin-top:32px"><a href="/todo">To-do list</a> '
                        '<a href="/stocks">My stocks</a> <a href="/teji">Teji Mandi</a> <a href="/ask">Ask AI</a> <a href="/advisor">Stock advisor</a> <a href="/anim">Animations</a> <a href="/presence">Presence</a> <a href="/desk">Desk time</a> <a href="/room">Room</a> <a href="/leds">LED ring</a> <a href="/settings">Settings</a></p>'
                        '<p style="margin-top:16px"><a href="/cricket" '
                        'style="background:#444">Cricket matches</a></p>'
                        '<p style="margin-top:16px"><a href="/rotate?on=%d" style="background:#444">'
                        'Auto-rotate screens: %s (tap to turn %s)</a></p>'
                        '<p style="margin-top:16px"><a href="/theme" style="background:#444">'
                        'Look: %s (change)</a></p>'
                        '<p style="margin-top:16px"><a href="/pet" style="background:#444">Pet</a> '
                        '<a href="/stat/debug" style="background:#444">Stat feed</a> '
                        '<a href="/debug" style="background:#444">Debug</a></p></body>'
                        % (0 if auto_rotate else 1, "ON" if auto_rotate else "OFF",
                           "off" if auto_rotate else "on", THEME_NAMES[THEME]))
    return Response(request, body, content_type="text/html")


@server.route("/rotate")
def rotate_page(request: Request):
    global auto_rotate, last_switch
    on = request.query_params.get("on", safe=False)
    if on in ("0", "1"):
        set_auto_rotate(on == "1")
    msg = ("Auto-rotate is ON: screens change every %d s (the KEY button still works)." % SCREEN_SECONDS
           if auto_rotate else
           "Auto-rotate is OFF: screens change only when you press the KEY button.")
    link = '<a href="/rotate?on=%d">Turn %s</a> &nbsp; <a href="/" style="background:#444">Back</a>' % (
        0 if auto_rotate else 1, "off" if auto_rotate else "on")
    return Response(request, PAGE.replace("Zerodha login", "Screens") % (msg, link),
                    content_type="text/html")


@server.route("/theme")
def theme_page(request: Request):
    global reboot_at
    name = request.query_params.get("name", safe=False)
    if name in THEMES or name == "default":
        try:
            microcontroller.nvm[0] = THEMES.index(name) + 1 if name in THEMES else 0
            reboot_at = time.monotonic() + 2
            msg = ("Switching to %s. The board restarts in a few seconds."
                   % ("the THEME in settings.toml" if name == "default" else THEME_NAMES[name]))
        except Exception as e:  # noqa: BLE001
            msg = "Couldn't save the choice: %s" % e
    else:
        msg = "Current look: %s%s" % (THEME_NAMES[THEME], " (chosen here)" if THEME_FROM_WEB
                                      else " (from settings.toml)")
    rows = "".join(
        '<p><a href="/theme?name=%s"%s>%s</a> <small>%s%s</small></p>'
        % (t, ' style="background:#2e7d32"' if t == THEME else "", THEME_NAMES[t], THEME_ABOUT[t],
           " &nbsp;<b>(now)</b>" if t == THEME else "") for t in THEME_ORDER)
    links = (rows + '<p><small>The board restarts to switch (about 10 seconds). Retro terminal uses the '
             'pixel fonts in /fonts/px on the board (copy that folder too).</small></p>'
             '<p><a href="/theme?name=default" style="background:#444">Use settings.toml</a>'
             ' &nbsp; <a href="/" style="background:#444">Back</a></p>')
    return Response(request, PAGE.replace("Zerodha login", "Look") % (msg, links),
                    content_type="text/html")


@server.route("/pet")
def pet_page(request: Request):
    if request.query_params.get("feed", safe=False) == "1":
        pet_screen.feed(time.monotonic())
        msg = "Fed %s. Yum!" % PET_NAME
    else:
        h = pet_screen.hours_hungry()
        msg = ("%s hasn't been fed yet." % PET_NAME if not pet_screen.born else
               "%s was fed %s ago (%d meals so far)." % (PET_NAME, _ago(h * 3600), pet_screen.meals))
    return Response(request, PAGE.replace("Zerodha login", PET_NAME) %
                    (msg, '<a href="/pet?feed=1">Feed %s</a> &nbsp; <a href="/" '
                          'style="background:#444">Back</a>' % PET_NAME),
                    content_type="text/html")


@server.route("/debug")
def debug_page(request: Request):
    import gc
    gc.collect()
    try:
        rssi = wifi.radio.ap_info.rssi
    except Exception:  # noqa: BLE001
        rssi = "?"
    info = [
        "Board: %s:%d, Wi-Fi %s dBm, network %s, up %s, free memory %d KB" % (
            MY_IP, LOGIN_PORT, rssi, net_state, _ago(time.monotonic()),
            getattr(gc, "mem_free", lambda: 0)() // 1024),
        "Speed test: " + net_screen.speed_log,
        "Router uptime: " + net_screen.upnp_log,
        "Stat of the day: " + stat_screen.debug.replace("\n", " | ")[:400],
        "",
        "Recent problems (newest last):",
    ] + (ERRLOG or ["none"])
    return Response(request, PAGE.replace("Zerodha login", "Debug") %
                    ("Send a screenshot of this page if something isn't working.",
                     "<pre style='white-space:pre-wrap;font-size:12px'>%s</pre>"
                     '<p><a href="/debug">Refresh</a> &nbsp; <a href="/" style="background:#444">Back</a></p>'
                     % esc("\n".join(info))),
                    content_type="text/html")


@server.route("/stat/debug")
def stat_debug(request: Request):
    p = stat_screen.player()
    return Response(request, PAGE.replace("Zerodha login", "Stat of the day") %
                    ("Player: %s" % (esc(p[1]) if p else "none set"),
                     "<pre style='white-space:pre-wrap'>%s</pre>" % esc(stat_screen.debug)),
                    content_type="text/html")


# ------------------------------------------------------------- settings page
SCREEN_LABELS = {"weather": "Weather", "portfolio": "Portfolio", "heatmap": "Holdings heatmap",
                 "markets": "Markets", "cricket": "Cricket", "stat": "Stat of the day",
                 "news": "News", "trivia": "Trivia", "net": "Internet", "pet": "Pet", "todo": "To-do", "stocks": "My stocks", "ask": "Ask AI", "advisor": "Stock advisor", "teji": "Teji calls", "rebal": "Teji rebalance alert",
                 "clock": "Big clock", "matrix": "Matrix rain", "fire": "Fire", "stars": "Starfield",
                 "plasma": "Aurora", "fireworks": "Fireworks", "mystify": "Mystify", "pipes": "Pipes",
                 "life": "Game of Life", "bounce": "Bouncing clock"}
if TERM:
    SCREEN_LABELS["home"] = "Desk overview"
RESTART_KEYS = ("WEATHER_TOWN", "WEATHER_LAT", "WEATHER_LON", "TRIVIA_SOURCE", "PET_NAME", "NEWS_COUNT")
force_show = None            # the loop switches to this screen on its next pass


def _num(v, lo, hi, default, is_float=False):
    try:
        x = float(v) if is_float else int(float(v))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, x))


def set_order(names):
    """Use a new screen order straight away (and move off a screen that was turned off)."""
    global ORDER, screen, force_show
    cur = ORDER[screen] if 0 <= screen < len(ORDER) else None
    ORDER = parse_order(",".join(names))
    if cur in ORDER:
        screen = ORDER.index(cur)
    else:
        screen = 0
        force_show = ORDER[0]


def apply_cfg():
    """Apply everything that can change without a restart."""
    global SCREEN_SECONDS, auto_rotate, NIGHT, DAY_BRIGHT, NIGHT_BRIGHT, NIGHT_SCREEN, \
        NEWS_SECONDS, NEWS_PER_VISIT, TRIVIA_SECONDS, CRIC_TEAM, STAT_PLAYERS, STAT_CLASS, PING_HOST
    SCREEN_SECONDS = _num(cfg("SCREEN_SECONDS") or "15", 3, 3600, 15)
    auto_rotate = (cfg("AUTO_ROTATE") or "on").strip().lower() not in ("off", "0", "no", "false")
    NIGHT = parse_night(cfg("NIGHT_HOURS"))
    DAY_BRIGHT = _num(cfg("DAY_BRIGHTNESS") or "0.6", 0.02, 1.0, 0.6, True)
    NIGHT_BRIGHT = _num(cfg("NIGHT_BRIGHTNESS") or "0.05", 0.01, 1.0, 0.05, True)
    set_brightness(NIGHT_BRIGHT if night_now else DAY_BRIGHT)
    NIGHT_SCREEN = (cfg("NIGHT_SCREEN") or "clock").strip().lower()
    NEWS_SECONDS = _num(cfg("NEWS_SECONDS") or "6", 2, 120, 6)
    NEWS_PER_VISIT = _num(cfg("NEWS_PER_VISIT") or "10", 1, 50, 10)
    TRIVIA_SECONDS = _num(cfg("TRIVIA_SECONDS") or "30", 5, 300, 30)
    TriviaScreen.dwell = TRIVIA_SECONDS + TRIVIA_REVEAL + 1
    CRIC_TEAM = (cfg("CRICKET_TEAM") or "").lower()
    STAT_PLAYERS = parse_players(cfg("STAT_PLAYERS"))
    STAT_CLASS = cfg("STAT_CLASS") or "11"
    stat_screen.refresh()
    PING_HOST = cfg("PING_HOST") or "1.1.1.1"
    net_screen.ping_lbl.text = "PING " + PING_HOST
    set_order(parse_order(cfg("SCREEN_ORDER")))


SET_PAGE = """<!doctype html><html><head><meta name=viewport content="width=device-width">
<title>Dashboard settings</title><style>
body{font-family:sans-serif;background:#111;color:#ddd;padding:16px;max-width:560px;margin:auto}
h2{margin:4px 0 12px}h3{margin:22px 0 8px;color:#8ab4f8;font-size:15px;text-transform:uppercase}
a{color:#8ab4f8}.row{display:flex;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid #222}
.row .name{flex:1}.pill{padding:4px 10px;border-radius:12px;text-decoration:none;font-size:13px;color:#fff}
.on{background:#1e9e50}.off{background:#555}.arr{text-decoration:none;font-size:18px;padding:0 6px}
.show{font-size:13px}label{display:block;margin:10px 0}
input,select{background:#222;color:#eee;border:1px solid #444;border-radius:6px;padding:8px;font-size:15px}
input[type=number]{width:90px}input[type=text]{width:100%%;box-sizing:border-box}
input[type=checkbox]{transform:scale(1.4);margin-right:10px}
button{background:#387ed1;color:#fff;border:0;border-radius:8px;padding:12px 18px;font-size:16px;margin:16px 8px 0 0}
.note{background:#2a2a14;border-left:4px solid #e0b020;padding:10px;margin:10px 0}
small{color:#888}</style></head><body><h2>Dashboard settings</h2>%s</body></html>"""


def _opt(options, cur):
    return "".join('<option value="%s"%s>%s</option>' % (v, " selected" if str(v) == str(cur) else "", t)
                   for v, t in options)


def settings_html(msg=""):
    out = ['<div class=note>%s</div>' % msg] if msg else []
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/stocks">Pick My stocks</a> &nbsp; '
               '<a href="/todo">To-do list</a></p><h3>Screens</h3>'
               '<small>Tap ON/OFF to include a screen, arrows to reorder, "show" to jump to it.</small>')
    for i, n in enumerate(ORDER):
        out.append('<div class=row><a class="pill on" href="/settings/screen?n=%s&op=off">ON</a>'
                   '<span class=name>%d. %s</span>'
                   '<a class=arr href="/settings/screen?n=%s&op=up">&#9650;</a>'
                   '<a class=arr href="/settings/screen?n=%s&op=down">&#9660;</a>'
                   '<a class=show href="/settings/screen?n=%s&op=show">show</a></div>'
                   % (n, i + 1, SCREEN_LABELS.get(n, n), n, n, n))
    for n in ALL_SCREENS:
        if n not in ORDER:
            out.append('<div class=row><a class="pill off" href="/settings/screen?n=%s&op=on">OFF</a>'
                       '<span class=name>%s</span></div>' % (n, SCREEN_LABELS.get(n, n)))
    hours = [(h, "%02d:00" % h) for h in range(24)]
    nf, nt = NIGHT if NIGHT else (23, 7)
    v = lambda k, d="": esc(str(cfg(k) if cfg(k) is not None else d))  # noqa: E731
    out.append('<form action="/settings/save">')
    out.append('<h3>Rotation</h3>'
               '<label><input type=checkbox name=AUTO_ROTATE value=on%s>Change screens automatically</label>'
               '<label>Seconds per screen <input type=number name=SCREEN_SECONDS min=3 max=3600 value=%d></label>'
               % (" checked" if auto_rotate else "", SCREEN_SECONDS))
    out.append('<h3>Night mode</h3>'
               '<label><input type=checkbox name=NIGHT_ON value=1%s>Dim night screen</label>'
               '<label>From <select name=NIGHT_FROM>%s</select> to <select name=NIGHT_TO>%s</select></label>'
               '<label>Night screen <select name=NIGHT_SCREEN>%s</select></label>'
               '<label>Night brightness <input type=number step=0.01 min=0.01 max=1 name=NIGHT_BRIGHTNESS value=%s></label>'
               '<small>KEY still wakes the other screens for a minute at night.</small>'
               % (" checked" if NIGHT else "", _opt(hours, nf), _opt(hours, nt),
                  _opt((("clock", "Analog clock"),) + tuple((n, SCREEN_LABELS[n]) for n in SAVERS) +
                       (("cycle", "A different one every 20 minutes"),), NIGHT_SCREEN),
                  NIGHT_BRIGHT))
    out.append('<h3>Look</h3>'
               '<label>Theme <select name=THEME>%s</select> <small>(restarts the board; '
               '<a href="/theme">see them all</a>)</small></label>'
               '<label>Day brightness <input type=number step=0.05 min=0.05 max=1 name=DAY_BRIGHTNESS value=%s></label>'
               % (_opt(tuple((t, THEME_NAMES[t]) for t in THEME_ORDER), THEME), DAY_BRIGHT))
    out.append('<h3>News</h3>'
               '<label>Seconds per headline <input type=number name=NEWS_SECONDS min=2 max=120 value=%d></label>'
               '<label>Headlines per visit <input type=number name=NEWS_PER_VISIT min=1 max=50 value=%d></label>'
               '<label>Headlines to cycle through <input type=number name=NEWS_COUNT min=1 max=15 value=%d>'
               ' <small>(restart)</small></label>' % (NEWS_SECONDS, NEWS_PER_VISIT, NEWS_COUNT))
    out.append('<h3>Trivia</h3>'
               '<label>Seconds to answer <input type=number name=TRIVIA_SECONDS min=5 max=300 value=%d></label>'
               '<label>Questions <select name=TRIVIA_SOURCE>%s</select> <small>(restart)</small></label>'
               % (TRIVIA_SECONDS, _opt((("india", "India (trivia_india.txt)"), ("world", "World (Open Trivia DB)"),
                                       ("mix", "Mix of both")), TRIVIA_SOURCE)))
    out.append('<h3>Cricket</h3>'
               '<label>Follow these teams automatically <input type=text name=CRICKET_TEAM value="%s"'
               ' placeholder="e.g. India, Mumbai Indians"></label>'
               '<small>Comma separated. Pick any other matches at <a href="/cricket">/cricket</a>.</small>'
               '<label>Stat of the day players <input type=text name=STAT_PLAYERS value="%s"></label>'
               '<small>Cricinfo id:Name, add :bowl for bowlers, comma separated.</small>'
               '<label>Stats from <select name=STAT_CLASS>%s</select></label>'
               % (v("CRICKET_TEAM"), v("STAT_PLAYERS", STAT_DEFAULT),
                  _opt((("11", "All internationals"), ("1", "Tests"), ("2", "ODIs"), ("3", "T20Is")),
                       STAT_CLASS)))
    out.append('<h3>Weather</h3>'
               '<label>Town <input type=text name=WEATHER_TOWN value="%s"></label>'
               '<label>Latitude <input type=text name=WEATHER_LAT value="%s" style="width:120px">'
               ' Longitude <input type=text name=WEATHER_LON value="%s" style="width:120px"></label>'
               '<small>Change the town and leave the numbers alone to look them up. Needs a restart.</small>'
               % (esc(TOWN), esc(LAT), esc(LON)))
    ck = lambda k, d="on": " checked" if (cfg(k) or d) != "off" else ""  # noqa: E731
    out.append('<h3 id=sound>Sound</h3>%s'
               '<label><input type=checkbox name=BUZZER value=on%s>Buzzer on</label>'
               '<label><input type=checkbox name=BUZZ_SL value=on%s>Stop-loss hit</label>'
               '<label><input type=checkbox name=BUZZ_TGT value=on%s>Target hit</label>'
               '<label><input type=checkbox name=BUZZ_PROFIT value=on%s>A stock in My stocks goes above '
               '&#8377;<input type=text name=PROFIT_BEEP value="%s" style="width:70px"> profit</label>'
               '<label style="margin-left:24px"><input type=checkbox name=NTFY_PROFIT value=on%s>'
               '...and send a notification (ntfy topic from the My stocks page)</label>'
               '<label><input type=checkbox name=BUZZ_TEJI value=on%s>New Teji Mandi buy / sell mail '
               '(<a href="/teji">set up</a>)</label>'
               '<label><input type=checkbox name=BUZZ_REBAL value=on%s>Teji Mandi portfolio rebalance '
               '<small>(critical: rings also at night and when you\'re away)</small></label>'
               '<label><input type=checkbox name=BUZZ_WICKET value=on%s>Wicket in a match you follow</label>'
               '<label><input type=checkbox name=BUZZ_KITE value=on%s>Kite login expired</label>'
               '<label><input type=checkbox name=BUZZ_NIGHT value=on%s>Also in night mode</label>'
               '<label>Buzzer pin: GPIO <input type=text name=BUZZER_PIN value="%s" style="width:50px"> '
               '<small>(restart; "off" for none)</small></label>'
               '<p><small>Try: %s</small></p>'
               % ("" if buzzer else ('<small>The buzzer pin is set to off.</small>' if
                                     str(cfg("BUZZER_PIN") or "1").lower() == "off" else
                                     '<small>Couldn\'t set up GPIO %s for the buzzer (see /debug).</small>'
                                     % esc(str(cfg("BUZZER_PIN") or "1"))),
                  ck("BUZZER"), ck("BUZZ_SL"), ck("BUZZ_TGT"), ck("BUZZ_PROFIT"),
                  esc(str(profit_line() or "")), ck("NTFY_PROFIT"), ck("BUZZ_TEJI"), ck("BUZZ_REBAL"), ck("BUZZ_WICKET"), ck("BUZZ_KITE"),
                  ck("BUZZ_NIGHT", "off"), esc(str(cfg("BUZZER_PIN") or "1")),
                  " &nbsp; ".join('<a href="/settings/buzz?s=%s">%s</a>' % (k, n) for k, n in SOUND_LABELS)))
    out.append('<h3 id=presence>Presence sensor</h3>'
               '<label><input type=checkbox name=PRESENCE value=on%s>Use the presence sensor</label>'
               '<label>Turn the screen off after <input type=number name=AWAY_MINUTES min=0 max=240 value=%s> '
               'minutes with nobody there <small>(0 = never)</small></label>'
               '<label>Break reminder every <input type=number name=BREAK_MINUTES min=0 max=600 value=%s> '
               'minutes of sitting <small>(0 = off)</small></label>'
               '<label><input type=checkbox name=PRES_GREET value=on%s>Pet says hello when you come back</label>'
               '<label><input type=checkbox name=BUZZ_BREAK value=on%s>Beep for the break reminder</label>'
               '<label><input type=checkbox name=BUZZ_AWAY value=on%s>No beeps while you\'re away</label>'
               '<label>Only notice people up to <input type=text name=PRES_MAX_M value="%s" style="width:60px"> m '
               '<small>(blank = the sensor\'s own range; 1.4 for just your chair)</small></label>'
               '<label>Ignore anything closer than <input type=text name=PRES_MIN_M value="%s" style="width:60px"> m '
               '<small>(blank = the sensor\'s own; 0.7 skips the first gate)</small></label>'
               '<label>Ignore a reading that hasn\'t moved for <input type=number name=PRES_STILL min=0 max=600 value=%s> s '
               '<small>(something fixed next to the sensor; a person always wobbles. 0 = off)</small></label>'
               '<label>Sensor absence delay <input type=text name=PRES_DELAY value="%s" style="width:60px"> s '
               '<small>(how long it waits before saying nobody; blank = unchanged)</small></label>'
               '<label>Daily desk summary to ntfy at <input type=text name=SUMMARY_AT value="%s" style="width:70px"> '
               '<small>(24-hour time, e.g. 23:00; blank = off. <a href="/presence/summary">See today\'s</a>)</small></label>'
               '<label>At the desk when Range is <input type=text name=PRES_NEAR value="%s" style="width:60px"> or less, '
               'away when it is <input type=text name=PRES_FAR value="%s" style="width:60px"> or more '
               '<small>(in between keeps the last state; blank either to turn this off)</small></label>'
               '<label>Sensor OT2 (purple) on GPIO <input type=text name=PRES_PIN value="%s" style="width:50px"> '
               'TX (blue) on GPIO <input type=text name=PRES_UART value="%s" style="width:50px"> '
               'RX (white) on GPIO <input type=text name=PRES_TX value="%s" style="width:50px"> '
               '<small>(restart; "off" for none)</small></label>'
               '<p><a href="/presence">Live sensor test</a></p>'
               % (ck("PRESENCE"), esc(str(cfg("AWAY_MINUTES") or "5")), esc(str(cfg("BREAK_MINUTES") or "60")),
                  ck("PRES_GREET"), ck("BUZZ_BREAK"), ck("BUZZ_AWAY"),
                  esc(str(cfg("PRES_MAX_M") or "")), esc(str(cfg("PRES_MIN_M") or "")), pres_still_secs(), esc(str(cfg("PRES_DELAY") or "")),
                  "" if str(cfg("SUMMARY_AT")) == "off" else esc(str(cfg("SUMMARY_AT") or "23:00")),
                  "" if str(cfg("PRES_NEAR")) == "off" else esc(str(cfg("PRES_NEAR") or "100")),
                  "" if str(cfg("PRES_FAR")) == "off" else esc(str(cfg("PRES_FAR") or "200")),
                  esc(str(cfg("PRES_PIN") or "16")), esc(str(cfg("PRES_UART") or "44")),
                  esc(str(cfg("PRES_TX") or "21"))))
    out.append('<h3>Other</h3>'
               '<label>Pet name <input type=text name=PET_NAME value="%s" maxlength=10> <small>(restart)</small></label>'
               '<label>Internet screen pings <input type=text name=PING_HOST value="%s" style="width:140px"></label>'
               % (esc(PET_NAME), esc(PING_HOST)))
    out.append('<button name=go value=save>Save</button><button name=go value=restart>Save and restart</button>'
               '</form><h3>Reset</h3><p><a href="/settings/reset">Forget everything set here and use '
               'settings.toml again</a></p><p><a href="/debug">Debug info (recent errors)</a></p>')
    return SET_PAGE % "".join(out)


def _page(request, html):
    return Response(request, html, content_type="text/html")


def _back(request, msg=""):
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/settings">%s' % esc(msg))


@server.route("/settings")
def settings_route(request: Request):
    return _page(request, settings_html())


@server.route("/settings/buzz")
def settings_buzz(request: Request):
    s_ = request.query_params.get("s", safe=False) or "test"
    beep(s_ if s_ in SOUNDS or s_ == "wicket" else "test", force=True)
    return _back(request)


@server.route("/settings/screen")
def settings_screen(request: Request):
    global force_show
    n = request.query_params.get("n", safe=False)
    op = request.query_params.get("op", safe=False)
    order = list(ORDER)
    if n in ALL_SCREENS:
        if op == "on" and n not in order:
            order.append(n)
        elif op == "off" and n in order and len(order) > 1:
            order.remove(n)
        elif op in ("up", "down") and n in order:
            i = order.index(n)
            j = i - 1 if op == "up" else i + 1
            if 0 <= j < len(order):
                order[i], order[j] = order[j], order[i]
        elif op == "show" and n in order:
            force_show = n
            return _back(request)
        CFG["SCREEN_ORDER"] = ",".join(order)
        save_cfg()
        set_order(order)
    return _back(request)


def geocode(town):
    """Town name -> (lat, lon) via Open-Meteo's free geocoder."""
    q = "".join(c if c.isalpha() or c.isdigit() else "%%%02X" % ord(c) for c in town)
    with requests.get("https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=" + q,
                      timeout=NET_TIMEOUT) as r:
        res = (r.json().get("results") or [None])[0]
    free_sockets()
    if not res:
        raise ValueError("no place called '%s'" % town)
    return "%.4f" % res["latitude"], "%.4f" % res["longitude"]


@server.route("/settings/save")
def settings_save(request: Request):
    global reboot_at
    q = request.query_params

    def g(k):
        val = q.get(k, safe=False)
        return None if val is None else unquote(val).strip()

    notes, restart = [], []
    CFG["AUTO_ROTATE"] = "on" if g("AUTO_ROTATE") else "off"
    CFG["SCREEN_SECONDS"] = str(_num(g("SCREEN_SECONDS"), 3, 3600, SCREEN_SECONDS))
    CFG["NIGHT_HOURS"] = ("%d-%d" % (_num(g("NIGHT_FROM"), 0, 23, 23), _num(g("NIGHT_TO"), 0, 23, 7))
                          if g("NIGHT_ON") else "")
    if g("NIGHT_SCREEN") in ("clock", "cycle") + SAVERS:
        CFG["NIGHT_SCREEN"] = g("NIGHT_SCREEN")
    CFG["NIGHT_BRIGHTNESS"] = "%.2f" % _num(g("NIGHT_BRIGHTNESS"), 0.01, 1, NIGHT_BRIGHT, True)
    CFG["DAY_BRIGHTNESS"] = "%.2f" % _num(g("DAY_BRIGHTNESS"), 0.02, 1, DAY_BRIGHT, True)
    CFG["NEWS_SECONDS"] = str(_num(g("NEWS_SECONDS"), 2, 120, NEWS_SECONDS))
    CFG["NEWS_PER_VISIT"] = str(_num(g("NEWS_PER_VISIT"), 1, 50, NEWS_PER_VISIT))
    CFG["NEWS_COUNT"] = str(_num(g("NEWS_COUNT"), 1, 15, NEWS_COUNT))
    CFG["TRIVIA_SECONDS"] = str(_num(g("TRIVIA_SECONDS"), 5, 300, TRIVIA_SECONDS))
    if g("TRIVIA_SOURCE") in ("india", "world", "mix"):
        CFG["TRIVIA_SOURCE"] = g("TRIVIA_SOURCE")
    if g("STAT_CLASS") in ("1", "2", "3", "11"):
        CFG["STAT_CLASS"] = g("STAT_CLASS")
    pb = (g("PROFIT_BEEP") or "").strip().replace(",", "")
    CFG["PROFIT_BEEP"] = pb if pb.isdigit() and int(pb) > 0 else "off"
    for k in ("BUZZER", "BUZZ_SL", "BUZZ_TGT", "BUZZ_PROFIT", "NTFY_PROFIT", "BUZZ_TEJI", "BUZZ_REBAL", "BUZZ_WICKET", "BUZZ_KITE", "BUZZ_NIGHT",
              "PRESENCE", "PRES_GREET", "BUZZ_BREAK", "BUZZ_AWAY"):
        CFG[k] = "on" if g(k) else "off"
    CFG["AWAY_MINUTES"] = str(_num(g("AWAY_MINUTES"), 0, 240, 5))
    CFG["BREAK_MINUTES"] = str(_num(g("BREAK_MINUTES"), 0, 600, 60))
    CFG["PRES_STILL"] = str(_num(g("PRES_STILL"), 0, 600, 60))
    radar_was = (str(cfg("PRES_MAX_M") or ""), str(cfg("PRES_MIN_M") or ""), str(cfg("PRES_DELAY") or ""))
    for k in ("PRES_MAX_M", "PRES_MIN_M"):
        try:
            CFG[k] = "%.1f" % float(g(k)) if g(k) else ""
        except ValueError:
            pass
    pd = g("PRES_DELAY") or ""
    CFG["PRES_DELAY"] = str(min(65535, int(pd))) if pd.isdigit() else ""
    pres_pins = []
    for k in ("PRES_NEAR", "PRES_FAR"):
        v = g(k) or ""
        CFG[k] = v if v.isdigit() else "off"
    sa = (g("SUMMARY_AT") or "").replace(".", ":")
    if sa and ":" not in sa and sa.isdigit():
        sa += ":00"
    try:
        h_, m_ = (int(x) for x in sa.split(":"))
        CFG["SUMMARY_AT"] = "%d:%02d" % (h_, m_) if 0 <= h_ < 24 and 0 <= m_ < 60 else "off"
    except ValueError:
        CFG["SUMMARY_AT"] = "off"
    for k, d in (("PRES_PIN", "16"), ("PRES_UART", "44"), ("PRES_TX", "21")):
        v = (g(k) or d).lower()
        if (v.isdigit() and int(v) < 49) or v == "off":
            if v != str(cfg(k) or d):
                pres_pins.append(k)
            CFG[k] = v
    pin = (g("BUZZER_PIN") or "1").lower()
    if (pin.isdigit() and int(pin) < 49) or pin == "off":
        if pin != str(cfg("BUZZER_PIN") or "1"):
            restart.append("buzzer pin")
        CFG["BUZZER_PIN"] = pin
    for k in ("CRICKET_TEAM", "STAT_PLAYERS", "PING_HOST"):
        if g(k) is not None:
            CFG[k] = g(k)
    if g("PET_NAME"):
        CFG["PET_NAME"] = g("PET_NAME")[:10]
    town, lat, lon = g("WEATHER_TOWN") or TOWN, g("WEATHER_LAT") or "", g("WEATHER_LON") or ""
    if town != TOWN and (lat, lon) in ((LAT, LON), ("", "")):
        try:
            lat, lon = geocode(town)
            notes.append("Found %s at %s, %s." % (esc(town), lat, lon))
        except Exception as e:  # noqa: BLE001
            notes.append("Couldn't look up %s (%s) - enter its latitude and longitude." % (esc(town), esc(repr(e))))
            lat, lon = LAT, LON
    CFG["WEATHER_TOWN"], CFG["WEATHER_LAT"], CFG["WEATHER_LON"] = town, lat or LAT, lon or LON
    # what only takes effect after a restart
    now_vals = {"WEATHER_TOWN": TOWN, "WEATHER_LAT": LAT, "WEATHER_LON": LON, "TRIVIA_SOURCE": TRIVIA_SOURCE,
                "PET_NAME": PET_NAME, "NEWS_COUNT": str(NEWS_COUNT)}
    restart = [k for k in RESTART_KEYS if str(CFG.get(k, now_vals[k])) != str(now_vals[k])] + restart + pres_pins
    theme = g("THEME")
    if theme in THEMES and theme != THEME:
        try:
            microcontroller.nvm[0] = THEMES.index(theme) + 1
            restart.append("THEME")
        except Exception as e:  # noqa: BLE001
            notes.append("Couldn't save the theme: %s" % esc(repr(e)))
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        return _page(request, settings_html("Couldn't save: %s" % esc(repr(e))))
    apply_cfg()
    if (str(cfg("PRES_MAX_M") or ""), str(cfg("PRES_MIN_M") or ""), str(cfg("PRES_DELAY") or "")) != radar_was:
        notes.append("Presence sensor range/delay saved, but not sent - tap Send on the presence page.")
    if g("go") == "restart":
        reboot_at = time.monotonic() + 2
        notes.append("Saved. The board restarts in a few seconds - reload this page in about 20 seconds.")
    elif restart:
        notes.append("Saved. These take effect after a restart: %s. "
                     '<a href="/settings/restart">Restart now</a>' % ", ".join(
                         k.replace("_", " ").lower() for k in restart))
    else:
        notes.append("Saved - already applied.")
    return _page(request, settings_html(" ".join(notes)))


@server.route("/settings/restart")
def settings_restart(request: Request):
    global reboot_at
    reboot_at = time.monotonic() + 2
    return _page(request, SET_PAGE % "<p>Restarting... reload in about 20 seconds.</p>"
                 '<p><a href="/settings">Back to settings</a></p>')


@server.route("/settings/reset")
def settings_reset(request: Request):
    global reboot_at, CFG
    if request.query_params.get("sure", safe=False) != "1":
        return _page(request, SET_PAGE % ('<p>This forgets every setting changed on this page (and the theme '
                                          'choice) and goes back to settings.toml. The board restarts.</p>'
                                          '<p><a href="/settings/reset?sure=1">Yes, reset</a> &nbsp; '
                                          '<a href="/settings">Cancel</a></p>'))
    CFG = {k: v for k, v in CFG.items() if k in ("STOCK_PICKS", "STOCK_ALERTS", "NTFY_TOPIC",   # set on /stocks
                                               "AIO_USER", "AIO_KEY", "TEJI_SEEN", "TEJI_NTFY")}  # /teji
    try:
        save_cfg()
        microcontroller.nvm[0] = 0
    except Exception as e:  # noqa: BLE001
        return _page(request, settings_html("Couldn't reset: %s" % esc(repr(e))))
    reboot_at = time.monotonic() + 2
    return _page(request, SET_PAGE % "<p>Reset. Restarting... reload in about 20 seconds.</p>")



# ------------------------------------------------------------- to-do page
def esc_attr(t):
    return esc(t).replace('"', "&quot;")


def _todo_find(i):
    for k, t in enumerate(todo_screen.items):
        if t[0] == i:
            return k
    return -1


def todo_html(msg="", edit=None):
    items = todo_screen.shown()
    out = ['<div class=note>%s</div>' % msg] if msg else []
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/todo/do?op=show">Show on the board</a></p>'
               '<form action="/todo/add" class=add>'
               '<input type=text name=t maxlength=80 placeholder="Add a task..." autofocus required>'
               '<div class=opts><select name=p><option value=0>Normal</option><option value=1>High priority'
               '</option></select> <input type=date name=d> <button>Add</button></div></form>')
    open_n = sum(1 for t in items if not t[2])
    out.append('<h3>%s</h3>' % ("%d to do" % open_n if open_n else ("All done!" if items else "No tasks yet")))
    for t in items:
        i, txt, done, high, due = t[:5]
        if edit == i:
            out.append('<form action="/todo/do" class="row edit"><input type=hidden name=op value=save>'
                       '<input type=hidden name=id value=%d><input type=text name=t maxlength=80 value="%s">'
                       '<div class=opts><select name=p>%s</select> <input type=date name=d value="%s"> '
                       '<button>Save</button> <a href="/todo">Cancel</a></div></form>'
                       % (i, esc_attr(txt), _opt(((0, "Normal"), (1, "High priority")), 1 if high else 0),
                          esc_attr(due)))
            continue
        d_txt, d_col = due_label(due) if not done else ("", 0)
        out.append(
            '<div class=row><a class="chk%s" href="/todo/do?op=toggle&id=%d">%s</a>'
            '<span class="name%s">%s%s</span>%s'
            '<a class=arr href="/todo/do?op=up&id=%d">&#9650;</a>'
            '<a class=arr href="/todo/do?op=down&id=%d">&#9660;</a>'
            '<a class=arr href="/todo?edit=%d">&#9998;</a>'
            '<a class="arr del" href="/todo/do?op=del&id=%d">&#10005;</a></div>'
            % (" done" if done else "", i, "&#10003;" if done else "",
               " done" if done else "", '<b class=hi>!</b> ' if high and not done else "", esc(txt),
               ('<span class=due style="color:#%06x">%s</span>' % (d_col or 0x8A9099, d_txt)) if d_txt else "",
               i, i, i, i))
    if any(t[2] for t in items) or open_n > 1:
        out.append('<p class=tools>')
        if open_n > 1:
            out.append('<a href="/todo/do?op=sort">Sort by priority and due date</a> &nbsp; ')
        if any(t[2] for t in items):
            out.append('<a href="/todo/do?op=clear">Clear done tasks</a>')
        out.append('</p>')
    out.append('<p><small>Tip: phone shortcuts can add tasks with http://%s:%d/todo/add?t=Buy+milk'
               '</small></p>' % (MY_IP, LOGIN_PORT))
    page = SET_PAGE.replace("Dashboard settings</title>", "To-do</title>").replace(
        "<h2>Dashboard settings</h2>", "<h2>To-do</h2>").replace("</style>", TODO_CSS + "</style>")
    return page % "".join(out)


TODO_CSS = (".add input[type=text]{font-size:17px;padding:10px}.opts{margin-top:8px;display:flex;gap:8px;"
            "flex-wrap:wrap;align-items:center}.opts button{margin:0}"
            ".chk{width:24px;height:24px;border:2px solid #8b7cf6;border-radius:6px;display:inline-flex;"
            "align-items:center;justify-content:center;text-decoration:none;color:#fff;flex:none}"
            ".chk.done{background:#8b7cf6}.name.done{color:#777;text-decoration:line-through}"
            ".hi{color:#ff5a5a}.due{font-size:13px;white-space:nowrap}.del{color:#e57373}"
            ".row.edit{display:block}.tools a{font-size:14px}")


@server.route("/todo")
def todo_page(request: Request):
    e = request.query_params.get("edit", safe=False)
    return _page(request, todo_html(edit=int(e) if e and e.isdigit() else None))


@server.route("/todo.json")
def todo_json(request: Request):
    items = todo_screen.shown()
    return Response(request, json.dumps([{"id": t[0], "text": t[1], "done": bool(t[2]), "high": bool(t[3]),
                                          "due": t[4]} for t in items]), content_type="application/json")


def _todo_fields(q):
    def g(k):
        v = q.get(k, safe=False)
        return "" if v is None else unquote(v).strip()
    due = g("d")
    if due and not (len(due) == 10 and due[4] == "-" and due[7] == "-" and
                    due.replace("-", "").isdigit()):
        due = ""
    return g("t")[:80], 1 if g("p") == "1" else 0, due


@server.route("/todo/add")
def todo_add(request: Request):
    txt, high, due = _todo_fields(request.query_params)
    msg = ""
    if txt:
        items = todo_screen.items
        new_id = max([t[0] for t in items] or [0]) + 1
        items.append([new_id, txt, 0, high, due])
        try:
            todo_screen.changed()
            msg = "Added."
        except Exception as e:  # noqa: BLE001
            items.pop()
            msg = "Couldn't add: %s" % esc(str(e))
    return _page(request, todo_html(msg))


@server.route("/todo/do")
def todo_do(request: Request):
    global force_show
    q = request.query_params
    op = q.get("op", safe=False)
    sid = q.get("id", safe=False)
    i = _todo_find(int(sid)) if sid and sid.isdigit() else -1
    items = todo_screen.items
    if op == "show":
        force_show = "todo"
        return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/todo">')
    if op == "toggle" and i >= 0:
        items[i][2] = 0 if items[i][2] else 1
    elif op == "del" and i >= 0:
        items.pop(i)
    elif op in ("up", "down") and i >= 0:
        same = [k for k, t in enumerate(items) if t[2] == items[i][2]]   # move among open (or done) tasks
        pos = same.index(i) + (-1 if op == "up" else 1)
        if 0 <= pos < len(same):
            j = same[pos]
            items[i], items[j] = items[j], items[i]
    elif op == "save" and i >= 0:
        txt, high, due = _todo_fields(q)
        if txt:
            items[i][1], items[i][3], items[i][4] = txt, high, due
    elif op == "clear":
        items[:] = [t for t in items if not t[2]]
    elif op == "sort":
        items.sort(key=lambda t: (t[2], 0 if t[3] else 1, t[4] or "9999-99-99"))
    try:
        todo_screen.changed()
    except Exception as e:  # noqa: BLE001
        return _page(request, todo_html("Couldn't save: %s" % esc(str(e))))
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/todo">')


# ------------------------------------------------------------- Room sensors page
@server.route("/room/tap")
def room_tap(request: Request):
    """The room board calls this the moment the touch pad is tapped: ?g=single|double|long&n=<number>."""
    g = (request.query_params.get("g", safe=False) or "").lower()
    n = request.query_params.get("n", safe=False)
    if g not in ROOM_GESTURES:
        return Response(request, "unknown gesture", content_type="text/plain")
    room_gesture(g, int(n) if n and n.isdigit() else None, "instant")
    return Response(request, "ok", content_type="text/plain")


@server.route("/room")
def room_page(request: Request):
    q = request.query_params
    if q.get("url", safe=False) is not None:
        CFG["ROOM_URL"] = unquote(q.get("url", safe=False)).strip() or "off"
        CFG["ROOM_DARK_RULE"] = unquote(q.get("rule", safe=False) or "").strip()
        try:
            save_cfg()
        except Exception as e:  # noqa: BLE001
            log_err("room settings save: %r" % (e,))
        globals()["room_path"] = None
        globals()["room_next"] = 0.0                    # look again straight away
    if room_fresh():
        age = int(time.monotonic() - room["at"])
        dark = {True: "Dark", False: "Bright", None: "?"}[room["dark"]]
        tip = "Readings from %s%s, %d s ago." % (esc(room_url()), esc(room_path or ""), age)
        rows = ("<table><tr><td>Temperature</td><td><b>%s</b></td></tr><tr><td>Humidity</td><td><b>%s</b></td></tr>"
                "<tr><td>Light</td><td><b>%s</b> <small>(%s)</small></td></tr><tr><td>Touch</td><td>%s</td></tr></table>") % (
            "--" if room["t"] is None else "%.1f &deg;C" % room["t"],
            "--" if room["h"] is None else "%d %%" % round(room["h"]),
            dark, esc(str(room["light"])),
            ("Touching now" if room["touch"] is True or str(room["touch"]).lower() in ("true", "1") else "Idle") +
            ("" if room.get("taps") is None else " &middot; <b>%d</b> taps on the board (%d since the LilyGO started)" % (
                room["taps"], room_taps_new)))
        if room_glast:
            g, at, how = room_glast
            rows += ("<p>Last gesture: <b>%s</b>, %d s ago <small>(%s)</small><br>Since the LilyGO started: "
                     "%d single, %d double, %d long</p>") % (
                ROOM_GESTURES.get(g, g), int(time.monotonic() - at),
                "arrived instantly" if how == "instant" else "caught by the 5-second check - the instant message didn't arrive",
                room_gcount["single"], room_gcount["double"], room_gcount["long"])
        else:
            rows += "<p>No touch gestures yet. Tap, double-tap or hold the pad: the LED ring blinks when one arrives.</p>"
        rows += "<p><small>%s. Auto-rotate is now <b>%s</b>.</small></p>" % (
            " &middot; ".join("%s: %s" % (ROOM_GESTURES[k], ROOM_ACTIONS[k]) for k in ("single", "double", "long")),
            "on" if auto_rotate else "off")
        if room["dark"] is None and room["light"] is not None:
            rows += ("<p>The light reading is a number, so tell the board which way is dark: e.g. "
                     "<b>&gt;3000</b> (dark when above 3000) or <b>&lt;20</b> (dark when below 20).</p>")
    else:
        tip = "No readings yet from %s. %s" % (esc(room_url()), esc(room_err))
        rows = ("<p>Make sure the sensor board is on and that its page opens at that address. If its readings "
                "are at a special address (like /data), put the full address below.</p>")
    body = rows + (
        "<form action='/room'><label>Sensor board address <input type=text name=url value='%s' style='width:240px'>"
        "</label><label>Dark when the light reading is <input type=text name=rule value='%s' style='width:80px'> "
        "<small>(only for number readings: &gt;3000 or &lt;20; leave blank for Dark/Bright)</small></label>"
        "<p><button>Save and check now</button></p></form>"
        "<p><small>The weather screen shows the room's temperature and humidity. When the room is dark, the LED ring "
        "becomes the night light (switch on the <a href='/leds'>LED ring</a> page).</small></p>"
        "<p><a href='/' style='background:#444'>Back</a></p>") % (
        esc(str(cfg("ROOM_URL") or "http://192.168.1.16")), esc(str(cfg("ROOM_DARK_RULE") or "")))
    html = PAGE.replace("Zerodha login", "Room sensors") % (tip, body)
    if q.get("url", safe=False) is None:                 # live: reload every 5 s (not right after saving)
        html = html.replace("<head>", "<head><meta http-equiv='refresh' content='5'>", 1)
    return Response(request, html, content_type="text/html")


# ------------------------------------------------------------- LED ring page
@server.route("/leds")
def leds_page(request: Request):
    if led_io is None:
        tip = ("The ring isn't set up: %s" % esc(led_err)) if led_err else \
              "The ring pin is switched off - set it below and restart."
    else:
        tip = "Ring on GPIO %s, %d LEDs, brightness %d%%." % (
            esc(str(cfg("LED_PIN") or "13")), led_n, int(led_bright() * 100))
    mode = cfg("LED_MODE") or "pnl"
    tests = " &nbsp; ".join('<a href="/leds/do?fx=%s">%s</a>' % (k, n) for k, n in (
        ("rainbow", "Rainbow"), ("party", "Party"), ("police", "Police"), ("heartbeat", "Heartbeat"),
        ("sparkle", "Sparkle"), ("wicket", "Wicket"), ("profit", "Profit"), ("target", "Target"),
        ("sl", "Stop-loss"), ("break", "Break"), ("hello", "Welcome"),
        ("teji_buy", "Teji buy"), ("teji_sell", "Teji sell"), ("teji_rebal", "Teji rebalance")))
    def _bctl(key, label, pct, presets):
        return ("<p><b>%s</b></p><p style='font-size:22px'><a href='/leds/do?%s=down'>&minus;</a> &nbsp;<b>%d%%</b>"
                "&nbsp; <a href='/leds/do?%s=up'>+</a></p><p>%s</p>") % (label, key, pct, key, " &nbsp; ".join(
                    "<a href='/leds/do?%s=%d'%s>%d%%</a>" % (key, v, " style='background:#2a6'" if v == pct else "", v)
                    for v in presets))
    bright = (_bctl("b", "Day", int(led_bright(False) * 100), (5, 10, 25, 40, 60)) +
              _bctl("nb", "Night light", int(led_bright(True) * 100), (1, 2, 5, 10, 20)) +
              "<p><a href='/leds/do?fx=nightlight'>Preview the night light (10 s)</a>%s</p>" % (
                  " &nbsp;<small>Night mode is on now, so the night-light level applies.</small>" if night_now else ""))
    modes = "".join('<label><input type=radio name=LED_MODE value=%s%s>%s</label>' % (
        k, " checked" if k == mode else "", n) for k, n in LED_MODES)
    evs = "".join('<label><input type=checkbox name=LED_%s value=on%s>%s</label>' % (
        k, "" if (cfg("LED_" + k) or "on") == "off" else " checked", n) for k, n in LED_EVENTS)
    body = ("<h3>Brightness</h3>%s<h3>Try an effect</h3><p>%s</p>"
            "<form action='/leds/save'><h3>When nothing is happening</h3>%s"
            "<label>Colour for comet / breathing / solid <input type=color name=LED_COLOR value='#%02x%02x%02x'></label>"
            "<h3>Flash for</h3>%s"
            "<h3>Night light</h3>"
            "<label><input type=checkbox name=LED_NIGHTLIGHT value=on%s>In night mode, glow as a night light "
            "(stays on even when you're away from the desk)</label>"
            "<label>Night-light colour <input type=color name=LED_NCOLOR value='#%02x%02x%02x'></label>"
            "<label><input type=checkbox name=LED_TAPFX value=on%s>Blink when the room board's touch pad is tapped</label>"
            "<label><input type=checkbox name=LED_DARKROOM value=on%s>Also when the room goes dark "
            "(light sensor on the <a href='/room'>room board</a>)</label>"
            "<label><input type=checkbox name=LED_NIGHT value=on%s>Also flash for wickets and alerts at night</label>"

            "<label>Ring on GPIO <input type=text name=LED_PIN value='%s' style='width:50px'> with "
            "<input type=number name=LED_COUNT min=1 max=60 value=%d> LEDs <small>(restart after changing)</small></label>"
            "<p><button>Save</button></p></form>"
            "<p><small>In the day the ring goes dark when you're away from the desk.</small></p>"
            "<p><a href='/' style='background:#444'>Back</a></p>") % (
        bright, tests, modes, led_colour()[0], led_colour()[1], led_colour()[2], evs,
        "" if (cfg("LED_NIGHTLIGHT") or "on") == "off" else " checked",
        led_ncolour()[0], led_ncolour()[1], led_ncolour()[2],
        "" if (cfg("LED_TAPFX") or "on") == "off" else " checked",
        "" if (cfg("LED_DARKROOM") or "on") == "off" else " checked",
        "" if (cfg("LED_NIGHT") or "off") == "off" else " checked", esc(str(cfg("LED_PIN") or "13")),
        _num(cfg("LED_COUNT") or "16", 1, 60, 16))
    return Response(request, PAGE.replace("Zerodha login", "LED ring") % (tip, body), content_type="text/html")


@server.route("/leds/do")
def leds_do(request: Request):
    global led_fx, led_prev
    fx = request.query_params.get("fx", safe=False) or ""
    if fx in LED_FX_SECS:
        led_fx = (fx, time.monotonic())                 # tests play even if that event is switched off
    for qk, ck_, night in (("b", "LED_BRIGHT", False), ("nb", "LED_NBRIGHT", True)):
        b = request.query_params.get(qk, safe=False) or ""
        if not b:
            continue
        cur = int(led_bright(night) * 100 + 0.5)
        new = cur + (5 if cur >= 10 else 1) if b == "up" else (
            cur - (5 if cur > 10 else 1) if b == "down" else _num(b, 1, 60, cur))
        CFG[ck_] = str(max(1, min(60, new)))
        if night and not night_now:
            led_fx = ("nightlight", time.monotonic())   # show the new night level for a moment
        led_prev = None                                 # show the new brightness at once
        try:
            save_cfg()
        except Exception as e:  # noqa: BLE001
            log_err("LED brightness save: %r" % (e,))
    return Response(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/leds">',
                    content_type="text/html")


@server.route("/leds/save")
def leds_save(request: Request):
    q = request.query_params

    def g(k):
        v = q.get(k, safe=False)
        return None if v is None else unquote(v).strip()
    m = g("LED_MODE")
    if m in [k for k, _ in LED_MODES]:
        CFG["LED_MODE"] = m
    for k, _ in LED_EVENTS:
        CFG["LED_" + k] = "on" if g("LED_" + k) else "off"
    CFG["LED_NIGHT"] = "on" if g("LED_NIGHT") else "off"
    CFG["LED_NIGHTLIGHT"] = "on" if g("LED_NIGHTLIGHT") else "off"
    CFG["LED_DARKROOM"] = "on" if g("LED_DARKROOM") else "off"
    CFG["LED_TAPFX"] = "on" if g("LED_TAPFX") else "off"
    nc = (g("LED_NCOLOR") or "").lstrip("#").lower()
    if len(nc) == 6 and all(ch in "0123456789abcdef" for ch in nc):
        CFG["LED_NCOLOR"] = "#" + nc
    c = (g("LED_COLOR") or "").lstrip("#").lower()
    if len(c) == 6 and all(ch in "0123456789abcdef" for ch in c):
        CFG["LED_COLOR"] = "#" + c
    pin = (g("LED_PIN") or "13").lower()
    if (pin.isdigit() and int(pin) < 49) or pin == "off":
        CFG["LED_PIN"] = pin
    CFG["LED_COUNT"] = str(_num(g("LED_COUNT"), 1, 60, 16))
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        log_err("LED settings save: %r" % (e,))
    return Response(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/leds">',
                    content_type="text/html")


# ------------------------------------------------------------- Desk timeline & insights page
# The page is static; the browser fetches /desk.json (raw 5-minute bits for every stored day)
# and draws the timelines, charts and insights itself, so switching ranges needs no reload.
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _slot_hm(s):
    return "%d:%02d" % (s * 5 // 60, s * 5 % 60)


DESK_PAGE = r"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Desk time</title><style>
:root{--bg:#07090d;--card:rgba(255,255,255,.035);--line:rgba(255,255,255,.08);--tx:#e6edf3;--mu:#7d8796;--dim:#4a5260;
--on:#3ef0a0;--on2:#22c3e6;--away:#1c2330;--we:#a78bfa;--warn:#f5b84a;--bad:#ff6b81}
*{box-sizing:border-box}html{background:var(--bg)}
body{margin:0;color:var(--tx);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:radial-gradient(900px 500px at 85% -10%,rgba(34,195,230,.13),transparent 60%),radial-gradient(700px 400px at -10% 10%,rgba(62,240,160,.09),transparent 60%),var(--bg);min-height:100vh}
.w{max-width:920px;margin:auto;padding:16px 16px 40px}
a{color:var(--on2);text-decoration:none}.num{font-variant-numeric:tabular-nums;font-family:ui-monospace,"SF Mono",Menlo,monospace}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:22px;margin:0;letter-spacing:.3px}h1 small{display:block;font-size:12px;color:var(--mu);font-weight:400;letter-spacing:1.5px;text-transform:uppercase}
h2{font-size:12px;letter-spacing:1.6px;text-transform:uppercase;color:var(--mu);font-weight:600;margin:0 0 12px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.pill{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:99px;border:1px solid var(--line);background:var(--card);font-size:13px}
.dot{width:9px;height:9px;border-radius:50%;background:var(--dim)}.pill.on .dot{background:var(--on);box-shadow:0 0 0 0 rgba(62,240,160,.6);animation:p 2s infinite}
@keyframes p{70%{box-shadow:0 0 0 9px rgba(62,240,160,0)}100%{box-shadow:0 0 0 0 rgba(62,240,160,0)}}
.seg{display:inline-flex;padding:3px;border-radius:99px;background:var(--card);border:1px solid var(--line)}
.seg button{all:unset;cursor:pointer;padding:6px 14px;border-radius:99px;color:var(--mu);font-size:13px;transition:.2s}
.seg button.on{background:linear-gradient(90deg,var(--on),var(--on2));color:#04130c;font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;margin-bottom:14px;backdrop-filter:blur(6px)}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:14px}
.kpi{padding:14px;display:flex;flex-direction:column;gap:4px;margin:0;position:relative;overflow:hidden}
.kpi .l{font-size:11px;letter-spacing:1.4px;text-transform:uppercase;color:var(--mu)}.kpi .v{font-size:22px;font-weight:600}
.kpi .s{font-size:12px;color:var(--mu)}.ring{position:absolute;right:12px;top:12px}
.up{color:var(--on)}.down{color:var(--bad)}
.tl{position:relative;height:44px;border-radius:10px;background:repeating-linear-gradient(135deg,rgba(255,255,255,.025) 0 6px,transparent 6px 12px);overflow:hidden;cursor:crosshair;touch-action:pan-y}
.tl i{position:absolute;top:0;bottom:0}.tl .a{background:var(--away)}.tl .p{background:linear-gradient(180deg,var(--on),#1fae74);box-shadow:0 0 12px rgba(62,240,160,.35)}
.tl .p.hl{background:linear-gradient(180deg,#fff,var(--on));z-index:2}
.grid{position:absolute;inset:0;pointer-events:none;background-image:linear-gradient(90deg,rgba(255,255,255,.06) 1px,transparent 1px);background-size:12.5% 100%}
.now{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--warn);box-shadow:0 0 10px var(--warn);z-index:3;pointer-events:none}
.ax{position:relative;height:16px;font-size:10px;color:var(--dim);margin-top:4px}.ax span{position:absolute;transform:translateX(-50%)}
.ax span:first-child{transform:none}.ax span:last-child{transform:translateX(-100%)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.chip{cursor:pointer;padding:5px 10px;border-radius:9px;border:1px solid var(--line);background:rgba(255,255,255,.03);font-size:12px;position:relative;overflow:hidden;transition:.15s}
.chip:hover,.chip.on{border-color:var(--on);background:rgba(62,240,160,.08)}.chip b{font-weight:600}.chip em{font-style:normal;color:var(--mu);margin-left:6px}
.chip.short{opacity:.55}.sub{color:var(--mu);font-size:13px;margin:10px 0 0}
.ins{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.in{display:flex;gap:12px;align-items:flex-start;padding:12px;border-radius:12px;background:rgba(255,255,255,.025);border:1px solid var(--line)}
.ic{flex:none;width:34px;height:34px;border-radius:10px;display:grid;place-items:center;font-size:16px;background:linear-gradient(135deg,rgba(62,240,160,.18),rgba(34,195,230,.18))}
.in b{display:block;font-size:13px;margin-bottom:2px}.in span{color:var(--mu);font-size:13px}
.rows{position:relative}.row{display:grid;grid-template-columns:80px 1fr 64px;gap:10px;align-items:center;padding:3px 0;cursor:pointer}
.row .d{white-space:nowrap;font-size:12px;color:var(--mu)}.row .d.we{color:var(--dim)}.row.off .tl{opacity:.75}.row.off .tl .p{background:linear-gradient(180deg,var(--we),#7c5fd6);box-shadow:0 0 10px rgba(167,139,250,.35)}.off-b{font-size:9px;letter-spacing:1px;padding:0 4px;margin-left:4px;border-radius:4px;background:rgba(167,139,250,.15);color:var(--we)}.row.off .t{color:var(--we)}.rows.nowe .row.off{display:none}.tg{all:unset;cursor:pointer;font-size:11px;padding:3px 9px;border-radius:99px;border:1px solid var(--line);color:var(--mu);letter-spacing:0;text-transform:none}.tg.on{border-color:var(--we);color:var(--we)}.row .t{font-size:12px;text-align:right}
.row .tl{height:20px;border-radius:6px}.rows.m .row .tl{height:12px;border-radius:4px}.rows.m .row{padding:2px 0}
.row:hover .d{color:var(--tx)}.row.today .d{color:var(--on)}
.det{grid-column:1/-1;padding:4px 0 10px 90px;display:none}.det.on{display:block}
.xh{position:absolute;top:0;bottom:0;width:1px;background:rgba(255,255,255,.5);pointer-events:none;display:none;z-index:4}
.xh span{position:absolute;top:-18px;left:50%;transform:translateX(-50%);font-size:10px;background:#fff;color:#000;padding:1px 5px;border-radius:4px}
.cols{position:relative;display:flex;align-items:flex-end;gap:3px;height:140px;padding-top:16px}
.band{position:absolute;top:0;bottom:0;background:rgba(34,195,230,.06);border-left:1px dashed rgba(34,195,230,.35);border-right:1px dashed rgba(34,195,230,.35);border-radius:6px}
.col{flex:1;position:relative;height:100%;display:flex;align-items:flex-end;cursor:pointer}
.col i{display:block;width:100%;border-radius:4px 4px 1px 1px;background:linear-gradient(180deg,var(--on2),rgba(34,195,230,.25));min-height:2px;transition:height .5s}
.col.top i{background:linear-gradient(180deg,var(--on),rgba(62,240,160,.3));box-shadow:0 0 14px rgba(62,240,160,.35)}
.col em{position:absolute;bottom:calc(var(--h) + 3px);left:50%;transform:translateX(-50%);font-size:10px;font-style:normal;color:var(--on)}
.col:hover i{filter:brightness(1.4)}.lab{display:flex;gap:3px;font-size:10px;color:var(--dim);margin-top:4px}.lab div{flex:1;text-align:center}
.wd{display:grid;grid-template-columns:62px 1fr 64px;gap:10px;align-items:center;margin:6px 0;font-size:12px}
.wd .b{height:12px;border-radius:6px;background:rgba(255,255,255,.04);overflow:hidden}.wd .b i{display:block;height:100%;border-radius:6px;background:linear-gradient(90deg,var(--on2),var(--on));transition:width .5s}
.wd.best span:first-child{color:var(--on)}.wd.off span:first-child{color:var(--we)}.wd.off .b i{background:linear-gradient(90deg,#7c5fd6,var(--we))}.wd .t{text-align:right}
.two{display:grid;grid-template-columns:3fr 2fr;gap:14px}.two .card{margin:0}
.lg{display:flex;gap:14px;font-size:12px;color:var(--mu);flex-wrap:wrap}.lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
#tip{position:fixed;pointer-events:none;z-index:9;background:rgba(12,16,22,.95);border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12px;display:none;max-width:240px;box-shadow:0 8px 30px rgba(0,0,0,.5)}
#tip b{display:block;font-size:13px}.warn{border-color:rgba(245,184,74,.4);color:var(--warn)}
footer{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--mu);margin-top:18px}footer a{margin-left:14px}
.empty{color:var(--mu);font-size:13px;padding:8px 0}
@media(max-width:720px){.kpis{grid-template-columns:repeat(2,1fr)}.kpi .v{font-size:17px;white-space:nowrap}.kpi .l{letter-spacing:.8px}.ins,.two{grid-template-columns:1fr}.two{gap:14px}.row{grid-template-columns:72px 1fr 56px;gap:8px}#dax{margin:0 64px 4px 80px!important}.det{padding-left:0}}
</style></head><body><div class=w>
<header><h1><small>Presence sensor</small>Desk timeline</h1><span class=pill id=live><span class=dot></span><span id=lt>Connecting...</span></span></header>
<div class="card warn" id=nok style="display:none">The timeline isn't being saved: an old, long to-do list still uses that memory. Clear some done tasks on the To-do page and restart.</div>
<div class=kpis id=kpis></div>
<div class=card><h2><span>Today</span><span class=num id=tsum style="text-transform:none;letter-spacing:0;color:var(--tx)"></span></h2><div id=today></div></div>
<div style="display:flex;justify-content:space-between;align-items:center;margin:22px 0 12px;gap:10px;flex-wrap:wrap">
<div class=seg id=rng><button data-n=7 class=on>Last 7 days</button><button data-n=30>Last 30 days</button></div>
<div class=lg><span><i style="background:var(--on)"></i>At the desk</span><span><i style="background:var(--we)"></i>Weekend work</span><span><i style="background:var(--away)"></i>Away</span><span><i style="background:repeating-linear-gradient(135deg,#333 0 2px,transparent 2px 4px)"></i>No data</span></div></div>
<div class=card><h2>What stands out</h2><div class=ins id=ins></div></div>
<div class=card><h2><span>Day by day</span><span style="text-transform:none;letter-spacing:0;display:flex;gap:10px;align-items:center">Hover to compare &#xb7; tap for details <button class=tg id=wet>Hide weekends</button></span></h2><div class=ax id=dax style="margin:0 74px 4px 90px"></div><div class=rows id=rows></div></div>
<div class=two><div class=card><h2>By hour <span style="text-transform:none;letter-spacing:0">workdays &#xb7; share of sensor-on time</span></h2><div class=cols id=cols></div><div class=lab id=clab></div></div>
<div class=card><h2>By weekday <span style="text-transform:none;letter-spacing:0">average</span></h2><div id=wds></div></div></div>
<footer><span>Kept on the board for 35 days in 5-minute steps.</span><span><a href="/desk.csv">Download CSV</a><a href="/presence">Presence sensor</a><a href="/">Back</a></span></footer>
</div><div id=tip></div>
<script>
var D=null,R=7,DAYS=[],T0=Date.now(),$=function(i){return document.getElementById(i)},tip=$("tip");
var WD=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"],WDL=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
MO=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function z(n){return(n<10?"0":"")+n}
function hm(s){return(s*5/60|0)+":"+z(s*5%60)}
function dur(m){m=Math.round(m);return m>=60?(m/60|0)+"h "+z(m%60)+"m":m+" min"}
function hn(h){var b=(h+1)%24,sa=h<12?"AM":"PM",sb=b<12?"AM":"PM",a=h%12||12,c=b%12||12;return sa==sb?a+"-"+c+" "+sb:a+" "+sa+"-"+c+" "+sb}
function med(x){x=x.slice().sort(function(a,b){return a-b});return x.length?x[x.length>>1]:null}
function bytes(h){var o=[];for(var i=0;i<h.length;i+=2)o.push(parseInt(h.substr(i,2),16));return o}
function decode(r){var pb=bytes(r[5]),kb=bytes(r[6]),p=[],k=[],s,h;for(s=0;s<288;s++){h=s/6|0;p.push(pb[s>>3]>>(s&7)&1);k.push(kb[h>>3]>>(h&7)&1)}
 var d={n:r[0],y:r[1],m:r[2],d:r[3],w:r[4],p:p,k:k,min:0};d.min=p.reduce(function(a,b){return a+b},0)*5;d.runs=sit(p);return d}
function sit(p){var o=[],st=null,g=0,l=0;for(var s=0;s<289;s++){var x=s<288&&p[s];if(x){if(st===null)st=s;g=0;l=s}else if(st!==null){if(++g>1){o.push([st,l]);st=null;g=0}}}return o}
function state(d,s){return d.p[s]?2:d.k[s]?1:0}
function lbl(d){return WD[d.w]+" "+d.d}
function bar(d,cls){var h="",s=0;while(s<288){var t=state(d,s),e=s;while(e<288&&state(d,e)==t)e++;
 if(t)h+="<i class="+(t==2?"p":"a")+" data-a="+s+" data-b="+(e-1)+" style='left:"+(s/2.88)+"%;width:"+((e-s)/2.88)+"%'></i>";s=e}
 return"<div class='tl "+(cls||"")+"'>"+h+"<div class=grid></div></div>"}
function axis(){var h="";for(var i=0;i<=24;i+=3)h+="<span style='left:"+(i/24*100)+"%'>"+i+"</span>";return h}
function runOf(d,s){for(var i=0;i<d.runs.length;i++)if(s>=d.runs[i][0]-1&&s<=d.runs[i][1]+1)return d.runs[i];return null}
function showTip(e,html){tip.innerHTML=html;tip.style.display="block";var x=e.clientX+14,y=e.clientY+14,w=tip.offsetWidth,hh=tip.offsetHeight;
 if(x+w>innerWidth-8)x=e.clientX-w-14;if(y+hh>innerHeight-8)y=e.clientY-hh-14;tip.style.left=x+"px";tip.style.top=y+"px"}
function hide(){tip.style.display="none"}
function slotAt(el,e){var r=el.getBoundingClientRect();return Math.max(0,Math.min(287,((e.clientX-r.left)/r.width*288)|0))}
function slotTip(d,s){var t=state(d,s),r=runOf(d,s),m=s*5,
 h="<b>"+lbl(d)+" "+MO[d.m-1]+" \u00b7 "+(m/60|0)+":"+z(m%60)+"</b>"+(t==2?"<span class=up>At the desk</span>":t==1?"Away":"<span style='color:var(--dim)'>No data</span>");
 if(r&&t==2)h+="<br>Sitting "+hm(r[0])+"\u2013"+hm(r[1]+1)+" ("+dur((r[1]-r[0]+1)*5)+")";return h}
function nowMin(){return D?(D.now+(Date.now()-T0)/60000)%1440:0}

function stats(days){var st={n:days.length,total:0,hp:[],hk:[],wm:[0,0,0,0,0,0,0],wn:[0,0,0,0,0,0,0],starts:[],ends:[],lg:[0],nr:0,rm:0},i;
 for(i=0;i<24;i++){st.hp.push(0);st.hk.push(0)}
 days.forEach(function(d){st.total+=d.min;st.wm[d.w]+=d.min;st.wn[d.w]++;
  for(var s=0;s<288;s++)if(d.k[s]){st.hk[s/12|0]++;if(d.p[s])st.hp[s/12|0]++}
  if(d.runs.length){st.starts.push(d.runs[0][0]);st.ends.push(d.runs[d.runs.length-1][1]);
   d.runs.forEach(function(r){var m=(r[1]-r[0]+1)*5;st.nr++;st.rm+=m;if(m>st.lg[0])st.lg=[m,d,r[0],r[1]]})}});
 st.avg=st.n?st.total/st.n:0;st.a=med(st.starts);st.b=med(st.ends);return st}

function ring(f){var c=2*Math.PI*16,v=Math.min(1,f);
 return"<svg class=ring width=40 height=40 viewBox='0 0 40 40'><circle cx=20 cy=20 r=16 fill=none stroke='rgba(255,255,255,.08)' stroke-width=4 /><circle cx=20 cy=20 r=16 fill=none stroke='url(#g)' stroke-width=4 stroke-linecap=round stroke-dasharray='"+(c*v)+" "+c+"' transform='rotate(-90 20 20)'/><defs><linearGradient id=g><stop offset=0 stop-color='#3ef0a0'/><stop offset=1 stop-color='#22c3e6'/></linearGradient></defs></svg>"}
function kpi(l,v,s,x){return"<div class='card kpi'>"+(x||"")+"<span class=l>"+l+"</span><span class='v num'>"+v+"</span><span class=s>"+s+"</span></div>"}

function renderToday(st){var t=DAYS.filter(function(d){return d.n==D.today})[0],el=$("today");
 if(!t){el.innerHTML="<p class=empty>Nothing recorded yet today.</p>";$("tsum").textContent="";return t}
 var nm=nowMin(),runs=t.runs;
 el.innerHTML=bar(t,"big")+"<div class=ax>"+axis()+"</div><div class=chips>"+(runs.map(function(r,i){var m=(r[1]-r[0]+1)*5;
  return"<span class='chip"+(m<=10?" short":"")+"' data-i="+i+"><b class=num>"+hm(r[0])+"\u2013"+hm(r[1]+1)+"</b><em>"+dur(m)+"</em></span>"}).join("")||"<span class=empty>No sittings yet.</span>")+"</div>"+
  (runs.length?"<p class=sub>"+runs.length+" sitting"+(runs.length>1?"s":"")+" \u00b7 first sat down "+hm(runs[0][0])+" \u00b7 last seen "+hm(runs[runs.length-1][1]+1)+(t.w>4?" \u00b7 off day":st.avg?" \u00b7 "+Math.round(t.min*100/st.avg)+"% of your workday average":"")+"</p>":"");
 var tl=el.querySelector(".tl");tl.style.height="52px";
 tl.insertAdjacentHTML("beforeend","<div class=now style='left:"+(nm/14.4)+"%'></div>");
 $("tsum").textContent=dur(t.min)+" so far";
 hook(tl,t);
 el.querySelectorAll(".chip").forEach(function(c){c.onclick=function(){var r=runs[+c.dataset.i],on=!c.classList.contains("on");
  el.querySelectorAll(".chip").forEach(function(x){x.classList.remove("on")});tl.querySelectorAll(".p").forEach(function(x){
  x.classList.toggle("hl",on&&+x.dataset.a<=r[1]&&+x.dataset.b>=r[0])});if(on)c.classList.add("on")}});
 return t}

function hook(tl,d,xh,box){tl.addEventListener("pointermove",function(e){var s=slotAt(tl,e);showTip(e,slotTip(d,s));
  if(xh){var r=tl.getBoundingClientRect(),b=box.getBoundingClientRect(),x=r.left-b.left+(s+.5)/288*r.width;xh.style.display="block";xh.style.left=x+"px";xh.firstChild.textContent=hm(s)}});
 tl.addEventListener("pointerleave",function(){hide();if(xh)xh.style.display="none"})}

function isWe(d){return d.w>4}
function render(){var all=DAYS,done=all.filter(function(d){return d.n!=D.today}).slice(-R),
 shown=all.filter(function(d){return d.n>D.today-R-1}),wk=done.filter(function(d){return!isWe(d)}),we=done.filter(isWe),
 st=stats(wk),sw=stats(we),prev=null;
 if(R==7)prev=stats(all.filter(function(d){return d.n<D.today-7&&d.n>=D.today-14&&!isWe(d)}));
 var ref=all[all.length-1],wcal=0;   // weekend days on the calendar in the range (with or without data)
 if(ref)for(var n=D.today-R;n<D.today;n++)if(((ref.w+n-ref.n)%7+7)%7>4)wcal++;
 sw.cal=wcal;sw.worked=we.filter(function(d){return d.min>0}).length;
 var t=renderToday(st),delta="",off=t&&isWe(t);
 if(prev&&prev.n&&prev.avg){var p=Math.round((st.avg-prev.avg)*100/prev.avg);delta="<span class="+(p>=0?"up":"down")+">"+(p>=0?"\u25b2 ":"\u25bc ")+Math.abs(p)+"%</span> vs week before"}
 var lg=st.lg;
 $("kpis").innerHTML=kpi(off?"Today \u00b7 off day":"Today",t?dur(t.min):"\u2013",off?(t.min?"<span style='color:var(--we)'>weekend bonus time</span>":"enjoy the day off"):st.avg&&t?Math.round(t.min*100/st.avg)+"% of a usual workday":"so far",t&&st.avg&&!off?ring(t.min/st.avg):"")+
  kpi("Workday average",st.n?dur(st.avg):"\u2013",delta||(st.n+" workday"+(st.n==1?"":"s")+" \u00b7 "+dur(st.total)+" total"))+
  kpi("Usual workday",st.a!==null?hm(st.a)+"<span style='color:var(--mu)'> \u2192 </span>"+hm(st.b+1):"\u2013","typical start \u2192 finish, Mon\u2013Fri")+
  kpi("Longest sitting",lg[1]?dur(lg[0]):"\u2013",lg[1]?WD[lg[1].w]+" "+lg[1].d+" "+MO[lg[1].m-1]+", "+hm(lg[2])+"\u2013"+hm(lg[3]+1):"no sittings yet");
 insights(st,sw);days(shown);hours(st);wdays(st,sw)}

function insights(st,sw){var o=[];
 if(!st.n&&!sw.n){$("ins").innerHTML="<p class=empty>No data yet. The timeline fills in while the presence sensor is working.</p>";return}
 var pct=[];for(var h=0;h<24;h++)if(st.hk[h]>=6)pct.push([st.hp[h]*100/st.hk[h]|0,h]);
 var top=pct.slice().sort(function(a,b){return b[0]-a[0]}).slice(0,3).filter(function(x){return x[0]>0});
 if(top.length)o.push(["\u26a1","Peak hours",top.map(function(x){return hn(x[1])+" ("+x[0]+"%)"}).join(", ")]);
 if(st.a!==null){var lo=st.a/12|0,hi=st.b/12|0,ins=pct.filter(function(x){return x[1]>lo&&x[1]<hi});
  if(ins.length){var q=ins.reduce(function(a,b){return b[0]<a[0]?b:a});o.push(["\u2615","Quietest stretch",hn(q[1])+" \u2014 only "+q[0]+"% at the desk inside your usual day"])}}
 var wd=[];for(var i=0;i<5;i++)if(st.wn[i])wd.push([st.wm[i]/st.wn[i],i]);
 if(wd.length>=2){wd.sort(function(a,b){return b[0]-a[0]});var a=wd[0],b=wd[wd.length-1];o.push(["\ud83d\udcc5","Busiest vs lightest workday",WDL[a[1]]+" ("+dur(a[0])+") vs "+WDL[b[1]]+" ("+dur(b[0])+")"])}
 if(st.nr)o.push(["\u23f1","Sitting rhythm","Avg sitting "+dur(st.rm/st.nr)+", "+(st.nr/st.n).toFixed(1)+" sittings a day"]);
 if(st.starts.length>=3){var sd=0,m=st.starts.reduce(function(a,b){return a+b},0)/st.starts.length;st.starts.forEach(function(x){sd+=(x-m)*(x-m)});
  sd=Math.sqrt(sd/st.starts.length)*5;o.push(["\ud83c\udfaf","Start-time consistency",(sd<45?"Steady":sd<90?"Fairly regular":"All over the place")+" \u2014 first sit-down varies by \u00b1"+dur(sd)])}
 if(sw.cal){var wt=sw.worked?"Worked "+sw.worked+" of "+sw.cal+" weekend days \u00b7 "+dur(sw.total)+" in all ("+dur(sw.total/sw.worked)+" on a day you did)":"Fully off on all "+sw.cal+" weekend days \u2014 nice";
  o.push([sw.worked?"\ud83c\udf19":"\ud83c\udf34","Weekends",wt])}
 o.push(["\u03a3","Total",dur(st.total+sw.total)+" \u2014 "+dur(st.total)+" on "+st.n+" workday"+(st.n==1?"":"s")+(sw.total?", "+dur(sw.total)+" on weekends":"")]);
 $("ins").innerHTML=o.map(function(x){return"<div class=in><div class=ic>"+x[0]+"</div><div><b>"+x[1]+"</b><span>"+x[2]+"</span></div></div>"}).join("")}

var HW=false;try{HW=localStorage.deskHW=="1"}catch(_){}
function days(shown){var box=$("rows");box.className="rows"+(R>7?" m":"")+(HW?" nowe":"");$("wet").classList.toggle("on",HW);$("wet").textContent=HW?"Show weekends":"Hide weekends";$("dax").innerHTML=axis();
 if(!shown.length){box.innerHTML="<p class=empty>No days recorded yet.</p>";return}
 var list=shown.slice().reverse();
 box.innerHTML="<div class=xh><span></span></div>"+list.map(function(d,i){return"<div class='row"+(d.n==D.today?" today":"")+(isWe(d)?" off":"")+"' data-i="+i+"><span class='d"+(d.w>4?" we":"")+"'>"+(d.n==D.today?"Today":lbl(d))+(isWe(d)?"<span class=off-b>OFF</span>":"")+"</span>"+bar(d)+"<span class='t num'>"+dur(d.min)+"</span><div class=det></div></div>"}).join("");
 var xh=box.firstChild;
 box.querySelectorAll(".row").forEach(function(row){var d=list[+row.dataset.i];hook(row.querySelector(".tl"),d,xh,box);
  row.onclick=function(e){var det=row.querySelector(".det");if(det.contains(e.target))return;var on=!det.classList.contains("on");
   box.querySelectorAll(".det").forEach(function(x){x.classList.remove("on")});if(!on)return;
   var r=d.runs,lg=r.reduce(function(a,b){return b[1]-b[0]>a[1]-a[0]?b:a},r[0]||[0,-1]);
   det.innerHTML=r.length?"<div class=chips style='margin-top:4px'>"+r.map(function(x){var m=(x[1]-x[0]+1)*5;return"<span class='chip"+(m<=10?" short":"")+"'><b class=num>"+hm(x[0])+"\u2013"+hm(x[1]+1)+"</b><em>"+dur(m)+"</em></span>"}).join("")+
    "</div><p class=sub>"+r.length+" sittings \u00b7 "+hm(r[0][0])+" \u2192 "+hm(r[r.length-1][1]+1)+" \u00b7 longest "+dur((lg[1]-lg[0]+1)*5)+"</p>":"<p class=sub>No sittings this day.</p>";
   det.classList.add("on")}})}

function hours(st){var c=$("cols");if(!st.n){c.innerHTML="<p class=empty>No data yet.</p>";$("clab").innerHTML="";return}
 var v=[],h;for(h=0;h<24;h++)v.push(st.hk[h]?st.hp[h]*100/st.hk[h]|0:0);
 var top=v.slice().sort(function(a,b){return b-a})[2]||1,mx=Math.max.apply(null,v)||1,band="";
 if(st.a!==null)band="<div class=band style='left:"+(st.a/288*100)+"%;width:"+((st.b+1-st.a)/288*100)+"%'></div>";
 c.innerHTML=band+v.map(function(p,h){var ht=Math.max(1.5,p/mx*100);return"<div class='col"+(p>=top&&p>0?" top":"")+"' data-h="+h+" style='--h:"+ht+"%'><i style='height:"+ht+"%'></i>"+(p>=top&&p>0?"<em>"+p+"%</em>":"")+"</div>"}).join("");
 c.querySelectorAll(".col").forEach(function(el){var h=+el.dataset.h;el.onpointermove=function(e){showTip(e,"<b>"+hn(h)+"</b>"+v[h]+"% at the desk<br><span style='color:var(--mu)'>"+dur(st.hp[h]*5)+" of "+dur(st.hk[h]*5)+" sensor-on</span>")};el.onpointerleave=hide});
 var l="";for(h=0;h<24;h++)l+="<div>"+(h%3?"":h)+"</div>";$("clab").innerHTML=l}

function wdays(st,sw){var o=[],v=[],mx=0,best=-1,i,a;
 for(i=0;i<7;i++){var x=i>4?sw:st;v.push(x.wn[i]?x.wm[i]/x.wn[i]:null);if(v[i]>mx)mx=v[i];if(i<5&&v[i]!=null&&(best<0||v[i]>v[best]))best=i}
 for(i=0;i<7;i++){a=v[i]||0;o.push("<div class='wd"+(i==best?" best":"")+(i>4?" off":"")+"'><span>"+WD[i]+(i>4?"<span class=off-b>OFF</span>":"")+"</span><div class=b><i style='width:"+(mx?a*100/mx:0)+"%'></i></div><span class='t num'>"+(v[i]!=null?dur(a):"\u2013")+"</span></div>")}
 $("wds").innerHTML=st.n||sw.n?o.join(""):"<p class=empty>No data yet.</p>"}

function load(){fetch("/desk.json").then(function(r){return r.json()}).then(function(j){D=j;T0=Date.now();DAYS=j.days.map(decode);$("nok").style.display=j.ok?"none":"block";render()}).catch(function(){})}
function live(){fetch("/presence.json").then(function(r){return r.json()}).then(function(d){var p=$("live"),t=$("lt");
 if(!d.on){p.className="pill";t.textContent="Sensor off"}else if(d.here){p.className="pill on";t.textContent="At the desk"+(d.sitting!=null?" \u00b7 "+dur(d.sitting/60):"")}
 else{p.className="pill";t.textContent="Away"}}).catch(function(){$("lt").textContent="Offline"})}
$("rng").onclick=function(e){var b=e.target.closest("button");if(!b)return;R=+b.dataset.n;
 this.querySelectorAll("button").forEach(function(x){x.classList.toggle("on",x==b)});try{localStorage.deskR=R}catch(_){}if(D)render()};
try{if(localStorage.deskR==30)$("rng").children[1].click()}catch(_){}
$("wet").onclick=function(){HW=!HW;try{localStorage.deskHW=HW?"1":"0"}catch(_){}if(D)render()};
load();live();setInterval(function(){if(!document.hidden)live()},15000);setInterval(function(){if(!document.hidden)load()},120000);
document.addEventListener("scroll",hide,{passive:true});
</script></body></html>"""


@server.route("/desk")
def desk_page(request: Request):
    return Response(request, DESK_PAGE, content_type="text/html")


@server.route("/desk.json")
def desk_json(request: Request):
    """Every stored day as [day number, year, month, day, weekday, at-desk bits (hex), sensor-on bits (hex)]."""
    out = []
    if tl_day is not None:
        for d in range(tl_day - TL_DAYS + 1, tl_day + 1):
            rec = tl_rec if d == tl_day else tl_read(d)
            if rec is None or not any(rec[38:TL_REC]):
                continue
            t = day_date(d)
            out.append([d, t.tm_year, t.tm_mon, t.tm_mday, t.tm_wday,
                        "".join("%02x" % b for b in rec[2:38]), "".join("%02x" % b for b in rec[38:TL_REC])])
    t = time.localtime()
    return Response(request, json.dumps({"ok": tl_ok, "today": tl_day, "now": t.tm_hour * 60 + t.tm_min, "days": out}),
                    content_type="application/json")


@server.route("/desk.csv")
def desk_csv(request: Request):
    rows = ["date,weekday,desk_minutes,first,last,sittings,longest_minutes"]
    for d, pres, known in tl_history(TL_DAYS):
        t = day_date(d)
        runs = tl_sittings(pres)
        rows.append("%d-%02d-%02d,%s,%d,%s,%s,%d,%d" % (
            t.tm_year, t.tm_mon, t.tm_mday, WEEKDAYS[t.tm_wday], sum(pres) * 5,
            _slot_hm(runs[0][0]) if runs else "", _slot_hm(runs[-1][1] + 1) if runs else "",
            len(runs), max([(b - a + 1) * 5 for a, b in runs] or [0])))
    return Response(request, "\n".join(rows) + "\n", content_type="text/csv")


# ------------------------------------------------------------- Presence sensor page
PRES_PAGE = """<!doctype html><html><head><meta name=viewport content="width=device-width">
<title>Presence sensor</title><style>
body{font-family:sans-serif;background:#111;color:#ddd;padding:16px;max-width:560px;margin:auto}
a{color:#8ab4f8}#big{font-size:44px;font-weight:bold;margin:10px 0;padding:18px;border-radius:12px;text-align:center}
table{border-collapse:collapse;width:100%%}td{padding:7px 4px;border-bottom:1px solid #222}td:first-child{color:#999;width:45%%}
pre{background:#1a1a1a;padding:10px;border-radius:8px;font-size:13px;white-space:pre-wrap;min-height:60px}
.note{background:#2a2a14;border-left:4px solid #e0b020;padding:10px;margin:10px 0;font-size:14px}
</style></head><body><h2>Presence sensor</h2>
<div id=big style="background:#333">...</div>
<table>
<tr><td>OT2 pin (GPIO %s)</td><td id=pin>-</td></tr>
<tr><td>Serial text says</td><td id=said>-</td></tr>
<tr><td>Distance reading</td><td id=dist>-</td></tr>
<tr><td>Sensor settings</td><td id=cfgm>-</td></tr>
<tr><td>Range rule</td><td id=rule>-</td></tr>
<tr><td>Fixed object ignored</td><td id=fixd>-</td></tr>
<tr><td>Serial bytes received</td><td id=bytes>-</td></tr>
<tr><td>Changed</td><td id=chg>-</td></tr>
<tr><td>Screen</td><td id=scr>-</td></tr>
<tr><td>At the desk today</td><td id=desk>-</td></tr>
<tr><td>This sitting</td><td id=sit>-</td></tr>
</table>
<p>Last lines from the sensor (GPIO %s):</p><pre id=lines></pre>
<div class=note id=help></div>
<p>Only notice people up to:
<a href="/presence/range?m=1.4">1.4 m</a> &nbsp; <a href="/presence/range?m=2.1">2.1 m</a> &nbsp;
<a href="/presence/range?m=3.5">3.5 m</a> &nbsp; <a href="/presence/range?m=">sensor default</a><br>
<br>Ignore anything closer than:
<a href="/presence/range?n=0">0 m</a> &nbsp; <a href="/presence/range?n=0.7">0.7 m</a> &nbsp;
<a href="/presence/range?n=1.4">1.4 m</a><br>
<a href="/presence/range?send=1">Send these settings to the sensor</a>
<small>(experimental: so far this has left the sensor silent until the USB is unplugged)</small><br>
<a href="/presence/unstick">Sensor gone quiet? Unstick it</a> &nbsp;
<a href="/presence/hello">Test the white wire</a><br>
<small>Your chair should sit between the two. Something right next to the sensor (a charger, cables)
that keeps it saying "someone there": ignore the first 0.7 m and put the sensor 1 m or more from your seat.</small></p>
<p><a href="/desk">Desk timeline and weekly / monthly insights</a></p>
<p><a href="/presence/summary">Today's desk summary</a> (sent to your phone at night)</p>
<p><a href="/presence/scan">Find the sensor wires (pin scan)</a></p>
<p><a href="/settings#presence">Presence settings</a> &nbsp; <a href="/">Back</a></p>
<script>
function ago(s){s=Math.round(s);return s<90?s+"s ago":Math.round(s/60)+" min ago"}
function hm(s){var m=Math.floor(s/60);return m>=60?Math.floor(m/60)+"h "+(m%%60)+"m":m+" min"}
function tick(){fetch("/presence.json").then(function(r){return r.json()}).then(function(d){
 var b=document.getElementById("big");
 b.textContent=d.here?"SOMEONE THERE":(d.phantom?"NOBODY (only the fixed object)":"NOBODY");
 fixd.textContent=d.band===null?"none found yet":("Range "+d.band+(d.phantom?" - ignoring it now":""));b.style.background=d.here?"#1e7a3e":"#5a2a2a";
 pin.textContent=d.pin===null?"not set up":(d.pin?"HIGH (someone there)":"LOW (nobody)");
 said.textContent=d.said===null?"nothing yet":(d.said?"ON":"OFF");
 dist.textContent=d.dist===null?"-":"Range "+d.dist;cfgm.textContent=d.cfg;rule.textContent=d.rule;
 bytes.textContent=d.bytes;chg.textContent=ago(d.changed);
 scr.textContent=!d.on?"presence switched off in Settings":(d.asleep?"OFF (nobody here)":
  (d.off_in===null?"on":"on - turns off in "+hm(d.off_in)));
 desk.textContent=hm(d.desk);sit.textContent=d.sitting===null?"-":hm(d.sitting);
 lines.textContent=d.lines.join("\\n")||"(nothing received)";
 var h=[];
 if(d.err)h.push("Problem: "+d.err);
 if(d.pin===false&&!d.seen)h.push("OT2 has never gone high. Sit in front of the sensor with the gold antennas facing you. Still nothing: check the purple wire is on the 5th pin of the left header (GPIO 16) and the yellow wire on the 1st (3V).");
 if(d.bytes==0)h.push("No serial data yet. That's fine for presence (OT2 does the work). For distance, check the blue wire: sensor TX to the 9th pin (GPIO 44).");
 if(d.seen&&d.bytes>0)h.push("Sensor working. Walk away and the board's screen turns off after the away time in Settings.");
 help.innerHTML=h.join("<br><br>");
}).catch(function(){}).then(function(){setTimeout(tick,700)})}
tick();
</script></body></html>"""


@server.route("/presence")
def presence_page(request: Request):
    return Response(request, PRES_PAGE % (esc(str(cfg("PRES_PIN") or "16")), esc(str(cfg("PRES_UART") or "44"))),
                    content_type="text/html")


@server.route("/presence/scan")
def presence_scan(request: Request):
    """Which header pins does the sensor drive? Frees the sensor pins for a moment and samples every
    free pin: a powered sensor holds its TX high and OT2 high while someone is there."""
    global pres_io, pres_uart
    for o in (pres_io, pres_uart):
        try:
            if o is not None:
                o.deinit()
        except Exception:  # noqa: BLE001
            pass
    pres_io = pres_uart = None
    names = {16: "left 5", 21: "left 6", 17: "left 7", 18: "left 8", 44: "left 9", 43: "left 10",
             13: "right", 12: "right", 11: "right", 10: "right", 3: "right", 2: "right", 1: "right"}
    busy = str(cfg("BUZZER_PIN") or "1")
    rows = []
    for g, where in names.items():
        if str(g) == busy and buzzer is not None:
            rows.append((g, where, "buzzer"))
            continue
        try:
            io = digitalio.DigitalInOut(getattr(microcontroller.pin, "GPIO%d" % g))
            io.switch_to_input(pull=digitalio.Pull.DOWN)
            hi = 0
            for _ in range(300):
                hi += io.value
            io.deinit()
            rows.append((g, where, "HIGH" if hi > 270 else ("toggling (%d%% high)" % (hi // 3)) if hi else "low"))
        except Exception as e:  # noqa: BLE001
            rows.append((g, where, "busy (%s)" % type(e).__name__))
    presence_init()
    found = [r for r in rows if r[2].startswith(("HIGH", "toggling"))]
    tip = ("Nothing drives any pin, so the sensor isn't powered (or is faulty). Check its 3V3 and GND "
           "wires on both ends." if not found else
           "Pins the sensor drives: %s. Sensor TX sits HIGH all the time; OT2 is HIGH only while "
           "someone is in front of it. Sit in front of it and scan again, then step away and scan "
           "once more." % ", ".join("GPIO %d (%s)" % (g, w) for g, w, _ in found))
    body = "".join("<tr><td>GPIO %d</td><td>%s</td><td>%s</td></tr>" % (g, w, v) for g, w, v in rows)
    return Response(request, PAGE.replace("Zerodha login", "Find the sensor wires") % (
        esc(tip), "<table style='width:100%%'><tr><td>Pin</td><td>Header, pin from USB end</td><td>Reads</td></tr>"
        "%s</table><p><a href='/presence/scan'>Scan again</a> &nbsp; <a href='/presence' "
        "style='background:#444'>Back</a></p>" % body), content_type="text/html")


@server.route("/presence/range")
def presence_range(request: Request):
    q = request.query_params
    for key, cfg_key in (("m", "PRES_MAX_M"), ("n", "PRES_MIN_M")):
        v = q.get(key, safe=False)
        if v is None:
            continue
        try:
            CFG[cfg_key] = "%.1f" % float(v.strip()) if v.strip() else ""
        except ValueError:
            pass
    try:
        save_cfg()
    except Exception as e:  # noqa: BLE001
        log_err("presence range save: %r" % (e,))
    global pres_cfg_msg
    if q.get("send", safe=False) == "1":
        radar_config()
    else:
        pres_cfg_msg = "saved, not sent yet"
    return Response(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/presence">',
                    content_type="text/html")


@server.route("/presence/unstick")
def presence_unstick(request: Request):
    global pres_cfg_msg
    pres_cfg_msg = radar_unstick()
    return Response(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/presence">',
                    content_type="text/html")


@server.route("/presence/hello")
def presence_hello(request: Request):
    global pres_cfg_msg
    pres_cfg_msg = radar_hello()
    return Response(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/presence">',
                    content_type="text/html")


@server.route("/presence/summary")
def presence_summary(request: Request):
    global pres_cfg_msg
    if request.query_params.get("send", safe=False) == "1":
        st = summary_send()
        body = "<p>%s</p>" % esc(st)
    else:
        body = ""
    title, msg = summary_text()
    when = summary_at()
    return Response(request, PAGE.replace("Zerodha login", "Desk summary") % (
        "Sent by ntfy every day at %s." % ("%d:%02d" % when if when else "never (switched off in Settings)"),
        "%s<h3>%s</h3><pre style='white-space:pre-wrap'>%s</pre>"
        "<p><a href='/presence/summary?send=1'>Send it to my phone now</a> &nbsp; "
        "<a href='/presence' style='background:#444'>Back</a></p>" % (body, esc(title), esc(msg))),
        content_type="text/html")


@server.route("/presence.json")
def presence_json(request: Request):
    now = time.monotonic()
    idle = now - max(pres_last_here, pres_poke)
    off_in = None
    if pres_on() and pres_seen and away_secs() and not pres_here and not screen_asleep:
        off_in = max(0, away_secs() - idle)
    d = {"here": bool(pres_here), "pin": pres_level, "said": pres_said, "dist": pres_dist,
         "bytes": pres_bytes, "changed": now - pres_changed, "asleep": screen_asleep,
         "on": pres_on(), "seen": pres_seen, "off_in": off_in, "desk": desk_secs,
         "sitting": None if pres_session is None else now - pres_session, "err": pres_err,
         "cfg": pres_cfg_msg, "phantom": pres_phantom,
         "rule": ("off" if not pres_limits() else
                  "at the desk at Range %d or less, away at %d or more - now: %s" % (
                      pres_limits()[0], pres_limits()[1],
                      "no reading" if pres_rstate is None or now - pres_rng_at > 5 else
                      ("at the desk" if pres_rstate else "too far, counts as away"))),
         "band": None if pres_band is None else "%d-%d" % (pres_band[0] + 1, pres_band[1] - 1),
         "lines": ["%s ago  %s%s" % (_ago(now - t_), ln, "  (x%d)" % n if n > 1 else "")
                   for t_, ln, n in pres_lines]}
    return Response(request, json.dumps(d), content_type="application/json")


# ------------------------------------------------------------- Animations page
def anim_html(msg=""):
    left = play_until - time.monotonic()
    out = ['<div class=note>%s</div>' % msg] if msg else []
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/settings">Settings</a></p>')
    if play_name and left > 0:
        out.append('<div class=note>Playing <b>%s</b>%s &nbsp; <a href="/anim/play?a=stop">Stop</a></div>'
                   % (esc(SCREEN_LABELS.get(play_name, play_name)),
                      " until you stop it" if left > 86400 else " for %d more min" % (left // 60 + 1)))
    out.append('<form action="/anim/play"><label>Play for <select name=m>%s</select></label>'
               % _opt((("1", "1 minute"), ("5", "5 minutes"), ("15", "15 minutes"), ("60", "1 hour"),
                       ("0", "Until I stop it")), "5"))
    for name in SAVERS:
        out.append('<div class=row><span class=name><b>%s</b>%s</span>'
                   '<button name=a value=%s style="margin:0;padding:8px 16px">Play</button></div>'
                   % (esc(SCREEN_LABELS.get(name, name)),
                      " <small>(playing)</small>" if name == play_name and left > 0 else "", name))
    out.append('</form><p><small>On the board: BOOT on the weather, portfolio, markets or clock screen starts '
               'an animation; BOOT again shows the next one; KEY stops it. Choose the night-time one in '
               '<a href="/settings">Settings</a>.</small></p>')
    page = SET_PAGE.replace("Dashboard settings</title>", "Animations</title>").replace(
        "<h2>Dashboard settings</h2>", "<h2>Animations</h2>")
    return page % "".join(out)


@server.route("/anim")
def anim_page(request: Request):
    return _page(request, anim_html())


@server.route("/anim/play")
def anim_play(request: Request):
    global play_until
    q = request.query_params
    a = q.get("a", safe=False) or ""
    if a == "stop":
        play_until = 0.0                    # the main loop puts the normal screen back
    elif a in SAVERS:
        try:
            mins = int(q.get("m", safe=False) or "5")
        except ValueError:
            mins = 5
        play(a, max(0, min(mins, 600)) * 60)
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/anim">')


# ------------------------------------------------------------- Ask AI + Stock advisor pages
ASK_CSS = ("textarea{width:100%%;box-sizing:border-box;font-size:17px;padding:10px;background:#1c1c1c;"
           "color:#eee;border:1px solid #444;border-radius:8px;font-family:inherit}"
           ".q{color:#f0b49a;margin:14px 0 4px}.a{font-size:17px;line-height:1.45;white-space:pre-wrap}"
           ".v{display:flex;gap:10px;align-items:center;padding:10px 0;border-bottom:1px solid #222}"
           ".v b{min-width:110px}.tag{padding:3px 9px;border-radius:10px;font-size:13px;color:#fff}"
           ".RECOMMEND{background:#1e8e4e}.REJECT{background:#b03a3a}.NODATA{background:#555}"
           ".v small{color:#999}.rep{white-space:pre-wrap;font-size:15px;line-height:1.5;background:#181818;"
           "padding:12px;border-radius:8px}")


def _ai_page(title, body, refresh=False):
    page = SET_PAGE.replace("Dashboard settings</title>", "%s</title>" % title).replace(
        "<h2>Dashboard settings</h2>", "<h2>%s</h2>" % title).replace("</style>", ASK_CSS + "</style>")
    if refresh:                                   # while Claude works: look again in a few seconds
        page = page.replace("<title>", '<meta http-equiv="refresh" content="5"><title>', 1)
    return page % body


def _ai_notes(kind):
    out = []
    if not CLAUDE_KEY:
        out.append('<div class=note>Add <b>ANTHROPIC_API_KEY = "sk-ant-..."</b> to settings.toml on the board, '
                   'then restart it. The key is never shown on these pages.</div>')
    if ai_err[kind]:
        out.append('<div class=note>That didn\'t work: %s<br>The board still shows the last answer.</div>'
                   % esc(ai_err[kind]))
    busy = ai_busy == kind or (ai_job is not None and ai_job["kind"] == kind)
    if busy:
        out.append('<div class=note>Claude is working on it - this page refreshes by itself. '
                   'The board shows the progress.</div>')
    return out, busy


def _ai_cost(kind):
    """'Last request ~$0.02 ... This month ~$1.20 over 40 requests' (estimates)."""
    bits = []
    u = ai_last_cost.get(kind)
    if u:
        bits.append("Last request ~$%.3f (%d tokens in, %d out, %d web search%s)" % (
            u.get("usd", 0), u["in"], u["out"], u["search"], "" if u["search"] == 1 else "es"))
    sp = CFG.get("AI_SPEND")
    if isinstance(sp, list) and len(sp) == 3:
        bits.append("%s so far: ~$%.2f over %d request%s (all Claude requests)" % (
            sp[0], sp[1], sp[2], "" if sp[2] == 1 else "s"))
    return ('<p><small>%s &middot; estimates; the Anthropic Console has the real bill.</small></p>'
            % " &middot; ".join(bits)) if bits else ""


def _ai_queue(kind, q, news=False):
    global ai_job
    if not CLAUDE_KEY or ai_busy or ai_job is not None:
        return False
    ai_job = {"kind": kind, "q": q, "news": news}
    ai_err[kind] = ""
    return True


def ask_html(msg=""):
    out, busy = _ai_notes("ask")
    if msg:
        out.insert(0, '<div class=note>%s</div>' % msg)
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/ask/do?op=show">Show on the board</a> &nbsp; '
               '<a href="/advisor">Stock advisor</a></p>')
    if not busy:
        out.append('<form action="/ask/go"><textarea name=q rows=3 maxlength=300 placeholder="Ask anything - '
                   'the answer stays on the board until you ask again" autofocus></textarea>'
                   '<p><button>Ask</button> <small>Answers are kept short to fit the screen. '
                   'Takes a few seconds (longer when it searches the web).</small></p></form>')
    out.append(_ai_cost("ask"))
    if ask_screen.a:
        out.append('<h3>On the board now</h3><div class=q>&gt; %s</div><div class=a>%s</div>'
                   '<p><small>%s &middot; %s &middot; <a href="/ask/do?op=clear">clear</a></small></p>'
                   % (esc(ask_screen.q), esc(ask_screen.a), esc(ask_screen.when), esc(claude_model())))
    return _ai_page("Ask AI", "".join(out), busy)


@server.route("/ask")
def ask_page(request: Request):
    return _page(request, ask_html())


@server.route("/ask/go")
def ask_go(request: Request):
    q = request.query_params.get("q", safe=False)
    q = " ".join(unquote(q).split())[:300] if q else ""
    if q and not _ai_queue("ask", q) and CLAUDE_KEY:
        return _page(request, ask_html("Claude is still busy with the last request - try again in a moment."))
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/ask">')


@server.route("/ask/do")
def ask_do(request: Request):
    global force_show
    op = request.query_params.get("op", safe=False)
    if op == "show" and ask_screen.a:
        _screen_on("ask", "weather")
        force_show = "ask"
    elif op == "clear":
        ask_screen.set("", "")
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/ask">')


def advisor_html(msg=""):
    out, busy = _ai_notes("adv")
    if msg:
        out.insert(0, '<div class=note>%s</div>' % msg)
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/advisor/do?op=show">Show on the board</a> &nbsp; '
               '<a href="/ask">Ask AI</a></p>')
    if not busy:
        out.append('<form action="/advisor/go"><textarea name=q rows=4 maxlength=400 autofocus placeholder="'
                   'One or more stocks, target price optional. For example:&#10;TATAMOTORS 850&#10;JKCEMENT&#10;'
                   'COROMANDEL target 2100 in 6 months, bought at 1650"></textarea>'
                   '<label><input type=checkbox name=news value=on> Also check the latest results and news '
                   '(1 web search per stock: slower, about 3x the cost)</label>'
                   '<p><button>Research</button> <small>The board fetches live prices from Yahoo Finance and Claude '
                   'judges each stock: RECOMMEND or REJECT. Up to 8 stocks.</small></p></form>')
    out.append(_ai_cost("adv"))
    if adv_screen.items:
        out.append('<h3>On the board now</h3><p><small>%s &middot; %s &middot; %s</small></p>'
                   % (esc(adv_screen.q), esc(adv_screen.when), esc(claude_model())))
        for sym, v, price_, target, up, conf, why in adv_screen.items:
            out.append('<div class=v><b>%s</b><span class="tag %s">%s</span><span>&#8377;%s &rarr; &#8377;%s '
                       '(%s%%)<br><small>%s confidence &middot; %s</small></span></div>' % (
                           esc(sym), esc(v), esc(v), esc(price_), esc(target), esc(up), esc(conf), esc(why)))
    if adv_report:
        out.append('<h3>Claude\'s notes</h3><div class=rep>%s</div>' % esc(adv_report))
    elif adv_screen.items:
        out.append('<p><small>The full research text isn\'t kept over a restart - only the verdicts.</small></p>')
    out.append('<p><small>Research to inform your own decision, not personalised financial advice. '
               'Prices move; check before acting.</small></p>')
    return _ai_page("Stock advisor", "".join(out), busy)


@server.route("/advisor")
def advisor_page(request: Request):
    return _page(request, advisor_html())


@server.route("/advisor/go")
def advisor_go(request: Request):
    q = request.query_params.get("q", safe=False)
    q = "; ".join(" ".join(x.split()) for x in unquote(q).replace("\r", "").split("\n") if x.strip())[:400] if q else ""
    news = bool(request.query_params.get("news", safe=False))
    if q and not _ai_queue("adv", q, news) and CLAUDE_KEY:
        return _page(request, advisor_html("Claude is still busy with the last request - try again in a moment."))
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/advisor">')


@server.route("/advisor/do")
def advisor_do(request: Request):
    global force_show
    if request.query_params.get("op", safe=False) == "show" and adv_screen.items:
        _screen_on("advisor", "ask")
        force_show = "advisor"
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/advisor">')


# ------------------------------------------------------------- My stocks page
def urlq(s):
    """Percent-encode a link value (M&M -> M%26M)."""
    out = []
    for c in s:
        if "A" <= c <= "Z" or "a" <= c <= "z" or "0" <= c <= "9" or c in "-_.":
            out.append(c)
        else:
            out.append("".join("%%%02X" % b for b in c.encode()))
    return "".join(out)


def _stock_line(r):
    """'20 @ 2,450.00 · LTP 2,912.40 · ▲ +32.30 (+1.12%) today · P&L +₹9,248 (+18.9%)'."""
    _key, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _day = r
    chg = ltp - close if close else 0.0
    pct = chg / close * 100 if close else 0.0
    cls = "up" if chg > 0 else ("dn" if chg < 0 else "flat")
    arrow = "&#9650;" if chg > 0 else ("&#9660;" if chg < 0 else "&ndash;")
    return ('%d @ %s &middot; LTP <b>%s</b> &middot; <span class=%s>%s %s (%+.2f%%) today</span> '
            '&middot; P&amp;L <span class=%s>%s (%+.1f%%)</span>'
            % (qty, price(avg), price(ltp), cls, arrow, price(chg, True), pct,
               "up" if pnl >= 0 else "dn", inr(pnl, signed=True), pnl_pct))


def _stock_name(key):
    """'NIFTY25NOV24000CE:NRML' -> 'NIFTY25NOV24000CE <tag>NRML</tag>'; holdings stay as they are."""
    sym, _, prod = key.partition(":")
    return "<b>%s</b>%s" % (esc(sym), (" <span class=tag>%s</span>" % esc(prod)) if prod else "")


STOCK_MSGS = {"on": "Turned on the My stocks screen (after Portfolio) - move it in Settings.",
              "full": "The board keeps up to %d stocks." % STOCK_MAX,
              "none": "Pick a stock first - the screen only shows stocks you picked.",
              "err": "Couldn't save - try again.",
              "set": "Alert saved.", "off": "Alert removed.", "topic": "ntfy topic saved.",
              "test": "Test notification sent - check your phone.",
              "sl": "Not saved: the stop-loss has to be on the losing side of the current price "
                    "(below it for a holding, above it for a short).",
              "tgt": "Not saved: the target has to be on the winning side of the current price "
                     "(above it for a holding, below it for a short).",
              "num": "Not saved: enter prices as numbers."}

STOCK_CSS = (".up{color:#4cd964}.dn{color:#ff5a5a}.flat{color:#999}.del{color:#e57373}"
             ".name small{display:block;margin-top:3px;line-height:1.5}"
             ".pg{color:#8ab4f8;font-size:12px;margin:14px 0 0;text-transform:uppercase}"
             ".tools a{font-size:14px}.add{min-width:56px;text-align:center}"
             ".al{margin:6px 0 2px;font-size:13px;color:#aaa}.al span{white-space:nowrap;display:inline-block;"
             "margin:2px 6px 2px 0}.al input[type=number]{width:62px;padding:5px;font-size:14px}"
             ".al input[type=text]{padding:6px}.al button{margin:0 0 0 4px;padding:6px 12px;font-size:13px}"
             ".tag{background:#4a3a10;color:#ffb020;font-size:11px;padding:1px 6px;border-radius:8px;"
             "vertical-align:2px;font-weight:normal}")


def stocks_html(msg=""):
    scr = stocks_screen
    picks = scr.picks
    by = {}
    for r in scr.data or ():
        if r[0] not in by:
            by[r[0]] = r
    alerts = stock_alerts()
    out = ['<div class=note>%s</div>' % msg] if msg else []
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/stocks/do?op=show">Show on the board</a>'
               ' &nbsp; <a href="/settings">Settings</a></p>')
    topic = (cfg("NTFY_TOPIC") or "").strip()
    out.append('<h3>Alerts</h3><small>Set a stop-loss and/or a target on any stock below. When its price '
               'gets there the board marks it and sends one notification to your phone through ntfy. '
               'Prices are checked each time they refresh: about once a minute in market hours.</small>'
               '<form action="/stocks/ntfy" class=al>ntfy topic <input type=text name=topic value="%s" '
               'style="width:210px" placeholder="your-topic-name"> <button>Save</button>%s</form>%s'
               % (esc_attr(topic), ' &nbsp;<a href="/stocks/ntfy?test=1">Send a test</a>' if topic else "",
                  ('<small>Last notification: %s</small>' % esc(ntfy_status)) if ntfy_status else ""))
    if scr.data is None:
        out.append('<div class=note>Log in to Kite on the <a href="/">home page</a> to see your '
                   'holdings and positions. The ones you already picked are kept.</div>')
    out.append('<h3>On the board (%d)</h3><small>%d per page; the board flips pages every %d s '
               '(BOOT button: next page).</small>' % (len(picks), STOCK_ROWS, STOCK_PAGE_SECONDS))
    stale = 0
    for k, key in enumerate(picks):
        if len(picks) > STOCK_ROWS and k % STOCK_ROWS == 0:
            out.append('<div class=pg>Page %d</div>' % (k // STOCK_ROWS + 1))
        r = by.get(key)
        if r:
            info = _stock_line(r)
        elif scr.data is None:
            info = ""
        elif ":" in key and pos_cache is None:
            info = "positions not loaded yet"        # Kite's positions call failed: don't call it closed
        else:
            stale += 1
            info = "position closed" if ":" in key else "not in your holdings any more"
        q = urlq(key)
        al = alerts.get(key) or [0, 0, ""]
        hit = ""
        if al[2]:
            hit = ('<small class=%s>%s hit at %s &middot; %s &middot; set it again to re-arm</small>'
                   % ("dn" if al[2][0] == "sl" else "up", "Stop-loss" if al[2][0] == "sl" else "Target",
                      price(al[2][1]), esc(al[2][2])))
        info += ('<form action="/stocks/alert" class=al><input type=hidden name=s value="%s">'
                 '<span>Stop-loss <input type=number step=any min=0 name=sl value="%s"></span> '
                 '<span>Target <input type=number step=any min=0 name=t value="%s"> <button>Set</button></span>'
                 '</form>%s'
                 % (esc_attr(key), _lvl(al[0]) if al[0] else "", _lvl(al[1]) if al[1] else "", hit))
        out.append('<div class=row><span class=name>%s<small>%s</small></span>'
                   '<a class=arr href="/stocks/do?op=up&s=%s">&#9650;</a>'
                   '<a class=arr href="/stocks/do?op=down&s=%s">&#9660;</a>'
                   '<a class="arr del" href="/stocks/do?op=del&s=%s">&#10005;</a></div>'
                   % (_stock_name(key), info, q, q, q))
    if not picks:
        out.append('<p><small>Nothing picked yet - add from your holdings and positions below.</small></p>')
    full = len(picks) >= STOCK_MAX
    rest = [k for k in by if k not in picks]
    if scr.data is not None:
        pos_note = ("Couldn't load positions from Kite - retrying." if pos_cache is None else
                    "None open right now. Intraday, F&amp;O and today's delivery buys show up here.")
        for title, is_pos, none, all_in in (
                ("Your holdings", False, "No holdings.", "All your holdings are on the board."),
                ("Open positions", True, pos_note, "All your open positions are on the board.")):
            keys = sorted(k for k in rest if (":" in k) == is_pos)
            out.append('<h3>%s (%d more)</h3>' % (title, len(keys)))
            for key in keys:
                add = ('<a class="pill on add" href="/stocks/do?op=add&s=%s">+ Add</a>' % urlq(key)) if not full else ""
                out.append('<div class=row>%s<span class=name>%s<small>%s</small></span></div>'
                           % (add, _stock_name(key), _stock_line(by[key])))
            if not keys:
                out.append('<p><small>%s</small></p>'
                           % (all_in if any((":" in k) == is_pos for k in by) else none))
    tools = []
    if rest and not full:
        tools.append('<a href="/stocks/do?op=all">Add all</a>')
    if len(picks) > 1:
        tools.append('<a href="/stocks/do?op=sort">Sort A-Z</a>')
    if stale:
        tools.append('<a href="/stocks/do?op=stale">Remove closed (%d)</a>' % stale)
    if picks:
        tools.append('<a href="/stocks/do?op=clear">Remove all</a>')
    if tools:
        out.append('<p class=tools>%s</p>' % " &nbsp; ".join(tools))
    page = SET_PAGE.replace("Dashboard settings</title>", "My stocks</title>").replace(
        "<h2>Dashboard settings</h2>", "<h2>My stocks</h2>").replace("</style>", STOCK_CSS + "</style>")
    return page % "".join(out)


@server.route("/stocks")
def stocks_page(request: Request):
    m = request.query_params.get("m", safe=False)
    return _page(request, stocks_html(STOCK_MSGS.get(m, "")))


def _stocks_on():
    """Put My stocks in the rotation (after Portfolio) if it isn't there yet."""
    return _screen_on("stocks", "portfolio")


@server.route("/stocks/do")
def stocks_do(request: Request):
    global force_show
    q = request.query_params
    op = q.get("op", safe=False)
    s = q.get("s", safe=False)
    s = unquote(s).strip().upper() if s else ""
    picks = list(stocks_screen.picks)
    keys = [r[0] for r in stocks_screen.data or ()]
    held = sorted(k for k in keys if ":" not in k) + sorted(k for k in keys if ":" in k)
    m = ""
    if op == "show":
        if not picks:
            m = "none"
        else:
            if _stocks_on():
                m = "on"
                try:
                    save_cfg()
                except Exception:  # noqa: BLE001
                    m = "err"
            force_show = "stocks"
        return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/stocks%s">'
                     % ("?m=" + m if m else ""))
    if op == "add" and s in held and s not in picks:
        if len(picks) >= STOCK_MAX:
            m = "full"
        else:
            picks.append(s)
    elif op == "all":
        picks += [h for h in held if h not in picks]
        if len(picks) > STOCK_MAX:
            picks, m = picks[:STOCK_MAX], "full"
    elif op == "del" and s in picks:
        picks.remove(s)
    elif op in ("up", "down") and s in picks:
        i = picks.index(s)
        j = i - 1 if op == "up" else i + 1
        if 0 <= j < len(picks):
            picks[i], picks[j] = picks[j], picks[i]
    elif op == "sort":
        picks.sort()
    elif op == "stale" and stocks_screen.data is not None:
        picks = [k for k in picks if k in keys or (":" in k and pos_cache is None)]
    elif op == "clear":
        picks = []
    if picks != stocks_screen.picks:
        old = stocks_screen.picks
        for k in list(stock_alerts()):
            if k not in picks:
                del CFG["STOCK_ALERTS"][k]       # an alert goes with its stock
        stocks_screen.set_picks(picks)
        if picks and not old and _stocks_on():
            m = m or "on"
        try:
            save_cfg()
        except Exception:  # noqa: BLE001
            stocks_screen.set_picks(old)
            m = "err"
    return _page(request, '<!doctype html><meta http-equiv="refresh" content="0;url=/stocks%s">'
                 % ("?m=" + m if m else ""))


def _stocks_back(m=""):
    return '<!doctype html><meta http-equiv="refresh" content="0;url=/stocks%s">' % ("?m=" + m if m else "")


@server.route("/stocks/alert")
def stocks_alert(request: Request):
    q = request.query_params

    def g(k):
        v = q.get(k, safe=False)
        return unquote(v).strip() if v else ""
    key = g("s").upper()
    if key not in stocks_screen.picks:
        return _page(request, _stocks_back())
    try:
        sl, tgt = float(g("sl") or 0), float(g("t") or 0)
    except ValueError:
        return _page(request, _stocks_back("num"))
    if sl < 0 or tgt < 0:
        return _page(request, _stocks_back("num"))
    row = None
    for r in stocks_screen.data or ():
        if r[0] == key:
            row = r
    if row and row[5]:                  # refuse levels that would trigger straight away
        short, ltp = row[3] < 0, row[5]
        if sl and (sl <= ltp if short else sl >= ltp):
            return _page(request, _stocks_back("sl"))
        if tgt and (tgt >= ltp if short else tgt <= ltp):
            return _page(request, _stocks_back("tgt"))
    alerts = stock_alerts()
    if sl or tgt:
        alerts[key], m = [sl, tgt, ""], "set"
    else:
        alerts.pop(key, None)
        m = "off"
    stocks_screen.dirty = True
    try:
        save_cfg()
    except Exception:  # noqa: BLE001
        m = "err"
    return _page(request, _stocks_back(m))


@server.route("/stocks/ntfy")
def stocks_ntfy(request: Request):
    q = request.query_params
    if q.get("test", safe=False):
        try:
            ntfy_send("Test from your desk dashboard", "Stop-loss and target alerts will arrive like this.",
                      "white_check_mark", "default")
        except Exception as e:  # noqa: BLE001
            log_err("ntfy test failed: %r" % (e,))
            free_sockets()
            return _page(request, stocks_html("The test didn't go: %s" % esc(str(e) or repr(e))))
        return _page(request, _stocks_back("test"))
    topic = q.get("topic", safe=False)
    topic = "".join(c for c in unquote(topic).strip() if c.isalpha() or c.isdigit() or c in "-_")[:64] if topic else ""
    CFG["NTFY_TOPIC"] = topic
    try:
        save_cfg()
    except Exception:  # noqa: BLE001
        return _page(request, _stocks_back("err"))
    return _page(request, _stocks_back("topic"))


@server.route("/teji")
def teji_page(request: Request):
    """Teji Mandi mail watcher: setup, status, recent alerts and tests."""
    global teji_next, force_show
    q = request.query_params
    act = q.get("do", safe=False)
    msg = ""
    if act == "save":
        old = (_aio_user(), _aio_key())
        CFG["AIO_USER"] = unquote(q.get("user", safe=False) or "").strip()
        k = unquote(q.get("key", safe=False) or "").strip()
        if k and k != "(saved)":
            CFG["AIO_KEY"] = k
        CFG["TEJI_NTFY"] = "on" if q.get("ntfy", safe=False) else "off"
        if (_aio_user(), _aio_key()) != old:
            CFG.pop("TEJI_SEEN", None)          # a different account: start fresh
        try:
            save_cfg()
            msg = "Saved. Checking now..."
        except Exception as e:  # noqa: BLE001
            msg = "Couldn't save: %r" % (e,)
        teji_next = 0.0
    elif act == "check":
        ok = safe(teji_check, "teji")
        msg = "Checked." if ok else "The check failed - see the status below."
    elif act in ("buy", "sell"):
        teji_ring([{"k": act, "s": "Test %s alert" % act}])
        msg = "Played the %s alert (the buzzer stays quiet at night, when you're away or when muted in Settings)." % act
    elif act == "rebal":
        rebal_screen.start("Teji Mandi Flagship Portfolio Rebalance Available - Execute Now", test=True)
        msg = ("Started a test rebalance alert: alarm, LED strobe, red screen and a phone push. "
               "Press a board button or tap the touch pad to stop it, or use Stop the alarm below.")
    elif act == "ack":
        if rebal_screen.alert is not None:
            rebal_screen.stop("the web page")
            msg = "Stopped the rebalance alarm."
        else:
            msg = "No rebalance alarm is going."
    elif act == "recheck":                  # ask Claude again about today's calls (e.g. after a prompt change)
        if not CLAUDE_KEY:
            msg = "Add ANTHROPIC_API_KEY first."
        elif teji_queue or ai_busy:
            msg = "Claude is still busy - try again when the queue is empty."
        else:
            for x in teji_screen.items:
                teji_queue.append({"sym": x[0], "name": "", "t": x[7], "up": x[4], "at": ""})
            msg = "Checking %d calls again." % len(teji_queue)
    elif act == "show":
        force_show = "teji"
        msg = "Showing it on the board."
    out = []
    if msg:
        out.append('<div class=note>%s</div>' % esc(msg))
    if teji_ai_err:
        out.append('<div class=note>Checking the calls failed at %s. The board tries again in 10 minutes.</div>'
                   % esc(teji_ai_err))
    if not CLAUDE_KEY:
        out.append('<div class=note>Add <b>ANTHROPIC_API_KEY</b> to settings.toml to have Claude check the calls; '
                   'until then the board only rings.</div>')
    busy = ai_busy == "teji" or bool(teji_queue)
    out.append('<p>A Google Apps Script reads your <b>Teji Mandi Stocks Recommendation</b> mails every 5 minutes, '
               'picks out today\'s long, mid and short term calls it hasn\'t sent before, and adds them to your '
               'Adafruit IO feed. The board reads the feed every minute, rings, fetches Yahoo prices and has Claude '
               'judge each call (RECOMMEND or REJECT), with one web search per stock for the latest results and news. The verdicts stay on the TEJI CALLS screen for the day.</p>'
               '<p><b>Feed:</b> %s</p>' % esc(teji_status))
    if teji_queue:
        out.append('<p><b>Waiting for Claude:</b> %s%s</p>' % (esc(", ".join(c["sym"] for c in teji_queue)),
                   " (working on it - this page refreshes)" if ai_busy == "teji" else ""))
    out.append(_ai_cost("teji"))
    if teji_screen.items:
        out.append('<h3>%s calls</h3><p><small>Updated %s &middot; %s</small></p>' % (
            "Today's" if teji_screen.day == _today() else "Last day's", esc(teji_screen.when), esc(claude_model())))
        for sym, v, price_, target, up, conf, why, terms in teji_screen.items:
            out.append('<div class=v><b>%s</b><span class="tag %s">%s</span><span>&#8377;%s &rarr; &#8377;%s '
                       '(%s%%)<br><small>%s &middot; %s confidence &middot; %s</small></span></div>' % (
                           esc(sym), esc(v), esc(v), esc(price_), esc(target), esc(up),
                           esc(" + ".join(TEJI_TERMS[t][0] for t in terms if t in TEJI_TERMS) or "-"),
                           esc(conf), esc(why)))
        if teji_report:
            out.append('<h3>Claude\'s notes (last batch)</h3><div class=rep>%s</div>' % esc(teji_report))
        out.append('<p><small>Research to inform your own decision, not personalised financial advice. '
                   'Prices move; check before acting.</small></p>')
    if rebal_screen.status():
        out.append('<div class=note><b>Portfolio rebalance alert:</b> %s%s</div>' % (
            esc(rebal_screen.status()),
            ' &nbsp; <a href="/teji?do=ack">Stop the alarm</a>' if rebal_screen.alert is not None else ""))
    if teji_last_new:
        out.append('<p><b>Last alert:</b> %s</p>' % esc("; ".join(
            "%s %s %s" % (w, k.upper(), s) for w, k, s in teji_last_new)))
    if teji_items:
        out.append('<h3>Latest in the feed</h3>' + "".join(
            '<div class=row><span class="pill %s">%s</span><span class=name>%s</span></div>' % (
                "on" if i["k"] not in ("sell", "rebal") else "off",
                "REBALANCE" if i["k"] == "rebal" else esc(i["k"].upper()), esc(i["s"]))
            for i in teji_items))
    out.append('<p><a href="/teji?do=check">Check now</a> &nbsp; <a href="/teji?do=show">Show on the board</a> &nbsp; '
               '<a href="/teji?do=recheck">Re-check these calls</a> &nbsp; '
               '<a href="/teji?do=buy">Test buy alert</a> &nbsp; '
               '<a href="/teji?do=sell">Test sell alert</a> &nbsp; '
               '<a href="/teji?do=rebal">Test rebalance alert</a> &nbsp; <a href="/settings#sound">Sound settings</a></p>'
               '<p><small>A mail with <b>Teji Mandi</b> and <b>Rebalance</b> in its subject is a critical alert: an alarm '
               'every 2 minutes (5 times, also at night and when you\'re away), a red and white LED strobe, a flashing '
               'red screen and an urgent push to your phone (whenever an ntfy topic is set on the My stocks page). '
               'A press on a board button or a tap on the touch pad stops it.</small></p>')
    out.append('<form action="/teji"><input type=hidden name=do value=save><h3>Setup</h3>'
               '<label>Adafruit IO username <input type=text name=user value="%s"></label>'
               '<label>Adafruit IO key <input type=text name=key value="%s" placeholder="aio_..."></label>'
               '<label><input type=checkbox name=ntfy value=on%s>Also send it to my phone '
               '(ntfy topic from the <a href="/stocks">My stocks</a> page)</label><button>Save</button></form>'
               % (esc(_aio_user()), "(saved)" if _aio_key() else "",
                  " checked" if (cfg("TEJI_NTFY") or "off") == "on" else ""))
    out.append('<h3>One-time setup</h3><ol>'
               '<li>Make a free account at io.adafruit.com; the key icon shows your username and key.</li>'
               '<li>In script.google.com (signed in to the Gmail that gets the recommendation mails), paste '
               'teji_mandi_watch.gs into Code.gs, fill in AIO_USER and AIO_KEY, Save.</li>'
               '<li>Choose <b>setup</b>, press Run and allow the permissions. It now checks every 5 minutes.</li>'
               '<li>Enter the same username and key above and Save. Then run <b>sendTest</b> in the script: the '
               'board should play the buy alert within a minute.</li></ol>'
               '<p><a href="/">Back</a></p>')
    return _page(request, _ai_page("Teji Mandi calls", "".join(out), busy))


@server.route("/kite")
def kite_redirect(request: Request):
    q = request.query_params
    tok = q.get("request_token", safe=False)
    if not tok and q.get("url", safe=False):
        tok = find_token(unquote(q.get("url", safe=False)))
    if not tok or q.get("status", safe=False) not in (None, "success"):
        return Response(request, PAGE % ("No login token found - try again.", ""),
                        content_type="text/html")
    try:
        kite_login(tok)
        safe(get_portfolio, "kite")
        msg = "Logged in. The board will show your portfolio until tomorrow morning."
    except Exception as e:  # noqa: BLE001
        msg = "Login failed: %s" % e
    return Response(request, PAGE % (msg, ""), content_type="text/html")


def esc(t):
    return (t or "").replace("&", "&amp;").replace("<", "&lt;")


@server.route("/cricket/debug")
def cricket_debug(request: Request):
    rows = ["<p><b>%s</b><br><code style='word-break:break-all'>%s</code></p>" % (esc(str(k)), esc(str(v)))
            for k, v in cric_debug.items()]
    rows.append("<p><b>shown</b><br><code>%s</code></p>" % esc(str(cric_detail)))
    return Response(request, PAGE.replace("Zerodha login", "Cricket debug") %
                    ("What the board last got for the selected match:",
                     "".join(rows) or "Nothing fetched yet - pick a live match first."),
                    content_type="text/html")


def _screen_on(name, after):
    """Put a screen in the rotation (after `after`) if it isn't there; True if it was added."""
    if name in ORDER:
        return False
    order = list(ORDER)
    order.insert(order.index(after) + 1 if after in order else len(order), name)
    CFG["SCREEN_ORDER"] = ",".join(order)
    set_order(order)
    return True


def _cric_state(m):
    if CRIC_RSS:
        return "live" if "*" in m.get("title", "") else ""
    if CRIC_CB:
        return esc(" - ".join(x for x in (m.get("state"), m.get("status")) if x))
    state = "ended" if m.get("matchEnded") else ("live" if m.get("matchStarted") else "upcoming")
    return "%s - %s" % (state, esc(m.get("status") or ""))


@server.route("/cricket")
def cricket_page(request: Request):
    global cric_id, last_cric, last_cdetail, force_show
    if not CRIC_ON:
        return Response(request, PAGE % ("Add CRICKET_API_KEY to settings.toml first "
                                         "(free key from cricketdata.org).", ""),
                        content_type="text/html")
    q = request.query_params

    def arg(k):
        v = q.get(k, safe=False)
        return unquote(v).strip() if v else ""
    add, rem, show = arg("id"), arg("del"), arg("show")
    try:
        items = cric_feed()
    except Exception as e:  # noqa: BLE001
        return _page(request, SET_PAGE % ('<p><a href="/">&larr; Back</a></p><div class=note>Could not load '
                                          'the matches: %s</div>' % esc(repr(e))))
    feed = {}
    for m in items:
        if m.get("id"):
            feed[m["id"]] = m
    if not CRIC_CB:             # (Cricbuzz keeps its per-match reads in cric_items)
        cric_items.clear()
        cric_items.update(feed)

    def info(mid):              # what we know about a match: its latest read, else its list entry
        return cric_items.get(mid) or feed.get(mid)

    def name(mid):
        m = info(mid)
        return esc(cric_title(m)) if m else "that match"
    msg = ""
    if add == "off":
        for mid in list(cric_ids):
            cric_remove(mid)
        msg = "Not following any match now."
    elif add:
        if add not in feed:
            msg = "That match isn't in the feed any more."
        elif cric_add(add, show=True):
            msg = "Following " + name(add)
            if _screen_on("cricket", "markets"):
                msg += " - and turned the cricket screen on."
        else:
            msg = "The board follows up to %d matches - stop one first." % CRIC_MAX
    elif rem:
        cric_remove(rem)
        msg = "Stopped following " + name(rem)
    elif show and show in cric_ids:
        cric_id = show
        _screen_on("cricket", "markets")
        force_show = "cricket"
        msg = "Showing " + name(show)
    if add or rem or show:
        cric_save()
        last_cric = 0.0 if CRIC_CB else time.monotonic()    # Cricbuzz: read the new match now
        last_cdetail = 0.0             # overs/batters for a new match right away
        if CRIC_CB and add in cric_ids:
            cric_detail_at.pop(add, None)
    cric_update(items)                 # and redraw the board with what we just fetched

    out = ['<div class=note>%s</div>' % msg] if msg else []
    out.append('<p><a href="/">&larr; Back</a> &nbsp; <a href="/settings">Settings</a></p>'
               '<small>Follow up to %d matches. The cricket screen shows each one for %d s '
               '(BOOT: next match) and stays up long enough to show them all.</small>'
               % (CRIC_MAX, CRIC_MATCH_SECONDS))
    out.append('<h3>Following (%d)</h3>' % len(cric_ids))
    for mid in cric_ids:
        m = info(mid)
        state = ("on the board now &middot; " if mid == cric_id and m else "") + (
            _cric_state(m) if m else ("waiting for its first read" if CRIC_CB and mid not in cric_gone else
                                      "left the live feed (finished?) - forgotten after 30 min"))
        out.append('<div class=row><span class=name><b>%s</b><small>%s</small></span>%s'
                   '<a class="arr del" href="/cricket?del=%s">&#10005;</a></div>'
                   % (name(mid) if m else "Match %s" % esc(mid), state,
                      ('<a class=show href="/cricket?show=%s">show</a>' % urlq(mid)) if m else "",
                      urlq(mid)))
    if not cric_ids:
        out.append('<p><small>Not following any match - pick some below.</small></p>')
    rest = [m for m in items if m.get("id") and m["id"] not in cric_ids]
    out.append('<h3>%s (%d)</h3>' % ("Live on Cricinfo" if CRIC_RSS else (
        "On Cricbuzz now (live, recent and next)" if CRIC_CB else "Current matches"), len(rest)))
    full = len(cric_ids) >= CRIC_MAX
    for m in rest:
        out.append('<div class=row>%s<span class=name><b>%s</b><small>%s</small></span></div>'
                   % ('' if full else '<a class="pill on add" href="/cricket?id=%s">+ Follow</a>' % urlq(m["id"]),
                      esc(cric_title(m)), _cric_state(m)))
    if not items:
        out.append('<p><small>No matches in the feed right now.</small></p>')
    if cric_ids:
        out.append('<p class=tools><a href="/cricket?id=off">Stop following all</a></p>')
    if CRIC_TEAM:
        out.append('<p><small>Also following %s automatically (Settings &rarr; Cricket).</small></p>'
                   % esc(CRIC_TEAM.title()))
    if not CRIC_RSS and not CRIC_CB:
        out.append('<p><small>API hits today: %s</small></p>' % esc(cric_hits))
    out.append('<p><small>Scores from %s. <a href="/cricket/debug">What the board last got</a></small></p>'
               % ("Cricbuzz" if CRIC_CB else "ESPNcricinfo" if CRIC_RSS else "CricketData.org"))
    page = SET_PAGE.replace("Dashboard settings</title>", "Cricket</title>").replace(
        "<h2>Dashboard settings</h2>", "<h2>Cricket matches</h2>").replace("</style>", STOCK_CSS + "</style>")
    return _page(request, page % "".join(out))


server.socket_timeout = 1   # don't let idle browser "preconnects" stall the loop
server.start(MY_IP, port=LOGIN_PORT)
print("Kite login page: http://%s:%d" % (MY_IP, LOGIN_PORT))

# ------------------------------------------------------------- buttons
button = digitalio.DigitalInOut(microcontroller.pin.GPIO14)   # the KEY button
button.switch_to_input(pull=digitalio.Pull.UP)
try:                                    # BOOT button: next headline on the news screen
    boot = digitalio.DigitalInOut(microcontroller.pin.GPIO0)
    boot.switch_to_input(pull=digitalio.Pull.UP)
except Exception as e:  # noqa: BLE001 - pin busy on some builds
    print("BOOT button unavailable:", repr(e))
    boot = None
boot_was = True

# ------------------------------------------------------------- buzzer
# A passive buzzer module (MH-FMD, "low level triggered") on BUZZER_PIN: GPIO 1 by default.
# Wiring: VCC -> 3V (not 5V), GND -> G, I/O -> 1.  Its transistor conducts while the pin is LOW,
# so the pin rests HIGH when silent. BUZZER_ACTIVE = "high" for modules that sound on HIGH.
# Sounds: stop-loss / target hit, a wicket in a followed match, Kite login expired.
# Quiet in night mode unless BUZZ_NIGHT is on; every sound can be switched off in Settings.
buzzer = None
BUZZ_LOW = (os.getenv("BUZZER_ACTIVE") or "low").strip().lower() != "high"
BUZZ_IDLE = 65535 if BUZZ_LOW else 0          # silent: no current through the buzzer
SOUNDS = {
    "target": ((1047, 110), (1319, 110), (1568, 110), (2093, 340)),
    "sl": ((1760, 180), (0, 50), (1175, 180), (0, 50), (784, 380), (0, 150),
           (1760, 180), (0, 50), (1175, 180), (0, 50), (784, 380)),
    "chime": ((1319, 160), (0, 40), (988, 260)),
    "break": ((880, 120), (0, 60), (1175, 120), (0, 60), (1568, 240)),
    "profit": ((2637, 70), (0, 30), (2637, 70), (0, 30), (3136, 90), (0, 60), (2093, 90), (2637, 260)),
    "buy": ((784, 110), (988, 110), (1175, 110), (1568, 260), (0, 120), (1568, 110), (2093, 380)),
    "sell": ((2093, 150), (0, 40), (1568, 150), (0, 40), (1175, 150), (0, 40), (784, 420)),
    "test": ((2000, 150),),
    "rebal": ((2400, 120), (1600, 120)) * 6,          # played three times: a fast two-tone alarm
}
SOUND_LABELS = (("target", "Target hit"), ("sl", "Stop-loss hit"), ("wicket", "Wicket siren"),
                ("chime", "Kite login expired"), ("break", "Break reminder"), ("profit", "Profit bell"),
                ("buy", "Teji Mandi buy"), ("sell", "Teji Mandi sell"), ("rebal", "Teji rebalance alarm"))


def buzz_on(key):
    """A Settings switch: on unless set to off."""
    return (cfg(key) or "on") != "off"


def buzzer_init():
    global buzzer
    pin_no = str(cfg("BUZZER_PIN") or "1").strip().lower()
    if pin_no in ("", "off", "none", "no"):
        return
    try:
        import pwmio
        pin = getattr(microcontroller.pin, "GPIO" + pin_no)
        buzzer = pwmio.PWMOut(pin, frequency=2000, duty_cycle=BUZZ_IDLE, variable_frequency=True)
    except Exception as e:  # noqa: BLE001 - no buzzer, no sound
        log_err("buzzer on GPIO%s: %r" % (pin_no, e))


def beep(name, force=False):
    """Play a sound now (blocks for up to ~2.5 s). Skipped when muted or at night, unless forced."""
    if buzzer is None:
        return
    if not force and (not buzz_on("BUZZER") or
                      (is_night(time.localtime()) and (cfg("BUZZ_NIGHT") or "off") != "on") or
                      (buzz_on("BUZZ_AWAY") and pres_away())):
        return
    try:
        if name == "wicket":                     # siren: two up-and-down sweeps
            for _ in range(2):
                for f in list(range(600, 1900, 60)) + list(range(1900, 600, -60)):
                    buzzer.frequency = f
                    buzzer.duty_cycle = 32768
                    time.sleep(0.022)
                dog()
        elif name == "rebal":                    # critical alarm: three bursts of two tones
            for _ in range(3):
                for f, ms in SOUNDS["rebal"]:
                    buzzer.frequency = f
                    buzzer.duty_cycle = 32768
                    time.sleep(ms / 1000)
                buzzer.duty_cycle = BUZZ_IDLE
                time.sleep(0.25)
                dog()
        else:
            for f, ms in SOUNDS.get(name, SOUNDS["test"]):
                if f:
                    buzzer.frequency = f
                    buzzer.duty_cycle = 32768
                else:
                    buzzer.duty_cycle = BUZZ_IDLE
                time.sleep(ms / 1000)
            dog()
    except Exception as e:  # noqa: BLE001
        log_err("beep %s: %r" % (name, e))
    finally:
        buzzer.duty_cycle = BUZZ_IDLE


buzzer_init()


# ------------------------------------------------------------- presence (mmWave radar)
# Waveshare HMMD mmWave sensor (24 GHz, S3KM1110). Wiring, LilyGO left header counted from
# the USB end:  3V3 -> pin 1 (3V), GND -> pin 2 (G), OT2 -> pin 5 (GPIO 16),
#               TX -> pin 9 (GPIO 44), RX -> pin 10 (GPIO 43, not used yet).
# OT2 is high while someone is there. TX sends ON/OFF and "Range <cm>" text at 115200 baud.
# The screen turns off after AWAY_MINUTES with nobody there and comes back when you sit down;
# the pet says hello, the clock shows today's desk time and a beep suggests a break.
# Live test page: http://<board>:8080/presence
pres_io = None
pres_uart = None
pres_err = ""
pres_level = None            # OT2 pin right now
pres_said = None             # what the serial text last said: True (ON) / False (OFF)
pres_dist = None             # cm, from "Range" lines
pres_lines = []              # last few lines from the sensor (for the test page)
pres_buf = b""
pres_bytes = 0
pres_seen = False            # the sensor has reported someone at least once: trust it
pres_here = False
pres_last_here = -1e9        # monotonic: last time someone was there
pres_poke = -1e9             # a button press also keeps the screen on
pres_changed = time.monotonic()
pres_session = None          # monotonic: start of this sitting
pres_nudged = 0              # break reminders given this sitting
desk_secs = 0.0
# "fixed object" filter: a person's distance reading always wobbles (sitting: 15, 30, 20...), but
# something next to the sensor (a charger, cables) reads the same number for minutes on end.
# A reading that stays within 2 for PRES_STILL seconds is learnt as a fixed object and ignored;
# a reading outside that band counts as a person again straight away.
pres_rng = []                # [second, lowest, highest] reading for each second (last 2 minutes)
pres_band = None             # (lo, hi) of the fixed object, once learnt
pres_phantom = False         # True while the sensor only sees the fixed object


pres_rstate = None           # Range rule: True = at the desk, False = away, None = no reading yet
pres_rng_at = -1e9           # when the last Range reading came


def pres_limits():
    """(near, far) for the Range rule; None when it's switched off."""
    near, far = str(cfg("PRES_NEAR") or "100").strip(), str(cfg("PRES_FAR") or "200").strip()
    if not (near.isdigit() and far.isdigit()) or int(far) <= int(near):
        return None
    return int(near), int(far)


def pres_note_range(v):
    global pres_rstate, pres_rng_at
    pres_rng_at = time.monotonic()
    lim = pres_limits()
    if lim:
        if v <= lim[0]:
            pres_rstate = True                # close: you're at the desk
        elif v >= lim[1]:
            pres_rstate = False               # far: someone elsewhere in the room
        # in between: keep what it was
    sec = int(time.monotonic())
    if pres_rng and pres_rng[-1][0] == sec:
        b = pres_rng[-1]
        b[1], b[2] = min(b[1], v), max(b[2], v)
    else:
        pres_rng.append([sec, v, v])
        while pres_rng and sec - pres_rng[0][0] > 120:
            pres_rng.pop(0)


def pres_still_secs():
    v = str(cfg("PRES_STILL") or "60").strip()
    return int(v) if v.isdigit() else 60


def pres_fixed_only(now):
    """True when the only thing the sensor sees is the fixed object."""
    global pres_band
    w = pres_still_secs()
    if not w or not pres_rng:
        return False
    sec = int(now)
    recent = [b for b in pres_rng if sec - b[0] <= w]
    if len(recent) >= max(5, int(w * 0.7)):
        lo, hi = min(b[1] for b in recent), max(b[2] for b in recent)
        if hi - lo <= 2:
            pres_band = (lo - 1, hi + 1)
            return True
    if pres_band:
        last = [b for b in pres_rng if sec - b[0] <= 3]
        if last and all(pres_band[0] <= b[1] and b[2] <= pres_band[1] for b in last):
            return True
    return False
desk_day = -1
pres_tick_at = time.monotonic()


def pres_on():
    return (cfg("PRESENCE") or "on") != "off"


def away_secs():
    return 60 * _num(cfg("AWAY_MINUTES") or "5", 0, 240, 5)


def pres_away():
    """True when the sensor works and nobody has been there for a minute or more."""
    return pres_on() and pres_seen and not pres_here and time.monotonic() - pres_last_here > 60


def presence_init():
    global pres_io, pres_uart, pres_err
    pin_no = str(cfg("PRES_PIN") or "16").strip().lower()
    if pin_no not in ("", "off", "none", "no"):
        try:
            pres_io = digitalio.DigitalInOut(getattr(microcontroller.pin, "GPIO" + pin_no))
            pres_io.switch_to_input(pull=digitalio.Pull.DOWN)   # unplugged reads as nobody there
        except Exception as e:  # noqa: BLE001
            pres_err = "OT2 on GPIO%s: %r" % (pin_no, e)
            log_err("presence " + pres_err)
    rx_no = str(cfg("PRES_UART") or "44").strip().lower()
    if rx_no not in ("", "off", "none", "no"):
        try:
            import busio
            tx_no = str(cfg("PRES_TX") or "21").strip().lower()      # to the sensor's RX (white wire)
            tx = None if tx_no in ("", "off", "none", "no") else getattr(microcontroller.pin, "GPIO" + tx_no)
            pres_uart = busio.UART(tx, getattr(microcontroller.pin, "GPIO" + rx_no), baudrate=115200,
                                   timeout=0, receiver_buffer_size=512)
        except Exception as e:  # noqa: BLE001
            pres_err = (pres_err + "; " if pres_err else "") + "TX on GPIO%s: %r" % (rx_no, e)
            log_err("presence serial: %r" % (e,))


def _pres_line(raw):
    """One line of the sensor's text output."""
    global pres_said, pres_dist, pres_rstate
    if all(32 <= b < 127 or b == 9 for b in raw):
        line = raw.decode().strip()
    else:                                    # not text (report mode): show it as hex
        line = " ".join("%02X" % b for b in raw[:24])
    if not line:
        return
    up = line.upper()
    if up == "ON":
        pres_said = True
    elif up == "OFF":
        pres_said = False
        pres_dist = None
        pres_rstate = None
    elif up.startswith("RANGE"):
        try:
            pres_dist = int(up.split()[-1])
            pres_note_range(pres_dist)
        except (ValueError, IndexError):
            pass
    if pres_lines and pres_lines[-1][1] == line:          # repeats: just count them
        pres_lines[-1][2] += 1
    else:
        pres_lines.append([time.monotonic(), line, 1])
        del pres_lines[:-10]


def pres_read():
    global pres_buf, pres_bytes, pres_said, pres_dist
    if pres_uart is None:
        return
    try:
        n = pres_uart.in_waiting
        data = pres_uart.read(min(n, 512)) if n else None
    except Exception as e:  # noqa: BLE001
        log_err("presence read: %r" % (e,))
        return
    if not data:
        return
    pres_bytes += len(data)
    pres_buf += data
    # report mode (binary frames F4 F3 F2 F1 ... 08 07 06 05): presence byte + distance
    i = pres_buf.find(b"\xf4\xf3\xf2\xf1")
    if i >= 0 and len(pres_buf) >= i + 9:
        pres_said = pres_buf[i + 6] == 1
        pres_dist = pres_buf[i + 7] | (pres_buf[i + 8] << 8)
        pres_note_range(pres_dist)
    while b"\n" in pres_buf:
        raw, pres_buf = pres_buf.split(b"\n", 1)
        _pres_line(raw.strip(b"\r"))
    if len(pres_buf) > 200:                               # no line breaks: binary output
        _pres_line(pres_buf[-24:])
        pres_buf = b""



# ---- sensor settings (sent over the sensor's RX wire; the radar forgets them when power is lost,
# so they are sent again at every start). Protocol: frames FD FC FB FA <len> <cmd> <data> 04 03 02 01;
# 0x00FF opens configuration, 0x0007 writes parameters (0x0000 nearest gate, 0x0001 farthest gate,
# 0x0004 absence delay in seconds; one gate = 70 cm), 0x00FE closes it.
GATE_M = 0.7
pres_cfg_msg = "not sent yet"


def _radar_frame(cmd, data=b""):
    body = struct.pack("<H", cmd) + data
    return b"\xfd\xfc\xfb\xfa" + struct.pack("<H", len(body)) + body + b"\x04\x03\x02\x01"


pres_reply = ""               # what the sensor last answered to a command (hex), for the test page


def _radar_send(frame, ack):
    """Send one command; True when the sensor answers with the expected ACK."""
    global pres_reply
    pres_uart.write(frame)
    got = b""
    t_end = time.monotonic() + 0.6
    while time.monotonic() < t_end:
        n = pres_uart.in_waiting
        if n:
            got += pres_uart.read(n)
            if ack in got:
                break
        time.sleep(0.02)
    i = got.find(b"\xfd\xfc\xfb\xfa")              # keep only the reply frame, not the ON/Range text
    pres_reply = " ".join("%02X" % b for b in got[i:i + 24]) if i >= 0 else "no reply frame"
    return ack in got


def pres_max_m():
    """Farthest distance to look (metres), or None for the sensor's own setting."""
    v = str(cfg("PRES_MAX_M") or "").strip()
    try:
        return max(GATE_M, min(15 * GATE_M, float(v))) if v else None
    except ValueError:
        return None


def pres_min_m():
    """Ignore anything closer than this (metres), or None for the sensor's own setting."""
    v = str(cfg("PRES_MIN_M") or "").strip()
    try:
        return max(0.0, min(14 * GATE_M, float(v))) if v else None
    except ValueError:
        return None


def _radar_talking(secs):
    """True when the sensor sends its normal ON / OFF / Range text within secs."""
    got = b""
    t_end = time.monotonic() + secs
    while time.monotonic() < t_end:
        n = pres_uart.in_waiting
        if n:
            got = (got + pres_uart.read(n))[-200:]
            if b"ON" in got or b"OFF" in got or b"Range" in got:
                return True
        time.sleep(0.05)
    return False


def radar_hello():
    """Harmless check of the white wire: ask for the firmware version (command 0x0000, no
    configuration mode needed) and report exactly what comes back."""
    if pres_uart is None or not getattr(pres_uart, "write", None):
        return "can't test: no serial connection"
    try:
        n = pres_uart.in_waiting                       # drop text already waiting
        if n:
            pres_uart.read(n)
        pres_uart.write(_radar_frame(0x0000))
        got = b""
        t_end = time.monotonic() + 1.0
        while time.monotonic() < t_end:
            n = pres_uart.in_waiting
            if n:
                got += pres_uart.read(n)
            time.sleep(0.02)
        i = got.find(b"\xfd\xfc\xfb\xfa\x0c\x00\x00\x01")
        if i < 0:
            i = got.find(b"\xfd\xfc\xfb\xfa")
        if i >= 0:
            frame = got[i:i + 24]
            ver = ""
            if frame[6:8] == b"\x00\x01" and len(frame) > 12:
                n = frame[10] | (frame[11] << 8)
                ver = frame[12:12 + n].decode("ascii", "replace")
            return ("white wire works: sensor answered%s (%s)" %
                    (" with firmware " + ver if ver else "", " ".join("%02X" % b for b in frame)))
        text = got.replace(b"\r", b"").replace(b"\n", b" ")[:40]
        return ("no answer to the version request - the sensor isn't hearing the board "
                "(white wire / GPIO 21). Got %d bytes of normal text: %s" % (len(got), text))
    except Exception as e:  # noqa: BLE001
        return "test failed: %r" % (e,)


def radar_unstick():
    """A sensor that stopped talking is stuck in configuration mode: close it, and if that
    doesn't help, restart the sensor (command 0x0068). Returns what happened."""
    if pres_uart is None or not getattr(pres_uart, "write", None):
        return "can't reach it: no serial connection"
    try:
        if _radar_talking(1.5):
            return "sensor is talking normally"
        for _ in range(2):
            _radar_send(_radar_frame(0x00FE), b"\xfe\x01\x00\x00")
        if _radar_talking(2):
            return "sensor was stuck in configuration mode - closed it, talking again"
        for ver in (1, 2):
            if _radar_send(_radar_frame(0x00FF, struct.pack("<H", ver)), b"\xff\x01\x00\x00"):
                break
        _radar_send(_radar_frame(0x0068), b"\x68\x01\x00\x00")
        if _radar_talking(4):
            return "sensor was stuck - restarted it, talking again"
        _radar_send(_radar_frame(0x00FE), b"\xfe\x01\x00\x00")
        return "sensor is still silent - unplug the USB for 10 seconds"
    except Exception as e:  # noqa: BLE001
        log_err("presence unstick: %r" % (e,))
        return "couldn't reach it: %r" % (e,)


def radar_config():
    """Send the range and absence delay to the sensor."""
    global pres_cfg_msg
    far = pres_max_m()
    delay = str(cfg("PRES_DELAY") or "").strip()
    params = []
    near = pres_min_m()
    if far is not None or near is not None:
        g_near = int((near or 0) / GATE_M + 0.5)
        g_far = max(g_near + 1, min(15, int((far or 12 * GATE_M) / GATE_M + 0.5)))
        params += [(0x0000, g_near), (0x0001, g_far)]
    if delay.isdigit():
        params.append((0x0004, min(65535, int(delay))))
    if not params:
        pres_cfg_msg = "nothing to send (range and delay are blank)"
        return
    if pres_uart is None or not getattr(pres_uart, "write", None):
        pres_cfg_msg = "can't send: no serial connection to the sensor"
        return
    try:
        ok_open = False
        for ver in (1, 2):                       # radars in this family want protocol 1 or 2
            ok_open = _radar_send(_radar_frame(0x00FF, struct.pack("<H", ver)), b"\xff\x01\x00\x00")
            if ok_open:
                break
            time.sleep(0.2)
        open_reply = pres_reply
        ok_set = _radar_send(_radar_frame(0x0007, b"".join(struct.pack("<HI", k, v) for k, v in params)),
                             b"\x07\x01\x00\x00")
        for _ in range(2):                       # always close configuration, or the sensor goes quiet
            if _radar_send(_radar_frame(0x00FE), b"\xfe\x01\x00\x00"):
                break
        what = []
        if far is not None or near is not None:
            what.append("range %.1f to %.1f m" % (params[0][1] * GATE_M, params[1][1] * GATE_M))
        if delay.isdigit():
            what.append("absence delay %s s" % delay)
        pres_cfg_msg = ("sensor accepted: " if ok_set else
                        "sent, but the sensor didn't confirm%s (check the white wire: sensor RX -> GPIO 21): "
                        % ("" if ok_open else " anything")) + ", ".join(what)
        if not ok_set:
            pres_cfg_msg += " | reply to 'open': %s | reply to 'set': %s" % (open_reply, pres_reply)
        if not _radar_talking(2):                # make sure it went back to reporting
            pres_cfg_msg += " | " + radar_unstick()
    except Exception as e:  # noqa: BLE001
        pres_cfg_msg = "couldn't send: %r" % (e,)
        log_err("presence config: %r" % (e,))


def pres_wake(now):
    global screen_asleep
    if screen_asleep:
        screen_asleep = False
        set_brightness(want_bright)


# ---- daily desk summary (sent through ntfy at SUMMARY_AT, default 23:00)
# The day's numbers live in CFG["DESK_LOG"] (saved every 10 minutes) so a restart keeps them:
# [year, yday, desk seconds, first arrival (minute of day), last at desk, sittings, longest sitting
#  seconds, break reminders, summary sent (0/1)]
day_log = None
day_saved_at = time.monotonic()
summary_retry_at = 0.0


def _day_now():
    t = time.localtime()
    return t, t.tm_year >= 2024          # before the clock is set we can't tell days apart


def day_load():
    global day_log, desk_secs, desk_day
    t, ok = _day_now()
    if not ok:
        return
    old = CFG.get("DESK_LOG")
    if isinstance(old, list) and len(old) == 9 and old[0] == t.tm_year and old[1] == t.tm_yday:
        day_log = old
        desk_secs, desk_day = float(old[2]), t.tm_yday
    else:
        day_log = [t.tm_year, t.tm_yday, 0, -1, -1, 0, 0, 0, 0]
        desk_secs, desk_day = 0.0, t.tm_yday


def day_save(force=False):
    global day_saved_at
    if day_log is None:
        return
    day_log[2] = int(desk_secs)
    if force or time.monotonic() - day_saved_at > 600:
        day_saved_at = time.monotonic()
        CFG["DESK_LOG"] = list(day_log)
        try:
            save_cfg()
        except Exception as e:  # noqa: BLE001
            log_err("desk log save: %r" % (e,))


def summary_at():
    """(hour, minute) of the daily summary, or None when it's off."""
    v = str(cfg("SUMMARY_AT") or "23:00").strip()
    try:
        h, m = (int(x) for x in v.split(":"))
        return (h, m) if 0 <= h < 24 and 0 <= m < 60 else None
    except ValueError:
        return None


def _hm(minute):
    return "%d:%02d" % (minute // 60, minute % 60)


def summary_text(now_min=None):
    """Title and message for the day so far."""
    t = time.localtime()
    if now_min is None:
        now_min = t.tm_hour * 60 + t.tm_min
    lg = day_log or [0, 0, 0, -1, -1, 0, 0, 0, 0]
    desk = desk_secs
    longest = lg[6]
    if pres_session is not None:                      # the sitting still going on counts too
        longest = max(longest, pres_last_here - pres_session)
    if lg[3] < 0:
        return ("Desk day: no desk time", "The sensor didn't see you at the desk today.")
    span = max(0, now_min - lg[3]) * 60
    away = max(0, span - desk)
    lines = ["At the desk: %s" % dur_text(desk) if desk >= 60 else "At the desk: under a minute",
             "Away: %s (between %s and %s)" % (dur_text(away) if away >= 60 else "0 min", _hm(lg[3]), _hm(now_min)),
             "Sittings: %d, longest %s" % (lg[5], dur_text(longest) if longest >= 60 else "under a minute"),
             "First at the desk %s, last %s" % (_hm(lg[3]), _hm(lg[4] if lg[4] >= 0 else lg[3]))]
    if lg[7]:
        lines.append("Break reminders: %d" % lg[7])
    return ("Desk day: %s at the desk" % dur_text(desk), "\n".join(lines))


def summary_send():
    """Send today's summary now. Returns a short status."""
    title, msg = summary_text()
    try:
        ntfy_send(title, msg, tags="computer", priority="default")
    except Exception as e:  # noqa: BLE001
        log_err("desk summary: %r" % (e,))
        return "couldn't send: %r" % (e,)
    return "sent: " + title


def summary_tick(now):
    """Called every pass: send the daily summary once, at SUMMARY_AT (retry every 5 min if it fails)."""
    global summary_retry_at
    when = summary_at()
    if not when or day_log is None or day_log[8] or now < summary_retry_at or \
            not (pres_seen or day_log[3] >= 0):
        return
    t = time.localtime()
    late = (t.tm_hour * 60 + t.tm_min) - (when[0] * 60 + when[1])
    if not 0 <= late < 60:                # only in the hour after SUMMARY_AT (e.g. 23:00-23:59)
        return
    st = summary_send()
    if st.startswith("sent"):
        day_log[8] = 1
        day_save(force=True)
    else:
        summary_retry_at = now + 300


# ---- desk timeline: which 5-minute slots you were at the desk, day by day (35 days kept in NVM)
tl_ok = True                 # False if an old, long to-do list still occupies that part of NVM
try:
    _n = microcontroller.nvm[TODO_NVM] | (microcontroller.nvm[TODO_NVM + 1] << 8)
    if TL_NVM - TODO_NVM - 2 < _n <= len(microcontroller.nvm) - TODO_NVM - 2:
        tl_ok = False
except Exception:  # noqa: BLE001
    tl_ok = False
tl_day = None                # day number of the record held in RAM
tl_rec = None                # that record (bytearray of TL_REC)
tl_key = None                # (year, yday) the day number was worked out for
tl_slot = -1
tl_slot_here = 0.0
tl_dirty = False
tl_saved_at = 0.0


def _dayno(t):
    return int(time.mktime(time.struct_time((t.tm_year, t.tm_mon, t.tm_mday, 12, 0, 0, 0, -1, -1))) // 86400)


def day_date(d):
    """Day number -> struct_time of that day (noon)."""
    return time.localtime(d * 86400 + 43200)


def tl_read(d):
    """The stored record for day number d, or None."""
    if not tl_ok:
        return None
    off = TL_NVM + (d % TL_DAYS) * TL_REC
    rec = bytearray(microcontroller.nvm[off:off + TL_REC])
    return rec if (rec[0] | (rec[1] << 8)) == (d & 0xFFFF) else None


def tl_flush(force=False):
    global tl_dirty, tl_saved_at
    if not (tl_ok and tl_dirty and tl_rec is not None):
        return
    if not force and time.monotonic() - tl_saved_at < 600:
        return
    try:
        off = TL_NVM + (tl_day % TL_DAYS) * TL_REC
        microcontroller.nvm[off:off + TL_REC] = tl_rec
        tl_dirty, tl_saved_at = False, time.monotonic()
    except Exception as e:  # noqa: BLE001
        log_err("desk timeline save: %r" % (e,))


def tl_tick(dt, here, sensor_ok):
    """Every pass: mark this 5-minute slot as at-the-desk once you've been there 90 s of it."""
    global tl_day, tl_rec, tl_key, tl_slot, tl_slot_here, tl_dirty
    t = time.localtime()
    if t.tm_year < 2024:
        return
    key = (t.tm_year, t.tm_yday)
    if key != tl_key:
        d = _dayno(t)
        if d != tl_day:
            tl_flush(force=True)                     # finish yesterday
            tl_rec = tl_read(d)
            if tl_rec is None:
                tl_rec = bytearray(TL_REC)
                tl_rec[0], tl_rec[1] = d & 255, (d >> 8) & 255
                tl_dirty = True
            tl_day, tl_slot = d, -1
        tl_key = key
    slot = (t.tm_hour * 60 + t.tm_min) // 5
    if slot != tl_slot:
        tl_slot, tl_slot_here = slot, 0.0
    if sensor_ok:
        h = slot // 6
        if not tl_rec[38 + h // 8] & (1 << (h % 8)):
            tl_rec[38 + h // 8] |= 1 << (h % 8)
            tl_dirty = True
    if here:
        tl_slot_here += dt
        if tl_slot_here >= 90 and not tl_rec[2 + slot // 8] & (1 << (slot % 8)):
            tl_rec[2 + slot // 8] |= 1 << (slot % 8)
            tl_dirty = True
    tl_flush()


def tl_bits(rec):
    """(at the desk, sensor on) as two lists of 288 booleans."""
    pres = [bool(rec[2 + s // 8] & (1 << (s % 8))) for s in range(288)]
    known = [bool(rec[38 + (s // 6) // 8] & (1 << ((s // 6) % 8))) for s in range(288)]
    return pres, known


def tl_history(ndays):
    """[(day number, at-desk bits, sensor-on bits)] for the last ndays (oldest first), days with data only."""
    out = []
    if tl_day is None:
        return out
    for d in range(tl_day - ndays + 1, tl_day + 1):
        rec = tl_rec if d == tl_day else tl_read(d)
        if rec is None:
            continue
        pres, known = tl_bits(rec)
        if any(known):
            out.append((d, pres, known))
    return out


def tl_sittings(pres):
    """[(first slot, last slot)] runs of at-the-desk slots; a single 5-minute gap doesn't split a sitting."""
    runs, start, gap = [], None, 0
    for s in range(289):
        p = s < 288 and pres[s]
        if p:
            if start is None:
                start = s
            gap, last = 0, s
        elif start is not None:
            gap += 1
            if gap > 1:
                runs.append((start, last))
                start, gap = None, 0
    return runs


def pres_tick(now):
    """Every pass of the main loop: read the sensor, count desk time, sleep or wake the screen."""
    global pres_level, pres_seen, pres_here, pres_last_here, pres_changed, pres_session, \
        pres_nudged, desk_secs, desk_day, pres_tick_at, screen_asleep, force_show, pres_phantom
    pres_read()
    if pres_io is not None:
        try:
            pres_level = pres_io.value
        except Exception:  # noqa: BLE001
            pres_level = None
    here = pres_level if pres_level is not None else bool(pres_said)
    if here and pres_rstate is False and pres_limits() and now - pres_rng_at < 5:
        here = False                      # Range rule: the person it sees is too far away
    pres_phantom = bool(here) and pres_fixed_only(now)
    if pres_phantom:
        here = False
    if here or pres_said:
        pres_seen = True
    dt = min(30.0, max(0.0, now - pres_tick_at))
    pres_tick_at = now
    t = time.localtime()
    if day_log is None or (t.tm_year >= 2024 and (day_log[0], day_log[1]) != (t.tm_year, t.tm_yday)):
        day_load()                            # first pass with the clock set, or a new day
    elif t.tm_yday != desk_day:
        desk_day, desk_secs = t.tm_yday, 0.0
    if here:
        desk_secs += dt
        if day_log is not None:
            mnow = t.tm_hour * 60 + t.tm_min
            if day_log[3] < 0:
                day_log[3] = mnow             # first time at the desk today
            day_log[4] = mnow
    day_save()
    summary_tick(now)
    try:
        tl_tick(dt, here and pres_on(), pres_on() and pres_seen)
    except Exception as e:  # noqa: BLE001
        log_err("desk timeline: %r" % (e,))
    if not pres_on():
        pres_here = here
        pres_wake(now)
        return
    if here != pres_here:
        pres_here = here
        pres_changed = now
        if here:
            gone = now - pres_last_here
            if gone > 180 or pres_session is None:            # a new sitting
                pres_session, pres_nudged = now, 0
                if gone < 1e8:
                    led_event("hello")
                if day_log is not None:
                    day_log[5] += 1
            pres_wake(now)
            pet = EXTRA.get("pet")
            if pet and gone > max(180, away_secs()) and gone < 1e8 and not night_now and \
                    (cfg("PRES_GREET") or "on") != "off" and "pet" in ORDER and not play_name:
                pet.greet_msg = ("Woof! You're back! You were away %s. *wag wag*" % dur_text(gone))
                pet.greet_until = now + 20
                force_show = "pet"
    if here:
        pres_last_here = now
    # sleep the screen once nobody has been there for AWAY_MINUTES (0 = never)
    idle = now - max(pres_last_here, pres_poke)
    if pres_seen and away_secs() and not here and idle > away_secs() and not screen_asleep and \
            rebal_screen.alert is None:          # (the rebalance alert keeps the screen on)
        screen_asleep = True
        set_brightness(want_bright)
    # stretch break: every BREAK_MINUTES of one sitting (a few minutes away ends the sitting)
    brk = 60 * _num(cfg("BREAK_MINUTES") or "60", 0, 600, 60)
    if pres_session is not None and now - pres_last_here > 180:
        if day_log is not None:                   # the sitting ended: was it the longest?
            day_log[6] = max(day_log[6], int(pres_last_here - pres_session))
        pres_session = None
    if brk and pres_session is not None and here and not night_now and \
            now - pres_session >= brk * (pres_nudged + 1):
        pres_nudged += 1
        if day_log is not None:
            day_log[7] += 1
        pet = EXTRA.get("pet")
        if pet and "pet" in ORDER and not play_name:
            pet.greet_msg = "You've been at the desk %s. Stretch break? *paw*" % dur_text(now - pres_session)
            pet.greet_until = now + 30
            force_show = "pet"
        led_event("break")
        if buzz_on("BUZZ_BREAK"):
            beep("break")


def dur_text(s):
    m = int(s // 60)
    return "%dh %02dm" % (m // 60, m % 60) if m >= 60 else "%d min" % max(1, m)


def desk_text():
    if not (pres_on() and pres_seen):
        return ""
    m = int(desk_secs // 60)
    return "AT DESK %dH %02dM" % (m // 60, m % 60)


# ------------------------------------------------------------- LED ring (WS2812B / NeoPixel)
# 16-LED ring: 5V -> 5V-side pin 1, GND -> any G, DI -> GPIO 13 (5V-side pin 5). Uses the
# built-in neopixel_write module, so no library is needed. Brightness is capped (16 LEDs at
# full white would pull about 1 A through the board). Page: http://<board>:8080/leds
LED_MODES = (("pnl", "Today's P&L glow"), ("clock", "Minutes clock"), ("presence", "Soft light while you're here"),
             ("rainbow", "Slow rainbow"), ("comet", "Spinning comet"), ("fire", "Fireplace flicker"),
             ("ocean", "Ocean waves"), ("twinkle", "Twinkling stars"), ("breathe", "Breathing colour"),
             ("solid", "Solid colour"), ("off", "Off (only events)"))
LED_EVENTS = (("WICKET", "Wicket: red flash"), ("PROFIT", "Profit bell: green spin"),
              ("ALERTS", "Stop-loss / target hit"), ("BREAK", "Break reminder: blue breathing"),
              ("HELLO", "Welcome back when you sit down"), ("TEJI", "Teji Mandi buy / sell mail"),
              ("REBAL", "Teji portfolio rebalance: red / white strobe (also at night)"))
LED_FX_SECS = {"wicket": 3.0, "profit": 3.0, "sl": 3.0, "target": 3.0, "break": 8.0, "hello": 2.0, "teji_buy": 15.0, "teji_sell": 15.0, "teji_rebal": 20.0,
               "rainbow": 6.0, "party": 5.0, "police": 5.0, "heartbeat": 5.0, "sparkle": 5.0,
               "nightlight": 10.0, "tap_single": 0.35, "tap_double": 0.7, "tap_long": 1.0,
               "rot_on": 1.2, "rot_off": 1.2}
led_tw = []                  # twinkle / sparkle brightness per LED


def led_colour():
    """The colour picked on /leds for breathing / solid / comet, as (r, g, b)."""
    v = str(cfg("LED_COLOR") or "#ff8c1a").lstrip("#")
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except (ValueError, IndexError):
        return 255, 140, 26


def _scale(c, f):
    return int(c[0] * f), int(c[1] * f), int(c[2] * f)


def _fire():
    """Each LED's 'heat' wanders up and down, like embers."""
    global led_tw
    if len(led_tw) != led_n:
        led_tw = [0.6] * led_n
    out = []
    for i in range(led_n):
        h = led_tw[i] + (random.random() - 0.5) * 0.3
        h = 0.25 if h < 0.25 else (1.0 if h > 1.0 else h)
        led_tw[i] = h
        out.append((int(255 * h), int(90 * h * h), int(8 * h)))
    return out


def _twinkle(new_chance, col=None):
    """Random LEDs light up and fade out."""
    global led_tw
    if len(led_tw) != led_n:
        led_tw = [0.0] * led_n
    out = []
    for i in range(led_n):
        led_tw[i] *= 0.88
        if random.random() < new_chance:
            led_tw[i] = 1.0
        c = col or (255, 240, 200)
        out.append(_scale(c, led_tw[i]))
    return out
led_io = None
led_nw = None
led_n = 16
led_buf = None
led_err = ""
led_fx = None                # (effect, started at)
led_next = 0.0
led_prev = None


def led_bright(night=None):
    """Day brightness, or the night-light brightness at night (0..1)."""
    if night is None:
        night = bool(night_now) or led_dark_room() or (led_fx is not None and led_fx[0] == "nightlight")
    if night:
        return _num(cfg("LED_NBRIGHT") or "5", 1, 60, 5) / 100
    return _num(cfg("LED_BRIGHT") or "25", 1, 60, 25) / 100


def led_dark_room():
    """The room sensor says it's dark, and the ring should become the night light."""
    return (cfg("LED_DARKROOM") or "on") != "off" and room_dark()


def led_ncolour():
    """Night-light colour, warm amber unless changed on /leds."""
    v = str(cfg("LED_NCOLOR") or "#ff7a1a").lstrip("#")
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except (ValueError, IndexError):
        return 255, 122, 26


def leds_init():
    global led_io, led_nw, led_n, led_buf, led_err
    pin = str(cfg("LED_PIN") or "13").strip().lower()
    if pin in ("", "off", "none", "no"):
        return
    try:
        import neopixel_write
        led_nw = neopixel_write
        led_io = digitalio.DigitalInOut(getattr(microcontroller.pin, "GPIO" + pin))
        led_io.direction = digitalio.Direction.OUTPUT
        led_n = _num(cfg("LED_COUNT") or "16", 1, 60, 16)
        led_buf = bytearray(3 * led_n)
        led_nw.neopixel_write(led_io, led_buf)          # all off
    except Exception as e:  # noqa: BLE001
        led_io = None
        led_err = "LED ring on GPIO %s: %r" % (pin, e)
        log_err(led_err)


def leds_show(cols):
    """cols: list of (r, g, b) 0-255, one per LED."""
    global led_prev
    if led_io is None:
        return
    b = led_bright()
    out = bytearray(3 * led_n)
    for i, c in enumerate(cols[:led_n]):
        out[3 * i] = int(c[1] * b)                       # the ring wants green, red, blue
        out[3 * i + 1] = int(c[0] * b)
        out[3 * i + 2] = int(c[2] * b)
    if out == led_prev:
        return
    led_prev = out
    try:
        led_nw.neopixel_write(led_io, out)
    except Exception as e:  # noqa: BLE001
        log_err("LED ring: %r" % (e,))


def led_event(name):
    """Play a short effect, if that kind of event is switched on (or always, for tests)."""
    global led_fx
    key = {"sl": "ALERTS", "target": "ALERTS", "teji_buy": "TEJI", "teji_sell": "TEJI",
           "teji_rebal": "REBAL"}.get(name, name.upper())
    if name != "rainbow" and (cfg("LED_" + key) or "on") == "off":
        return
    if night_now and (cfg("LED_NIGHT") or "off") != "on":
        return                                   # at night the ring stays a calm night light
    led_fx = (name, time.monotonic())


def _wheel(h):
    """Hue 0..1 -> (r, g, b)."""
    h = (h % 1.0) * 6
    i, f = int(h), h - int(h)
    q, t_ = int(255 * (1 - f)), int(255 * f)
    return ((255, t_, 0), (q, 255, 0), (0, 255, t_), (0, q, 255), (t_, 0, 255), (255, 0, q))[i % 6]


def _spin(t, col, back=False, tail=5):
    n = led_n
    head = int(t * n * 1.5) % n
    out = [(0, 0, 0)] * n
    for k in range(tail):
        i = (head - k) % n if not back else (n - 1 - head + k) % n
        f = (tail - k) / tail
        out[i] = (int(col[0] * f), int(col[1] * f), int(col[2] * f))
    return out


def led_frame(now):
    """What the ring shows right now."""
    global led_fx
    n = led_n
    if led_fx is not None:
        name, t0 = led_fx
        t = now - t0
        if t > LED_FX_SECS.get(name, 3.0):
            led_fx = None
        elif name == "wicket":
            return [(255, 0, 0) if int(t * 8) % 2 == 0 else (0, 0, 0)] * n
        elif name == "profit":
            return _spin(t, (0, 255, 60))
        elif name == "target":
            return _spin(t, (255, 180, 0))
        elif name == "sl":
            return [(255, 40, 0) if int(t * 4) % 2 == 0 else (60, 0, 0)] * n
        elif name == "break":
            lvl = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(t * 2.4))
            return [(0, int(90 * lvl), int(255 * lvl))] * n
        elif name == "hello":
            lit = min(n, int(t / 1.2 * n) + 1)
            return [(255, 170, 90) if i < lit else (0, 0, 0) for i in range(n)]
        elif name == "rainbow":
            return [_wheel(i / n + t * 0.3) for i in range(n)]
        elif name == "party":                           # fast rainbow strobe
            return [_wheel(i / n + t * 1.5) if int(t * 10) % 2 == 0 else (0, 0, 0) for i in range(n)]
        elif name == "police":                          # red and blue halves swapping
            red_first = int(t * 4) % 2 == 0
            return [((255, 0, 0) if (i < n // 2) == red_first else (0, 40, 255)) for i in range(n)]
        elif name == "heartbeat":                       # lub-dub
            ph = t % 1.0
            lvl = 1.0 if ph < 0.1 else (0.25 if ph < 0.2 else (0.8 if ph < 0.3 else 0.08))
            return [_scale((255, 0, 40), lvl)] * n
        elif name == "sparkle":
            return _twinkle(0.25, (255, 255, 255))
        elif name in ("teji_buy", "teji_sell"):          # Teji Mandi: green (buy) / red (sell) chase + pulse
            col = (0, 255, 70) if name == "teji_buy" else (255, 25, 0)
            if int(t / 1.5) % 2 == 0:
                return _spin(t, col, name == "teji_sell", tail=7)
            return [_scale(col, 0.2 + 0.8 * (0.5 - 0.5 * math.cos(t * 6.3)))] * n
        elif name == "teji_rebal":                      # critical: red / white strobe, then red flashes
            if int(t / 1.2) % 2 == 0:
                red_first = int(t * 8) % 2 == 0
                return [(255, 0, 0) if (i % 2 == 0) == red_first else (255, 255, 255) for i in range(n)]
            return [(255, 0, 0) if int(t * 6) % 2 == 0 else (0, 0, 0)] * n
        elif name == "tap_single":                      # one white blink
            return [(255, 255, 255)] * n if t < 0.2 else [(0, 0, 0)] * n
        elif name == "tap_double":                      # two white blinks
            return [(255, 255, 255)] * n if (t < 0.15 or 0.35 < t < 0.5) else [(0, 0, 0)] * n
        elif name == "tap_long":                        # a white glow that fades
            return [_scale((255, 255, 255), max(0.0, 1.0 - t))] * n
        elif name in ("rot_on", "rot_off"):              # auto-rotate: green glow = on, red = off
            c = (0, 255, 60) if name == "rot_on" else (255, 30, 0)
            return [_scale(c, max(0.0, 1.0 - t / 1.2))] * n
    mode = cfg("LED_MODE") or "pnl"
    col = led_colour()
    if mode == "rainbow":
        return [_wheel(i / n + now * 0.05) for i in range(n)]
    if mode == "comet":
        return _spin(now * 0.4, col, tail=7)
    if mode == "fire":
        return _fire()
    if mode == "ocean":
        return [_scale((0, 110, 255), 0.25 + 0.75 * (0.5 + 0.5 * math.sin(now * 1.6 + i * 0.8))) for i in range(n)]
    if mode == "twinkle":
        return _twinkle(0.04)
    if mode == "breathe":
        return [_scale(col, 0.1 + 0.9 * (0.5 - 0.5 * math.cos(now * 1.3)))] * n
    if mode == "solid":
        return [col] * n
    if mode == "pnl" and port_day_pct is not None:
        lvl = 0.25 + 0.75 * min(1.0, abs(port_day_pct) / 2.0)
        lvl *= 0.85 + 0.15 * math.sin(now * 1.5)        # a slow, gentle breath
        c = (0, 200, 60) if port_day_pct >= 0 else (220, 30, 0)
        return [(int(c[0] * lvl), int(c[1] * lvl), int(c[2] * lvl))] * n
    if mode == "clock":
        t = time.localtime()
        lit = t.tm_min * n // 60
        out = [(0, 70, 90) if i < lit else (0, 0, 0) for i in range(n)]
        out[(t.tm_min * n // 60) % n] = (0, 160, 200)
        out[(t.tm_sec * n // 60) % n] = (200, 200, 200)
        return out
    if mode == "presence" and pres_here:
        return [(120, 70, 30)] * n
    return [(0, 0, 0)] * n


def leds_tick(now):
    global led_next
    if led_io is None or now < led_next:
        return
    led_next = now + 0.04
    if led_fx is not None and led_fx[0] == "nightlight":          # preview from /leds
        if now - led_fx[1] < LED_FX_SECS["nightlight"]:
            leds_show([led_ncolour()] * led_n)
            return
        globals()["led_fx"] = None
    if night_now or led_dark_room():
        if led_fx is not None:                                     # an event or a test, at night
            leds_show(led_frame(now))
        elif (cfg("LED_NIGHTLIGHT") or "on") != "off":
            leds_show([led_ncolour()] * led_n)                     # night light, even when away
        else:
            leds_show([(0, 0, 0)] * led_n)
        return
    if screen_asleep:
        leds_show([(0, 0, 0)] * led_n)                  # nobody at the desk: dark
        return
    leds_show(led_frame(now))


leds_init()


presence_init()
# Nothing is sent to the sensor at start-up: on this sensor, configuration commands leave it silent
# until it loses power. Settings are only sent from the /presence page, on request.
pres_cfg_msg = "nothing sent (settings are only sent when you tap Send on this page)"


# ------------------------------------------------------------- start-up
if ORDER[0] in EXTRA:            # draw the first screen now, so it isn't blank while data loads
    try:
        EXTRA[ORDER[0]].enter(time.monotonic())
    except Exception as e:  # noqa: BLE001
        log_err("first screen: %r" % (e,))
if not internet_ok():            # Wi-Fi up but no internet: don't stall on every start-up fetch
    set_offline("noinet", time.monotonic())
weather_ticker.set("Fetching weather for " + TOWN + "...")
safe(get_weather, "weather")
safe(ntp_sync, "ntp")
safe(get_air, "air")
weather_ticker.set("#" + weather_msg + "  " + air_msg + stamp())
if KITE_KEY and KITE_SECRET:
    kite_token = kite_load()
    if kite_token:               # still today's login, kept from before the restart
        kite_status = "Logged in (kept across restart)"
        port_ticker.set("#Restoring today's Kite login...")
        if not safe(get_portfolio, "kite") and kite_token:
            port_ticker.set("#Kite login kept - waiting for the network")
    else:
        show_login_needed("Kite login needed")
else:
    port_ticker.set("#" + kite_status)
if CRIC_TEAM and CRIC_ON and not CRIC_CB:                  # (Cricbuzz: the main loop looks, 10 min in)
    safe(auto_pick, "cricket")
if cric_ids and CRIC_ON and not CRIC_CB and not CRIC_TEAM:    # matches followed before the restart
    safe(get_cricket, "cricket")                              # (Cricbuzz ones are read by the main loop)
if not CRIC_ON:
    cric_ticker.set("#Add CRICKET_API_KEY to settings.toml (free key from cricketdata.org)")
elif not cric_ids:
    cric_ticker.set("#Pick matches at http://%s:%d/cricket" % (MY_IP, LOGIN_PORT))

safe(lambda: get_fmp("us"), "fmp")
safe(get_yahoo_india, "yahoo")
safe(get_news, "news")
clock_minute(time.localtime())

last_weather = last_air = last_ntp = last_kite = last_switch = time.monotonic()
last_cric = last_pick = time.monotonic()
last_cdetail = last_cmatch = 0.0
last_fmp_in = last_fmp_us = time.monotonic()
last_news = last_npage = time.monotonic()
was_showing = None
news_left = 0
reboot_at = 0.0
last_sec = last_min = -1
sec_mark = time.monotonic()
btn_was = True
night_now = False
wake_until = 0.0             # a button press at night shows other screens for a while
last_netcheck = time.monotonic()
loop_errors = []

# ------------------------------------------------------------- main loop
while True:
    try:
        now_m = time.monotonic()
        dog()
        if now_m - last_netcheck > 5:
            last_netcheck = now_m
            net_tick(now_m)
        if refresh_all:              # just back online: refresh every screen now
            refresh_all = False
            last_weather = last_air = last_ntp = last_kite = last_cric = last_pick = -1e6
            last_fmp_in = last_fmp_us = last_news = -1e6
            last_cdetail = 0.0
            for _s in EXTRA_LIST:
                _s.refresh()

        if now_m > room_next:
            room_next = now_m + ROOM_EVERY
            safe(get_room, "room", free=False)
            wx_text()

        if now_m - last_weather > WEATHER_EVERY:
            last_weather = now_m
            ok = safe(get_weather, "weather")
            counter = (counter + 1) % 100
            lbl_counter.text = str(counter)
            if now_m - last_air > AIR_EVERY:
                last_air = now_m
                safe(get_air, "air")
            if now_m - last_ntp > NTP_EVERY:
                last_ntp = now_m
                safe(ntp_sync, "ntp")
            weather_ticker.set(("#" + weather_msg + "  " + air_msg) if ok
                               else "#Update failed - will retry  " + weather_msg)

        if market_open():
            every = KITE_EVERY_FAST if ORDER[screen] in ("portfolio", "stocks") else KITE_EVERY_OPEN
        else:
            every = KITE_EVERY_CLOSED
        if kite_token and now_m - last_kite > every:
            last_kite = now_m
            # keep the Kite connection open between fast refreshes
            if not safe(get_portfolio, "kite", free=(every > 30)):
                port_ticker.set("#Portfolio update failed - will retry" + stamp())

        if cric_ids and CRIC_CB:
            # Cricbuzz: one match per read; the one on screen every ~20 s, others less often
            on = ORDER[screen] == "cricket"
            if now_m - last_cric > (4 if on else 20):
                due = cb_due(now_m, on)
                if due:
                    last_cric = now_m
                    safe(lambda: cb_fetch(due), "cricket")
        elif cric_ids and CRIC_ON:
            every = CRIC_EVERY if (CRIC_RSS or cric_any_live()) else 15 * 60
            if now_m - last_cric > every:
                last_cric = now_m
                safe(get_cricket, "cricket")       # one feed read covers every followed match
            # overs + batters for the match on screen: a big page, so at most one every 20 s
            if CRIC_RSS and cric_item and now_m - last_cdetail > 20 and \
                    now_m - cric_detail_at.get(cric_id, -1e9) > (60 if ORDER[screen] == "cricket" else 180):
                last_cdetail = now_m
                safe(lambda: get_cricket_detail(cric_item), "cricket detail")
        if CRIC_TEAM and (CRIC_RSS or CRIC_CB or (CRIC_KEY and not cric_any_live())) and \
                now_m - last_pick > (5 if CRIC_RSS else 10 if CRIC_CB else 30) * 60:
            last_pick = now_m            # follow the team's new matches
            safe(auto_pick, "cricket")

        # market indices
        showing = ORDER[screen]
        # India (Yahoo): 1 min while the markets screen is up in market hours
        if market_open():
            every = 60 if showing == "markets" else 600
        else:
            every = 3600
        if now_m - last_fmp_in > every:
            last_fmp_in = now_m
            safe(get_yahoo_india, "yahoo")
        # FMP free plan = 250 calls/day: 12 min while the US market is open, hourly otherwise
        if now_m - last_fmp_us > (12 * 60 if us_market_open() else 3600):
            last_fmp_us = now_m
            safe(lambda: get_fmp("us"), "fmp")

        # news: refresh every 15 min (headline flipping happens next to the screen switching)
        if now_m - last_news > (NEWS_EVERY if news_items else 120):
            last_news = now_m
            safe(get_news, "news")

        # Teji Mandi mails (the Apps Script checks Gmail every 5 min, adds them to Adafruit IO): every minute
        if now_m > teji_next:
            teji_next = now_m + TEJI_EVERY
            if teji_on():
                safe(teji_check, "teji")

        # the extra screens refresh their own data (stats, trivia, pings...)
        for _s in EXTRA_LIST:
            _s.tick(now_m)

        # handle a few queued connections per pass (browsers open several at once)
        if ai_job is not None and net_state == "ok":
            ai_run()                         # Ask AI / Stock advisor: blocks while Claude answers
        elif teji_queue and net_state == "ok" and time.monotonic() >= teji_retry_at:
            teji_run()                       # today's Teji Mandi calls, a few per pass
        for _ in range(4):
            try:
                if server.poll() == "no_request":
                    break
            except Exception as e:  # noqa: BLE001
                print("login page error:", repr(e))
                break

        t = time.localtime()
        try:
            pres_tick(now_m)                 # presence sensor: desk time, screen off when away
        except Exception as e:  # noqa: BLE001
            log_err("presence: %r" % (e,))
        try:
            leds_tick(now_m)                 # LED ring
        except Exception as e:  # noqa: BLE001
            log_err("LED ring: %r" % (e,))

        # night mode: dark, dim clock only (a button press wakes other screens for 60 s)
        night = is_night(t)
        if night != night_now:
            night_now = night
            clock_theme(night)
            set_brightness(NIGHT_BRIGHT if night else DAY_BRIGHT)
            if night:
                screen = ORDER.index("clock") if "clock" in ORDER else screen
                showing = night_name(t)
                display.root_group = ALL_SCREENS[showing]
            else:                       # morning: back to the normal rotation
                display.root_group = ALL_SCREENS[ORDER[screen]]
                showing = ORDER[screen]

        # screen switching: KEY button cycles every screen in SCREEN_ORDER;
        # the automatic rotation skips screens with nothing to show
        pressed = not button.value
        switch = pressed and btn_was
        btn_was = not pressed
        if pressed or (boot is not None and not boot.value):
            pres_poke = now_m                # a button press keeps the screen on too
            if rebal_screen.alert is not None:   # a press stops the rebalance alarm (and does nothing else)
                rebal_screen.stop("a board button")
                switch = False
                boot_was = False
            if screen_asleep:                # ...and the first press only wakes it
                pres_wake(now_m)
                switch = False
                boot_was = False
        back = False
        if room_nav:                         # the room board's touch pad: next / previous screen
            nav, room_nav = room_nav, None
            pres_poke = now_m
            if screen_asleep:
                pres_wake(now_m)             # like the KEY button, the first tap only wakes the screen
            else:
                switch, back = True, nav == "prev"
        if switch:
            wake_until = now_m + 60
        if force_show:                       # "show" on the Settings page, or a screen turned off
            name, force_show = force_show, None
            if name in ORDER:
                screen = ORDER.index(name)
            display.root_group = ALL_SCREENS[name]
            showing = name
            last_switch = now_m
            wake_until = now_m + 60
            was_showing = None
        boot_down = boot is not None and not boot.value
        boot_press = boot_down and boot_was
        boot_was = not boot_down
        if boot_press and showing in EXTRA:             # BOOT: the screen's own action
            EXTRA[showing].boot(now_m)
        elif boot_press and showing in ("weather", "portfolio", "markets", "clock"):
            play_next()                                 # BOOT: play an animation
        elif boot_press and showing == "cricket":       # BOOT: next followed match
            last_cmatch = now_m
            cric_next()
        # news: next headline every NEWS_SECONDS (or on the BOOT button); with auto-rotate on,
        # the news screen moves on after NEWS_PER_VISIT headlines instead of SCREEN_SECONDS
        news_done = False
        if showing == "news":
            skip = boot_press
            if skip or now_m - last_npage > NEWS_SECONDS:
                last_npage = now_m
                news_page += 1
                news_left -= 1
                if auto_rotate and news_left <= 0 and not skip:
                    news_done = True              # leave; the next visit starts at this headline
                else:
                    show_news()
        if showing == "news":
            auto = auto_rotate and news_done
        else:
            dwell = EXTRA[showing].dwell if showing in EXTRA else (
                cric_dwell() if showing == "cricket" else None)
            auto = auto_rotate and now_m - last_switch > (dwell or SCREEN_SECONDS)
        if play_name:                        # an animation played on demand (/anim or BOOT)
            if switch or now_m > play_until:     # KEY, Stop or time up: back to normal
                play_name = None
                if not switch:
                    if night_now:
                        wake_until = 0.0
                    else:
                        display.root_group = ALL_SCREENS[ORDER[screen]]
                        showing = ORDER[screen]
                        last_switch = now_m
            else:
                auto = False
                if showing != play_name:
                    display.root_group = ALL_SCREENS[play_name]
                    showing = play_name
        if night_now and not switch and not play_name:
            auto = False
            if now_m > wake_until:            # not woken by the button: the night screen
                nname = night_name(t)
                if display.root_group is not ALL_SCREENS[nname]:
                    display.root_group = ALL_SCREENS[nname]
                showing = nname
        if switch or auto:
            last_switch = now_m
            was_showing = None            # (re)entering a screen restarts its news count
            for _ in range(len(ORDER)):
                screen = (screen + (-1 if back else 1)) % len(ORDER)
                name = ORDER[screen]
                if switch:
                    break
                if name == "cricket" and not cric_ids:
                    continue
                if name == "markets" and not FMP_KEY:
                    continue
                if name in EXTRA and EXTRA[name].skip():
                    continue
                break
            display.root_group = ALL_SCREENS[ORDER[screen]]
            showing = ORDER[screen]
        if showing == "news" and was_showing != "news":
            news_left = min(NEWS_PER_VISIT, max(1, len(news_items)))
            last_npage = now_m
            show_news()
        if showing in EXTRA and was_showing != showing:
            EXTRA[showing].enter(now_m)
        if showing == "cricket":                         # several matches: take turns
            if was_showing != "cricket":
                last_cmatch = now_m
            elif now_m - last_cmatch > CRIC_MATCH_SECONDS:
                last_cmatch = now_m
                cric_next()
        was_showing = showing

        if t.tm_sec != last_sec:
            last_sec = t.tm_sec
            sec_mark = now_m
            hhmm = "%02d:%02d" % (t.tm_hour, t.tm_min)
            lbl_pclock.text = hhmm
            lbl_cclock.text = hhmm
            lbl_mclock.text = hhmm
            lbl_nclock.text = hhmm
            th_second()
            for _s in EXTRA_LIST:
                _s.second(hhmm)
            if TERM:
                term_second(hhmm)
            if t.tm_min != last_min:
                last_min = t.tm_min
                clock_minute(t)

        frac = min(0.99, time.monotonic() - sec_mark)
        if showing == "weather":
            wx_clock.update(t.tm_hour, t.tm_min, t.tm_sec, frac)
        elif showing == "clock":
            big_clock.update(t.tm_hour, t.tm_min, t.tm_sec, frac)
        tk = TICKERS.get(showing)
        if tk:
            tk.step()
        th_frame(showing)
        if showing in EXTRA:
            EXTRA[showing].frame(now_m)
        if TERM:
            term_frame(showing, now_m)
        if reboot_at and now_m > reboot_at:          # theme changed on the web page
            microcontroller.reset()
        time.sleep(0.03)
    except MemoryError as e:
        print("out of memory:", repr(e))
        free_sockets()
        microcontroller.reset()
    except Exception as e:  # noqa: BLE001 - one bad update must not kill the dashboard
        t_err = time.monotonic()
        log_err("loop error: %r" % e)
        loop_errors = [x for x in loop_errors if t_err - x < 60] + [t_err]
        if len(loop_errors) > 10:            # failing over and over: start clean
            print("too many errors - restarting")
            microcontroller.reset()
        time.sleep(0.5)
