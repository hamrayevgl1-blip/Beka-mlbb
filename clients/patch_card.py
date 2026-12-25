"""Patch o'zgarishlarining o'zbekcha jadvali: geroy portreti, kuchaydi/zaiflashdi belgisi, eski → yangi raqam.

Begona (ruscha) jadval ustiga yozilmaydi — hammasi noldan chiziladi, shuning uchun yozuvlar doim toza.
"""
import html
import io
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from clients import card, media

log = logging.getLogger("patch_card")

W, PAD, HEAD = 1080, 36, 250
MAX_HEROES, MAX_LINES = 9, 2
KINDS = {  # tartib ham shu: yangi, kuchaydi, o'zgardi, zaiflashdi
    "yangi": ("YANGI GEROY", (255, 205, 96)),
    "kuchaydi": ("KUCHAYDI ▲", (84, 214, 122)),
    "ozgardi": ("O'ZGARDI", (120, 180, 255)),
    "zaiflashdi": ("ZAIFLASHDI ▼", (255, 104, 98)),
}


def _short(old: str, new: str) -> tuple[str, str]:
    """Uzun formuladan faqat o'zgargan qismi qoladi: "100 (+60% hujum)" → "100 (+75% hujum)" = +60% → +75%."""
    split = re.compile(r"^(.*?)\s*\(\s*([^()]*)\)$")
    a, b = split.match(old), split.match(new)
    if a and b and a[1] != b[1] and a[2] == b[2]:
        old, new = a[1], b[1]
    elif a and b and a[1] == b[1]:
        old, new = a[2], b[2]
        pct = re.compile(r"^(\+?\s*[\d.]+%)\s*(.*)$")
        x, y = pct.match(old), pct.match(new)
        if x and y and x[2] == y[2]:
            old, new = x[1], y[1]
    return tuple(re.sub(r"\+\s+(?=[\d.]+%)", "+", v).replace("*", "×").strip() for v in (old, new))


def clean(changes) -> list[dict]:
    """Model qaytargan ro'yxatdan faqat to'liq va tushunarli qatorlarni qoldiradi."""
    rows, seen = [], set()
    for c in changes if isinstance(changes, list) else []:
        if not isinstance(c, dict):
            continue
        hero = str(c.get("hero") or "").strip()
        kind = str(c.get("kind") or "").strip().lower().replace("'", "").replace("‘", "").replace("ʻ", "")
        lines = []
        for ln in c.get("lines") or []:
            if isinstance(ln, dict) and str(ln.get("what") or "").strip():
                old, new = _short(str(ln.get("old") or "").strip(), str(ln.get("new") or "").strip())
                lines.append({"what": str(ln["what"]).strip(), "old": old, "new": new})
        if hero and hero.lower() not in seen and kind in KINDS and lines:
            seen.add(hero.lower())
            rows.append({"hero": hero, "kind": kind, "lines": lines[:MAX_LINES]})
    order = list(KINDS)
    return sorted(rows, key=lambda r: order.index(r["kind"]))[:MAX_HEROES]


def caption(rows: list[dict], patch: str, test_server: bool) -> str:
    """Jadval ostidagi matn — jadvaldagi ma'lumotning o'zidan tuziladi."""
    names = {k: ", ".join(r["hero"] for r in rows if r["kind"] == k) for k in KINDS}
    where = "Test serverda" if test_server else "Asosiy serverda"
    what = f"{patch} patch" if patch else "yangi balans"
    out = [f"🔥 <b>{where} {what}: kimda nima o'zgardi?</b>"]
    lines = [f"{icon} <b>{label}:</b> {names[k]}" for k, icon, label in (
        ("yangi", "🆕", "Yangi geroy"), ("kuchaydi", "🟢", "Kuchaydi"),
        ("ozgardi", "🔵", "O'zgardi"), ("zaiflashdi", "🔴", "Zaiflashdi")) if names[k]]
    out.append("\n".join(lines))
    plain = [f"• <b>{r['hero']}:</b> {html.escape(ln['what'], quote=False)}"
             for r in rows for ln in r["lines"] if not ln["new"]][:3]
    if plain:
        out.append("\n".join(plain))
    out.append("Aniq raqamlar rasmda: chapda eskisi, o'ngda yangisi.")
    if test_server:
        out.append("<blockquote>Bu hali test server, asosiy serverga chiqquncha o'zgarishi mumkin.</blockquote>")
    return "\n\n".join(out)


def _portrait(hero: str) -> bytes | None:
    try:
        hit = media.wiki_file_url(f"{hero}.png")
        url = hit[0] if hit else media.wiki_splash(hero)
        return media.download(url, max_mb=10)[0] if url else None
    except Exception as e:
        log.warning("Portret topilmadi (%s): %s", hero, e)
        return None


