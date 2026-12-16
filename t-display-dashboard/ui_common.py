"""Shared engine for the redesigned looks (ui_terminal, ui_glass, ui_neon, ui_eink).

code.py imports only the module of the look in use and calls its build(globals()). The views
here draw the screens their own way; the original screens keep fetching and ticking in the
background and the views read the same data (DATA, the screen objects and code.py's globals).

A view's render(now) redraws it from scratch with at() (text) and the shared canvas (bars,
lines, graphs); the engine reuses labels between frames and only touches what changed.
"""
import time
import displayio
import vectorio
import bitmaptools
import terminalio

_LIVE = [{}]        # code.py's globals dict (live: use V() for values that code.py reassigns)


def bind(mod_globals, g):
    """Give a ui module (and this one) every name from code.py that it doesn't define itself.
    Copies references, so a name code.py later reassigns must be read with V()."""
    _LIVE[0] = g
    for target in (globals(), mod_globals):
        for k, v in g.items():
            if not k.startswith("__") and k not in target:
                target[k] = v


def V(name, default=None):
    """A code.py global that gets reassigned (news_items, room, net_state, night_now, ...)."""
    return _LIVE[0].get(name, default)


# ------------------------------------------------------------------ the shared canvas
# One 320 x 170 bitmap for bars, meters, lines and graphs, moved to whichever view is on screen.
# Colour 0 is transparent; each look fills the palette with its own colours (index constants).
CANVAS = displayio.Bitmap(320, 170, 16)
CPAL = displayio.Palette(16)
CPAL.make_transparent(0)
CANVAS_TG = displayio.TileGrid(CANVAS, pixel_shader=CPAL)
_CAN = {"owner": None, "ops": None}


def set_colours(cols):
    """Fill the canvas palette: cols[i] for index i + 1."""
    for i, c in enumerate(cols):
        CPAL[i + 1] = c


class View:
    """A screen of a redesigned look. Subclasses build static chrome into self.back and draw
    everything that changes in render(now)."""

    FPS = 2
    PLAIN = True

    def __init__(self, orig=None):
        self.grp = displayio.Group()
        self.back = displayio.Group()
        self.layer = displayio.Group()
        self.grp.append(self.back)
        self.grp.append(self.layer)
        self.orig = orig
        self.pools, self.used = {}, {}
        self.next_draw, self.t_enter = 0.0, 0.0
        self.ops = []
        self.hhmm = "--:--"

    # ---- text
    def at(self, x, y, s, colour, font=None, scale=1, align=0):
        """Text with its top at y; align 0 = left edge at x, 1 = right edge, 0.5 = centred."""
        if not s:
            return None
        font = font or terminalio.FONT
        key = (id(font), scale)
        pool = self.pools.setdefault(key, [])
        i = self.used.get(key, 0)
        self.used[key] = i + 1
        anchor = (align, 0)
        if i < len(pool):
            lab = pool[i]
            if lab.hidden:
                lab.hidden = False
            if lab.text != s:
                lab.text = s
        else:
            lab = _Label(font, text=s, color=colour, scale=scale, anchor_point=anchor)
            lab._c = colour
            pool.append(lab)
            self.layer.append(lab)
        if lab._c != colour:
            lab.color = colour
            lab._c = colour
        if lab.anchor_point != anchor:
            lab.anchor_point = anchor
        if lab.anchored_position != (x, y):
            lab.anchored_position = (x, y)
        return lab

    # ---- canvas drawing (recorded, applied only when something changed)
    def fill(self, x, y, w, h, ci):
        if w > 0 and h > 0:
            self.ops.append((0, int(x), int(y), int(w), int(h), ci))

    def line(self, x0, y0, x1, y1, ci):
        self.ops.append((1, int(x0), int(y0), int(x1), int(y1), ci))

    def graph(self, x, y, w, h, vals, ci, lo=None, hi=None, area=0):
        """A line graph of vals in the box; area = colour index to fill under the line (0 = none)."""
        pts = [v for v in vals if v is not None]
        if len(pts) < 2:
            return
        lo = min(pts) if lo is None else lo
        hi = max(pts) if hi is None else hi
        span = (hi - lo) or 1
        n, prev = len(vals), None
        for i, v in enumerate(vals):
            if v is None:
                prev = None
                continue
            px = x + int(i * (w - 1) / max(1, n - 1))
            py = y + h - 1 - int((min(hi, max(lo, v)) - lo) / span * (h - 1))
            if prev is not None:
                if area:
                    for xx in range(prev[0], px):
                        yy = prev[1] + (py - prev[1]) * (xx - prev[0]) // max(1, px - prev[0])
                        self.ops.append((0, xx, yy + 1, 1, y + h - yy - 1, area))
                self.ops.append((1, prev[0], prev[1], px, py, ci))
            prev = (px, py)

    def _apply(self):
        if self.ops == _CAN["ops"] and _CAN["owner"] is self:
            return
        CANVAS.fill(0)
        for op in self.ops:
            if op[0] == 0:
                _, x, y, w, h, ci = op
                x0, y0 = max(0, x), max(0, y)
                x1, y1 = min(320, x + w), min(170, y + h)
                if x1 > x0 and y1 > y0:
                    bitmaptools.fill_region(CANVAS, x0, y0, x1, y1, ci)
            else:
                _, x0, y0, x1, y1, ci = op
                bitmaptools.draw_line(CANVAS, max(0, min(319, x0)), max(0, min(169, y0)),
                                      max(0, min(319, x1)), max(0, min(169, y1)), ci)
        _CAN["ops"] = self.ops

    # ---- the screen protocol (delegated to the original screen when there is one)
    def enter(self, now):
        if self.orig is not None:
            self.orig.enter(now)
        self.t_enter = now
        self.next_draw = 0.0
        self._grab()

    def _grab(self):
        """Bring the shared canvas over (under the text) and set its colours for this look."""
        if _CAN["owner"] is self:
            return
        old = _CAN["owner"]
        if old is not None:
            try:
                old.grp.remove(CANVAS_TG)
            except ValueError:
                pass
        self.grp.insert(1, CANVAS_TG)
        _CAN["owner"], _CAN["ops"] = self, None
        self.palette()

    def palette(self):
        pass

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
        self.hhmm = hhmm

    def frame(self, now):
        if self.orig is not None:
            self.orig.frame(now)
        if now < self.next_draw:
            return
        self._grab()
        self.next_draw = now + 1.0 / self.FPS
        self.used, self.ops = {}, []
        try:
            self.render(now)
        except Exception as e:  # noqa: BLE001 - a bad value must not blank the screen
            print("render", type(self).__name__, repr(e))
            self.at(4, 158, ("render error: %r" % (e,))[:52], 0xFF5050)
        self._apply()
        for key, pool in self.pools.items():
            for lab in pool[self.used.get(key, 0):]:
                if not lab.hidden:
                    lab.hidden = True

    def refresh(self):
        pass

    clock = None

    def render(self, now):
        pass


