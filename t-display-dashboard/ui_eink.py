"""Minimal e-ink: the dashboard as calm typography (THEME = "eink").

Black, soft white and greys, one teal accent (and a muted rose for losses), big type with plenty
of space, hairline rules instead of boxes, a sentence where a widget would be. Loaded by code.py
only when this is the look in use; see ui_common.py.
"""
import time
import displayio
import terminalio
from ui_common import *  # noqa: F401,F403

INK, GREY, DIM, ACC, ROSE = 0xEDEDED, 0x8E8E8E, 0x4C4C4C, 0x7FDCC8, 0xE58A8A
# canvas: 1 hairline, 2 accent, 3 rose, 4 grey, 5 ink
C_RULE, C_ACC, C_ROSE, C_GREY, C_INK = range(1, 6)
M = 14                  # the margin


def sgn(v):
    return ACC if v > 0 else (ROSE if v < 0 else GREY)


def word(v):
    return "up" if v > 0 else ("down" if v < 0 else "flat")


class EView(View):
    """Black page, a quiet caption, the clock in grey."""

    def __init__(self, caption, orig=None):
        View.__init__(self, orig)
        self.caption = caption

    def palette(self):
        set_colours((0x2C2C2C, ACC, ROSE, GREY, INK))

    def head(self, right=""):
        self.at(M, 8, self.caption.lower(), GREY)
        self.at(320 - M, 8, ("%s   %s" % (right, self.hhmm)) if right else self.hhmm, DIM, None, 1, 1)

    def rule(self, y, x0=M, x1=320 - M):
        self.fill(x0, y, x1 - x0, 1, C_RULE)

    def small(self, x, y, s, colour=GREY, align=0):
        self.at(x, y, s, colour, None, 1, align)


# ------------------------------------------------------------------ screens
class EHome(EView):
    def render(self, now):
        t = time.localtime()
        greet = "Good morning." if t.tm_hour < 12 else ("Good afternoon." if t.tm_hour < 17 else "Good evening.")
        self.at(M, 10, greet, INK, F_NEWS)
        self.small(M, 44, "%s, %d %s   %s" % (WDAY[t.tm_wday], t.tm_mday, MON[t.tm_mon - 1], self.hhmm))
        lines = []
        w, a, p = wx(), aqi(), port()
        if w:
            lines.append(("%.0f° and %s" % (w["t"], w["cond"].lower()), INK,
                          ("air %d" % a["v"]) if a else "", ROSE if a and a["sev"] >= 3 else GREY))
        if p:
            lines.append(("%s today" % money(p["day"], True), sgn(p["day"]), "%+.2f%%" % p["pct"], sgn(p["pct"])))
        else:
            lines.append(("Kite isn't connected", GREY, "", GREY))
        m = [x for x in markets() if x["last"] is not None]
        if m:
            k = m[1] if len(m) > 1 else m[0]
            lines.append(("%s is %s" % (k["name"].replace(" 50", ""), word(k["pct"])), INK,
                          "%+.2f%%" % k["pct"], sgn(k["pct"])))
        c = cric()
        if c:
            tm = c["teams"]
            lines.append(("%s %s, %s %s" % (tm[0][0], tm[0][1], tm[1][0], tm[1][1]), INK,
                          "live" if c["live"] else "", ACC))
        else:
            td = [x for x in todos() if not x["done"]]
            if td:
                lines.append((clip(td[0]["txt"], 26), INK, "%d to do" % len(td), ROSE if td[0]["late"] else GREY))
        for i, (s, c1, r, c2) in enumerate(lines[:4]):
            y = 66 + i * 25
            self.rule(y - 5)
            self.at(M, y, _fit(F_MED, s, 230), c1, F_MED)
            if r:
                self.small(320 - M, y + 3, r, c2, 1)


