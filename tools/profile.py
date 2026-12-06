# Draws the org profile images from the site's own fonts, colours and copy.
# Text is converted to outlines, because GitHub won't load web fonts in an SVG.
# Usage: venv/bin/python gen.py <fonts dir> <site repo> <out dir>
import base64, math, random, subprocess, sys, tempfile
from pathlib import Path
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

FONTS, SITE, OUT = (Path(p) for p in sys.argv[1:4])
OUT.mkdir(parents=True, exist_ok=True)

INK, BONE, ACC = "#141112", "#f4f2e5", "rgb(0,142,174)"
DIM, HAIR = 0.62, 0.18
W = 1280
num = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")


class Face:
    def __init__(self, file):
        data = (FONTS / file).read_bytes()
        self.tt = TTFont(FONTS / file)
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(data))

    def shape(self, text, size, ls=0.0):
        """Glyphs with their x positions (px), and the line's width."""
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf)
        s = size / self.upem
        x, out = 0.0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((self.order[info.codepoint], x + pos.x_offset * s, pos.y_offset * s))
            x += pos.x_advance * s + ls * size
        return out, x - ls * size

    def width(self, text, size, ls=0.0):
        return self.shape(text, size, ls)[1]

    def d(self, text, size, x, y, ls=0.0, anchor="start"):
        glyphs, width = self.shape(text, size, ls)
        if anchor == "middle":
            x -= width / 2
        elif anchor == "end":
            x -= width
        s = size / self.upem
        pen = SVGPathPen(self.glyphs, ntos=num)
        for name, gx, gy in glyphs:
            self.glyphs[name].draw(TransformPen(pen, (s, 0, 0, -s, x + gx, y - gy)))
        return pen.getCommands()

    def bounds(self, text, size):
        glyphs, _ = self.shape(text, size)
        s = size / self.upem
        pen = BoundsPen(self.glyphs)
        for name, gx, gy in glyphs:
            self.glyphs[name].draw(TransformPen(pen, (s, 0, 0, -s, gx, -gy)))
        return pen.bounds  # xmin, ymin, xmax, ymax with y down

    def wrap(self, text, size, max_width):
        lines, line = [], ""
        for word in text.split(" "):
            trial = f"{line} {word}".strip()
            if line and self.width(trial, size) > max_width:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line]


WORDMARK = Face("Boldonse-Regular.ttf")
DISPLAY = Face("IBMPlexSansCondensed-SemiBold.ttf")
DISPLAY_REG = Face("IBMPlexSansCondensed-Regular.ttf")
MONO = Face("GeistMono-Regular.ttf")
MONO_MED = Face("GeistMono-Medium.ttf")
SANS = Face("Geist-Regular.ttf")


def text(face, s, size, x, y, fill=BONE, opacity=1, ls=0.0, anchor="start"):
    op = f' fill-opacity="{opacity}"' if opacity != 1 else ""
    return f'<path fill="{fill}"{op} d="{face.d(s, size, x, y, ls, anchor)}"/>'


def label(s, x, y, size=16, fill=BONE, opacity=1, anchor="start", face=MONO_MED):
    return text(face, s.upper(), size, x, y, fill, opacity, 0.14, anchor)


def rect(x, y, w, h, fill=BONE, opacity=1):
    op = f' fill-opacity="{opacity}"' if opacity != 1 else ""
    return f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" fill="{fill}"{op}/>'


def hairline(x, y, w, h=1):
    return rect(x, y, w, h, BONE, HAIR)


def cells(on, cols, rows, x, y, cell, fill, bleed=0.0):
    """A pixel grid as one path, with each row's runs merged."""
    d = []
    for r in range(rows):
        c = 0
        while c < cols:
            if on(c, r):
                start = c
                while c < cols and on(c, r):
                    c += 1
                d.append(f"M{num(x + start * cell)} {num(y + r * cell)}h{num((c - start) * cell)}v{num(cell + bleed)}h{num(-(c - start) * cell)}z")
            else:
                c += 1
    return f'<path fill="{fill}" shape-rendering="crispEdges" d="{"".join(d)}"/>'


