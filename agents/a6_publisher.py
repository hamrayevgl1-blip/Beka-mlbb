"""6-agent: admin bot orqali kanalga postni chiqaradi — rasm va matn doim bitta xabarda."""
import logging

from clients import telegram
from config import settings

log = logging.getLogger("agent6.publisher")


def run(post: dict, image: tuple | None, audio: tuple[bytes, str, str] | None,
        chat_id: str | None = None) -> dict:
    chat_id = chat_id or settings.CHANNEL_ID
    log.info("Post chiqarilmoqda: %s", chat_id)

    if image:
        data, mime = image[0], image[1]
        ext = "jpg" if "jpeg" in mime else mime.split("/")[-1]
        main_msg = telegram.send_photo(chat_id, data, post["post_html"], filename=f"post.{ext}")
    else:  # faqat admin'ga qoralama yuborishda bo'lishi mumkin
        main_msg = telegram.send_message(chat_id, post["post_html"])

    audio_msg = None
    if audio:
        data, mime, filename = audio
        audio_msg = telegram.send_audio(chat_id, data, filename, mime, title=post["title"],
                                        performer=settings.CHANNEL_NAME)
    log.info("Post chiqdi ✅ (message_id=%s)", main_msg.get("message_id"))
    return {"chat_id": chat_id, "photo_message_id": main_msg.get("message_id"),
            "audio_message_id": audio_msg.get("message_id") if audio_msg else None}
