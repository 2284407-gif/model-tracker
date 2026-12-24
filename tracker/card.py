"""Render a dark alert card (PNG) like the tracker cards people post on X.

One thing dominates: the model name. Above it a badge says what happened (OPEN WEIGHTS,
SPOTTED IN CODE, ...), below it are the price or details and where it was found, with the
round company mark on the right. An alert with many items leads with its headline and
lists them. Company-coloured edge bar and light, Inter and JetBrains Mono, avatar footer.
Exported 3200 px wide, 16:9; a long list makes the card taller.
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
W, H = 1600, 900    # layout units; H is the least height
OUT_W = 3200        # exported width in pixels
SCALE = OUT_W // W
PAD = 100           # left and right margin of the content


def u(v):  # layout units -> pixels
    return int(round(v * SCALE))


def _font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), u(size))


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _bright(c):
    """The company colour lifted so it reads on near-black."""
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return _mix(c, (255, 255, 255), 0.5 if lum < 110 else 0.25)


def _wrap(text, font, width):
    """Lines no wider than width. Breaks at spaces, and inside a long ID after - / _ or,
    if there is nothing else, anywhere."""
    lines, line = [], ""
    for part in re.findall(r"\S+\s*", text):
        if font.getlength((line + part).rstrip()) <= width:
            line += part
            continue
        if font.getlength(part.rstrip()) <= width:
            lines.append(line)
            line = part
            continue
        for bit in re.findall(r"[^-/_]*[-/_]|[^-/_]+", part):
            if font.getlength((line + bit).rstrip()) > width and line:
                lines.append(line)
                line = ""
            while font.getlength(bit.rstrip()) > width:
                n = len(bit)
                while n > 1 and font.getlength(bit[:n]) > width:
                    n -= 1
                lines.append(bit[:n])
                bit = bit[n:]
            line += bit
    return [x.rstrip() for x in lines + [line] if x.strip()]


def _fit(text, font, width):
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _wrap_detail(text, font, width):
    """Like _wrap, but breaks between the " · " parts where it can."""
    lines, line = [], ""
    for part in text.split(" · "):
        joined = line + " · " + part if line else part
        if font.getlength(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        *full, line = _wrap(part, font, width) or [""]
        lines += full
    return lines + [line] if line else lines


def _clip(lines, n, font, width):
    """At most n lines, the last one ending in … when something was cut."""
    return lines if len(lines) <= n else lines[:n - 1] + [_fit(lines[n - 1] + " …", font, width)]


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


# What happened, from the alert's headline. First match wins.
_BADGES = [
    (r"^open weights", "OPEN WEIGHTS"),
    (r"^new hugging face repo", "NEW REPO"),
    (r"stealth", "STEALTH MODEL"),
    (r"arena checkpoint", "ARENA CHECKPOINT"),
    (r"price change", "PRICE CHANGE"),
    (r"price list|cloud billing", "PRICE LIST"),
    (r"^model pr", "PULL REQUEST"),
    (r"knows an unreleased", "UNRELEASED"),
    (r"google cloud quotas", "SPOTTED IN CLOUD"),
    (r"^new model id", "SPOTTED IN CODE"),
    (r"^new text", "NEW IN APP"),
    (r"features$", "NEW FEATURES"),
    (r"^new post", "OFFICIAL POST"),
    (r"^interview", "INTERVIEW"),
    (r"^new model", "NEW MODEL"),
]


def _badge(headline, company):
    if company == "Tracker":
        return "TRACKER NOTICE"
    for pat, label in _BADGES:
        if re.search(pat, headline, re.I):
            return label
    return "NEW"


def _short(name, company):
    """The name without its maker, which the card already shows: "Tencent: Hy4.1 flash" and
    "tencent/Hy4.1-flash" both lead with the model."""
    if re.fullmatch(r"[\w.-]+(/[\w.:-]+)+", name):
        return name.rsplit("/", 1)[1]
    m = re.match(r"([^:]{2,24}): (?=\S)", name)
    if m and re.sub(r"\W", "", m.group(1)).lower() == re.sub(r"\W", "", company).lower():
        return name[m.end():]
    return name


def _plan(company, headline, items, subline, more):
    """Rows to draw as (kind, text, font, line height, gap above), and their total height."""
    wide, beside = W - 2 * PAD, W - 2 * PAD - 420     # full width / left of the company mark
    rows = []

    def put(kind, lines, font, lh, gap):
        for i, t in enumerate(lines):
            rows.append((kind, t, font, lh, gap if i == 0 else 0))

    def big(text, sizes, most):
        for size in sizes:                 # one line if the name can stay large
            f = _font("InterDisplay-Bold.otf", size)
            if f.getlength(text) <= u(beside) and size * 1.5 >= sizes[0]:
                return [text], f, size * 1.12
        for size in sizes[1:]:
            f = _font("InterDisplay-Bold.otf", size)
            lines = _wrap(text, f, u(beside))
            if len(lines) <= most:
                break
        return _clip(lines, most, f, u(beside)), f, size * 1.12

    where = _font("Inter-SemiBold.otf", 36)
    lead = len(items) <= 3 and not more and not subline and not re.search(
        r"price|billing|features$", headline, re.I)
    if lead:
        n = len(items)
        sizes = {1: (136, 120, 104, 90, 76, 64), 2: (84, 72, 62, 54), 3: (62, 54, 48)}[n or 1]
        mono = _font("JetBrainsMono-Regular.ttf", {1: 34, 2: 29}.get(n, 26))
        said = {d_ for _, d_ in items}
        if len(said) == 1:                 # the same note under every name: once is enough,
            note = said.pop()              # and not at all if the headline says it
            items = [(n_, "") for n_, _ in items[:-1]] + [
                (items[-1][0], "" if note.lower() in headline.lower() else note)]
        if headline.endswith("on Hugging Face") and n == 1:
            headline = "huggingface.co/" + items[0][0]
        for i, (name, detail) in enumerate(items):
            lines, f, lh = big(_short(name, company), sizes, 3 if n == 1 else 2)
            put("big", lines, f, lh, 0 if i == 0 else 30)
            if detail:
                lh = mono.size / SCALE * 1.45
                put("mono", _clip(_wrap_detail(detail, mono, u(beside)), 3 if n == 1 else 2, mono, u(beside)),
                    mono, lh, 20 if n == 1 else 8)
        put("where", _clip(_wrap(headline, where, u(beside)), 2, where, u(beside)), where, 48, 32)
    else:
        kind, _, topic = headline.partition(" · ")
        lines, f, lh = big(topic or headline, (84, 72, 62, 54), 2)
        put("big", lines, f, lh, 0)
        if topic:
            put("where", [_fit(kind, where, u(beside))], where, 48, 6)
        if subline:
            put("where", [_fit(subline, where, u(beside))], where, 48, 6)
        few = len(items) <= 5
        fi, fm = _font("Inter-SemiBold.otf", 38 if few else 34), _font("JetBrainsMono-Regular.ttf", 27 if few else 24)
        used = sum(r[3] + r[4] for r in rows)
        for i, (name, detail) in enumerate(items):
            # rows level with the company mark stay left of it
            width = beside if used < 380 else wide
            part = [("item", _fit(name, fi, u(width - 34)), fi, 50 if few else 44, 30 if i == 0 else 14)]
            if detail:
                part += [("note", t, fm, 38 if few else 34, 0)
                         for t in _clip(_wrap_detail(detail, fm, u(width - 34)), 3, fm, u(width - 34))]
            rows += part
            used += sum(r[3] + r[4] for r in part)
        if more:
            put("note", ["+ %d more" % more], _font("Inter-Medium.otf", 30), 44, 14)
    return rows, sum(r[3] + r[4] for r in rows)


def render(company, color, headline, items, discovered, source, brand, more=0, subline=""):
    """items: list of (name, detail). Returns PNG bytes."""
    accent = _hex(color)
    light = _bright(accent)
    rows, need = _plan(company, headline, items, subline, more)
    top, foot = 196, 156                       # space for the top row and the footer
    height = max(H, int(top + need + 40 + foot))
    size = (OUT_W, u(height))

    # backdrop: near-black lit by the company colour
    img = Image.new("RGBA", size, BG + (255,))
    img.alpha_composite(_vgrad(size, _mix(BG, accent, 0.16), BG).convert("RGBA"))
    img.alpha_composite(_glow(size, (u(W - 290), u(420)), u(520), accent, 0.42))
    img.alpha_composite(_glow(size, (0, size[1]), u(420), accent, 0.20))
    img.alpha_composite(_grain(size, 0.03))

    # company-coloured bar down the left edge, with a glow
    bar_glow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(bar_glow).rectangle((0, 0, u(18), size[1]), fill=accent + (170,))
    img.alpha_composite(bar_glow.filter(ImageFilter.GaussianBlur(u(22))))
    img = img.convert("RGB")
    img.paste(_vgrad((u(14), size[1]), light, accent), (0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    # top row: what happened, who, when
    x, mid = u(PAD), u(108)
    f_badge, f_who, f_when = (_font("Inter-SemiBold.otf", 30), _font("Inter-SemiBold.otf", 36),
                              _font("Inter-Medium.otf", 30))
    label = _badge(headline, company)
    bw = f_badge.getlength(label) + u(48)
    d.rounded_rectangle((x, mid - u(31), x + bw, mid + u(31)), radius=u(16), fill=light + (255,))
    d.text((x + u(24), mid), label, font=f_badge, fill=_mix(accent, (0, 0, 0), 0.78) + (255,), anchor="lm")
    d.text((OUT_W - u(PAD), mid), discovered, font=f_when, fill=MUTED + (255,), anchor="rm")
    if company not in ("Other", "Tracker"):
        room = OUT_W - u(PAD) - f_when.getlength(discovered) - u(40) - (x + bw + u(26))
        d.text((x + bw + u(26), mid), _fit(company, f_who, room), font=f_who, fill=TEXT + (255,), anchor="lm")

    # company mark: glow, rings, shaded disc, logo
    space = height - top - foot
    cx, r = u(W - 290), u(150)
    cy = u(top + min(space, H - top - foot) / 2)
    base = img.convert("RGBA")
    base.alpha_composite(_glow(size, (cx, cy), r * 1.5, accent, 0.45))
    img = base.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    for ring, a in ((r + u(22), 90), (r + u(52), 40)):
        d.ellipse((cx - ring, cy - ring, cx + ring, cy + ring), outline=light + (a,), width=u(2))
    disc = _vgrad((2 * r, 2 * r), _mix(accent, (255, 255, 255), 0.18), _mix(accent, (0, 0, 0), 0.2))
    dmask = Image.new("L", (4 * r, 4 * r), 0)
    ImageDraw.Draw(dmask).ellipse((0, 0, 4 * r - 1, 4 * r - 1), fill=255)
    img.paste(disc, (cx - r, cy - r), dmask.resize((2 * r, 2 * r), Image.LANCZOS))
    logo = _logo(company)
    if logo is not None:
        ls = int(r * 1.15)
        logo = logo.resize((ls, ls), Image.LANCZOS)
        img.paste(logo, (cx - ls // 2, cy - ls // 2), logo)
    else:
        d.text((cx, cy), "?" if company == "Other" else company[:1].upper(),
               font=_font("InterDisplay-Bold.otf", 150), fill=(255, 255, 255, 255), anchor="mm")

    # content, centred between the top row and the footer
    y = u(top + max(0, (space - need) / 2))
    for kind, text, font, lh, gap in rows:
        y += u(gap)
        line_mid = y + u(lh) // 2
        if kind == "big":
            mask = Image.new("L", (int(font.getlength(text)) + u(20), u(lh * 1.3)), 0)
            ImageDraw.Draw(mask).text((0, mask.height // 2), text, font=font, fill=255, anchor="lm")
            fade = _vgrad(mask.size, (255, 255, 255), _mix(light, (255, 255, 255), 0.45))
            img.paste(fade, (x, line_mid - mask.height // 2), mask)
        elif kind == "item":
            d.ellipse((x + u(2), line_mid - u(6), x + u(14), line_mid + u(6)), fill=light + (255,))
            d.text((x + u(34), line_mid), text, font=font, fill=light + (255,), anchor="lm")
        else:
            left = u(34) if kind == "note" else 0
            fill = {"mono": light, "where": (222, 225, 231)}.get(kind, MUTED)
            d.text((x + left, line_mid), text, font=font, fill=fill + (255,), anchor="lm")
        y += u(lh)

    # footer: who runs the tracker, and the source
    fy = size[1] - u(128)
    d.line((x, fy, OUT_W - u(PAD), fy), fill=(255, 255, 255, 34), width=u(2))
    my, tx = fy + u(64), x
    av = _avatar(u(72))
    if av is not None:
        img.paste(av, (x, my - u(36)), av)
        tx = x + u(92)
    f_brand, f_src = _font("Inter-SemiBold.otf", 34), _font("Inter-Medium.otf", 30)
    d.text((tx, my), brand, font=f_brand, fill=(222, 225, 231, 255), anchor="lm")
    d.text((OUT_W - u(PAD), my), _fit("Source: " + source, f_src, u(620)), font=f_src,
           fill=MUTED + (255,), anchor="rm")

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
