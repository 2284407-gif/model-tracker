"""Render a dark alert card (PNG) like the tracker cards people post on X.

Same layout as before (company tag, headline, Discovered pills, item list,
round company mark on the right, avatar footer). Styling: a dark backdrop lit
by the company colour, a glass card with a glowing edge bar, Inter and
JetBrains Mono. Exported 3200 px wide and at least 16:9; the layout grid shrinks (text grows)
until short alerts fill the card.
"""
import re
import io
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "fonts")
LOGOS = os.path.join(ROOT, "assets", "logos")

BG = (9, 10, 13)
CARD = (20, 22, 28)
TEXT = (244, 245, 247)
MUTED = (150, 156, 167)
W = 1000            # widest layout grid (a smaller grid = bigger text)
OUT_W = 3200        # exported width in pixels
SCALE = OUT_W / W


def _font(name, size, sc=SCALE):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), int(round(size * sc)))


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _bright(c):
    """The company colour lifted so it reads on near-black."""
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return _mix(c, (255, 255, 255), 0.5 if lum < 110 else 0.25)


def _wrap(draw, text, font, width):
    words, lines, line = text.split(), [], ""
    for w in words:
        t = (line + " " + w).strip()
        if draw.textlength(t, font=font) <= width or not line:
            line = t
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def _fit(draw, text, font, width):
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def _logo(company):
    """White company mark (from Simple Icons) if there is one, else None."""
    path = os.path.join(LOGOS, re.sub(r"[^a-z0-9]", "", company.lower()) + ".png")
    if not os.path.exists(path):
        return None
    return Image.open(path).convert("RGBA")


def _avatar(size):
    """Round avatar shown before the brand name in the footer."""
    path = os.path.join(os.path.dirname(LOGOS), "avatar.png")
    if not os.path.exists(path):
        return None
    im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    im.putalpha(mask.resize((size, size), Image.LANCZOS))
    return im


def _glow(size, centre, radius, color, alpha):
    """Soft radial light. Drawn small and blurred, then scaled up."""
    k = 8
    w, h = max(1, size[0] // k), max(1, size[1] // k)
    layer = Image.new("RGBA", (w, h), color + (0,))
    cx, cy, r = centre[0] / k, centre[1] / k, radius / k
    ImageDraw.Draw(layer).ellipse((cx - r, cy - r, cx + r, cy + r), fill=color + (int(255 * alpha),))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.6))
    return layer.resize(size, Image.BILINEAR)


def _grain(size, amount):
    w, h = size[0] // 2, size[1] // 2
    small = Image.frombytes("L", (w, h), random.Random(7).randbytes(w * h))
    noise = small.resize(size, Image.NEAREST).convert("RGBA")
    noise.putalpha(int(255 * amount))
    return noise


def _vgrad(size, top, bottom):
    """Vertical gradient image (RGB)."""
    col = Image.new("RGB", (1, 256))
    col.putdata([_mix(top, bottom, i / 255) for i in range(256)])
    return col.resize(size, Image.BILINEAR)


def _fonts(sc):
    return {
        "tag": _font("Inter-SemiBold.otf", 22, sc),
        "meta": _font("Inter-Medium.otf", 22, sc),
        "meta_b": _font("Inter-SemiBold.otf", 22, sc),
        "item": _font("Inter-SemiBold.otf", 34, sc),
        "detail": _font("JetBrainsMono-Regular.ttf", 20, sc),
        "brand": _font("Inter-SemiBold.otf", 22, sc),
    }


def _measure(grid, headline, items, subline, more):
    """Natural height in pixels on a layout grid this wide, plus what drawing needs."""
    sc = OUT_W / grid

    def u(v):
        return int(round(v * sc))
    f = _fonts(sc)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    text_w = u(grid - 2 * 40) - u(48) * 2 - u(200)
    hs = 48                      # shrink a long headline before wrapping it
    while hs > 38 and tmp.textlength(headline, font=_font("InterDisplay-Bold.otf", hs, sc)) > text_w:
        hs -= 2
    f_head = _font("InterDisplay-Bold.otf", hs, sc)
    head_lines = _wrap(tmp, headline, f_head, text_w)[:2]
    item_w = text_w + u(150)
    details = [_wrap(tmp, d_, f["detail"], item_w)[:3] if d_ else [] for _, d_ in items]
    h = u(56) + u(40) + len(head_lines) * u(60) + u(30) + u(60) + (u(44) if subline else 0)
    h += sum(u(50) + max(1, len(dl)) * u(28) for dl in details) + (u(40) if more else 0) + u(140)
    return h, f, f_head, head_lines, details, text_w, item_w


