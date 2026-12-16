"""Neon / cyberpunk: the dashboard as a heads-up display (THEME = "neon").

Black and deep purple with a synthwave floor grid, cyan and magenta frames with bright corner
brackets, numbers with a chromatic (magenta-shadow) glow, segmented meters, SYS// labels and a
scrolling news marquee. Loaded by code.py only when this is the look in use; see ui_common.py.
"""
import time
import displayio
import terminalio
from ui_common import *  # noqa: F401,F403

CY, MG, YL, GN, RD = 0x19E6FF, 0xFF2BD6, 0xFFE600, 0x39FF6E, 0xFF2D55
TXT, SUB, DIM, BG = 0xE8F4FF, 0x9A8FD0, 0x4A3A7A, 0x05010C
# canvas: 1 cyan, 2 magenta, 3 yellow, 4 green, 5 red, 6 dim, 7 dim cyan, 8 dim magenta, 9 table stripe
C_CY, C_MG, C_YL, C_GN, C_RD, C_DIM, C_CY2, C_MG2, C_ROW = range(1, 10)
AQI_C = (GN, YL, YL, RD, RD)
AQI_CI = (C_GN, C_YL, C_YL, C_RD, C_RD)


def sgn(v):
    return GN if v > 0 else (RD if v < 0 else SUB)


def csgn(v):
    return C_GN if v > 0 else (C_RD if v < 0 else C_DIM)


class NView(View):
    """A HUD screen: black, a floor grid, dark panels with cyan edges; brackets and the header
    line are drawn on the canvas."""

    PANELS = ()
    EDGE = CY

    def __init__(self, code, orig=None, panels=None):
        View.__init__(self, orig)
        self.code = code
        self.panels = panels if panels is not None else self.PANELS
        self.back.append(solid_tile(BG, self.panels, 0x0B0420, mix(self.EDGE, BG, 0.45), 0, (128, 16), 0x1A0833))

    def palette(self):
        set_colours((CY, MG, YL, GN, RD, DIM, mix(CY, BG, 0.55), mix(MG, BG, 0.55), 0x160A2E))

    def head(self, right=""):
        self.fill(0, 3, 4, 10, C_MG)
        self.at(8, 3, "SYS//" + self.code, CY)
        self.at(316, 3, ("%s  %s" % (right, self.hhmm)) if right else self.hhmm, MG, None, 1, 1)
        self.fill(0, 15, 320, 1, C_CY2)
        self.fill(120, 15, 80, 1, C_CY)
        for x, y, w, h in self.panels:                  # bright corner brackets
            for (a, b, c, d) in ((x, y, 8, 1), (x, y, 1, 8), (x + w - 8, y, 8, 1), (x + w - 1, y, 1, 8),
                                 (x, y + h - 1, 8, 1), (x, y + h - 8, 1, 8), (x + w - 8, y + h - 1, 8, 1),
                                 (x + w - 1, y + h - 8, 1, 8)):
                self.fill(a, b, c, d, C_CY)

    def glow(self, x, y, s, colour=TXT, font=None, align=0, shadow=MG):
        """Text with a magenta shadow: the chromatic-aberration look."""
        self.at(x + 2, y + 1, s, mix(shadow, BG, 0.25), font, 1, align)
        self.at(x, y, s, colour, font, 1, align)

    def label(self, x, y, s, colour=SUB):
        self.at(x, y, s.upper(), colour)

    def seg(self, x, y, n, frac, ci, w=5, h=8):
        lit = int(max(0.0, min(1.0, frac)) * n + 0.5)
        for i in range(n):
            self.fill(x + i * (w + 2), y, w, h, ci if i < lit else C_DIM)


