"""Render an alert card (PNG) to post on X.

Full-bleed dark card: the company colour glows from the top right, the company
mark sits large and faint behind the text, and a single model name is the hero.
Several items fall back to a headline with a list underneath.
"""
import re
import io
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "fonts")
LOGOS = os.path.join(ROOT, "assets", "logos")

BG = (10, 11, 14)
TEXT = (244, 245, 247)
MUTED = (139, 145, 156)
FAINT = (92, 97, 107)
W = 1600          # logical width; 16:9 at minimum height
MIN_H = 900
SCALE = 2
P = 96            # outer padding

# words that start a "label value" part in an item's detail line
LABELS = {"built", "id", "previous", "released", "context", "ctx", "updated", "created", "version"}


def _font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), int(size * SCALE))


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _bright(c):
    """The company colour lifted so it reads on near-black."""
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return _mix(c, (255, 255, 255), 0.55 if lum < 110 else 0.3)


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
    path = os.path.join(os.path.dirname(LOGOS), "avatar.png")
    if not os.path.exists(path):
        return None
    im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    im.putalpha(mask.resize((size, size), Image.LANCZOS))
    return im


def _tint(im, color, alpha):
    """Recolour a white-on-transparent mark, scaling its opacity."""
    a = im.getchannel("A").point(lambda v: int(v * alpha))
    out = Image.new("RGBA", im.size, color + (0,))
    out.putalpha(a)
    return out


def _glow(size, centre, radius, color, alpha):
    """Soft radial light. Drawn small and blurred, then scaled up."""
    k = 8
    w, h = size[0] // k, size[1] // k
    layer = Image.new("RGBA", (w, h), color + (0,))
    d = ImageDraw.Draw(layer)
    cx, cy, r = centre[0] / k, centre[1] / k, radius / k
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color + (int(255 * alpha),))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.6))
    return layer.resize(size, Image.BILINEAR)


def _grain(size, amount):
    w, h = size[0] // 2, size[1] // 2
    rnd = random.Random(7)
    small = Image.frombytes("L", (w, h), rnd.randbytes(w * h))
    noise = small.resize(size, Image.NEAREST).convert("RGBA")
    noise.putalpha(int(255 * amount))
    return noise


def _gradient_text(img, xy, text, font, top, bottom):
    """Text filled with a vertical gradient (top colour to bottom colour)."""
    l, t, r, b = font.getbbox(text)
    w, h = r, b
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((0, 0), text, font=font, fill=255)
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for y in range(h):
        k = max(0.0, (y - t) / max(1, b - t))
        gd.line((0, y, w, y), fill=_mix(top, bottom, k) + (255,))
    img.paste(grad, (int(xy[0]), int(xy[1])), mask)


def _chip(d, x, y, parts, fonts, maxw, s):
    """One metadata chip: optional small-caps label then a mono value.
    Returns its width (logical px * s)."""
    f_label, f_val = fonts
    label, value = parts
    pad, gap = 16 * s, 12 * s
    lw = d.textlength(label, font=f_label) + gap if label else 0
    value = _fit(d, value, f_val, maxw - lw - 2 * pad)
    w = pad * 2 + lw + d.textlength(value, font=f_val)
    h = 46 * s
    d.rounded_rectangle((x, y, x + w, y + h), radius=10 * s,
                        fill=(255, 255, 255, 9), outline=(255, 255, 255, 26), width=s)
    tx = x + pad
    if label:
        d.text((tx, y + 15 * s), label, font=f_label, fill=FAINT + (255,))
        tx += lw
    d.text((tx, y + 10 * s), value, font=f_val, fill=(214, 218, 225, 255))
    return w


def _tracked_len(d, text, font, track):
    return sum(d.textlength(c, font=font) for c in text) + track * max(0, len(text) - 1)


def _tracked(d, xy, text, font, fill, track):
    """Letter-spaced text (PIL has no tracking of its own)."""
    x, y = xy
    for c in text:
        d.text((x, y), c, font=font, fill=fill)
        x += d.textlength(c, font=font) + track


def _split(detail):
    out = []
    for part in [p.strip() for p in detail.split(" · ")] if detail else []:
        if not part:
            continue
        m = re.match(r"(\w+)\s+(.+)", part)
        if m and m.group(1).lower() in LABELS:
            out.append((m.group(1).upper(), m.group(2)))
        else:
            out.append(("", part))
    # glue time fragments back on ("19 Dec 2026" + "11:02 ET")
    merged = []
    for lab, val in out:
        if merged and not lab and re.fullmatch(r"\d{1,2}:\d{2}( [A-Z]{2,4})?", val):
            merged[-1] = (merged[-1][0], merged[-1][1] + " · " + val)
        else:
            merged.append((lab, val))
    return merged


