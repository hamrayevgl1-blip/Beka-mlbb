"""Afishadagi inglizcha/ruscha katta yozuvni o'zbekchaga almashtirish va brend chizig'i."""
import io
import logging

from PIL import Image, ImageDraw, ImageFont

from clients import gemini

log = logging.getLogger("poster")

BRAND = "BekaMLBB   •   Donat: @BekDonatbot"

FIND = """Bu Mobile Legends afishasi. Undagi KATTA sarlavha yozuvlarini top (logotip, kichik matn,
o'yin interfeysi va skrinshot matnlari kerak emas). Har bir qator uchun alohida blok:
box — [ymin, xmin, ymax, xmax] 0..1000 shkalada, yozuvni to'liq qamrasin;
uz — yozuvning O'ZBEKCHA (lotin) tarjimasi, BOSH HARFLARDA. Inglizcha jumlani o'zicha qaytarma!
Misollar: "WORLD CHAMPIONSHIP" -> "JAHON CHEMPIONATI", "EVENTS PREVIEW" -> "EVENTLAR PREVYUSI",
"NEW SEASON" -> "YANGI MAVSUM", "COMING SOON" -> "TEZ KUNDA". Faqat M8, event, skin, battle pass va nomlar qoladi;
plain — yozuv ortidagi fon to'q va deyarli bir tekis bo'lsa true (qahramon/effekt ustida bo'lsa false).
Javob FAQAT JSON: {"blocks": [{"box": [0,0,0,0], "uz": "...", "plain": true}]}"""

VERIFY = """Afishadagi yozuv almashtirildi. Eski yozuv qoldiqlari, dog', ustma-ust tushgan yoki kesilgan harflar
ko'rinyaptimi? Javob FAQAT JSON: {"broken": true yoki false}"""


def _font(serif: bool, size: int):
    names = (["DejaVuSerif-Bold.ttf", "georgiab.ttf"] if serif else ["DejaVuSans-Bold.ttf", "arialbd.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _jpeg(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95)
    return out.getvalue()


def _ask(prompt: str, image: bytes) -> dict:
    return gemini.parse_json(gemini.generate_text(prompt, json_mode=True, temperature=0,
                                                  images=[(image, "image/jpeg")]))


def _replace(im: Image.Image, blocks: list[dict]) -> Image.Image | None:
    """Faqat to'q, tekis fondagi yozuvlar almashtiriladi; aks holda None (asl rasm qoladi)."""
    import cv2
    import numpy as np

    pixels = np.array(im)
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    mask = np.zeros(gray.shape, np.uint8)
    places = []
    for b in blocks:
        y0, x0, y1, x1 = (int(v) for v in b["box"])
        x0, x1 = x0 * im.width // 1000, x1 * im.width // 1000
        y0, y1 = y0 * im.height // 1000, y1 * im.height // 1000
        if abs((x0 + x1) / 2 - im.width / 2) < im.width * 0.1 and x1 - x0 > im.width * 0.4:
            # markazdagi sarlavha: model qutisi tor bo'lsa chetki harflar qolib ketmasin
            x0, x1 = min(x0, im.width // 25), max(x1, im.width - im.width // 25)
        pad = max(6, (y1 - y0) // 6)
        x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)
        area = gray[y0:y1, x0:x1]
        if not b.get("plain") or not str(b.get("uz", "")).strip() or area.size == 0:
            return None
        base = float(np.median(area))
        text = area.astype(float) - base > 40
        if base > 90 or text.mean() > 0.55:
            return None
        mask[y0:y1, x0:x1] = text.astype(np.uint8) * 255
        ys, xs = np.nonzero(text)
        if not len(ys):
            return None
        places.append((str(b["uz"]).strip(), y0 + int(ys.min()), y0 + int(ys.max()),
                       tuple(int(v) for v in np.percentile(pixels[y0:y1, x0:x1][text], 75, axis=0))))

    mask = cv2.dilate(mask, np.ones((11, 11), np.uint8))
    out = Image.fromarray(cv2.inpaint(pixels, mask, 8, cv2.INPAINT_TELEA))
    d = ImageDraw.Draw(out)
    for text, top, bottom, color in places:
        height = bottom - top
        serif = height > im.height * 0.045
        size = max(14, int(height * 1.2))
        font = _font(serif, size)
        while font.getlength(text) > im.width * 0.9 and size > 14:
            size -= 2
            font = _font(serif, size)
        y = (top + bottom) // 2
        d.text((im.width // 2 + 2, y + 3), text, font=font, fill=(0, 0, 0), anchor="mm")
        d.text((im.width // 2, y), text, font=font, fill=color, anchor="mm")
    return out


def localize(image: bytes) -> bytes:
    im = Image.open(io.BytesIO(image)).convert("RGB")
    if im.width < 1400:
        im = im.resize((1440, round(im.height * 1440 / im.width)), Image.LANCZOS)
    try:
        blocks = _ask(FIND, _jpeg(im)).get("blocks", [])
        if blocks:
            edited = _replace(im, blocks)
            if edited is not None and not _ask(VERIFY, _jpeg(edited)).get("broken", True):
                return _jpeg(edited)
            log.info("Yozuv toza almashmadi — asl rasm qoldirildi")
    except Exception as e:
        log.warning("Rasm tarjimasi o'tkazib yuborildi: %s", e)
    return _jpeg(im)


def brand(image: bytes) -> bytes:
    """Rasm ostiga (san'atni yopmasdan) kanal va donat bot nomi."""
    im = Image.open(io.BytesIO(image)).convert("RGB")
    bar = max(44, im.width // 14)
    out = Image.new("RGB", (im.width, im.height + bar), (16, 12, 28))
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    d.rectangle((0, im.height, im.width, im.height + 3), fill=(255, 205, 96))
    size = int(bar * 0.45)
    d.text((im.width // 2, im.height + bar // 2 + 2), BRAND, font=_font(False, size),
           fill=(255, 226, 160), anchor="mm")
    return _jpeg(out)