def arrow(x, y, size=15, fill=BONE, opacity=1, down=False):
    """The → after "Learn more", drawn so it doesn't depend on a font having it."""
    w = size * 0.8
    h = size * 0.3
    op = f' stroke-opacity="{opacity}"' if opacity != 1 else ""
    cy = y - size * 0.34
    return (f'<path fill="none" stroke="{fill}"{op} stroke-width="{num(size * 0.09)}" '
            f'd="M{num(x)} {num(cy)}h{num(w)}M{num(x + w - h)} {num(cy - h)}l{num(h)} {num(h)}l{num(-h)} {num(h)}"/>')


def svg(name, height, body, alt):
    alt = alt.replace("&", "&amp;")
    (OUT / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 {W} {num(height)}" role="img" aria-label="{alt}">'
        f'<rect width="{W}" height="{num(height)}" fill="{INK}"/>{"".join(body)}</svg>\n')


BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
dither = lambda v, x, y: v > (BAYER[(y & 3) * 4 + (x & 3)] + 0.5) / 16
jsround = lambda v: math.floor(v + 0.5)

LOGO = ('<polygon points="164.315 363.632 228.52 363.632 228.52 0 164.315 0"/>'
        '<polygon points="107.306 363.632 149.725 363.632 149.725 0 107.306 0"/>'
        '<polygon points="66.803 363.632 92.717 363.632 92.717 0 66.803 0"/>'
        '<polygon points="39.256 363.632 52.213 363.632 52.213 0 39.256 0"/>'
        '<polygon points="18.189 363.632 24.668 363.632 24.668 0 18.189 0"/>'
        '<polygon points="0 363.632 3.6 363.632 3.6 0 0 0"/>'
        '<path d="M258.072,363.632 L243.108,363.632 L243.108,0 L251.32,0 C315.215,0 359.371,42.596 359.371,96.104 '
        'C359.371,131.427 343.267,158.439 315.734,171.427 C351.578,186.493 372.877,216.101 372.877,257.14 '
        'C372.877,316.36 327.683,363.632 258.072,363.632"/>')


def logo(x, y, height, fill=BONE):
    s = height / 363.632
    return f'<g fill="{fill}" transform="translate({num(x)} {num(y)}) scale({s:.4f})">{LOGO}</g>'


# --- Hero: header mark, label, the dithered wordmark, the spec row, the button.
def hero():
    body = [logo(W / 2 - 27, 40, 52)]
    body.append(label("Web & software consultancy · Est. 2017", W / 2, 206, 16, anchor="middle"))

    # Wordmark, sized to the same share of the page as on the site.
    target = 1090
    size = 100 * target / WORDMARK.width("BLUE NEBULA", 100)
    x0, top = (W - target) / 2, 234
    bx0, by0, bx1, by1 = WORDMARK.bounds("BLUE NEBULA", size)
    base = top - by0
    cell = size / 70
    cols, rows = math.ceil((bx1 - bx0) / cell) + 1, math.ceil((by1 - by0) / cell) + 1
    ref = 91  # the site's canvas is 1.3 x font size tall, in cells
    t, cx = 12.0, cols / ref / 2

    def bone(c, r):
        u, v = c / ref, (r + (ref - rows) / 2) / ref
        n = (math.sin(u * 1.3 + t * 0.21) + math.sin(v * 2.4 - t * 0.17)
             + math.sin((u - v) * 1.9 + t * 0.13) + math.sin(math.hypot(u - cx, v - 0.5) * 2.6 - t * 0.25))
        return 0.68 + n * 0.3 > (BAYER[(r & 3) * 4 + (c & 3)] + 0.5) / 16

    gx, gy = x0 + bx0, base + by0
    body.append(f'<clipPath id="w"><path d="{WORDMARK.d("BLUE NEBULA", size, x0, base)}"/></clipPath>')
    body.append(f'<g clip-path="url(#w)">{rect(gx - 2, gy - 2, bx1 - bx0 + 4, by1 - by0 + 4, BONE)}'
                f'{cells(lambda c, r: not bone(c, r), cols, rows, gx, gy, cell, ACC, bleed=0.5)}</g>')
    bottom = base + by1

    # Spec row.
    spec = [("Practice", "Design and development"), ("Offering", "High-fidelity web applications"),
            ("Clients", "Enterprises worldwide")]
    pad, y = 36, bottom + 36
    widths = [max(MONO_MED.width(k.upper(), 14, 0.14), MONO.width(v, 20)) + pad * 2 for k, v in spec]
    x = (W - sum(widths)) / 2
    body += [hairline(x, y, sum(widths)), hairline(x, y + 96, sum(widths))]
    for i, ((k, v), w) in enumerate(zip(spec, widths)):
        if i:
            body.append(hairline(x, y, 1, 96))
        body.append(label(k, x + pad, y + 36, 14, ACC))
        body.append(text(MONO, v, 20, x + pad, y + 68))
        x += w

    # Button with the barcode stripes, and the text link beside it.
    y += 96 + 48
    cta, more = "START A PROJECT", "WHAT WE DO"
    bw = 50 + 22 + DISPLAY_REG.width(cta, 20, 0.1) + 30
    mw = DISPLAY_REG.width(more, 20, 0.1) + 24
    x = (W - (bw + 36 + mw)) / 2
    for a, b in ((0, 2), (6, 9), (13, 18), (22, 30), (34, 46)):
        body.append(rect(x + a, y, b - a, 66, ACC))
    body.append(rect(x + 50, y, bw - 50, 66, ACC))
    body.append(text(DISPLAY_REG, cta, 20, x + 72, y + 40, ls=0.1))
    mx = x + bw + 36
    body.append(text(DISPLAY_REG, more, 20, mx, y + 40, BONE, DIM, 0.1))
    ax = mx + mw - 6
    body.append(f'<path fill="none" stroke="{BONE}" stroke-opacity="{DIM}" stroke-width="1.4" '
                f'd="M{num(ax)} {num(y + 25)}v15M{num(ax - 5)} {num(y + 35)}l5 5l5 -5"/>')
    body.append(hairline(mx, y + 51, mw))
    svg("hero.svg", y + 66 + 96, body,
        "Blue Nebula. Web and software consultancy, established 2017. Practice: design and development. "
        "Offering: high-fidelity web applications. Clients: enterprises worldwide. Start a project.")


