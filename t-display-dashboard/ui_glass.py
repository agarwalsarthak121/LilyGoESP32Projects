"""Glass cards: the dashboard as a set of frosted widgets (THEME = "glass").

Deep gradient backgrounds tinted per screen, rounded frosted cards with a light edge, big smooth
numbers, soft pastel colours and small caps captions, laid out like phone widgets. Loaded by
code.py only when this is the look in use; see ui_common.py.
"""
import time
import math
import displayio
import terminalio
from ui_common import *  # noqa: F401,F403

TXT, SUB, MUTE = 0xF4F6FF, 0xB4BCE0, 0x8089B4
GOOD, BAD, WARN, INK = 0x7CF0B4, 0xFF9C9C, 0xFFD58A, 0x141833
# canvas colours: 1 text white, 2 good, 3 bad, 4 warn, 5 accent, 6 track, 7 frost, 8 good soft, 9 bad soft
C_TXT, C_GOOD, C_BAD, C_WARN, C_ACC, C_TRACK, C_FROST, C_GOOD2, C_BAD2, C_INK = range(1, 11)
SEV = (GOOD, 0xE8F08A, WARN, 0xFFB07A, BAD)        # AQI: good .. severe
C_SEV = (C_GOOD, C_WARN, C_WARN, C_BAD, C_BAD)

# per screen: gradient top, bottom and the accent
MOODS = {"home": (0x1B2350, 0x3A2466, 0x9FB4FF), "weather": (0x0F3A66, 0x2A2F6E, 0x8FD3FF),
         "portfolio": (0x123D3A, 0x1F2A55, 0x7CF0B4), "stocks": (0x162C55, 0x2B2160, 0x9FB4FF),
         "heatmap": (0x14304A, 0x2A1F55, 0x9FB4FF), "markets": (0x3A2A12, 0x30204E, 0xFFD58A),
         "cricket": (0x10402A, 0x1A2E52, 0x8FF0B0), "news": (0x3A1730, 0x23205A, 0xFFA8C8),
         "clock": (0x1A1F4A, 0x40205A, 0xC8B4FF), "net": (0x0E3446, 0x23245A, 0x8FE8FF),
         "todo": (0x2A2050, 0x46205A, 0xD7B4FF), "trivia": (0x3D2A12, 0x2E1F55, 0xFFD58A),
         "pet": (0x3A2A1A, 0x2E2250, 0xFFC890), "stat": (0x123A30, 0x1E2655, 0x8FF0D0),
         "ask": (0x22204A, 0x3E1F5C, 0xB4C4FF), "advisor": (0x16334A, 0x2A2058, 0x9FE0FF),
         "teji": (0x3A2414, 0x2C1F52, 0xFFC08A)}


def sgn(v):
    return GOOD if v > 0 else (BAD if v < 0 else SUB)


def csgn(v):
    return C_GOOD if v > 0 else (C_BAD if v < 0 else C_TRACK)


class GView(View):
    """A glass screen: gradient + frosted cards built once, a caption row with the clock."""

    CARDS = ()

    def __init__(self, name, caption, orig=None, cards=None):
        View.__init__(self, orig)
        top, bot, acc = MOODS.get(name, MOODS["home"])
        self.acc = acc
        mid = mix(top, bot, 0.5)
        card = mix(mid, 0xFFFFFF, 0.13)
        self.card = card
        tile = gradient_tile(top, bot, cards if cards is not None else self.CARDS, card,
                             mix(card, 0xFFFFFF, 0.28), 10)
        self.back.append(tile)
        self.bg_pal = tile.pixel_shader
        self.bg_cols = [self.bg_pal[i] for i in range(15)]
        self.caption = caption

    def dim(self, k):
        """Darken the background (the night clock)."""
        for i, c in enumerate(self.bg_cols):
            self.bg_pal[i] = mix(c, 0x000000, 1 - k)

    def palette(self):
        set_colours((TXT, GOOD, BAD, WARN, self.acc, mix(self.card, 0x000000, 0.35),
                     mix(self.card, 0xFFFFFF, 0.18), mix(self.card, GOOD, 0.45), mix(self.card, BAD, 0.45), INK))

    def head(self, extra=""):
        self.at(8, 4, self.caption, SUB)
        self.at(312, 4, ("%s   %s" % (extra, self.hhmm)) if extra else self.hhmm, SUB, None, 1, 1)

    def cap(self, x, y, s, colour=MUTE):
        self.at(x, y, s.upper(), colour)

    def meter(self, x, y, w, frac, ci, h=4):
        self.fill(x, y, w, h, C_TRACK)
        self.fill(x, y, int(w * max(0.0, min(1.0, frac))), h, ci)

    def chip(self, x, y, s, ci, align=0, ink=INK):
        """A small filled tag."""
        w = len(s) * 6 + 8
        x0 = x - w if align == 1 else x
        self.fill(x0, y, w, 13, ci)
        self.at(x0 + 4, y + 1, s, ink)