# ------------------------------------------------------------------ screens
class NHome(NView):
    PANELS = ((4, 20, 154, 78), (162, 20, 154, 78), (4, 102, 312, 44))
    FPS = 8

    def render(self, now):
        t = time.localtime()
        self.head("%s %02d.%02d" % (WDAY[t.tm_wday].upper(), t.tm_mday, t.tm_mon))
        w, a, p = wx(), aqi(), port()
        self.label(12, 25, "env")
        if w:
            s = "%.0f" % w["t"]
            self.glow(12, 38, s, TXT, F_BIG)
            self.at(16 + px_width(F_BIG, s), 38, "°C", CY, F_TITLE)
            self.at(150, 40, clip(w["cond"].upper(), 12), MG, None, 1, 1)
        if a:
            self.at(150, 58, "AQI %d" % a["v"], AQI_C[a["sev"]], None, 1, 1)
            self.seg(12, 84, 20, a["v"] / 300, AQI_CI[a["sev"]], 5, 6)
        self.label(170, 25, "p&l.today")
        if p:
            self.glow(170, 40, money(p["day"], True), sgn(p["day"]), F_MONEY)
            self.at(170, 70, "%+.2f%%" % p["pct"], sgn(p["pct"]))
            self.at(308, 70, "TOT " + money(p["total"], True), SUB, None, 1, 1)
            self.seg(170, 84, 20, 0.5 + p["pct"] / 4, csgn(p["pct"]), 5, 6)
        else:
            self.at(170, 44, "KITE OFFLINE", RD, F_TITLE)
            self.at(170, 70, login_hint()[:24], SUB)
        m = [x for x in markets() if x["last"] is not None][:2]
        x = 12
        for k in m:
            self.label(x, 108, clip(k["name"], 10), MG)
            self.at(x + 70, 108, "%+.2f%%" % k["pct"], sgn(k["pct"]))
            x += 150
        c = cric()
        if c:
            s = "  ".join("%s %s" % (t_[0], t_[1]) for t_ in c["teams"])
            self.at(12, 122, clip(s + ("  //LIVE" if c["live"] else ""), 50), YL if c["live"] else TXT)
        items, pg, _a, _m = news()
        if items:
            msg = "  //  ".join(h for h, _s in items[:5]) + "  //  "
            msg = _screen_text(msg)
            off = int((now - self.t_enter) * 9) % len(msg)
            self.fill(0, 150, 320, 1, C_MG2)
            self.at(4, 155, (msg[off:] + msg)[:52], CY)


class NWeather(NView):
    PANELS = ((4, 20, 150, 86), (160, 20, 156, 86), (4, 112, 312, 54))

    def render(self, now):
        self.head(TOWN.upper())
        w, a, r = wx(), aqi(), room_now()
        if not w:
            self.at(160, 60, "SCANNING...", CY, F_TITLE, 1, 0.5)
            return
        s = "%.0f" % w["t"]
        self.label(12, 25, "temp.now")
        self.glow(12, 40, s, TXT, F_BIG)
        self.at(16 + px_width(F_BIG, s), 40, "°C", CY, F_TITLE)
        self.at(12, 82, clip(w["cond"].upper(), 18), MG, F_MED)
        rows = (("feels", "%.0f°C" % w["feels"], TXT), ("humid", "%d%%" % w["hum"], TXT),
                ("wind", "%.1f m/s" % w["wind"], TXT), ("press", "%d hPa" % w["pres"], SUB))
        for i, (k, v, c) in enumerate(rows):
            self.label(168, 25 + i * 13, k)
            self.at(308, 25 + i * 13, v, c, None, 1, 1)
        if a:
            self.label(168, 79, "aqi")
            self.at(308, 79, "%d %s" % (a["v"], a["band"].upper()), AQI_C[a["sev"]], None, 1, 1)
            self.seg(168, 93, 20, a["v"] / 300, AQI_CI[a["sev"]], 5, 6)
        self.label(12, 116, "t-24h")
        if w["lo"] is not None:
            self.at(308, 116, "%.0f..%.0f°C" % (w["lo"], w["hi"]), SUB, None, 1, 1)
            self.graph(12, 130, 296, 30, w["hours"], C_CY, w["lo"] - 1, w["hi"] + 1, C_MG2)
        if r:
            self.at(60, 116, "ROOM %.1f°C" % r["t"], YL)