class EWeather(EView):
    def render(self, now):
        self.head(TOWN)
        w, a, r = wx(), aqi(), room_now()
        if not w:
            self.at(M, 60, "Waiting for the forecast.", GREY, F_MED)
            return
        s = "%.0f" % w["t"]
        self.at(M, 28, s, INK, F_BIG)
        self.at(M + 2 + px_width(F_BIG, s), 26, "°", INK, F_NEWS)
        self.at(130, 30, w["cond"], INK, F_NEWS2)
        self.small(130, 58, "feels %.0f°   high %.0f°  low %.0f°" % (
            w["feels"], w["hi"] if w["hi"] is not None else w["t"], w["lo"] if w["lo"] is not None else w["t"]))
        if w["hours"]:
            self.graph(130, 74, 176, 18, w["hours"], C_GREY, w["lo"], w["hi"])
        self.rule(104)
        cols = []
        if a:
            cols.append(("air", "%d" % a["v"], a["band"].lower(), ROSE if a["sev"] >= 3 else INK))
        cols.append(("humidity", "%d%%" % w["hum"], "wind %.1f m/s" % w["wind"], INK))
        if r:
            cols.append(("room", "%.1f°" % r["t"], ("%d%%" % r["h"]) if r.get("h") is not None else "", INK))
        else:
            cols.append(("pressure", "%d" % w["pres"], "hPa", INK))
        for i, (k, v, sub, c) in enumerate(cols):
            x = M + i * 102
            self.small(x, 114, k)
            self.at(x, 128, v, c, F_TITLE)
            self.small(x, 152, sub, DIM)


