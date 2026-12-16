"""Retro terminal: the dashboard as a text-mode terminal (THEME = "terminal").

53 x 13 cells of the board's 6 x 12 pixel font under an inverse-video status bar, a desk:~$ command
line, ASCII bars, phosphor line graphs, big blocky pixel numbers, typed-out text and a blinking
cursor. Loaded by code.py only when this is the look in use; see ui_common.py.
"""
import time
import displayio
import vectorio
import bitmaptools
import terminalio
from ui_common import *  # noqa: F401,F403 - View, install, frame, second, bind, V

# ------------------------------------------------------------- RETRO TERMINAL UI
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


class TermView(View):
    """A text-mode screen. render(now) draws it with put() / big()."""

    FPS = 2                         # redraws per second while showing (typing screens ask for more)

    def __init__(self, title, orig=None):
        View.__init__(self, orig)
        bg = skin_screen_bg()       # dark green with scanlines
        if bg is not None:
            self.back.append(bg)
        self.title = title
        self.bar_pal = displayio.Palette(1)
        self.bar_pal[0] = T_FG
        self.back.append(vectorio.Rectangle(pixel_shader=self.bar_pal, width=320, height=12, x=0, y=0))
        self.t_title = _Label(terminalio.FONT, text=" %s " % title, color=T_INK, anchor_point=(0, 0),
                              anchored_position=(2, 0))
        self.t_clock = _Label(terminalio.FONT, text="--:--", color=T_INK, anchor_point=(1, 0),
                              anchored_position=(318, 0))
        self.t_info = _Label(terminalio.FONT, text="", color=T_INK, anchor_point=(1, 0),
                             anchored_position=(282, 0))
        for lab in (self.t_title, self.t_clock, self.t_info):
            self.back.append(lab)

    def at(self, x, y, text_, colour=T_FG, font=None, scale=1, right=False):
        """Text at pixel x, y (top-left, or top-right with right=True)."""
        return View.at(self, x, y, text_, colour, font, scale, 1 if right else 0)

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

    def second(self, hhmm):
        View.second(self, hhmm)
        if self.t_clock.text != hhmm:
            self.t_clock.text = hhmm

    def frame(self, now):
        bar = _cscale(T_AMB, 0.35) if V("night_now") else T_FG          # no bright bar in a dark room
        if self.bar_pal[0] != bar:
            self.bar_pal[0] = bar
        View.frame(self, now)

    def info(self, s):
        if self.t_info.text != s:
            self.t_info.text = s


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
                                (("  room %.1fC" % V("room")["t"]) if V("room") and V("room").get("t") is not None else "", T_DIM)]))
        else:
            rows.append(("WX", [("waiting for the forecast...", T_DIM)]))
        p = DATA.get("port")
        if p:
            rows.append(("PNL", [(_tmoney(p[0], True), _tsign(p[0])), ("  %+.2f%%" % p[1], _tsign(p[1])),
                                 ("  total " + _tmoney(p[2], True), _tsign(p[2]))]))
        else:
            rows.append(("PNL", [("kite: log in at %s:%d" % (V("MY_IP"), LOGIN_PORT), T_AMB)]))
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
        if V("news_items"):
            h = V("news_items")[V("news_page") % len(V("news_items"))][0]
            rows.append(("NEWS", [(_tfit(h, 46), T_FG)]))
        st = {"ok": ("online", T_FG), "noinet": ("OFFLINE", T_RED), "nowifi": ("NO WI-FI", T_RED)}.get(V("net_state"))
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
    if V("cric_ids"):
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
        if V("room") and V("room").get("t") is not None:
            self.put(0, 12, "room %.1fC %s%s" % (V("room")["t"], ("%d%%" % V("room")["h"]) if V("room").get("h") is not None else "",
                                                 "  dark" if V("room").get("dark") else ""), T_FG)
        self.put(T_COLS, 12, "sun: %s" % ("up" if cur.get("is_day") else "down"), T_DIM, right=True)
        self.prompt(13, "", now)


class TPort(TermView):
    def render(self, now):
        self.put(0, 1, "desk:~$", T_DIM)
        self.put(8, 1, "kite pnl --today", T_FG)
        p = DATA.get("port")
        if not p:
            self.put(0, 3, "kite: not logged in", T_AMB, scale=2)
            self.put(0, 6, _tfit(DATA.get("login") or V("kite_status") or "", T_COLS), T_DIM)
            self.put(0, 8, "open http://%s:%d on your phone" % (V("MY_IP"), LOGIN_PORT), T_FG)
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
        if not V("cric_ids"):
            self.put(0, 4, "no match followed", T_AMB, scale=2)
            self.put(0, 7, "pick matches at http://%s:%d/cricket" % (V("MY_IP"), LOGIN_PORT), T_FG)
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
        if not V("news_items"):
            self.put(0, 3, _tfit(V("news_msg"), T_COLS), T_DIM)
            return
        n = len(V("news_items"))
        pg = V("news_page") % n
        if pg != self.shown_page:
            self.shown_page, self.t_page = pg, now
        head, src = V("news_items")[pg]
        self.put(T_COLS, 1, "[%02d/%02d]" % (pg + 1, n), T_DIM, right=True)
        self.put(0, 2, _tfit("%s  %s" % (V("news_at"), src), T_COLS), T_DIM)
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
                self.put(0, 11 + j, _tfit("> " + V("news_items")[(pg + j) % n][0], T_COLS), T_DIM)


class TClock(TermView):
    def render(self, now):
        t = time.localtime()
        col = _cscale(T_AMB, 0.45) if V("night_now") else T_HI
        dim = _cscale(T_AMB, 0.3) if V("night_now") else T_DIM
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
            self.put(0, 6, "choose them at http://%s:%d/stocks" % (V("MY_IP"), LOGIN_PORT), T_FG)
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
            V("net_state"), ("?", T_DIM))
        pt = o.ping.text.replace(" ms", "").replace("ms", "")
        self.big(4, 27, _tfit(pt, 8), T_HI if st[0] == "ONLINE" else T_RED)
        if pt[:1].isdigit():
            self.at(8 + px_width(F_MONEY, pt), 34, "ms", T_FG, None, 2)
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
            self.put(0, 6, "add tasks at http://%s:%d/todo" % (V("MY_IP"), LOGIN_PORT), T_FG)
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
            self.put(0, 4, "http://%s:%d/ask" % (V("MY_IP"), LOGIN_PORT), T_HI)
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


def rebind(g):
    """Called again once code.py has defined everything (some names come after the look is built)."""
    bind(globals(), g)


def build(g):
    """Swap the screens for their terminal versions (the originals keep fetching and ticking)."""
    bind(globals(), g)
    core = {"home": THome("DESK"), "weather": TWeather(), "portfolio": TPort("PORTFOLIO"),
            "markets": TMarkets("MARKETS"), "cricket": TCricket("CRICKET"), "news": TNews(),
            "clock": TClock("CLOCK")}
    wrapped = {"stocks": lambda o: TStocks("MY STOCKS", o), "heatmap": lambda o: THeat("HOLDINGS", o),
               "net": TNet, "todo": lambda o: TTodo("TO-DO", o), "trivia": lambda o: TTrivia("TRIVIA", o),
               "pet": lambda o: TPet(PET_NAME.upper(), o), "stat": lambda o: TStat("STAT OF THE DAY", o),
               "ask": TAsk, "advisor": lambda o: TAdvisor("ADVISOR", "advisor --pick", o),
               "teji": lambda o: TAdvisor("TEJI MANDI", "teji --calls", o)}
    install(core, wrapped)
