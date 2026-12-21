"""4-agent: kerak bo'lganda audio topadi (generatsiya qilmaydi).

Avval media/ papkadagi qo'lda qo'yilgan audio (masalan, o'zingiz yozgan ovozli maslahat),
bo'lmasa MLBB Wiki dagi audio (masalan, geroy ovoz satrlari). Topilmasa — audiosiz.
"""
import logging

from clients import media

log = logging.getLogger("agent4.audio")


def run(topic_name: str) -> tuple[bytes, str, str] | None:
    """(baytlar, mime, fayl_nomi) yoki None."""
    local = media.local_file(topic_name, media.AUDIO_EXT)
    if local:
        log.info("Lokal audio ishlatiladi: %s", local.name)
        return local.read_bytes(), media.MIME[local.suffix.lower()], local.name
    try:
        urls = media.wiki_audio_files(topic_name, limit=1)
        if not urls:
            log.info("Audio topilmadi — post audiosiz chiqadi")
            return None
        data, mime = media.download(urls[0], max_mb=20)
        name = urls[0].split("/revision")[0].rsplit("/", 1)[-1]
        log.info("Audio yuklandi: %s (%d KB)", name, len(data) // 1024)
        return data, mime, name
    except Exception as e:
        log.warning("Audio qidirishda xato (audiosiz chiqadi): %s", e)
        return None