def render(company, color, headline, items, discovered, source, brand, more=0, subline=""):
    """items: list of (name, detail). Returns PNG bytes.

    Picks the layout grid so the content fills a 16:9 card: short alerts get
    bigger text, long ones keep the base size and the card grows taller."""
    grid = W
    target = OUT_W * 9 // 16
    h = _measure(grid, headline, items, subline, more)[0]
    for _ in range(3):
        if h >= target * 0.97 or grid <= 760:
            break
        grid = max(760, int(grid * h / target))
        h = _measure(grid, headline, items, subline, more)[0]
    while h > target and grid < W:      # overshot: back off a little
        grid = min(W, grid + 20)
        h = _measure(grid, headline, items, subline, more)[0]
    return _draw(grid, company, color, headline, items, discovered, source, brand, more, subline)


def _draw(grid, company, color, headline, items, discovered, source, brand, more, subline):
    sc = OUT_W / grid

    def u(v):  # layout units -> pixels
        return int(round(v * sc))

    h, f, f_head, head_lines, details, text_w, item_w = _measure(grid, headline, items, subline, more)
    f_tag, f_meta, f_meta_b = f["tag"], f["meta"], f["meta_b"]
    f_item, f_detail, f_brand = f["item"], f["detail"], f["brand"]
    accent = _hex(color)
    light = _bright(accent)

    inner = u(48)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    # at least 16:9; spare height mostly goes under the content, footer stays at the bottom
    target = max(h, OUT_W * 9 // 16)
    dy = int((target - h) * 0.3)
    h = target
    size = (OUT_W, h)

    # backdrop: near-black lit by the company colour
    img = Image.new("RGBA", size, BG + (255,))
    img.alpha_composite(_glow(size, (OUT_W * 0.88, -h * 0.1), u(560), accent, 0.55))
    img.alpha_composite(_glow(size, (OUT_W * 0.02, h * 1.05), u(380), accent, 0.18))

    x0, y0, x1, y1 = u(40), u(30), OUT_W - u(40), h - u(30)
    rad = u(22)

    # card: soft shadow, translucent dark glass
    shadow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0, y0 + u(10), x1, y1 + u(10)), radius=rad, fill=(0, 0, 0, 150))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(u(18))))
    glass = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(glass).rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=CARD + (205,))
    img.alpha_composite(glass)
    # a little of the company colour inside the card, behind the mark
    inside = _glow(size, (x1 - u(130), y0 + u(150) + dy), u(260), accent, 0.35)
    cmask = Image.new("L", size, 0)
    ImageDraw.Draw(cmask).rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=255)
    inside.putalpha(Image.composite(inside.getchannel("A"), Image.new("L", size, 0), cmask))
    img.alpha_composite(inside)
    img.alpha_composite(_grain(size, 0.03))

    img = img.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle((x0, y0, x1, y1), radius=rad, outline=(255, 255, 255, 26), width=max(1, u(1)))
    # lit top edge of the card, fading in from the left
    ramp = Image.frombytes("L", (256, 1), bytes(int(150 * (i / 255) ** 1.6) for i in range(256)))
    edge = Image.new("RGB", (x1 - x0 - 2 * rad, max(1, u(1.5))), light)
    img.paste(edge, (x0 + rad, y0), ramp.resize(edge.size, Image.BILINEAR))

    # accent bar on the left edge, lighter at the top, with a glow
    bw = u(10)
    bar_glow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(bar_glow).rounded_rectangle((x0 - u(4), y0, x0 + bw + u(4), y1), radius=u(8),
                                              fill=accent + (150,))
    base = img.convert("RGBA")
    base.alpha_composite(bar_glow.filter(ImageFilter.GaussianBlur(u(14))))
    img = base.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    bar = _vgrad((bw, y1 - y0), light, accent)
    bmask = Image.new("L", (bw, y1 - y0), 0)
    ImageDraw.Draw(bmask).rounded_rectangle((0, 0, bw - 1, y1 - y0 - 1), radius=u(5), fill=255)
    img.paste(bar, (x0, y0), bmask)

    x, y = x0 + inner, y0 + u(36) + dy

    # company tag
    tag = "@" + company
    tw = d.textlength(tag, font=f_tag)
    th = u(38)
    d.rounded_rectangle((x, y, x + tw + u(28), y + th), radius=u(9),
                        fill=accent + (70,), outline=light + (90,), width=max(1, u(1)))
    d.text((x + u(14), y + th / 2), tag, font=f_tag, fill=light + (255,), anchor="lm")
    y += u(60)

    # headline, white fading to a hint of the company colour
    for line in head_lines:
        l, t, r, b = f_head.getbbox(line)
        mask = Image.new("L", (r, b), 0)
        ImageDraw.Draw(mask).text((0, 0), line, font=f_head, fill=255)
        img.paste(_vgrad((r, b), (255, 255, 255), _mix(light, (255, 255, 255), 0.35)), (x, y), mask)
        y += u(60)
    if subline:
        d.text((x, y + u(2)), _fit(d, subline, f_meta_b, text_w), font=f_meta_b, fill=TEXT + (255,))
        y += u(44)
    y += u(10)

    # discovered + source pills
    ph = u(38)
    d.text((x, y + ph / 2), "Discovered:", font=f_meta_b, fill=MUTED + (255,), anchor="lm")
    px = x + d.textlength("Discovered:", font=f_meta_b) + u(14)
    for pill in (discovered, source):
        pill = _fit(d, pill, f_meta, u(420))
        pw = d.textlength(pill, font=f_meta)
        d.rounded_rectangle((px, y, px + pw + u(28), y + ph), radius=u(9),
                            fill=(255, 255, 255, 12), outline=(255, 255, 255, 34), width=max(1, u(1)))
        d.text((px + u(14), y + ph / 2), pill, font=f_meta, fill=TEXT + (255,), anchor="lm")
        px += pw + u(40)
    y += u(70)

    # items
    for (name, detail), dlines in zip(items, details):
        d.ellipse((x + u(2), y + u(16), x + u(14), y + u(28)), fill=light + (255,))
        d.text((x + u(30), y), _fit(d, name, f_item, item_w), font=f_item, fill=light + (255,))
        if detail and len(_wrap(tmp, detail, f_detail, item_w)) > 3:
            dlines[-1] = _fit(d, dlines[-1] + " …", f_detail, item_w)
        for i, line in enumerate(dlines):
            d.text((x + u(32), y + u(46) + i * u(28)), line, font=f_detail, fill=MUTED + (255,))
        y += u(50) + max(1, len(dlines)) * u(28)
    if more:
        d.text((x + u(30), y), "+ %d more" % more, font=f_meta, fill=MUTED + (255,))
        y += u(40)

    # big company mark on the right: glow, ring, shaded disc, logo
    cx, cy, r = x1 - u(130), y0 + u(150) + dy, u(70)
    base = img.convert("RGBA")
    base.alpha_composite(_glow(size, (cx, cy), r * 1.9, accent, 0.5))
    img = base.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    ring = r + u(12)
    d.ellipse((cx - ring, cy - ring, cx + ring, cy + ring), outline=light + (70,), width=max(1, u(1.5)))
    disc = _vgrad((2 * r, 2 * r), _mix(accent, (255, 255, 255), 0.18), _mix(accent, (0, 0, 0), 0.15))
    dmask = Image.new("L", (8 * r, 8 * r), 0)
    ImageDraw.Draw(dmask).ellipse((0, 0, 8 * r - 1, 8 * r - 1), fill=255)
    img.paste(disc, (cx - r, cy - r), dmask.resize((2 * r, 2 * r), Image.LANCZOS))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255, 45), width=max(1, u(1)))
    logo = _logo(company)
    if logo is not None:
        ls = int(r * 1.15)
        logo = logo.resize((ls, ls), Image.LANCZOS)
        img.paste(logo, (int(cx - ls / 2), int(cy - ls / 2)), logo)
    else:
        d.text((cx, cy), company[:1].upper(), font=_font("InterDisplay-Bold.otf", 72, sc),
               fill=(255, 255, 255, 255), anchor="mm")

    # footer
    fy = y1 - u(70)
    d.line((x, fy, x1 - inner, fy), fill=(255, 255, 255, 26), width=max(1, u(1)))
    av = _avatar(u(44))
    my = fy + u(14) + u(22)
    if av is not None:
        img.paste(av, (x, fy + u(14)), av)
        d.text((x + u(56), my), brand, font=f_brand, fill=(205, 209, 216, 255), anchor="lm")
    else:
        d.text((x, my), brand, font=f_brand, fill=(205, 209, 216, 255), anchor="lm")

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