def _wrap(d, text: str, font, width: int, limit: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if cur and d.textlength(f"{cur} {word}", font=font) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    if len(lines) > limit:
        lines = lines[:limit]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    return lines


def make(title: str, subtitle: str, rows: list[dict], art: bytes | None = None) -> bytes:
    """rows — clean() natijasi. art — sarlavha ortidagi geroy arti (bo'lmasa oddiy fon)."""
    from PIL import Image, ImageDraw, ImageFilter
    font = card._fonts()
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    f_name, f_tag, f_what, f_num = font(36), font(20), font(25, bold=False), font(30)
    tx, tw = 520, W - PAD - 24 - 520

    blocks = []
    for r in rows:
        parts, h = [], 0
        for ln in r["lines"]:
            what = _wrap(probe, ln["what"], f_what, tw, 2 if ln["new"] else 3)
            # bir qatorga sig'masa, eski va yangi qiymat ustma-ust yoziladi
            stacked = bool(ln["old"]) and probe.textlength(f"{ln['old']}  →  {ln['new']}", font=font(24)) > tw
            values = [(ln["old"], ""), ("→  ", ln["new"])] if stacked else [
                (f"{ln['old']}  →  " if ln["old"] else "", ln["new"])] if ln["new"] else []
            parts.append((what, values))
            h += 32 * len(what) + 42 * len(values) + 8
        blocks.append((r, parts, h, max(136, h + 28)))
    height = HEAD + sum(b[3] + 14 for b in blocks) + 22

    canvas = card._background(W, height)
    if art:
        try:
            src = Image.open(io.BytesIO(art)).convert("RGB")
            scale = max(W / src.width, HEAD / src.height)
            src = src.resize((round(src.width * scale), round(src.height * scale)), Image.LANCZOS)
            top = max(0, min(src.height - HEAD, int(src.height * 0.12)))
            left = (src.width - W) // 2
            src = src.crop((left, top, left + W, top + HEAD)).filter(ImageFilter.GaussianBlur(1))
            mask = Image.new("L", (W, HEAD))
            md = ImageDraw.Draw(mask)
            for y in range(HEAD):  # pastga qarab fonga singib ketadi
                md.line((0, y, W, y), fill=int(150 * (1 - (y / HEAD) ** 2)))
            canvas.paste(src, (0, 0), mask)
        except Exception as e:
            log.warning("Sarlavha arti joylanmadi: %s", e)
    d = ImageDraw.Draw(canvas)

    size = 84
    while d.textlength(title, font=font(size)) > W - 2 * PAD and size > 40:
        size -= 4
    d.text((W / 2, 98), title, font=font(size), fill=(255, 255, 255), anchor="mm", stroke_width=5, stroke_fill=(14, 10, 30))
    d.text((W / 2, 184), subtitle, font=font(34), fill=(255, 214, 120), anchor="mm", stroke_width=4, stroke_fill=(14, 10, 30))

    with ThreadPoolExecutor(3) as pool:
        portraits = list(pool.map(_portrait, [r["hero"] for r in rows]))
    y = HEAD
    for (r, parts, h, row_h), por in zip(blocks, portraits):
        label, color = KINDS[r["kind"]]
        d.rounded_rectangle((PAD, y, W - PAD, y + row_h), radius=24, fill=(24, 19, 50), outline=(70, 58, 118), width=2)
        d.rounded_rectangle((PAD, y + 18, PAD + 8, y + row_h - 18), radius=4, fill=color)
        px, py = PAD + 26, y + (row_h - 108) // 2
        pic = card._portrait(por, (108, 108))
        if pic:
            canvas.alpha_composite(pic, (px, py))
        else:
            d.rounded_rectangle((px, py, px + 108, py + 108), radius=28, fill=(60, 50, 100))
            d.text((px + 54, py + 54), r["hero"][0].upper(), font=font(56), fill=color, anchor="mm")
        d.rounded_rectangle((px, py, px + 108, py + 108), radius=28, outline=color, width=3)
        name, s = r["hero"], 36
        while d.textlength(name, font=font(s)) > tx - px - 150 and s > 20:
            s -= 2
        mid = y + row_h // 2
        d.text((px + 130, mid - 24), name, font=font(s), fill=(255, 255, 255), anchor="lm")
        tag_w = d.textlength(label, font=f_tag)
        d.rounded_rectangle((px + 130, mid + 6, px + 154 + tag_w, mid + 40), radius=12, fill=color)
        d.text((px + 142, mid + 23), label, font=f_tag, fill=(18, 14, 34), anchor="lm")
        ty = y + (row_h - h) // 2 + 4
        for what, values in parts:
            for line in what:
                d.text((tx, ty), line, font=f_what, fill=(206, 200, 236))
                ty += 32
            for before, new in values:
                s = 30
                while d.textlength(before + new, font=font(s)) > tw and s > 12:
                    s -= 1
                f = font(s)
                d.text((tx, ty + 19), before, font=f, fill=(165, 158, 196), anchor="lm")
                d.text((tx + d.textlength(before, font=f), ty + 19), new, font=f, fill=color, anchor="lm")
                ty += 42
            ty += 8
        y += row_h + 14

    out = io.BytesIO()
    canvas.convert("RGB").save(out, "JPEG", quality=95)
    return out.getvalue()