# ------------------------------------------------------------------ screens
class GHome(GView):
    CARDS = ((6, 18, 151, 72), (163, 18, 151, 72), (6, 96, 151, 68), (163, 96, 151, 68))

    def render(self, now):
        t = time.localtime()
        greet = "Good morning" if t.tm_hour < 12 else ("Good afternoon" if t.tm_hour < 17 else "Good evening")
        self.at(8, 4, greet, SUB)
        self.at(312, 4, "%s %d %s   %s" % (WDAY[t.tm_wday], t.tm_mday, MON[t.tm_mon - 1], self.hhmm), SUB,
                None, 1, 1)
        w, a = wx(), aqi()
        self.cap(14, 24, "weather")
        if w:
            self.at(14, 38, "%.0f" % w["t"], TXT, F_BIG)
            self.at(16 + px_width(F_BIG, "%.0f" % w["t"]), 38, "°", TXT, F_TITLE)
            self.at(150, 38, clip(w["cond"], 12), TXT, F_MED, 1, 1)
            if a:
                self.at(150, 58, "AQI %d" % a["v"], SEV[a["sev"]], None, 1, 1)
                self.meter(96, 74, 54, a["v"] / 300, C_SEV[a["sev"]])
        else:
            self.at(14, 44, "Loading...", MUTE, F_MED)
        p = port()
        self.cap(171, 24, "today's p&l")
        if p:
            self.at(171, 40, money(p["day"], True), sgn(p["day"]), F_MONEY)
            self.at(171, 72, "%+.2f%%   total %s" % (p["pct"], money(p["total"], True)), SUB)
        else:
            self.at(171, 42, "Kite not", TXT, F_MED)
            self.at(171, 60, "connected", TXT, F_MED)
        self.cap(14, 102, "markets")
        for i, m in enumerate([m for m in markets() if m["last"] is not None][:2]):
            y = 118 + i * 21
            self.at(14, y, clip(m["name"], 10), TXT, F_MED)
            self.at(150, y, "%+.2f%%" % m["pct"], sgn(m["pct"]), F_MED, 1, 1)
        c = cric()
        if c:
            self.cap(171, 102, "cricket" + ("  live" if c["live"] else ""), BAD if c["live"] else MUTE)
            for i, (short, score, ov, bat) in enumerate(c["teams"]):
                y = 118 + i * 21
                self.at(171, y, clip(short, 5), TXT if bat or not c["live"] else SUB, F_MED)
                self.at(306, y, clip(score, 11), TXT, F_MED, 1, 1)
        else:
            td = [x for x in todos() if not x["done"]]
            self.cap(171, 102, "to-do  %d open" % len(td) if td else "to-do")
            if td:
                for i, x in enumerate(td[:2]):
                    self.at(171, 118 + i * 21, clip(x["txt"], 20), BAD if x["late"] else TXT)
            else:
                self.at(171, 122, "All done", GOOD, F_MED)