class NPort(NView):
    PANELS = ((4, 20, 312, 64), (4, 88, 312, 78))

    def render(self, now):
        self.head("KITE")
        p = port()
        self.label(12, 25, "p&l.today")
        if not p:
            self.glow(12, 40, "OFFLINE", RD, F_TITLE)
            self.at(12, 66, login_hint(), SUB)
            return
        self.glow(12, 40, money(p["day"], True), sgn(p["day"]), F_MONEY)
        self.at(308, 28, "%+.2f%%" % p["pct"], sgn(p["pct"]), F_TITLE, 1, 1)
        self.at(308, 52, "TOTAL " + money(p["total"], True), SUB, None, 1, 1)
        self.at(308, 66, "%+.1f%%  %d POS" % (p["tpct"], p["n"]), DIM if p["tpct"] == 0 else sgn(p["tpct"]), None,
                1, 1)
        self.label(12, 92, "movers")
        mid = 128
        self.fill(12, mid, 296, 1, C_DIM)
        for i, (sym, val, mv) in enumerate(movers(5)):
            cx = 40 + i * 60
            h = int(min(1.0, abs(mv) / 3.0) * 22) + 1
            for k in range(0, h, 3):                     # stacked segments
                self.fill(cx - 8, (mid - 2 - k) if mv > 0 else (mid + 2 + k), 16, 2,
                          C_GN if mv > 0 else C_RD)
            self.at(cx, 104 if mv > 0 else 104, "%+.1f" % mv, sgn(mv), None, 1, 0.5)
            self.at(cx, 154, clip(sym, 9), CY, None, 1, 0.5)


