"""Render a dark alert card (PNG) like the tracker cards people post on X."""
import re
import io
import os

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fonts")
BG = (30, 31, 34)
CARD = (43, 45, 49)
TEXT = (242, 243, 245)
MUTED = (181, 186, 193)
LINK = (110, 160, 240)
PILL = (30, 31, 34)
W = 1200
SCALE = 2


def _font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size * SCALE)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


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


LOGOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "logos")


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
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    im.putalpha(mask)
    return im


def render(company, color, headline, items, discovered, source, brand, more=0, subline=""):
    """items: list of (name, detail). Returns PNG bytes."""
    s = SCALE
    f_tag = _font("DejaVuSans-Bold.ttf", 22)
    f_head = _font("DejaVuSans-Bold.ttf", 46)
    f_meta = _font("DejaVuSans.ttf", 22)
    f_meta_b = _font("DejaVuSans-Bold.ttf", 22)
    f_item = _font("DejaVuSans-Bold.ttf", 34)
    f_detail = _font("DejaVuSansMono.ttf", 20)
    f_foot = _font("DejaVuSans.ttf", 20)
    accent = _hex(color)

    pad, inner = 56 * s, 48 * s
    text_w = (W - 2 * 40) * s - inner * 2 - 200 * s

    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    head_lines = _wrap(tmp, headline, f_head, text_w)[:2]
    item_w = text_w + 150 * s
    details = [_wrap(tmp, d_, f_detail, item_w)[:3] if d_ else [] for _, d_ in items]
    h = pad + 40 * s + len(head_lines) * 60 * s + 30 * s + 60 * s + (44 * s if subline else 0)
    h += sum(50 * s + max(1, len(dl)) * 28 * s for dl in details) + (40 * s if more else 0) + 140 * s

    img = Image.new("RGB", (W * s, h), BG)
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = 40 * s, 30 * s, (W - 40) * s, h - 30 * s
    d.rounded_rectangle((x0, y0, x1, y1), radius=18 * s, fill=CARD)
    d.rounded_rectangle((x0, y0, x0 + 10 * s, y1), radius=5 * s, fill=accent)

    x, y = x0 + inner, y0 + 36 * s
    # company tag
    tag = "@" + company
    tw = d.textlength(tag, font=f_tag)
    d.rounded_rectangle((x, y, x + tw + 24 * s, y + 38 * s), radius=8 * s,
                        fill=tuple(int(c * 0.35 + 43 * 0.65) for c in accent))
    d.text((x + 12 * s, y + 6 * s), tag, font=f_tag, fill=accent)
    y += 60 * s
    for line in head_lines:
        d.text((x, y), line, font=f_head, fill=TEXT)
        y += 60 * s
    if subline:
        d.text((x, y + 2 * s), _fit(d, subline, f_meta_b, text_w), font=f_meta_b, fill=TEXT)
        y += 44 * s
    y += 10 * s
    # discovered + source pills
    d.text((x, y + 6 * s), "Discovered:", font=f_meta_b, fill=MUTED)
    px = x + d.textlength("Discovered:", font=f_meta_b) + 14 * s
    for pill in (discovered, source):
        pill = _fit(d, pill, f_meta, 420 * s)
        pw = d.textlength(pill, font=f_meta)
        d.rounded_rectangle((px, y, px + pw + 24 * s, y + 38 * s), radius=8 * s,
                            fill=PILL, outline=(60, 63, 68), width=s)
        d.text((px + 12 * s, y + 6 * s), pill, font=f_meta, fill=TEXT)
        px += pw + 36 * s
    y += 70 * s
    for (name, detail), dlines in zip(items, details):
        d.ellipse((x + 2 * s, y + 16 * s, x + 14 * s, y + 28 * s), fill=TEXT)
        d.text((x + 30 * s, y), _fit(d, name, f_item, item_w), font=f_item, fill=LINK)
        if detail and len(_wrap(tmp, detail, f_detail, item_w)) > 3:
            dlines[-1] = _fit(d, dlines[-1] + " …", f_detail, item_w)
        for i, line in enumerate(dlines):
            d.text((x + 32 * s, y + 44 * s + i * 28 * s), line, font=f_detail, fill=MUTED)
        y += 50 * s + max(1, len(dlines)) * 28 * s
    if more:
        d.text((x + 30 * s, y), "+ %d more" % more, font=f_meta, fill=MUTED)
        y += 40 * s
    # big accent mark on the right
    cx, cy, r = x1 - 130 * s, y0 + 150 * s, 70 * s
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent)
    logo = _logo(company)
    if logo is not None:
        size = int(r * 1.15)
        logo = logo.resize((size, size), Image.LANCZOS)
        img.paste(logo, (int(cx - size / 2), int(cy - size / 2)), logo)
    else:
        initial = company[:1].upper()
        f_big = _font("DejaVuSans-Bold.ttf", 72)
        iw = d.textlength(initial, font=f_big)
        d.text((cx - iw / 2, cy - 46 * s), initial, font=f_big, fill=(255, 255, 255))
    # footer
    fy = y1 - 70 * s
    d.line((x, fy, x1 - inner, fy), fill=(63, 65, 71), width=s)
    av = _avatar(44 * s)
    if av is not None:
        img.paste(av, (x, fy + 14 * s), av)
        d.text((x + 56 * s, fy + 22 * s), brand, font=_font("DejaVuSans-Bold.ttf", 22), fill=MUTED)
    else:
        d.text((x, fy + 22 * s), brand, font=f_foot, fill=MUTED)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