class GWeather(GView):
    CARDS = ((6, 18, 308, 84), (6, 108, 98, 56), (110, 108, 100, 56), (216, 108, 98, 56))

    def render(self, now):
        self.head(TOWN)
        w, a, r = wx(), aqi(), room_now()
        if not w:
            self.at(160, 52, "Fetching the forecast...", SUB, F_MED, 1, 0.5)
            return
        s = "%.0f" % w["t"]
        self.at(16, 26, s, TXT, F_BIG)
        self.at(18 + px_width(F_BIG, s), 26, "°", TXT, F_TITLE)
        self.at(16, 66, clip(w["cond"], 16), TXT, F_MED)
        if w["lo"] is not None:
            self.at(16, 86, "H %.0f°  L %.0f°" % (w["hi"], w["lo"]), SUB)
            self.graph(150, 32, 156, 46, w["hours"], C_ACC, w["lo"] - 1, w["hi"] + 1, C_FROST)
            self.cap(150, 84, "last 24 hours")
            self.at(306, 84, "now %.0f°" % w["t"], SUB, None, 1, 1)
        self.cap(14, 114, "air quality")
        if a:
            self.at(14, 128, "%d" % a["v"], SEV[a["sev"]], F_TITLE)
            self.at(96, 132, a["band"], SEV[a["sev"]], None, 1, 1)
            self.meter(14, 152, 82, a["v"] / 300, C_SEV[a["sev"]])
        self.cap(118, 114, "feels like")
        self.at(118, 128, "%.0f°" % w["feels"], TXT, F_TITLE)
        self.at(118, 150, "humidity %d%%" % w["hum"], SUB)
        if r:
            self.cap(224, 114, "room")
            self.at(224, 128, "%.1f°" % r["t"], TXT, F_TITLE)
            self.at(224, 150, ("%d%% " % r["h"] if r.get("h") is not None else "") + ("dark" if r.get("dark")
                                                                                     else ""), SUB)
        else:
            self.cap(224, 114, "wind")
            self.at(224, 128, "%.1f" % w["wind"], TXT, F_TITLE)
            self.at(224, 150, "m/s  %d hPa" % w["pres"], SUB)


class GPort(GView):
    CARDS = ((6, 18, 308, 72), (6, 96, 308, 68))

    def render(self, now):
        self.head()
        p = port()
        self.cap(16, 24, "today's p&l")
        if not p:
            self.at(16, 42, "Kite isn't connected", TXT, F_MED)
            self.at(16, 64, login_hint(), SUB)
            self.cap(16, 102, "movers")
            self.at(16, 124, "Your holdings show up after logging in.", MUTE)
            return
        self.at(16, 40, money(p["day"], True), sgn(p["day"]), F_MONEY)
        self.chip(304, 26, "%+.2f%%" % p["pct"], C_GOOD if p["pct"] >= 0 else C_BAD, 1)
        self.at(16, 72, "Total %s (%+.1f%%)" % (money(p["total"], True), p["tpct"]), SUB)
        self.at(304, 72, "%d stocks" % p["n"], MUTE, None, 1, 1)
        rows = movers(5)
        mid, cw = 128, 60
        self.fill(14, mid, 292, 1, C_TRACK)
        for i, (sym, val, mv) in enumerate(rows):
            cx = 14 + i * cw + cw // 2
            h = int(min(1.0, abs(mv) / 3.0) * 22) + 1
            self.fill(cx - 9, mid - h if mv > 0 else mid + 1, 18, h, csgn(mv))
            self.at(cx, 100 if mv > 0 else 100, "%+.1f%%" % mv, sgn(mv), None, 1, 0.5)
            self.at(cx, 150, clip(sym, 9), SUB, None, 1, 0.5)