# --- The accent block: statement, then one panel per service.
def statement(name, lines, alt, top=96, bottom=72, size=104, eyebrow=None, close=False, offset=0):
    body, y = [], top + offset
    if eyebrow:
        body.append(label(eyebrow, W / 2, y, 15, anchor="middle"))
        y += 22
    for line in lines:
        y += size * 0.95
        body.append(text(DISPLAY, line.upper(), size, W / 2, y - size * 0.2, ls=-0.01, anchor="middle"))
    height = y + bottom
    block = rect(41, offset, W - 82, height - offset - (40 if close else 0), ACC)
    svg(name, height, [block] + body, alt)


def glyph(name):
    N = 44
    on = [[False] * N for _ in range(N)]
    unit = lambda i: ((i + 0.5) / N) * 2 - 1

    def fill(x, y, w=1, h=1, value=True):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if 0 <= xx < N and 0 <= yy < N:
                    on[yy][xx] = value

    if name == "development":  # Conway's Game of Life, a few generations in
        rng = random.Random(4)
        alive = [[rng.random() < 0.3 for _ in range(N)] for _ in range(N)]
        for _ in range(30):
            nxt = [[False] * N for _ in range(N)]
            for y in range(N):
                for x in range(N):
                    n = sum(alive[(y + dy) % N][(x + dx) % N] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)
                    nxt[y][x] = n == 3 or (n == 2 and alive[y][x])
            alive = nxt
        on = alive
    elif name == "design":  # dithered sphere, lit from the upper right
        a = 1.0
        lx, lz = math.cos(a), math.sin(a)
        for y in range(N):
            for x in range(N):
                dx, dy = unit(x) / 0.88, unit(y) / 0.88
                r2 = dx * dx + dy * dy
                if r2 <= 1 and dither(0.07 + max(0, dx * lx - dy * 0.35 + math.sqrt(1 - r2) * lz) * 0.95, x, y):
                    fill(x, y)
    elif name == "ai":  # a small network with a signal passing through
        layers = [[(6 + l * 16, jsround(((i + 0.5) / count) * N)) for i in range(count)]
                  for l, count in enumerate((2, 3, 2))]
        path, step = [0, 1, 1], 1
        for l in range(2):
            for a in layers[l]:
                for b in layers[l + 1]:
                    active = step == l + 1 and a == layers[l][path[l]] and b == layers[l + 1][path[l + 1]]
                    for s in range(17):
                        if active or s % 3 == 0:
                            fill(jsround(a[0] + (b[0] - a[0]) * s / 16), jsround(a[1] + (b[1] - a[1]) * s / 16))
        for l, layer in enumerate(layers):
            for i, (nx, ny) in enumerate(layer):
                r = 3 if step == l and i == path[l] else 1
                fill(nx - r, ny - r, r * 2 + 1, r * 2 + 1)
    elif name == "security":  # radar sweep with blips
        sweep = 2.2
        behind = lambda angle: (sweep - angle + math.pi * 4) % (math.pi * 2)
        for y in range(N):
            for x in range(N):
                dx, dy = unit(x), unit(y)
                r = math.hypot(dx, dy)
                if r > 0.94:
                    continue
                ring = abs(r - 0.92) < 0.03 or abs(r - 0.5) < 0.025
                trail = max(0, 1 - behind(math.atan2(dy, dx)) / 2.6) ** 1.6
                if ring or dither(trail * 0.85, x, y):
                    fill(x, y)
        for bx, by in ((0.45, -0.3), (-0.5, 0.25), (0.15, 0.6)):
            if behind(math.atan2(by, bx)) < 2:
                px, py = jsround(((bx + 1) / 2) * N), jsround(((by + 1) / 2) * N)
                fill(px - 2, py - 2, 5, 5, False)
                fill(px - 1, py - 1, 3, 3)
    return on


