"""3-agent: post uchun rasmni internetdan topadi (generatsiya qilmaydi).

Tartib: media/<mavzu>.png → MLBB Wiki → media/default.png (kanal standart rasmi).
Post doim rasm bilan chiqadi.
"""
import logging

import io

from clients import card, media
from config import settings

log = logging.getLogger("agent3.image")


def default_image() -> tuple[bytes, str, str] | None:
    p = media.local_file("default", media.IMAGE_EXT)
    if p:
        log.info("Standart rasm ishlatiladi: %s", p.name)
        return p.read_bytes(), media.MIME[p.suffix.lower()], "default"
    log.warning("media/default.png yo'q — standart rasm qo'ying!")
    return None


def _maybe_card(data: bytes, mime: str, title: str) -> tuple[bytes, str]:
    """Kichik rasm (ikonka/portret) — kartochkaga joylanadi; katta splash — o'z holicha."""
    try:
        from PIL import Image
        w, h = Image.open(io.BytesIO(data)).size
    except Exception:
        return data, mime
    if max(w, h) >= 600:
        if mime not in ("image/jpeg", "image/png"):  # webp va boshqalar — JPEG ga
            buf = io.BytesIO()
            Image.open(io.BytesIO(data)).convert("RGB").save(buf, "JPEG", quality=92)
            return buf.getvalue(), "image/jpeg"
        return data, mime
    made = card.make_card(data, title, settings.IMAGE_FOOTER)
    return made if made else (data, mime)


def run(topic_name: str, title: str = "") -> tuple[bytes, str, str] | None:
    """(baytlar, mime, manba) — manba: 'local' | 'wiki' | 'default'."""
    local = media.local_file(topic_name, media.IMAGE_EXT)
    if local:
        log.info("Lokal rasm ishlatiladi: %s", local.name)
        return local.read_bytes(), media.MIME[local.suffix.lower()], "local"
    try:
        url = media.wiki_page_image(topic_name)
        if url:
            data, mime = media.download(url, max_mb=10)
            if mime.startswith("image/"):
                data, mime = _maybe_card(data, mime, title or topic_name)
                log.info("Wiki rasm tayyor: %d KB", len(data) // 1024)
                return data, mime, "wiki"
        log.info("Internetdan rasm topilmadi")
    except Exception as e:
        log.warning("Rasm qidirishda xato: %s", e)
    return default_image()


def infographic(spec: dict) -> tuple[bytes, str, str] | None:
    """Statistika posti uchun infografika: geroylar portreti + foizlar + top-3 diagramma."""
    def portrait(hero: str) -> bytes | None:
        try:
            hit = media.wiki_file_url(f"{hero}.png")
            url = hit[0] if hit else media.wiki_best_image(hero)
            return media.download(url, max_mb=10)[0] if url else None
        except Exception as e:
            log.warning("Portret topilmadi (%s): %s", hero, e)
            return None
    panels = [{**p, "image": portrait(p["hero"])} for p in spec["panels"]]
    made = card.make_stat_card(spec["title"], spec.get("subtitle", ""), panels, spec.get("bars_title", ""),
                               [tuple(b) for b in spec.get("bars", [])], settings.IMAGE_FOOTER,
                               spec.get("bar_unit", "%"))
    if made:
        log.info("Infografika tayyor: %d KB", len(made[0]) // 1024)
        return made[0], made[1], "infographic"
    return None
