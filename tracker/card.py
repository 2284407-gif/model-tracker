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


def _chip(d, x, y, parts, fonts, maxw, s, h):
    """One metadata chip: optional small-caps label then a mono value.
    Returns its width (logical px * s)."""
    f_label, f_val = fonts
    label, value = parts
    pad, gap = 22 * s, 14 * s
    lw = _tracked_len(d, label, f_label, 1.2 * s) + gap if label else 0
    value = _fit(d, value, f_val, maxw - lw - 2 * pad)
    w = pad * 2 + lw + d.textlength(value, font=f_val)
    d.rounded_rectangle((x, y, x + w, y + h), radius=14 * s,
                        fill=(255, 255, 255, 12), outline=(255, 255, 255, 30), width=s)
    tx, cy = x + pad, y + h / 2
    if label:
        _tracked(d, (tx, cy), label, f_label, MUTED + (255,), 1.2 * s, "lm")
        tx += lw
    d.text((tx, cy), value, font=f_val, fill=(226, 229, 235, 255), anchor="lm")
    return w


def _tracked_len(d, text, font, track):
    return sum(d.textlength(c, font=font) for c in text) + track * max(0, len(text) - 1)


def _tracked(d, xy, text, font, fill, track, anchor="la"):
    """Letter-spaced text (PIL has no tracking of its own)."""
    x, y = xy
    for c in text:
        d.text((x, y), c, font=font, fill=fill, anchor=anchor)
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

    f_company = _font("Inter-SemiBold.otf", 52)
    f_source = _font("Inter-Regular.otf", 38)
    f_eyebrow = _font("Inter-SemiBold.otf", 30)
    f_sub = _font("Inter-Medium.otf", 40)
    f_label = _font("Inter-SemiBold.otf", 25)
    f_val = _font("JetBrainsMono-Regular.ttf", 37)
    f_item = _font("Inter-SemiBold.otf", 58)
    f_detail = _font("JetBrainsMono-Regular.ttf", 34)
    f_brand = _font("Inter-SemiBold.otf", 40)
    f_foot = _font("JetBrainsMono-Medium.ttf", 35)
    BADGE, CHIP_H, AVATAR = 140, 78, 92
    ITEM_H, DETAIL_LH = 78, 48

    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    content_w = (W - 2 * P) * s
    single = len(items) == 1 and not more

    # hero text: the model name if there's one, else the headline
    hero = items[0][0] if single else headline
    size = 140 if single else 80
    while size > 52:
        f_hero = _font("InterDisplay-Bold.otf", size)
        if tmp.textlength(hero, font=f_hero) <= content_w * (0.86 if single else 1):
            break
        size -= 4
    hero_lines = [_fit(tmp, hero, f_hero, content_w)] if single else _wrap(tmp, hero, f_hero, content_w)[:2]
    hero_lh = int(size * 1.12) * s

    # chips for a single item, laid out in rows
    chip_rows = []
    if single:
        row, rw = [], 0
        for part in _split(items[0][1]):
            w = 44 * s + (_tracked_len(tmp, part[0], f_label, 1.2 * s) + 14 * s if part[0] else 0) \
                + min(tmp.textlength(part[1], font=f_val), content_w)
            if row and rw + w > content_w:
                chip_rows.append(row)
                row, rw = [], 0
            row.append(part)
            rw += w + 16 * s
        if row:
            chip_rows.append(row)

    details = [] if single else [_wrap(tmp, d_, f_detail, content_w - 34 * s)[:2] if d_ else []
                                 for _, d_ in items]

    # height
    sub_h = 66 * s if subline else 0
    body = len(hero_lines) * hero_lh + sub_h
    if single:
        body += 34 * s + len(chip_rows) * (CHIP_H + 16) * s
    else:
        body += 30 * s + sum((24 + ITEM_H + len(dl) * DETAIL_LH + 16) * s for dl in details) \
            + (54 * s if more else 0)
    head = P * s + BADGE * s
    foot = (44 + AVATAR) * s + P * s * 0.6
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
    edge = Image.new("RGB", (W * s, 3 * s), light)
    img.paste(edge, (0, 0), ramp.resize((W * s, 3 * s), Image.BILINEAR))

    x, y = P * s, P * s
    right = W * s - P * s

    # header: company badge + name + source, eyebrow pill on the right
    bd = BADGE * s
    cy = y + bd / 2
    d.ellipse((x, y, x + bd, y + bd), fill=accent + (255,), outline=(255, 255, 255, 50), width=s)
    if logo is not None:
        ls = int(bd * 0.58)
        m = logo.resize((ls, ls), Image.LANCZOS)
        img.paste(m, (int(x + (bd - ls) / 2), int(y + (bd - ls) / 2)), m)
    else:
        f_init = _font("InterDisplay-Bold.otf", 64)
        d.text((x + bd / 2, cy), company[:1].upper(), font=f_init, fill=(255, 255, 255, 255), anchor="mm")
    nx = x + bd + 32 * s
    d.text((nx, cy - 6 * s), company, font=f_company, fill=TEXT + (255,), anchor="ls")
    d.text((nx, cy + 10 * s), "via " + source, font=f_source, fill=MUTED + (255,), anchor="lt")

    tr = 3 * s
    eb = headline.upper() if single else "%d NEW" % (len(items) + more)
    while len(eb) > 4 and _tracked_len(d, eb, f_eyebrow, tr) > 760 * s:
        eb = eb[:-2].rstrip() + "…"
    ew = _tracked_len(d, eb, f_eyebrow, tr)
    ph = 74 * s
    pw = ew + 96 * s
    px, py = right - pw, cy - ph / 2
    d.rounded_rectangle((px, py, px + pw, py + ph), radius=ph / 2,
                        fill=accent + (46,), outline=light + (120,), width=s)
    d.ellipse((px + 30 * s, cy - 7 * s, px + 44 * s, cy + 7 * s), fill=light + (255,))
    _tracked(d, (px + 62 * s, cy), eb, f_eyebrow, light + (255,), tr, "lm")

    # centre the body between header and footer (a little above centre)
    room = H - foot - (y + bd) - body
    y += bd + max(64 * s, room * 0.45)

    # hero
    for line in hero_lines:
        _gradient_text(img, (x - 4 * s, y), line, f_hero, (255, 255, 255), _mix(light, (255, 255, 255), 0.25))
        y += hero_lh
    if subline:
        d.text((x, y + 14 * s), _fit(d, subline, f_sub, content_w), font=f_sub, fill=(205, 209, 216, 255))
        y += sub_h

    if single:
        y += 34 * s
        for row in chip_rows:
            cx = x
            for part in row:
                cx += _chip(d, cx, y, part, (f_label, f_val), content_w, s, CHIP_H * s) + 16 * s
            y += (CHIP_H + 16) * s
    else:
        y += 30 * s
        for (name, _), dl in zip(items, details):
            d.line((x, y, right, y), fill=(255, 255, 255, 26), width=s)
            y += 24 * s
            mid = y + ITEM_H * s / 2
            d.ellipse((x, mid - 7 * s, x + 14 * s, mid + 7 * s), fill=light + (255,))
            d.text((x + 34 * s, mid), _fit(d, name, f_item, content_w - 34 * s), font=f_item,
                   fill=TEXT + (255,), anchor="lm")
            y += ITEM_H * s
            for line in dl:
                d.text((x + 34 * s, y + DETAIL_LH * s / 2), line, font=f_detail, fill=MUTED + (255,), anchor="lm")
                y += DETAIL_LH * s
            y += 16 * s
        if more:
            d.text((x + 34 * s, y + 10 * s), "+ %d more" % more, font=f_source, fill=MUTED + (255,))

    # footer pinned to the bottom
    fy = H - foot
    d.line((x, fy, right, fy), fill=(255, 255, 255, 26), width=s)
    av = _avatar(AVATAR * s)
    by = fy + 36 * s
    my = by + AVATAR * s / 2
    bx = x
    if av is not None:
        img.paste(av, (x, int(by)), av)
        bx = x + (AVATAR + 20) * s
    d.text((bx, my), brand, font=f_brand, fill=(215, 219, 226, 255), anchor="lm")
    lab, val = "DISCOVERED", discovered.upper()
    vw = d.textlength(val, font=f_foot)
    d.text((right, my), val, font=f_foot, fill=(226, 229, 235, 255), anchor="rm")
    lw = _tracked_len(d, lab, f_label, 1.5 * s)
    _tracked(d, (right - vw - 20 * s - lw, my), lab, f_label, MUTED + (255,), 1.5 * s, "lm")

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