def service(i, slug, title, copy, last):
    panel_h, gap = 352, 12
    height = panel_h + (gap + 41 + 40 if last else gap)
    body = [rect(41, 0, W - 82, height - (40 if last else 0), ACC), rect(82, 0, W - 164, panel_h, INK)]
    cell = 5
    g = glyph(slug)
    left = i % 2 == 1  # every other panel puts the glyph on the left
    gx = 82 + 56 if left else W - 82 - 56 - 44 * cell
    tx = 82 + 56 + 44 * cell + 84 if left else 82 + 52
    body.append(cells(lambda c, r: g[r][c], 44, 44, gx, (panel_h - 44 * cell) / 2, cell, ACC))
    n = f"0{i + 1}"
    body.append(label(n, tx, 74, 15))
    body.append(label("/ 04", tx + MONO_MED.width(n, 15, 0.14) + 16, 74, 15, opacity=0.5))
    body.append(text(DISPLAY, title.upper(), 76, tx, 156, ls=-0.01))
    y = 204
    for line in SANS.wrap(copy, 22, 640):
        body.append(text(SANS, line, 22, tx, y, BONE, DIM))
        y += 34
    y += 22
    more_w = MONO_MED.width("LEARN MORE", 15, 0.14)
    body.append(label("Learn more", tx, y, 15))
    body.append(arrow(tx + more_w + 16, y, 15))
    body.append(hairline(tx, y + 12, more_w + 16 + 14))
    svg(f"service-{slug}.svg", height, body, f"{n} of 04. {title}. {copy} Learn more.")


# --- Selected work.
def thumbnail(slug):
    src = SITE / "public/images/work" / slug / "desktop.webp"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "t.jpg"
        subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "70", "--resampleWidth", "520",
                        str(src), "--out", str(out)], check=True, capture_output=True)
        return base64.b64encode(out.read_bytes()).decode()


def work_head():
    svg("work-head.svg", 150, [label("Selected work", W / 2, 96, 15, anchor="middle"), hairline(90, 149, W - 180)],
        "Selected work")