def render(company, color, headline, items, discovered, source, brand, more=0, subline=""):
    """items: list of (name, detail). Returns PNG bytes."""
    s = SCALE
    accent = _hex(color)
    light = _bright(accent)

    f_company = _font("Inter-SemiBold.otf", 28)
    f_source = _font("Inter-Regular.otf", 22)
    f_eyebrow = _font("Inter-SemiBold.otf", 17)
    f_sub = _font("Inter-Medium.otf", 28)
    f_label = _font("Inter-SemiBold.otf", 15)
    f_val = _font("JetBrainsMono-Regular.ttf", 21)
    f_item = _font("Inter-SemiBold.otf", 36)
    f_detail = _font("JetBrainsMono-Regular.ttf", 20)
    f_brand = _font("Inter-SemiBold.otf", 22)
    f_foot = _font("JetBrainsMono-Medium.ttf", 20)

    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    content_w = (W - 2 * P) * s
    single = len(items) == 1 and not more

    # hero text: the model name if there's one, else the headline
    hero = items[0][0] if single else headline
    size = 150 if single else 84
    while size > 44:
        f_hero = _font("InterDisplay-Bold.otf", size)
        if tmp.textlength(hero, font=f_hero) <= content_w * (0.86 if single else 1):
            break
        size -= 4
    hero_lines = [hero] if single else _wrap(tmp, hero, f_hero, content_w)[:2]
    if single:
        hero_lines = [_fit(tmp, hero, f_hero, content_w)]
    hero_lh = int(size * 1.12) * s

    # chips for a single item, laid out in rows
    chip_rows = []
    if single:
        row, rw = [], 0
        for part in _split(items[0][1]):
            w = 32 * s + (tmp.textlength(part[0], font=f_label) + 10 * s if part[0] else 0) \
                + min(tmp.textlength(part[1], font=f_val), content_w)
            if row and rw + w > content_w:
                chip_rows.append(row)
                row, rw = [], 0
            row.append(part)
            rw += w + 12 * s
        if row:
            chip_rows.append(row)

    details = [] if single else [_wrap(tmp, d_, f_detail, content_w - 28 * s)[:2] if d_ else []
                                 for _, d_ in items]

    # height
    body = len(hero_lines) * hero_lh + (56 * s if subline else 0)
    if single:
        body += 30 * s + len(chip_rows) * 58 * s
    else:
        body += 24 * s + sum(64 * s + len(dl) * 26 * s for dl in details) + (40 * s if more else 0)
    head = P * s + 56 * s
    foot = 72 * s + P * s * 0.6
    H = max(MIN_H * s, int(head + 64 * s + body + 48 * s + foot))
    size_px = (W * s, H)

    # background: near-black, company light, faint mark, grain
    img = Image.new("RGBA", size_px, BG + (255,))
    img.alpha_composite(_glow(size_px, (W * s * 0.92, -H * 0.15), 620 * s, accent, 0.55))
    img.alpha_composite(_glow(size_px, (W * s * 0.05, H * 1.1), 420 * s, accent, 0.16))
    logo = _logo(company)
    if logo is not None:
        big = int(H * 0.95)
        mark = _tint(logo.resize((big, big), Image.LANCZOS), (255, 255, 255), 0.05)
        img.alpha_composite(mark, (int(W * s - big * 0.72), int(H * 0.5 - big / 2)))
    img.alpha_composite(_grain(size_px, 0.035))
    img = img.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    # hairline frame and a lit top edge
    d.rectangle((0, 0, W * s - 1, H - 1), outline=(255, 255, 255, 18), width=s)
    ramp = Image.frombytes("L", (256, 1), bytes(int(200 * (i / 255) ** 2) for i in range(256)))
    edge = Image.new("RGB", (W * s, 2 * s), light)
    img.paste(edge, (0, 0), ramp.resize((W * s, 2 * s), Image.BILINEAR))

    x, y = P * s, P * s

    # header: company badge + name + source, eyebrow pill on the right
    bd = 56 * s
    d.ellipse((x, y, x + bd, y + bd), fill=accent + (255,))
    d.ellipse((x, y, x + bd, y + bd), outline=(255, 255, 255, 40), width=s)
    if logo is not None:
        ls = int(bd * 0.56)
        m = logo.resize((ls, ls), Image.LANCZOS)
        img.paste(m, (int(x + (bd - ls) / 2), int(y + (bd - ls) / 2)), m)
    else:
        f_init = _font("InterDisplay-Bold.otf", 26)
        ini = company[:1].upper()
        iw = d.textlength(ini, font=f_init)
        d.text((x + (bd - iw) / 2, y + 12 * s), ini, font=f_init, fill=(255, 255, 255, 255))
    nx = x + bd + 18 * s
    d.text((nx, y + 4 * s), company, font=f_company, fill=TEXT + (255,))
    d.text((nx, y + 33 * s), "via " + source, font=f_source, fill=MUTED + (255,))

    tr = 2.2 * s
    eb = headline.upper() if single else "%d NEW" % (len(items) + more)
    while len(eb) > 4 and _tracked_len(d, eb, f_eyebrow, tr) > 480 * s:
        eb = eb[:-2].rstrip() + "…"
    ew = _tracked_len(d, eb, f_eyebrow, tr)
    pw, ph = ew + 54 * s, 38 * s
    px, py = W * s - P * s - pw, y + (bd - ph) / 2
    d.rounded_rectangle((px, py, px + pw, py + ph), radius=ph / 2,
                        fill=accent + (40,), outline=light + (110,), width=s)
    d.ellipse((px + 18 * s, py + ph / 2 - 4 * s, px + 26 * s, py + ph / 2 + 4 * s), fill=light + (255,))
    _tracked(d, (px + 38 * s, py + 10 * s), eb, f_eyebrow, light + (255,), tr)

    # centre the body between header and footer (a little above centre)
    room = H - foot - (y + bd) - body
    y += bd + max(64 * s, room * 0.45)

    # hero
    for line in hero_lines:
        _gradient_text(img, (x - 4 * s, y), line, f_hero, (255, 255, 255), _mix(light, (255, 255, 255), 0.25))
        y += hero_lh
    if subline:
        d.text((x, y + 14 * s), _fit(d, subline, f_sub, content_w), font=f_sub, fill=(200, 204, 212, 255))
        y += 56 * s

    if single:
        y += 26 * s
        for row in chip_rows:
            cx = x
            for part in row:
                cx += _chip(d, cx, y, part, (f_label, f_val), content_w, s) + 12 * s
            y += 58 * s
    else:
        y += 24 * s
        for (name, _), dl in zip(items, details):
            d.line((x, y, W * s - P * s, y), fill=(255, 255, 255, 22), width=s)
            y += 18 * s
            d.ellipse((x, y + 20 * s, x + 10 * s, y + 30 * s), fill=light + (255,))
            d.text((x + 24 * s, y), _fit(d, name, f_item, content_w - 24 * s), font=f_item, fill=TEXT + (255,))
            for i, line in enumerate(dl):
                d.text((x + 24 * s, y + 46 * s + i * 26 * s), line, font=f_detail, fill=MUTED + (255,))
            y += 46 * s + len(dl) * 26 * s
        if more:
            d.text((x + 24 * s, y + 8 * s), "+ %d more" % more, font=f_source, fill=MUTED + (255,))

    # footer pinned to the bottom
    fy = H - P * s * 0.6 - 72 * s
    d.line((x, fy, W * s - P * s, fy), fill=(255, 255, 255, 22), width=s)
    av = _avatar(40 * s)
    by = fy + 28 * s
    if av is not None:
        img.paste(av, (x, int(by)), av)
        d.text((x + 54 * s, by + 9 * s), brand, font=f_brand, fill=(205, 209, 216, 255))
    else:
        d.text((x, by + 9 * s), brand, font=f_brand, fill=(205, 209, 216, 255))
    lab = "DISCOVERED"
    val = discovered.upper()
    vw = d.textlength(val, font=f_foot)
    lw = d.textlength(lab, font=f_label)
    rx = W * s - P * s
    d.text((rx - vw, by + 10 * s), val, font=f_foot, fill=(214, 218, 225, 255))
    lw = _tracked_len(d, lab, f_label, 1.5 * s)
    _tracked(d, (rx - vw - 14 * s - lw, by + 13 * s), lab, f_label, FAINT + (255,), 1.5 * s)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