class NStocks(NView):
    PANELS = ((4, 20, 312, 146),)

    def render(self, now):
        o = self.orig
        rows = o.shown
        if not rows:
            self.head()
            self.glow(160, 70, "NO PICKS" if o.data else "KITE OFFLINE", MG, F_TITLE, 0.5)
            self.at(160, 100, "%s:%d/stocks" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        per = 9
        pages = max(1, (len(rows) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        day = sum(r[9] for r in rows)
        self.head(("PG %d/%d" % (pg + 1, pages)) if pages > 1 else "")
        for x, s, al in ((12, "SYM", 0), (160, "LTP", 1), (216, "DAY", 1), (308, "P&L", 1)):
            self.at(x, 24, s, MG, None, 1, al)
        for i, r in enumerate(rows[pg * per:(pg + 1) * per]):
            _k, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _d = r
            chg = (ltp - close) / close * 100 if close else 0.0
            y = 38 + i * 13
            if i % 2 == 0:
                self.fill(6, y - 1, 308, 12, C_ROW)
            self.at(12, y, clip(fo_short(sym) if len(sym) > 13 else sym, 13), CY)
            self.at(160, y, "%.2f" % ltp, TXT, None, 1, 1)
            self.at(216, y, "%+.1f%%" % chg, sgn(chg), None, 1, 1)
            self.at(308, y, money(pnl, True), sgn(pnl), None, 1, 1)
        self.at(308, 155, "DAY " + money(day, True), sgn(day), None, 1, 1)


class NHeat(NView):
    PANELS = ((4, 20, 312, 146),)

    def render(self, now):
        self.head("HOLDINGS")
        rows = holdings()
        if not rows:
            self.glow(160, 80, "KITE OFFLINE", RD, F_TITLE, 0.5)
            return
        top = rows[0][1] or 1
        for i, (sym, val, mv) in enumerate(rows[:11]):
            y = 25 + i * 13
            self.at(12, y, clip(sym, 11), CY)
            self.seg(86, y + 2, 22, val / top, csgn(mv), 6, 7)
            self.at(308, y, "%+.1f%%" % mv, sgn(mv), None, 1, 1)


class NMarkets(NView):
    PANELS = ((4, 20, 312, 34), (4, 57, 312, 34), (4, 94, 312, 34), (4, 131, 312, 35))

    def render(self, now):
        self.head("IN:%s US:%s" % ("OPEN" if market_open() else "SHUT", "OPEN" if us_market_open() else "SHUT"))
        for i, m in enumerate(markets()[:4]):
            y = 24 + i * 37
            self.at(12, y, clip(m["name"].upper(), 12), MG)
            if m["last"] is None:
                self.at(12, y + 13, clip(m["msg"], 40), SUB)
                continue
            self.fill(98, y + 2, 5, 5, C_GN if m["open"] else C_DIM)
            self.glow(12, y + 12, group_num(m["last"]), TXT, F_MED)
            self.at(308, y + 4, "%+.2f%%" % m["pct"], sgn(m["pct"]), F_TITLE, 1, 1)
            self.seg(130, y + 26, 13, 0.5 + m["pct"] / 4, csgn(m["pct"]), 5, 4)


class NCricket(NView):
    PANELS = ((4, 20, 312, 70), (4, 94, 312, 72))

    def render(self, now):
        c = cric()
        self.head(c["format"].upper() if c else "")
        if not c:
            self.glow(160, 44, "NO MATCH", MG, F_TITLE, 0.5)
            self.at(160, 120, "%s:%d/cricket" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        if c["tag"]:
            tag = c["tag"].upper()
            if not c["live"] or int(now * 2) % 2:
                self.at(308, 24, "//" + tag, RD if c["live"] else SUB, None, 1, 1)
        for i, (short, score, ov, bat) in enumerate(c["teams"]):
            y = 28 + i * 30
            self.fill(12, y + 2, 44, 22, C_MG2 if bat else C_DIM)
            self.at(34, y + 6, clip(short, 5), TXT, None, 1, 0.5)
            self.glow(240, y, clip(score, 12), YL if bat else TXT, F_NEWS, 1)
            if ov:
                self.at(308, y + 8, ov, SUB, None, 1, 1)
        y = 99
        if c["status"]:
            for ln in wrap(c["status"].upper(), 50, 2):
                self.at(12, y, ln, YL)
                y += 12
        for k, v in c["lines"][:4]:
            if y > 154:
                break
            self.at(12, y, k.upper()[:8], MG)
            self.at(66, y, clip(v, 40), TXT)
            y += 12


class NNews(NView):
    PANELS = ((4, 20, 312, 146),)
    FPS = 10

    def __init__(self):
        NView.__init__(self, "NEWS")
        self.pg, self.t0 = -1, 0.0

    def render(self, now):
        items, pg, at_, msg = news()
        if not items:
            self.head()
            self.at(160, 80, clip(msg, 44), SUB, None, 1, 0.5)
            return
        if pg != self.pg:
            self.pg, self.t0 = pg, now
        head, src = items[pg]
        self.head("%02d/%02d" % (pg + 1, len(items)))
        self.at(12, 25, ">> INCOMING // %s %s" % (src.upper(), at_), MG)
        for font, n in ((F_NEWS, 4), (F_NEWS2, 5), (F_MED, 6)):
            lines, fits = wrap_px(font, _screen_text(head), 292, n)
            if fits:
                break
        lines = [l for l in lines if l]
        lh = {F_NEWS: 27, F_NEWS2: 23}.get(font, 19)
        shown = int((now - self.t0) * 60)               # decrypt effect: lines appear one by one
        for i, ln in enumerate(lines):
            if shown < i * 15:
                break
            self.glow(12, 42 + i * lh, ln, TXT, font, 0, CY)
        if int(now * 2) % 2:
            self.fill(12, 158, 8, 3, C_MG)


class NClock(NView):
    PANELS = ((4, 20, 312, 146),)
    FPS = 2

    def render(self, now):
        t = time.localtime()
        night = V("night_now")
        if night:                                   # no bright header or brackets in a dark room
            self.at(8, 3, "SYS//CHRONO", mix(CY, BG, 0.75))
        else:
            self.head("UPTIME " + _ago(time.monotonic()))
        col = mix(CY, BG, 0.6) if night else TXT
        self.at(162, 36, "%02d:%02d" % (t.tm_hour, t.tm_min), mix(MG, BG, 0.5 if not night else 0.8), F_TIME, 2,
                0.5)
        self.at(160, 34, "%02d:%02d" % (t.tm_hour, t.tm_min), col, F_TIME, 2, 0.5)
        self.seg(40, 112, 30, t.tm_sec / 59, C_MG2 if night else C_MG, 6, 4)
        self.at(160, 124, "%s // %02d.%02d.%d" % (WDAY[t.tm_wday].upper(), t.tm_mday, t.tm_mon, t.tm_year),
                mix(CY, BG, 0.5) if night else CY, F_MED, 1, 0.5)
        w = wx()
        if w:
            self.at(160, 148, "%.0f°C  %s" % (w["t"], clip(w["cond"].upper(), 16)), SUB, None, 1, 0.5)


class NNet(NView):
    PANELS = ((4, 20, 130, 80), (138, 20, 178, 80), (4, 104, 312, 62))

    def render(self, now):
        self.head(PING_HOST)
        n = net()
        self.label(12, 25, "uplink")
        self.at(126, 25, n["state"].upper(), GN if n["up"] else RD, None, 1, 1)
        pt = n["ping"].replace(" ms", "").replace("ms", "")
        self.glow(12, 44, clip(pt, 5), TXT, F_MONEY)
        if pt[:1].isdigit():
            self.at(16 + px_width(F_MONEY, pt), 56, "MS", CY, F_MED)
        self.at(12, 84, "LOSS %d%%" % n["loss"], RD if n["loss"] else SUB)
        sm = n["samples"]
        if sm:
            self.graph(146, 28, 162, 64, sm, C_CY, 0, max([s for s in sm if s] or [50]) * 1.2, C_MG2)
        rows = (("wifi", n["wifi"]), ("speed", n["speed"]), ("router", n["router"]), ("rtr.up", n["rup"]),
                ("online", n["on"]), ("outage", n["out"]))
        for i, (k, v) in enumerate(rows):
            x, y = (12, 164)[i % 2], 110 + (i // 2) * 17
            self.label(x, y, k, MG)
            self.at(x + 144, y, clip(v, 14), TXT, None, 1, 1)


class NTodo(NView):
    PANELS = ((4, 20, 312, 146),)

    def render(self, now):
        items = todos()
        opn = sum(1 for x in items if not x["done"])
        if not items:
            self.head()
            self.glow(160, 60, "QUEUE EMPTY", GN, F_TITLE, 0.5)
            self.at(160, 100, "%s:%d/todo" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        per = 9
        pages = max(1, (len(items) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        self.head("%d OPEN" % opn + (("  %d/%d" % (pg + 1, pages)) if pages > 1 else ""))
        for i, x in enumerate(items[pg * per:(pg + 1) * per]):
            y = 26 + i * 15
            self.at(12, y, "[x]" if x["done"] else "[ ]", DIM if x["done"] else CY)
            if x["high"] and not x["done"]:
                self.fill(34, y + 2, 3, 8, C_MG)
            self.at(42, y, clip(x["txt"], 34 if x["due"] else 44), DIM if x["done"] else (RD if x["late"] else TXT))
            if x["due"]:
                self.at(308, y, x["due"].upper(), RD if x["late"] else (YL if x["today"] else SUB), None, 1, 1)


class NTrivia(NView):
    PANELS = ((4, 20, 312, 72), (4, 96, 312, 70))

    def render(self, now):
        o = self.orig
        self.head("QUIZ")
        if not o.q:
            return
        q, opts, right = o.q
        if not o.revealed:
            self.seg(12, 84, 42, 1 - (now - o.t0) / TRIVIA_SECONDS, C_MG, 5, 3)
        for font, n in ((F_MED, 3), (None, 5)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(q), 292, n)
            if fits:
                break
        for i, ln in enumerate(l for l in lines if l):
            self.at(12, 25 + i * (19 if font else 12), ln, TXT, font)
        for i, op in enumerate(opts[:4]):
            y = 102 + i * 15
            ok = o.revealed and i == right
            self.at(12, y, "[%s]" % "ABCD"[i], MG if not ok else GN)
            self.at(40, y, clip(op, 40), GN if ok else (DIM if o.revealed else TXT))
            if ok:
                self.at(308, y, "<< MATCH", GN, None, 1, 1)


class NPet(NView):
    PANELS = ((4, 20, 312, 146),)

    def __init__(self, orig):
        NView.__init__(self, PET_NAME.upper(), orig)
        p = displayio.Palette(len(PCOL))
        for i, c in enumerate(PCOL):
            p[i] = c
        p.make_transparent(0)
        g = displayio.Group(scale=2, x=12, y=34)
        g.append(displayio.TileGrid(orig.bmp, pixel_shader=p))
        self.back.append(g)

    def render(self, now):
        o = self.orig
        mood = o.mood(now)
        self.head("COMPANION.UNIT")
        self.label(146, 26, "status")
        self.at(308, 26, mood.upper(), GN if mood in ("happy", "ecstatic", "eat") else YL, None, 1, 1)
        for i, ln in enumerate(wrap(o.words(mood, now), 26, 6)):
            self.at(146, 44 + i * 13, ln, TXT)
        hh = o.hours_hungry()
        full = max(0.0, 1 - min(hh, 24) / 24) if o.born else 0.0
        self.label(146, 134, "fuel")
        self.seg(146, 148, 22, full, C_GN if full > 0.3 else C_YL, 5, 8)
        self.at(12, 150, clip(o.info.text.upper(), 20), SUB)


class NStat(NView):
    PANELS = ((4, 20, 312, 82), (4, 106, 312, 60))

    def render(self, now):
        o = self.orig
        self.head("STATSGURU")
        self.at(12, 25, clip(o.name.text.upper(), 30), CY, F_TITLE)
        if o.big.text:
            b = clip(o.big.text, 8)
            f = bigfont(b)
            self.glow(12, 52, b, TXT, f)
            self.at(20 + px_width(f, b), 72, clip(o.unit.text.upper(), 26), MG)
        tiles = [(getattr(a, "text", ""), getattr(b, "text", b)) for a, b in zip(o.tile_lbls, o.tiles)] \
            if isinstance(o.tiles, list) else []
        for i, (k, v) in enumerate(tiles[:4]):
            x = 12 + i * 76
            self.label(x, 112, clip(k, 11), MG)
            self.at(x, 126, clip(getattr(v, "text", v), 9), TXT, F_MED)
        self.at(12, 152, clip(o.foot.text or o.note.text, 50), SUB)


class NAsk(NView):
    PANELS = ((4, 20, 312, 146),)

    def render(self, now):
        o = self.orig
        self.head(clip(o.when, 16).upper())
        if not o.q:
            self.glow(160, 60, "AWAITING QUERY", CY, F_TITLE, 0.5)
            self.at(160, 96, "%s:%d/ask" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        y = 25
        for ln in wrap(">> " + o.q, 50, 2):
            self.at(12, y, ln, MG)
            y += 12
        y += 4
        a = o.a or "PROCESSING..."
        for font, n in ((F_MED, 6), (None, 10)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(a), 292, n)
            if fits:
                break
        for ln in (l for l in lines if l):
            if y > 152:
                break
            self.at(12, y, ln, TXT if font else CY, font)
            y += 19 if font else 12


class NAdvisor(NView):
    PANELS = ((4, 20, 312, 58), (4, 82, 312, 84))

    def render(self, now):
        o = self.orig
        self.head(clip(o.page_lbl.text, 12))
        sym, v = o.sym.text, o.verdict.text.upper()
        if len(sym) <= 16:
            self.glow(12, 24, sym, TXT, F_NEWS)
        else:
            for i, ln in enumerate(wrap(sym, 48, 2)):
                self.at(12, 26 + i * 13, ln, CY)
        if v:
            good, bad = ("REC" in v or "BUY" in v), ("REJ" in v or "SELL" in v)
            self.at(308, 28, "//" + clip(v, 14), GN if good else (RD if bad else YL), F_MED, 1, 1)
        self.at(12, 60, clip(o.prices.text, 36), SUB)
        self.at(308, 60, clip(o.upside.text, 14), GN, None, 1, 1)
        t = body(o)
        for font, n in ((F_MED, 3), (None, 5)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(t), 292, n)
            if fits:
                break
        for i, ln in enumerate(l for l in lines if l):
            self.at(12, 88 + i * (19 if font else 12), ln, TXT, font)
        self.at(12, 152, clip(o.meta.text.upper(), 50), MG)


def rebind(g):
    bind(globals(), g)


def build(g):
    bind(globals(), g)
    core = {"home": NHome("STATUS"), "weather": NWeather("ENV.SCAN"), "portfolio": NPort("PORTFOLIO"),
            "markets": NMarkets("MARKETS"), "cricket": NCricket("CRICKET"), "news": NNews(),
            "clock": NClock("CHRONO")}
    wrapped = {"stocks": lambda o: NStocks("WATCHLIST", o), "heatmap": lambda o: NHeat("HOLDINGS", o),
               "net": lambda o: NNet("NETWORK", o), "todo": lambda o: NTodo("TASKS", o),
               "trivia": lambda o: NTrivia("TRIVIA", o), "pet": NPet, "stat": lambda o: NStat("STAT", o),
               "ask": lambda o: NAsk("ASK.AI", o), "advisor": lambda o: NAdvisor("ADVISOR", o),
               "teji": lambda o: NAdvisor("TEJI", o)}
    install(core, wrapped)