def work(slug, title, summary):
    height, tw, th = 244, 238, 149
    ty = (height - th) / 2 - 2
    body = [
        f'<clipPath id="t"><rect x="90" y="{num(ty)}" width="{tw}" height="{th + 10}" rx="7"/></clipPath>',
        f'<g clip-path="url(#t)">{rect(90, ty, tw, 10, "#2a2627")}'
        f'<image x="90" y="{num(ty + 10)}" width="{tw}" height="{th}" preserveAspectRatio="xMidYMin slice" '
        f'xlink:href="data:image/jpeg;base64,{thumbnail(slug)}"/></g>',
        f'<rect x="90.5" y="{num(ty + 0.5)}" width="{tw - 1}" height="{th + 9}" rx="7" fill="none" '
        f'stroke="{BONE}" stroke-opacity="{HAIR}"/>',
    ]
    for k in range(3):
        body.append(f'<circle cx="{100 + k * 8}" cy="{num(ty + 5)}" r="2" fill="{BONE}" fill-opacity="0.3"/>')
    size = 56
    lines = DISPLAY.wrap(title.upper(), size, 320)
    y = height / 2 - len(lines) * size / 2 + size * 0.82
    for line in lines:
        body.append(text(DISPLAY, line, size, 380, y))
        y += size
    lines = SANS.wrap(summary, 19, 300)
    y = height / 2 - len(lines) * 28 / 2 + 20
    for line in lines:
        body.append(text(SANS, line, 19, 730, y, BONE, DIM))
        y += 28
    body.append(label("Case study", W - 90 - 30, height / 2 + 5, 14, anchor="end"))
    body.append(arrow(W - 90 - 14, height / 2 + 5, 14))
    body.append(hairline(90, height - 1, W - 180))
    svg(f"work-{slug}.svg", height, body, f"{title}. {summary} Case study.")


def footer():
    body = [logo(90, 30, 28),
            label("© Blue Nebula Interactive", 90 + 29 + 24, 50, 14, opacity=DIM),
            label("Vancouver, BC · Canada", W - 90, 50, 14, opacity=DIM, anchor="end")]
    svg("footer.svg", 100, body, "Blue Nebula Interactive. Vancouver, BC, Canada.")


SERVICES = [
    ("development", "Development", "We design and build web applications, content platforms and the APIs behind them, using the right tools for each job."),
    ("design", "Design & Creative", "Brand identity, interface design and design systems, from the first logo sketch to the component library your developers use."),
    ("ai", "AI & Automation", "We help you work out where AI is worth using in your business, then build the automation and connect it to your existing tools."),
    ("security", "Security & Defense", "We secure the things a small business runs on: your website, servers, email and the AI tools your team uses every day."),
]
WORK = [
    ("nyc-zoning-resolution", "NYC Zoning Resolution", "New York City's zoning law, brought online after six decades of typewriters, Corel and Microsoft Word, with its full amendment history intact."),
    ("sesame-street", "Sesame Street", "The original Drupal build of sesamestreet.org, in partnership with Appnovation Technologies, and the signed-in experience that shows parents what their child enjoys."),
    ("nyc-planning", "NYC Planning", "Information architecture, UX and design for the new website of New York City's planning agency, delivered as a prototype for the agency's team to build."),
    ("goldseek-silverseek", "GoldSeek & SilverSeek", "Two high-traffic precious metals news sites with live prices, charts and daily commentary, built on one shared design system."),
    ("esi-automotive", "ESI Automotive", "A site in English and Chinese for an automotive materials supplier, with car renders you can explore to see where each technology sits on the vehicle."),
]

hero()
statement("statement.svg", ["Technology, built", "the way it should be"], "Technology, built the way it should be")
for i, (slug, title, copy) in enumerate(SERVICES):
    service(i, slug, title, copy, i == len(SERVICES) - 1)
work_head()
for item in WORK:
    work(*item)
statement("contact.svg", ["Let's build something"], "Contact. Let's build something.", top=120, bottom=140,
          eyebrow="Contact", close=True, offset=72)
footer()

# The README: one linked image per block, stacked with no gaps.
SITE_URL = "https://www.bluenebulainteractive.com"
import re
alt = lambda f: re.search(r'aria-label="([^"]*)"', (OUT / f).read_text()).group(1)
rows = [("hero.svg", SITE_URL), ("statement.svg", f"{SITE_URL}/#services")]
rows += [(f"service-{s}.svg", f"{SITE_URL}/services/{s}") for s, *_ in SERVICES]
rows += [("work-head.svg", f"{SITE_URL}/#work")]
rows += [(f"work-{s}.svg", f"{SITE_URL}/work/{s}") for s, *_ in WORK]
rows += [("contact.svg", f"{SITE_URL}/#contact"), ("footer.svg", SITE_URL)]
html = "".join(f'<a href="{url}"><img src="./{f}" alt="{alt(f)}" width="100%" align="top"></a>' for f, url in rows)
(OUT / "README.md").write_text(f"<p>{html}</p>\n")
print({f.name: f.stat().st_size // 1024 for f in sorted(OUT.iterdir())})
