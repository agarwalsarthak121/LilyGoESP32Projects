"""Make the blocky pixel versions of the dashboard fonts used by THEME="terminal".

Every glyph of fonts/<name>.pcf is redrawn on a grid of k x k blocks (a block is on when enough of it
was ink), keeping each glyph's advance width so screen layouts don't move. Writes BDF, then converts
to PCF with bdftopcf (apt install xfonts-utils).

    python3 tools/fonts/make_pixel_fonts.py      -> t-display-dashboard/fonts/px/*.pcf
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.join(HERE, "..", "..", "t-display-dashboard")
sys.path.insert(0, os.path.join(BOARD, "lib"))
from adafruit_bitmap_font import bitmap_font  # noqa: E402

# only the big number fonts: at 18-24 px a 2 x 2 grid leaves too few pixels for readable lowercase,
# so the terminal look keeps the normal title / med / news fonts (they're already crisp bitmaps).
BLOCK = {"big": (3, 0.34), "time": (3, 0.34), "money": (2, 0.5)}     # name: (block size, share of ink)


def glyphs(font):
    codes = list(range(32, 0x250)) + list(range(0x2000, 0x2200))
    font.load_glyphs(codes)                          # one pass over the file
    for code in codes:
        g = font._glyphs.get(code)
        if g is not None and g.bitmap is not None:
            yield code, g


def pixelate(g, k, thresh):
    on = set()
    for j in range(g.height):
        for i in range(g.width):
            if g.bitmap[i, j]:
                on.add((g.dx + i, g.dy + g.height - 1 - j))       # x right, y up from the baseline
    blocks = {}
    for x, y in on:
        b = (x // k, y // k)
        blocks[b] = blocks.get(b, 0) + 1
    keep = [b for b, n in blocks.items() if n >= thresh * k * k]
    if not keep:
        return 0, 0, 0, 0, []
    x0 = min(b[0] for b in keep) * k
    x1 = (max(b[0] for b in keep) + 1) * k
    y0 = min(b[1] for b in keep) * k
    y1 = (max(b[1] for b in keep) + 1) * k
    ks = set(keep)
    rows = []
    for y in range(y1 - 1, y0 - 1, -1):
        bits = "".join("1" if ((x // k, y // k) in ks) else "0" for x in range(x0, x1))
        bits += "0" * (-len(bits) % 8)
        rows.append("%0*X" % (len(bits) // 4, int(bits, 2)))
    return x1 - x0, y1 - y0, x0, y0, rows


def main():
    out_dir = os.path.join(BOARD, "fonts", "px")
    os.makedirs(out_dir, exist_ok=True)
    for name, (k, thresh) in BLOCK.items():
        f = bitmap_font.load_font(os.path.join(BOARD, "fonts", name + ".pcf"))
        bw, bh, bx, by = f.get_bounding_box()
        chars = []
        for code, g in glyphs(f):
            w, h, x0, y0, rows = pixelate(g, k, thresh)
            if not rows:
                w, h, x0, y0, rows = 1, 1, 0, 0, ["00"]
            chars.append("STARTCHAR U+%04X\nENCODING %d\nSWIDTH %d 0\nDWIDTH %d 0\nBBX %d %d %d %d\nBITMAP\n%s\nENDCHAR"
                         % (code, code, g.shift_x * 72, g.shift_x, w, h, x0, y0, "\n".join(rows)))
        asc, desc = getattr(f, "ascent", bh + by), getattr(f, "descent", -by)
        bdf = ("STARTFONT 2.1\nFONT -px-%s-medium-r-normal--%d-%d-75-75-c-0-iso10646-1\nSIZE %d 75 75\n"
               "FONTBOUNDINGBOX %d %d %d %d\nSTARTPROPERTIES 2\nFONT_ASCENT %d\nFONT_DESCENT %d\nENDPROPERTIES\n"
               "CHARS %d\n%s\nENDFONT\n" % (name, bh, bh * 10, bh, bw + k, bh + k, bx - k, by - k, asc, desc,
                                             len(chars), "\n".join(chars)))
        bdf_path = os.path.join("/tmp", "px_" + name + ".bdf")
        with open(bdf_path, "w") as fh:
            fh.write(bdf)
        subprocess.check_call(["bdftopcf", "-t", "-o", os.path.join(out_dir, name + ".pcf"), bdf_path])
        print(name, "x%d" % k, len(chars), "glyphs")


main()
