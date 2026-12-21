"""Kichik rasmni (predmet ikonkasi, portret) 1080x1080 kartochkaga joylaydi. AI ishlatilmaydi."""
import io
import logging

log = logging.getLogger("card")

SIZE = 1080


def make_card(image: bytes, title: str = "", footer: str = "") -> tuple[bytes, str] | None:
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except ImportError:
        log.warning("Pillow o'rnatilmagan — rasm o'z holicha yuboriladi")
        return None
    try:
        src = Image.open(io.BytesIO(image)).convert("RGBA")
    except Exception as e:
        log.warning("Rasmni ochib bo'lmadi: %s", e)
        return None

    # fon: to'q ko'k-binafsha gradient
    bg = Image.new("RGB", (SIZE, SIZE))
    px = bg.load()
    for y in range(SIZE):
        for x in range(SIZE):
            d = ((x - SIZE / 2) ** 2 + (y - SIZE * 0.42) ** 2) ** 0.5 / (SIZE * 0.75)
            t = min(1.0, d)
            px[x, y] = (int(48 - 36 * t), int(30 - 22 * t), int(92 - 70 * t))

    target = 560 if max(src.size) < 400 else 760
    scale = target / max(src.size)
    icon = src.resize((max(1, int(src.width * scale)), max(1, int(src.height * scale))), Image.LANCZOS)
    pos = ((SIZE - icon.width) // 2, int(SIZE * 0.42 - icon.height / 2))

    # yorug'lik (glow)
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    r = int(target * 0.62)
    cx, cy = SIZE // 2, int(SIZE * 0.42)
    gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 196, 80, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(glow)
    canvas.alpha_composite(icon, pos)

    draw = ImageDraw.Draw(canvas)
    def font(size):
        for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "arialbd.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
        return ImageFont.load_default(size=size)
    if title:
        f = font(64)
        w = draw.textlength(title, font=f)
        while w > SIZE - 80 and f.size > 30:
            f = font(f.size - 4); w = draw.textlength(title, font=f)
        draw.text(((SIZE - w) / 2, SIZE * 0.80), title, font=f, fill=(255, 236, 190))
    if footer:
        f = font(36)
        w = draw.textlength(footer, font=f)
        draw.text(((SIZE - w) / 2, SIZE * 0.91), footer, font=f, fill=(255, 214, 120))

    out = io.BytesIO()
    canvas.convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue(), "image/jpeg"


# ---------------- Statistika infografikasi ----------------
def _fonts():
    from PIL import ImageFont

    def font(size, bold=True):
        names = (["DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "arialbd.ttf"]
                 if bold else ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"])
        for n in names:
            try:
                return ImageFont.truetype(n, size)
            except OSError:
                continue
        return ImageFont.load_default(size=size)
    return font


def _background(w, h):
    from PIL import Image
    bg = Image.new("RGB", (w, h))
    px = bg.load()
    for y in range(h):
        for x in range(w):
            t = min(1.0, (((x - w * 0.5) ** 2 + (y - h * 0.3) ** 2) ** 0.5) / (w * 0.85))
            px[x, y] = (int(40 - 30 * t), int(26 - 20 * t), int(80 - 62 * t))
    return bg.convert("RGBA")


def _portrait(img_bytes, size):
    """Portretni yumaloq burchakli kvadratga kesadi."""
    from PIL import Image, ImageDraw
    w, h = size
    if not img_bytes:
        return None
    try:
        src = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    except Exception:
        return None
    scale = max(w / src.width, h / src.height)
    src = src.resize((int(src.width * scale) + 1, int(src.height * scale) + 1), Image.LANCZOS)
    left, top = (src.width - w) // 2, max(0, int((src.height - h) * 0.15))
    src = src.crop((left, top, left + w, top + h))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=28, fill=255)
    src.putalpha(mask)
    return src


def make_stat_card(title: str, subtitle: str, panels: list[dict], bars_title: str = "",
                   bars: list[tuple[str, float]] | None = None, footer: str = "",
                   bar_unit: str = "%") -> tuple[bytes, str] | None:
    """panels: [{"label","color":(r,g,b),"hero","value","note","image":bytes}] — 2 ta panel.
    bars: [(geroy, foiz)] — pastdagi gorizontal diagramma."""
    try:
        from PIL import ImageDraw
    except ImportError:
        return None
    W = H = 1080
    font = _fonts()
    canvas = _background(W, H)
    d = ImageDraw.Draw(canvas)

    def center(text, y, f, fill):
        d.text(((W - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)

    center(title.upper(), 38, font(54), (255, 232, 170))
    center(subtitle, 108, font(28, bold=False), (190, 180, 230))

    pw, ph, gap = 470, 560, 40
    x0 = (W - 2 * pw - gap) // 2
    for i, p in enumerate(panels[:2]):
        x, y = x0 + i * (pw + gap), 170
        col = p.get("color", (255, 200, 80))
        d.rounded_rectangle((x, y, x + pw, y + ph), radius=34, fill=(20, 16, 44, 235), outline=col, width=4)
        lab = font(30)
        d.rounded_rectangle((x + 30, y + 24, x + pw - 30, y + 74), radius=22, fill=col)
        lt = p["label"].upper()
        d.text((x + (pw - d.textlength(lt, font=lab)) / 2, y + 32), lt, font=lab, fill=(20, 14, 30))
        por = _portrait(p.get("image"), (300, 300))
        if por:
            canvas.alpha_composite(por, (x + (pw - 300) // 2, y + 96))
        else:
            d.rounded_rectangle((x + (pw - 300) // 2, y + 96, x + (pw + 300) // 2, y + 396), radius=28,
                                fill=(60, 50, 100))
        name = font(42)
        nt = p["hero"]
        d.text((x + (pw - d.textlength(nt, font=name)) / 2, y + 404), nt, font=name, fill=(255, 255, 255))
        big = font(76)
        vt = p["value"]
        d.text((x + (pw - d.textlength(vt, font=big)) / 2, y + 450), vt, font=big, fill=col)
        small = font(24, bold=False)
        st = p.get("note", "")
        d.text((x + (pw - d.textlength(st, font=small)) / 2, y + 528), st, font=small, fill=(200, 195, 230))

    if bars:
        by = 760
        d.text((x0, by), bars_title.upper(), font=font(30), fill=(255, 232, 170))
        mx = max(v for _, v in bars) or 1
        bw = W - 2 * x0 - 360
        for j, (hero, val) in enumerate(bars[:3]):
            yy = by + 52 + j * 66
            d.text((x0, yy + 4), hero, font=font(30), fill=(255, 255, 255))
            d.rounded_rectangle((x0 + 220, yy, x0 + 220 + bw, yy + 44), radius=22, fill=(52, 42, 92))
            fillw = max(44, int(bw * val / mx))
            d.rounded_rectangle((x0 + 220, yy, x0 + 220 + fillw, yy + 44), radius=22,
                                fill=(239, 83, 80) if j == 0 else (255, 140, 90))
            label = f"{val:.2f}%" if bar_unit == "%" else f"{int(val)} {bar_unit}"
            d.text((x0 + 230 + bw, yy + 4), label, font=font(30), fill=(255, 220, 200))
    if footer:
        center(footer, H - 58, font(32), (255, 214, 120))

    out = io.BytesIO()
    canvas.convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue(), "image/jpeg"


# ---------------- Sobitiya (event) e'loni ----------------
def make_event_card(date_title: str, date_sub: str, rows_title: str, rows_sub: str,
                    rows: list[tuple[str, str]], event_name: str, event_dates: str,
                    hero_image: bytes | None, footer: str = "", focus_x: float = 0.5) -> tuple[bytes, str] | None:
    """rows: [(mukofot, shart)] masalan ("1 token", "O'yinga kirganingiz uchun")."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return None
    W, H = 1080, 1350
    font = _fonts()
    canvas = _background(W, H)
    left_w = 470

    # chap tomonda geroy rasmi (tik kesilgan)
    if hero_image:
        try:
            src = Image.open(io.BytesIO(hero_image)).convert("RGBA")
            scale = H / src.height
            src = src.resize((int(src.width * scale), H), Image.LANCZOS)
            cx = int(src.width * focus_x)
            src = src.crop((max(0, cx - left_w // 2), 0, max(0, cx - left_w // 2) + left_w, H))
            fade = Image.new("L", (left_w, H), 255)
            fd = ImageDraw.Draw(fade)
            for i in range(140):
                fd.line((left_w - 140 + i, 0, left_w - 140 + i, H), fill=int(255 * (1 - i / 140)))
            src.putalpha(fade)
            canvas.alpha_composite(src, (0, 0))
        except Exception as e:
            log.warning("Geroy rasmi joylanmadi: %s", e)
    d = ImageDraw.Draw(canvas)
    gold, cream = (255, 205, 96), (255, 240, 205)

    # sana bloki (chap tepada)
    d.rounded_rectangle((24, 24, 452, 156), radius=20, fill=(14, 10, 30, 230), outline=gold, width=4)
    f = font(58)
    d.text((24 + (428 - d.textlength(date_title, font=f)) / 2, 36), date_title, font=f, fill=cream)
    f = font(26)
    d.text((24 + (428 - d.textlength(date_sub, font=f)) / 2, 110), date_sub, font=f, fill=gold)

    # sobitiya nomi (chap pastda)
    d.rounded_rectangle((24, H - 190, 452, H - 70), radius=20, fill=(14, 10, 30, 235), outline=gold, width=4)
    f = font(40)
    while d.textlength(event_name, font=f) > 400 and f.size > 24:
        f = font(f.size - 2)
    d.text((24 + (428 - d.textlength(event_name, font=f)) / 2, H - 176), event_name, font=f, fill=cream)
    f = font(24)
    d.text((24 + (428 - d.textlength(event_dates, font=f)) / 2, H - 116), event_dates, font=f, fill=gold)

    # o'ng tomon: shartlar ro'yxati
    rx, rw = 490, W - 490 - 24
    d.rounded_rectangle((rx, 24, rx + rw, 132), radius=20, fill=gold)
    f = font(36)
    d.text((rx + (rw - d.textlength(rows_title, font=f)) / 2, 34), rows_title, font=f, fill=(30, 18, 10))
    f = font(26)
    d.text((rx + (rw - d.textlength(rows_sub, font=f)) / 2, 88), rows_sub, font=f, fill=(70, 30, 10))
    n = len(rows)
    top, bottom = 150, H - 70
    rh = min(120, (bottom - top) // max(1, n))
    for i, (reward, cond) in enumerate(rows):
        y = top + i * rh
        d.rounded_rectangle((rx, y + 6, rx + rw, y + rh - 6), radius=16, fill=(16, 12, 36, 235),
                            outline=(200, 160, 80), width=2)
        d.rounded_rectangle((rx + 12, y + 14, rx + 132, y + rh - 14), radius=12, fill=(255, 205, 96))
        num, _, unit = reward.partition(" ")
        fn, fu = font(46), font(20)
        d.text((rx + 72 - d.textlength(num, font=fn) / 2, y + rh / 2 - 38), num, font=fn, fill=(40, 20, 8))
        d.text((rx + 72 - d.textlength(unit.upper(), font=fu) / 2, y + rh / 2 + 14), unit.upper(), font=fu,
               fill=(90, 45, 10))
        fc = font(25, bold=False)
        words, lines, cur = cond.split(), [], ""
        for w in words:
            if d.textlength((cur + " " + w).strip(), font=fc) > rw - 170:
                lines.append(cur); cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        ty = y + rh / 2 - 15 * len(lines)
        for ln in lines[:2]:
            d.text((rx + 150, ty), ln, font=fc, fill=(255, 255, 255)); ty += 30

    if footer:
        f = font(32)
        d.text(((W - d.textlength(footer, font=f)) / 2, H - 52), footer, font=f, fill=gold)
    out = io.BytesIO()
    canvas.convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue(), "image/jpeg"