# ------------------------------------------------------------------ static backgrounds
_BG = {}


def panel_bitmap(cards, radius=8, edge=True, grid=None):
    """A cached 320 x 170 bitmap: 0 background, 1 card fill, 2 card edge, 3 grid lines.
    cards: ((x, y, w, h), ...). Views share bitmaps with the same layout, each with its own palette."""
    key = (tuple(cards), radius, edge, grid)
    b = _BG.get(key)
    if b is not None:
        return b
    b = displayio.Bitmap(320, 170, 4)
    if grid:
        gy, step = grid
        for y in range(gy, 170, step):
            bitmaptools.fill_region(b, 0, y, 320, y + 1, 3)
        for x in range(0, 320, step):
            bitmaptools.fill_region(b, x, gy, x + 1, 170, 3)
    for cx, cy, cw, ch in cards:
        r = min(radius, cw // 2, ch // 2)
        for y in range(cy, cy + ch):
            dy = cy + r - y if y < cy + r else (y - (cy + ch - r - 1) if y >= cy + ch - r else 0)
            inset = r - int((r * r - dy * dy) ** 0.5) if dy > 0 else 0
            bitmaptools.fill_region(b, cx + inset, y, cx + cw - inset, y + 1, 1)
            if edge:
                b[cx + inset, y] = 2
                b[cx + cw - inset - 1, y] = 2
                if y in (cy, cy + ch - 1):
                    bitmaptools.fill_region(b, cx + inset, y, cx + cw - inset, y + 1, 2)
    _BG[key] = b
    return b


def gradient_tile(top, bottom, cards=(), card=0, edge=0, radius=8, grid=None, gridc=0):
    """A background TileGrid: a vertical gradient (16 bands, dithered) with cards on top."""
    n = 12
    key = ("grad", tuple(cards), radius, grid)
    b = _BG.get(key)
    if b is None:
        b = displayio.Bitmap(320, 170, n + 3)
        for y in range(170):
            v = y / 169 * (n - 1)
            lv = int(v)
            if v - lv > (0.125, 0.625, 0.375, 0.875)[y % 4] and lv < n - 1:
                lv += 1
            bitmaptools.fill_region(b, 0, y, 320, y + 1, lv)
        if grid:
            gy, step = grid
            for y in range(gy, 170, step):
                bitmaptools.fill_region(b, 0, y, 320, y + 1, n + 2)
        cb = panel_bitmap(cards, radius, True)
        for cx, cy, cw, ch in cards:
            for y in range(cy, cy + ch):
                for x in range(cx, cx + cw):
                    v = cb[x, y]
                    if v:
                        b[x, y] = n if v == 1 else n + 1
        _BG[key] = b
    p = displayio.Palette(n + 3)
    for i in range(n):
        p[i] = mix(top, bottom, i / (n - 1))
    p[n], p[n + 1], p[n + 2] = card, edge, gridc
    return displayio.TileGrid(b, pixel_shader=p)


def solid_tile(colour, cards=(), card=0, edge=0, radius=8, grid=None, gridc=0):
    b = panel_bitmap(cards, radius, True, grid)
    p = displayio.Palette(4)
    p[0], p[1], p[2], p[3] = colour, card, edge, gridc
    return displayio.TileGrid(b, pixel_shader=p)


# ------------------------------------------------------------------ data, the same for every look
WDAY = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def txt(s):
    """Text the fonts can draw: ASCII, the rupee and degree signs."""
    return "".join(c if 32 <= ord(c) < 127 or c in "₹°" else "?" for c in str(s))


def clip(s, n):
    s = txt(s)
    return s if len(s) <= n else s[:max(0, n - 1)] + "~"


def wrap(s, width, lines):
    words, out, cur = txt(s).split(), [], ""
    for w in words:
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
        out[-1] = clip(out[-1] + "~~", width)
    return out


def wrap_font(font, s, width, lines):
    """Word-wrap by pixel width for a proportional font."""
    rows, _fits = wrap_px(font, txt(s), width, lines)
    return [r for r in rows if r]


def bigfont(s, digits=None, fallback=None):
    """F_BIG has only digits, '.' and '-': use it when it can draw s, else the fallback (F_TIME)."""
    for ch in s:
        if ch not in "-.0123456789":
            return fallback or F_TIME
    return digits or F_BIG


def money(v, signed=False):
    return inr(v, signed)


def wx():
    w = DATA.get("wx")
    if not w:
        return None
    cur, hourly = w
    vals = [t for t in hourly if t is not None][-24:]
    return {"t": cur["temperature_2m"], "feels": cur["apparent_temperature"],
            "cond": WMO.get(cur["weather_code"], "?"), "code": cur["weather_code"],
            "hum": cur["relative_humidity_2m"], "wind": cur["wind_speed_10m"], "pres": cur["pressure_msl"],
            "day": cur.get("is_day", 1), "hours": vals, "lo": min(vals) if vals else None,
            "hi": max(vals) if vals else None}


def aqi():
    a = DATA.get("air")
    if not a or a.get("us_aqi") is None:
        return None
    v = a["us_aqi"]
    band, sev = (("Good", 0) if v <= 50 else ("Moderate", 1) if v <= 100 else ("Poor", 2) if v <= 150 else
                 ("Unhealthy", 3) if v <= 200 else ("Severe", 4))
    return {"v": v, "pm": a.get("pm2_5") or 0, "band": band, "sev": sev}


def room_now():
    r = V("room")
    return r if r and r.get("t") is not None else None


def port():
    p = DATA.get("port")
    if not p:
        return None
    day, pct, total, tpct, inv, cur, n, pos_day, pos_open = p
    return {"day": day, "pct": pct, "total": total, "tpct": tpct, "inv": inv, "cur": cur, "n": n,
            "pos": pos_day, "open": pos_open}


def login_hint():
    return "Log in to Kite at %s:%d" % (V("MY_IP"), LOGIN_PORT)


def movers(n):
    return sorted(heat_screen.rows or [], key=lambda r: -abs(r[2]))[:n]


def holdings():
    return sorted(heat_screen.rows or [], key=lambda r: -r[1])


def markets():
    m, out = DATA.get("mkt") or {}, []
    for i, ix in enumerate(INDICES):
        v = m.get(i)
        if isinstance(v, tuple):
            out.append({"name": ix["name"], "last": v[0], "chg": v[1], "pct": v[2], "open": v[3], "msg": ""})
        else:
            msg = "add FMP_API_KEY" if ix["mkt"] == "us" and not FMP_KEY else (v or "waiting...")
            out.append({"name": ix["name"], "last": None, "chg": 0, "pct": 0, "open": False, "msg": msg})
    return out


def cric():
    """None (no match followed) or {live, tag, format, teams: [(short, score, overs, batting)],
    lines: [(key, value)], status, title}."""
    if not V("cric_ids"):
        return None
    d = DATA.get("cb")
    if not d or not d.get("teams"):
        return {"live": False, "tag": lbl_clive.text, "format": "", "title": lbl_cname.text, "status": "",
                "lines": [], "teams": [(cric_team[i].text, cric_score[i].text, "", False) for i in range(2)]}
    live = (d.get("state") or "").lower() == "in progress" and not d.get("matchEnded")
    teams = []
    for tid, name, short in d["teams"][:2]:
        mine = [x for x in d["inns"] if x[1] == tid]
        teams.append((short, " & ".join(x[2] for x in mine) or "-", mine[-1][3] if mine else "",
                      live and tid is not None and tid == d.get("bat")))
    lines = [(k, d.get(f)) for k, f in (("Batting", "batters"), ("Bowling", "bowler"), ("Rates", "rates"),
                                         ("Recent", "recent"), ("Last wkt", "last")) if d.get(f)]
    return {"live": live, "tag": "RESULT" if d.get("matchEnded") else ("LIVE" if live else
                                                                     (d.get("state") or "")[:10]),
            "format": d.get("format") or "", "teams": teams, "lines": lines, "status": d.get("status") or "",
            "title": d.get("title") or ""}


def news():
    items = V("news_items") or []
    n = len(items)
    pg = V("news_page", 0) % n if n else 0
    return items, pg, V("news_at", ""), V("news_msg", "")


def todos():
    items = todo_screen.shown()
    out = []
    for _id, txt, done, high, dd in (t[:5] for t in items):
        d_txt, d_col = due_label(dd) if (dd and not done) else ("", 0)
        out.append({"txt": txt, "done": done, "high": high, "due": d_txt, "late": d_col == 0xFF5A5A,
                    "today": d_txt == "Today"})
    return out


def net():
    o = net_screen
    ok = [s for s in o.samples if s is not None]
    st = {"ok": "Online", "noinet": "Offline", "nowifi": "No Wi-Fi"}.get(V("net_state"), "?")
    return {"state": st, "up": st == "Online", "ping": o.ping.text, "samples": list(o.samples),
            "last": ok[-1] if ok else None,
            "loss": 100 * (len(o.samples) - len(ok)) // len(o.samples) if o.samples else 0,
            "wifi": o.t_wifi.text, "speed": o.t_speed.text, "router": o.t_router.text, "rup": o.t_rup.text,
            "on": o.t_on.text, "out": o.t_out.text}


def desk():
    """(minutes at the desk today, 36 half-hour cells from 06:00: 2 = there, 1 = away, 0 = unknown)."""
    h = tl_history(1)
    if not h:
        return None
    pres, known = h[-1][1], h[-1][2]
    cells = []
    for b in range(36):
        sl = range(72 + b * 6, 78 + b * 6)
        cells.append(2 if any(pres[s] for s in sl) else (1 if any(known[s] for s in sl) else 0))
    return sum(1 for s in range(288) if pres[s]) * 5, cells


def body(o):
    """The advisor / Teji screen's text (the original keeps it whole)."""
    return getattr(o, "body_text", "") or " ".join(lab.text for lab in o.lines if lab.text)


# ------------------------------------------------------------------ installing a look
VIEWS = {}              # views of the built-in screens (not in EXTRA): drawn from the main loop
_LAST = [None]

CORE = ("weather", "portfolio", "markets", "cricket", "news", "clock")


def install(core, wrapped):
    """core: {name: view} for the built-in screens and "home"; wrapped: {name: make(orig)} for the
    screens that are objects (their originals keep running and are delegated to)."""
    views = dict(core)
    for name, make in wrapped.items():
        o = EXTRA.get(name)
        if o is None:
            continue
        v = make(o)
        v._old_grp = o.grp              # keep the original's (now hidden) labels alive
        o.grp = v.grp                   # so its "am I on screen?" checks still work
        views[name] = v
        for k, s in enumerate(EXTRA_LIST):
            if s is o:
                EXTRA_LIST[k] = v
        EXTRA[name] = v
    for name, v in views.items():
        ALL_SCREENS[name] = v.grp
    for name in CORE:
        if name in views:
            VIEWS[name] = views[name]
    if "home" in views:
        EXTRA["home"] = views["home"]
        EXTRA_LIST.append(views["home"])


def frame(showing_, now):
    v = VIEWS.get(showing_)
    if v is not None:
        if showing_ != _LAST[0]:
            v.enter(now)
        v.frame(now)
    _LAST[0] = showing_


def second(hhmm):
    for v in VIEWS.values():
        v.second(hhmm)