class EPort(EView):
    def render(self, now):
        self.head()
        p = port()
        self.small(M, 28, "today")
        if not p:
            self.at(M, 44, "Kite isn't connected.", INK, F_MED)
            self.small(M, 70, login_hint())
            return
        self.at(M, 44, money(p["day"], True), sgn(p["day"]), F_MONEY)
        self.at(320 - M, 50, "%+.2f%%" % p["pct"], sgn(p["pct"]), F_TITLE, 1, 1)
        self.small(M, 80, "total %s  (%+.1f%%)   %d stocks" % (money(p["total"], True), p["tpct"], p["n"]))
        self.rule(98)
        rows = movers(4)
        for i, (sym, val, mv) in enumerate(rows):
            x, y = (M, 166)[i % 2], 108 + (i // 2) * 26
            self.at(x, y, _fit(F_MED, sym, 94), INK, F_MED)
            self.at(x + 140, y + 3, "%+.1f%%" % mv, sgn(mv), None, 1, 1)


class EStocks(EView):
    def render(self, now):
        o = self.orig
        rows = o.shown
        if not rows:
            self.head()
            self.at(M, 50, "No stocks picked." if o.data else "Kite isn't connected.", INK, F_MED)
            self.small(M, 78, "Choose them at %s:%d/stocks" % (V("MY_IP"), LOGIN_PORT))
            return
        per = 6
        pages = max(1, (len(rows) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        self.head(("%d / %d" % (pg + 1, pages)) if pages > 1 else "")
        for i, r in enumerate(rows[pg * per:(pg + 1) * per]):
            _k, sym, prod, qty, avg, ltp, close, pnl, pnl_pct, _d = r
            chg = (ltp - close) / close * 100 if close else 0.0
            y = 26 + i * 23
            if i:
                self.rule(y - 3)
            self.at(M, y, clip(fo_short(sym) if len(sym) > 12 else sym, 12), INK, F_MED)
            self.small(196, y + 3, "%.2f" % ltp, GREY, 1)
            self.small(244, y + 3, "%+.1f%%" % chg, sgn(chg), 1)
            self.small(320 - M, y + 3, money(pnl, True), sgn(pnl), 1)


class EHeat(EView):
    def render(self, now):
        self.head()
        rows = holdings()
        if not rows:
            self.at(M, 50, "Kite isn't connected.", INK, F_MED)
            return
        top = rows[0][1] or 1
        for i, (sym, val, mv) in enumerate(rows[:10]):
            y = 26 + i * 14
            self.small(M, y, clip(sym, 12), INK)
            self.fill(100, y + 5, max(1, int(150 * val / top)), 2, C_ACC if mv > 0 else (C_ROSE if mv < 0 else C_GREY))
            self.small(320 - M, y, "%+.1f%%" % mv, sgn(mv), 1)


class EMarkets(EView):
    def render(self, now):
        self.head("india %s" % ("open" if market_open() else "closed"))
        for i, m in enumerate(markets()[:4]):
            y = 26 + i * 36
            if i:
                self.rule(y - 6)
            self.small(M, y, m["name"].lower())
            if m["last"] is None:
                self.small(M, y + 14, m["msg"], DIM)
                continue
            self.at(M, y + 12, group_num(m["last"]), INK, F_MED)
            self.at(320 - M, y + 6, "%+.2f%%" % m["pct"], sgn(m["pct"]), F_TITLE, 1, 1)


class ECricket(EView):
    def render(self, now):
        c = cric()
        self.head(("live" if c and c["live"] else (c["tag"].lower() if c else "")))
        if not c:
            self.at(M, 50, "No match followed.", INK, F_MED)
            self.small(M, 78, "Pick matches at %s:%d/cricket" % (V("MY_IP"), LOGIN_PORT))
            return
        for i, (short, score, ov, bat) in enumerate(c["teams"]):
            y = 26 + i * 32
            self.at(M, y, clip(short, 6), INK if bat or not c["live"] else GREY, F_NEWS)
            self.at(230, y, clip(score, 12), INK if bat or not c["live"] else GREY, F_NEWS, 1, 1)
            if ov:
                self.small(320 - M, y + 10, "%s ov" % ov, DIM, 1)
            if bat:
                self.fill(4, y + 6, 3, 16, C_ACC)
        self.rule(92)
        y = 100
        if c["status"]:
            for ln in wrap_font(F_MED, c["status"], 292, 2):
                self.at(M, y, ln, ACC, F_MED)
                y += 20
        for k, v in c["lines"][:2]:
            if y > 150:
                break
            self.small(M, y, clip("%s  %s" % (k.lower(), v), 48))
            y += 13


class ENews(EView):
    def render(self, now):
        items, pg, at_, msg = news()
        if not items:
            self.head()
            self.small(M, 60, clip(msg, 46))
            return
        head, src = items[pg]
        self.head("%d of %d" % (pg + 1, len(items)))
        for font, n in ((F_NEWS, 4), (F_NEWS2, 5), (F_MED, 6)):
            lines, fits = wrap_px(font, _screen_text(head), 292, n)
            if fits:
                break
        lh = {F_NEWS: 28, F_NEWS2: 24}.get(font, 20)
        y = 28
        for ln in (l for l in lines if l):
            self.at(M, y, ln, INK, font)
            y += lh
        self.rule(y + 8, M, M + 30)
        self.small(M, y + 14, "%s, %s" % (src, at_))


class EClock(EView):
    FPS = 1

    def render(self, now):
        t = time.localtime()
        night = V("night_now")
        col = DIM if night else INK
        s = "%d:%02d" % (t.tm_hour, t.tm_min)
        self.at(160, 30, s, col, F_TIME, 2, 0.5)
        self.at(160, 108, "%s, %d %s" % (("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
                                         "Sunday")[t.tm_wday], t.tm_mday, MON[t.tm_mon - 1]),
                DIM if night else GREY, F_MED, 1, 0.5)
        w = wx()
        if w and not night:
            self.small(160, 136, "%.0f°, %s" % (w["t"], w["cond"].lower()), DIM, 0.5)
        done = (t.tm_hour * 60 + t.tm_min) / 1440
        self.fill(110, 156, 100, 1, C_RULE)
        self.fill(110, 156, int(100 * done), 1, C_GREY if night else C_ACC)


class ENet(EView):
    def render(self, now):
        self.head(PING_HOST)
        n = net()
        self.at(M, 26, n["state"] + ".", INK if n["up"] else ROSE, F_NEWS)
        pt = n["ping"].replace(" ms", "").replace("ms", "")
        self.at(320 - M, 26, pt + (" ms" if pt[:1].isdigit() else ""), INK, F_NEWS2, 1, 1)
        sm = n["samples"]
        if sm:
            self.graph(M, 62, 292, 26, sm, C_GREY, 0, max([s for s in sm if s] or [50]) * 1.2)
        self.rule(98)
        rows = (("wi-fi", n["wifi"]), ("speed", n["speed"]), ("online for", n["on"]), ("last outage", n["out"]),
                ("router", n["router"]), ("loss", "%d%%" % n["loss"]))
        for i, (k, v) in enumerate(rows):
            x, y = (M, 166)[i % 2], 106 + (i // 2) * 18
            self.small(x, y, k)
            self.small(x + 140, y, clip(v, 12), INK, 1)


class ETodo(EView):
    def render(self, now):
        items = todos()
        opn = sum(1 for x in items if not x["done"])
        if not items:
            self.head()
            self.at(M, 40, "Nothing to do.", INK, F_NEWS)
            self.small(M, 76, "Add tasks at %s:%d/todo" % (V("MY_IP"), LOGIN_PORT))
            return
        per = 6
        pages = max(1, (len(items) + per - 1) // per)
        pg = int((now - self.t_enter) / 8) % pages
        self.head("%d open" % opn + (("   %d / %d" % (pg + 1, pages)) if pages > 1 else ""))
        for i, x in enumerate(items[pg * per:(pg + 1) * per]):
            y = 26 + i * 23
            t_ = _fit(F_MED, _screen_text(x["txt"]), 200 if x["due"] else 270)
            self.at(M + 16, y, t_, DIM if x["done"] else (ROSE if x["late"] else INK), F_MED)
            if x["done"]:
                self.fill(M + 16, y + 9, px_width(F_MED, t_), 1, C_GREY)
                self.fill(M, y + 5, 7, 7, C_GREY)
            else:
                for (a, b, c, d) in ((M, y + 4, 8, 1), (M, y + 11, 8, 1), (M, y + 4, 1, 8), (M + 7, y + 4, 1, 8)):
                    self.fill(a, b, c, d, C_ACC if x["high"] else C_GREY)
            if x["due"]:
                self.small(320 - M, y + 3, x["due"].lower(), ROSE if x["late"] else (ACC if x["today"] else GREY), 1)


class ETrivia(EView):
    def render(self, now):
        o = self.orig
        self.head()
        if not o.q:
            return
        q, opts, right = o.q
        if not o.revealed:
            el = now - o.t0
            self.fill(M, 21, int(292 * max(0.0, 1 - el / TRIVIA_SECONDS)), 1, C_ACC)
        for font, n in ((F_MED, 3), (None, 5)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(q), 292, n)
            if fits:
                break
        y = 26
        for ln in (l for l in lines if l):
            self.at(M, y, ln, INK, font)
            y += 20 if font else 12
        y = max(y + 8, 96)
        for i, op in enumerate(opts[:4]):
            ok = o.revealed and i == right
            self.small(M, y + i * 16, "%s   %s" % ("abcd"[i], clip(op, 44)), ACC if ok else (DIM if o.revealed
                                                                                          else GREY))


class EPet(EView):
    def __init__(self, orig):
        EView.__init__(self, PET_NAME, orig)
        p = displayio.Palette(len(PCOL))
        for i, c in enumerate(PCOL):
            L = luma(c) / 255 if c else 0
            g = int(30 + 210 * L)
            p[i] = (g << 16) | (g << 8) | g
        p.make_transparent(0)
        g = displayio.Group(scale=2, x=M, y=36)
        g.append(displayio.TileGrid(orig.bmp, pixel_shader=p))
        self.back.append(g)

    def render(self, now):
        o = self.orig
        mood = o.mood(now)
        self.head(mood)
        for i, ln in enumerate(wrap_font(F_MED, o.words(mood, now), 166, 5)):
            self.at(142, 34 + i * 20, ln, INK, F_MED)
        hh = o.hours_hungry()
        full = max(0.0, 1 - min(hh, 24) / 24) if o.born else 0.0
        self.small(142, 140, "belly")
        self.fill(182, 145, 124, 1, C_RULE)
        self.fill(182, 145, int(124 * full), 1, C_ACC if full > 0.3 else C_ROSE)
        self.small(M, 152, clip(o.info.text.lower(), 20), DIM)


class EStat(EView):
    def render(self, now):
        o = self.orig
        self.head("stat of the day")
        self.at(M, 24, clip(o.name.text, 30), INK, F_TITLE)
        if o.big.text:
            b = clip(o.big.text, 8)
            f = bigfont(b)
            self.at(M, 50, b, ACC, f)
            self.at(M + 8 + px_width(f, b), 68, clip(o.unit.text, 26), GREY, F_MED)
        self.rule(98)
        tiles = [(getattr(a, "text", ""), getattr(b, "text", b)) for a, b in zip(o.tile_lbls, o.tiles)] \
            if isinstance(o.tiles, list) else []
        for i, (k, v) in enumerate(tiles[:4]):
            x = M + i * 74
            self.small(x, 106, clip(k, 11).lower())
            self.at(x, 120, clip(getattr(v, "text", v), 9), INK, F_MED)
        self.small(M, 152, clip(o.foot.text or o.note.text, 48), DIM)


class EAsk(EView):
    def render(self, now):
        o = self.orig
        self.head(clip(o.when, 16))
        if not o.q:
            self.at(M, 40, "Ask me anything.", INK, F_NEWS)
            self.small(M, 76, "%s:%d/ask" % (V("MY_IP"), LOGIN_PORT))
            return
        y = 26
        for ln in wrap(o.q, 48, 2):
            self.small(M, y, ln)
            y += 12
        self.rule(y + 2, M, M + 30)
        y += 10
        a = o.a or "Thinking..."
        for font, n in ((F_MED, 6), (None, 10)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(a), 292, n)
            if fits:
                break
        for ln in (l for l in lines if l):
            if y > 152:
                break
            self.at(M, y, ln, INK, font)
            y += 20 if font else 12


class EAdvisor(EView):
    def render(self, now):
        o = self.orig
        self.head(clip(o.page_lbl.text, 12))
        sym, v = o.sym.text, o.verdict.text
        if len(sym) <= 18:
            self.at(M, 24, sym, INK, F_NEWS)
        else:
            for i, ln in enumerate(wrap(sym, 48, 2)):
                self.small(M, 26 + i * 13, ln, INK)
        if v:
            vu = v.upper()
            good, bad = ("REC" in vu or "BUY" in vu), ("REJ" in vu or "SELL" in vu)
            self.at(320 - M, 30, v.lower(), ACC if good else (ROSE if bad else GREY), F_MED, 1, 1)
        self.small(M, 56, clip("%s   %s" % (o.prices.text, o.upside.text), 48))
        self.rule(72)
        t = body(o)
        for font, n in ((F_MED, 3), (None, 6)):
            lines, fits = wrap_px(font or terminalio.FONT, _screen_text(t), 292, n)
            if fits:
                break
        for i, ln in enumerate(l for l in lines if l):
            self.at(M, 80 + i * (20 if font else 12), ln, INK, font)
        self.small(M, 152, clip(o.meta.text, 48), DIM)


def rebind(g):
    bind(globals(), g)


def build(g):
    bind(globals(), g)
    core = {"home": EHome("desk"), "weather": EWeather("weather"), "portfolio": EPort("portfolio"),
            "markets": EMarkets("markets"), "cricket": ECricket("cricket"), "news": ENews("news"),
            "clock": EClock("clock")}
    wrapped = {"stocks": lambda o: EStocks("my stocks", o), "heatmap": lambda o: EHeat("holdings", o),
               "net": lambda o: ENet("internet", o), "todo": lambda o: ETodo("to-do", o),
               "trivia": lambda o: ETrivia("trivia", o), "pet": EPet, "stat": lambda o: EStat("cricket", o),
               "ask": lambda o: EAsk("ask", o), "advisor": lambda o: EAdvisor("advisor", o),
               "teji": lambda o: EAdvisor("teji mandi", o)}
    install(core, wrapped)