class GStocks(GView):
    CARDS = ((6, 18, 308, 146),)

    def render(self, now):
        o = self.orig
        rows = o.shown
        if not rows:
            self.head()
            self.at(160, 70, "No stocks picked" if o.data else "Kite isn't connected", TXT, F_MED, 1, 0.5)
            self.at(160, 96, "Choose them at %s:%d/stocks" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        per = 8
        pages = max(1, (len(rows) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        day = sum(r[9] for r in rows)
        self.head(("%d/%d" % (pg + 1, pages)) if pages > 1 else "")
        self.cap(16, 24, "today")
        self.at(56, 24, money(day, True), sgn(day))
        for i, r in enumerate(rows[pg * per:(pg + 1) * per]):
            _k, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _d = r
            chg = (ltp - close) / close * 100 if close else 0.0
            y = 40 + i * 15
            if i:
                self.fill(16, y - 2, 288, 1, C_TRACK)
            self.at(16, y, clip(fo_short(sym) if len(sym) > 12 else sym, 12), TXT)
            self.at(150, y, "%.2f" % ltp, SUB, None, 1, 1)
            self.at(210, y, "%+.1f%%" % chg, sgn(chg), None, 1, 1)
            self.at(304, y, money(pnl, True), sgn(pnl), None, 1, 1)


class GHeat(GView):
    CARDS = ()

    def render(self, now):
        self.head()
        rows = holdings()
        if not rows:
            self.at(160, 80, "Kite isn't connected", TXT, F_MED, 1, 0.5)
            return
        rows = rows[:12]
        tot = sum(r[1] for r in rows) or 1
        # rows of tiles: fill each strip until it holds about a quarter of the value
        strips, cur, acc = [], [], 0
        for r in rows:
            cur.append(r)
            acc += r[1]
            if acc >= tot / 3.2 or len(cur) == 4:
                strips.append(cur)
                cur, acc = [], 0
        if cur:
            strips.append(cur)
        y, H = 20, 146
        for k, strip in enumerate(strips):
            sv = sum(r[1] for r in strip)
            h = H - (y - 20) if k == len(strips) - 1 else int(H * sv / tot)
            x = 6
            for j, (sym, val, mv) in enumerate(strip):
                w = 314 - x if j == len(strip) - 1 else int(308 * val / sv)
                ci = (C_GOOD if mv > 1 else C_GOOD2) if mv > 0.05 else ((C_BAD if mv < -1 else C_BAD2) if mv < -0.05
                                                                       else C_FROST)
                self.fill(x + 1, y + 1, w - 2, h - 2, ci)
                ink = INK if ci in (C_GOOD, C_BAD) else TXT
                if w > 40 and h > 22:
                    self.at(x + 6, y + 5, clip(sym, max(3, w // 7)), ink)
                    self.at(x + 6, y + 18, "%+.1f%%" % mv, ink)
                elif w > 26:
                    self.at(x + w // 2, y + h // 2 - 6, clip(sym, max(2, w // 7)), ink, None, 1, 0.5)
                x += w
            y += h


class GMarkets(GView):
    CARDS = ((6, 18, 151, 71), (163, 18, 151, 71), (6, 95, 151, 69), (163, 95, 151, 69))

    def render(self, now):
        self.head("IN %s  US %s" % ("open" if market_open() else "closed", "open" if us_market_open() else "closed"))
        for i, m in enumerate(markets()[:4]):
            x, y = (6, 163)[i % 2] + 10, (18, 95)[i // 2] + 6
            self.cap(x, y, m["name"], WARN)
            if m["last"] is None:
                self.at(x, y + 22, clip(m["msg"], 22), MUTE)
                continue
            self.fill(x + 131 - 8, y + 2, 6, 6, C_GOOD if m["open"] else C_TRACK)
            self.at(x, y + 18, group_num(m["last"]), TXT, F_MED)
            self.at(x, y + 40, "%+.2f%%" % m["pct"], sgn(m["pct"]), F_TITLE)
            self.at(x + 131, y + 44, "%+.1f" % m["chg"], SUB, None, 1, 1)


class GCricket(GView):
    CARDS = ((6, 18, 308, 80), (6, 104, 308, 60))

    def render(self, now):
        c = cric()
        self.head()
        if not c:
            self.at(160, 46, "No match followed", TXT, F_MED, 1, 0.5)
            self.at(160, 126, "Pick matches at %s:%d/cricket" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        self.cap(16, 24, clip(c["title"] or c["format"], 34))
        if c["tag"]:
            self.chip(304, 22, c["tag"].upper(), C_BAD if c["live"] else C_FROST, 1, INK if c["live"] else TXT)
        for i, (short, score, ov, bat) in enumerate(c["teams"]):
            y = 42 + i * 26
            if bat:
                self.fill(12, y + 6, 4, 12, C_ACC)
            self.at(22, y, clip(short, 6), TXT if bat or not c["live"] else SUB, F_TITLE)
            self.at(246, y - 2, clip(score, 12), TXT, F_NEWS, 1, 1)
            if ov:
                self.at(304, y + 6, "%s ov" % ov, MUTE, None, 1, 1)
        lines = wrap_font(F_MED, c["status"], 288, 1) if c["status"] else []
        y = 110
        for ln in lines:
            self.at(16, y, ln, WARN, F_MED)
            y += 20
        for k, v in c["lines"][:3 if not lines else 2]:
            self.at(16, y, k.upper(), MUTE)
            self.at(80, y, clip(v, 37), SUB)
            y += 13


class GNews(GView):
    CARDS = ((6, 18, 308, 146),)
    FPS = 2

    def render(self, now):
        items, pg, at_, msg = news()
        if not items:
            self.head()
            self.at(160, 80, clip(msg, 44), SUB, None, 1, 0.5)
            return
        head, src = items[pg]
        self.head("%d of %d" % (pg + 1, len(items)))
        self.cap(16, 24, "%s  %s" % (src, at_), self.acc)
        for font, n in ((F_NEWS, 4), (F_NEWS2, 5), (F_MED, 6)):
            lines, fits = wrap_px(font, _screen_text(head), 288, n)
            if fits:
                break
        lh = {F_NEWS: 27, F_NEWS2: 23}.get(font, 19)
        for i, ln in enumerate(l for l in lines if l):
            self.at(16, 42 + i * lh, ln, TXT, font)
        n = min(len(items), 12)
        for i in range(n):
            self.fill(160 - n * 6 + i * 12, 154, 6 if i == pg % 12 else 4, 4, C_ACC if i == pg % 12 else C_TRACK)


class GClock(GView):
    CARDS = ((6, 18, 308, 146),)
    FPS = 4

    def __init__(self):
        GView.__init__(self, "clock", "CLOCK")
        self.dial = AnalogClock(self.back, 82, 91, 64, numbers=True, tip=True)
        self.night = None

    def render(self, now):
        t = time.localtime()
        night = bool(V("night_now"))
        if night != self.night:                     # a dark room: dim everything
            self.night = night
            self.dim(0.28 if night else 1.0)
            if night:
                self.dial.colours(0x000000, 0x1C1000, 0x2A1A04, 0x6A4208, 0x8A5A12, 0xA0691A, 0x6A1A08)
            else:
                self.dial.colours(0x000000, 0, 0, 0, 0xFFFFFF, 0xFFFFFF, 0xFF6A6A)
        self.dial.update(t.tm_hour, t.tm_min, t.tm_sec, now % 1)
        col, sub = (0x6A5A8A, 0x4A4060) if night else (TXT, SUB)
        self.at(8, 4, "CLOCK", sub)
        self.at(306, 34, "%02d:%02d" % (t.tm_hour, t.tm_min), col, F_TIME, 1, 1)
        self.at(306, 70, "%s, %d %s" % (WDAY[t.tm_wday], t.tm_mday, MON[t.tm_mon - 1]), sub, F_MED, 1, 1)
        w = wx()
        if w and not night:
            self.at(306, 96, "%.0f°  %s" % (w["t"], clip(w["cond"], 14)), SUB, None, 1, 1)
        if not night:
            done = (t.tm_hour * 60 + t.tm_min) / 1440
            self.cap(166, 128, "day %d%%" % (done * 100))
            self.meter(166, 142, 140, done, C_ACC)


class GNet(GView):
    CARDS = ((6, 18, 308, 84), (6, 108, 98, 56), (110, 108, 100, 56), (216, 108, 98, 56))

    def render(self, now):
        self.head(PING_HOST)
        n = net()
        self.cap(16, 24, "internet")
        self.chip(16, 38, n["state"].upper(), C_GOOD if n["up"] else C_BAD)
        pt = n["ping"].replace(" ms", "").replace("ms", "")
        self.at(16, 58, clip(pt, 6), TXT, F_MONEY)
        if pt[:1].isdigit():
            self.at(20 + px_width(F_MONEY, pt), 70, "ms", SUB, F_MED)
        sm = n["samples"]
        if sm:
            self.graph(140, 30, 166, 52, sm, C_ACC, 0, max([s for s in sm if s] or [50]) * 1.2, C_FROST)
        self.at(306, 86, "loss %d%%" % n["loss"], BAD if n["loss"] else MUTE, None, 1, 1)
        for x, k, v in ((14, "wi-fi", n["wifi"]), (118, "speed", n["speed"]), (224, "online for", n["on"])):
            self.cap(x, 114, k)
            self.at(x, 130, clip(v, 13), TXT, F_MED)
        self.at(14, 150, "router " + clip(n["router"], 8), MUTE)
        self.at(224, 150, "outage " + clip(n["out"], 8), MUTE)


class GTodo(GView):
    CARDS = ((6, 18, 308, 146),)

    def render(self, now):
        items = todos()
        opn = sum(1 for x in items if not x["done"])
        if not items:
            self.head()
            self.at(160, 64, "All clear", GOOD, F_NEWS, 1, 0.5)
            self.at(160, 100, "Add tasks at %s:%d/todo" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        per = 7
        pages = max(1, (len(items) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        self.head(("%d open" % opn) + (("  %d/%d" % (pg + 1, pages)) if pages > 1 else ""))
        for i, x in enumerate(items[pg * per:(pg + 1) * per]):
            y = 26 + i * 19
            if x["done"]:
                self.fill(16, y + 3, 10, 10, C_GOOD2)
            else:
                for (a, b, c, d) in ((16, y + 3, 10, 1), (16, y + 12, 10, 1), (16, y + 3, 1, 10), (25, y + 3, 1, 10)):
                    self.fill(a, b, c, d, C_BAD if x["late"] else C_FROST)
            self.at(34, y, _fit(F_MED, _screen_text(x["txt"]), 196 if x["due"] else 266), MUTE if x["done"] else TXT,
                    F_MED)
            if x["high"] and not x["done"]:
                self.fill(10, y + 4, 3, 9, C_WARN)
            if x["due"]:
                self.chip(304, y + 2, x["due"], C_BAD if x["late"] else (C_WARN if x["today"] else C_FROST), 1,
                          INK if (x["late"] or x["today"]) else TXT)


class GTrivia(GView):
    CARDS = ((6, 18, 308, 74),)

    def render(self, now):
        o = self.orig
        self.head()
        if not o.q:
            return
        q, opts, right = o.q
        el = now - o.t0
        if not o.revealed:
            self.meter(16, 84, 288, 1 - el / TRIVIA_SECONDS, C_ACC, 3)
        for font, n in ((F_MED, 3), (None, 5)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(q), 288, n)
            if fits:
                break
        for i, ln in enumerate(l for l in lines if l):
            self.at(16, 26 + i * (19 if font else 12), ln, TXT, font)
        for i, op in enumerate(opts[:4]):
            x, y = (6, 163)[i % 2], (98, 132)[i // 2]
            ok = o.revealed and i == right
            self.fill(x, y, 151, 30, C_GOOD if ok else (C_TRACK if o.revealed else C_FROST))
            self.at(x + 8, y + 8, "%s  %s" % ("ABCD"[i], clip(op, 20)), INK if ok else (MUTE if o.revealed else TXT))


class GPet(GView):
    CARDS = ((6, 18, 308, 146),)

    def __init__(self, orig):
        GView.__init__(self, "pet", PET_NAME.upper(), orig)
        p = displayio.Palette(len(PCOL))
        for i, c in enumerate(PCOL):
            p[i] = c
        p.make_transparent(0)
        g = displayio.Group(scale=2, x=14, y=36)
        g.append(displayio.TileGrid(orig.bmp, pixel_shader=p))
        self.back.append(g)

    def render(self, now):
        o = self.orig
        mood = o.mood(now)
        self.head("YOUR PORTFOLIO DOG")
        self.chip(146, 28, mood.upper(), C_GOOD if mood in ("happy", "ecstatic", "eat") else
                  (C_WARN if mood in ("hungry", "worried") else C_FROST), 0,
                  INK if mood not in ("sleep", "sad") else TXT)
        for i, ln in enumerate(wrap_font(F_MED, o.words(mood, now), 160, 4)):
            self.at(146, 50 + i * 19, ln, TXT, F_MED)
        hh = o.hours_hungry()
        full = max(0.0, 1 - min(hh, 24) / 24) if o.born else 0.0
        self.cap(146, 132, "belly")
        self.meter(146, 146, 158, full, C_GOOD if full > 0.3 else C_WARN, 5)
        self.at(16, 148, clip(o.info.text, 20), MUTE)


class GStat(GView):
    CARDS = ((6, 18, 308, 80), (6, 104, 308, 60))

    def render(self, now):
        o = self.orig
        self.head("STAT OF THE DAY")
        self.at(16, 24, clip(o.name.text, 28), TXT, F_TITLE)
        if o.big.text:
            b = clip(o.big.text, 8)
            f = bigfont(b)
            self.at(16, 50, b, self.acc, f)
            self.at(24 + px_width(f, b), 70, clip(o.unit.text, 24), SUB, F_MED)
        tiles = [(getattr(a, "text", ""), getattr(b, "text", b)) for a, b in zip(o.tile_lbls, o.tiles)] \
            if isinstance(o.tiles, list) else []
        for i, (k, v) in enumerate(tiles[:4]):
            x = 16 + i * 74
            self.cap(x, 110, clip(k, 11))
            self.at(x, 124, clip(getattr(v, "text", v), 9), TXT, F_MED)
        foot = o.foot.text or o.note.text
        self.at(16, 150, clip(foot, 48), MUTE)


class GAsk(GView):
    CARDS = ()

    def render(self, now):
        o = self.orig
        self.head(clip(o.when, 16))
        if not o.q:
            self.fill(40, 50, 240, 60, C_FROST)
            self.at(160, 62, "Ask me anything", TXT, F_MED, 1, 0.5)
            self.at(160, 86, "%s:%d/ask" % (V("MY_IP"), LOGIN_PORT), SUB, None, 1, 0.5)
            return
        ql = wrap(o.q, 38, 2)
        qh = 8 + 12 * len(ql)
        qw = max(len(x) for x in ql) * 6 + 16
        self.fill(312 - qw, 20, qw, qh, C_ACC)
        for i, ln in enumerate(ql):
            self.at(304, 24 + i * 12, ln, INK, None, 1, 1)
        a = o.a or "Thinking..."
        y0 = 26 + qh
        for font, n in ((F_MED, 6), (None, 10)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(a), 280, n)
            if fits:
                break
        lines = [l for l in lines if l]
        lh = 19 if font else 12
        h = min(164 - y0, 10 + lh * len(lines))
        self.fill(8, y0, 300, h, C_FROST)
        for i, ln in enumerate(lines):
            if y0 + 6 + i * lh + lh > 166:
                break
            self.at(16, y0 + 5 + i * lh, ln, TXT, font)


class GAdvisor(GView):
    CARDS = ((6, 18, 308, 60), (6, 84, 308, 80))

    def render(self, now):
        o = self.orig
        self.head(clip(o.page_lbl.text, 12))
        sym, v = o.sym.text, o.verdict.text.upper()
        if len(sym) <= 16:
            self.at(16, 26, sym, TXT, F_NEWS)
        else:
            for i, ln in enumerate(wrap(sym, 46, 2)):
                self.at(16, 26 + i * 13, ln, TXT)
        if v:
            good, bad = ("REC" in v or "BUY" in v), ("REJ" in v or "SELL" in v)
            self.chip(304, 26, clip(v, 14), C_GOOD if good else (C_BAD if bad else C_WARN), 1)
        self.at(16, 58, clip(o.prices.text, 34), SUB)
        self.at(304, 58, clip(o.upside.text, 14), GOOD, None, 1, 1)
        t = body(o)
        for font, n in ((F_MED, 3), (None, 5)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(t), 288, n)
            if fits:
                break
        for i, ln in enumerate(l for l in lines if l):
            self.at(16, 92 + i * (19 if font else 12), ln, TXT, font)
        self.at(16, 152, clip(o.meta.text, 48), MUTE)


def rebind(g):
    bind(globals(), g)


def build(g):
    bind(globals(), g)
    core = {"home": GHome("home", "DESK"), "weather": GWeather("weather", "WEATHER"),
            "portfolio": GPort("portfolio", "PORTFOLIO"), "markets": GMarkets("markets", "MARKETS"),
            "cricket": GCricket("cricket", "CRICKET"), "news": GNews("news", "NEWS"), "clock": GClock()}
    wrapped = {"stocks": lambda o: GStocks("stocks", "MY STOCKS", o),
               "heatmap": lambda o: GHeat("heatmap", "HOLDINGS", o),
               "net": lambda o: GNet("net", "INTERNET", o), "todo": lambda o: GTodo("todo", "TO-DO", o),
               "trivia": lambda o: GTrivia("trivia", "TRIVIA", o), "pet": GPet,
               "stat": lambda o: GStat("stat", "STAT", o), "ask": lambda o: GAsk("ask", "ASK AI", o),
               "advisor": lambda o: GAdvisor("advisor", "ADVISOR", o),
               "teji": lambda o: GAdvisor("teji", "TEJI MANDI", o)}
    install(core, wrapped)
