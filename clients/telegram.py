"""Telegram Bot API: rasm, audio va matn yuborish."""
import json
import logging
import time

import requests

from config import settings

log = logging.getLogger("telegram")


def _api(method: str, data: dict | None = None, files: dict | None = None, retries: int = 3,
         timeout: int = 120) -> dict | list | bool:
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}"
    for attempt in range(retries):
        try:
            r = requests.post(url, data=data, files=files, timeout=timeout)
            payload = r.json()
        except (requests.RequestException, ValueError) as e:
            if attempt == retries - 1:
                raise RuntimeError(f"Telegram bilan aloqa yo'q: {e}") from e
            time.sleep(5)
            continue
        if payload.get("ok"):
            return payload["result"]
        retry_after = payload.get("parameters", {}).get("retry_after")
        if retry_after and attempt < retries - 1:
            time.sleep(int(retry_after) + 1)
            continue
        raise RuntimeError(f"Telegram {method} xato: {payload.get('description')}")
    raise RuntimeError(f"Telegram {method} bajarilmadi")


def send_message(chat_id: str, text: str, html: bool = True) -> dict:
    data = {"chat_id": chat_id, "text": text[:4096], "disable_web_page_preview": "true"}
    if html:
        data["parse_mode"] = "HTML"
    return _api("sendMessage", data)


def send_photo(chat_id: str, image: bytes, caption: str, filename: str = "post.png",
               buttons: list[list[tuple[str, str]]] | None = None) -> dict:
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    if buttons:
        data["reply_markup"] = _keyboard(buttons)
    return _api("sendPhoto", data, {"photo": (filename, image)})


def send_video(chat_id: str, video: str, caption: str,
               buttons: list[list[tuple[str, str]]] | None = None) -> dict:
    """video — Telegram file_id."""
    data = {"chat_id": chat_id, "video": video, "caption": caption, "parse_mode": "HTML",
            "supports_streaming": "true"}
    if buttons:
        data["reply_markup"] = _keyboard(buttons)
    return _api("sendVideo", data)


def video_file_id(post_id: str) -> str | None:
    """Ochiq kanaldagi videoning file_id si ("kanal/123"). Hajmi katta videolar ham olinadi, chunki fayl
    yuklab olinmaydi: post admin'ga ovozsiz yuborilib, file_id olingach darhol o'chiriladi."""
    channel, _, number = post_id.partition("/")
    tries = [("sendVideo", {"video": f"https://t.me/{post_id}"}),
             ("forwardMessage", {"from_chat_id": f"@{channel}", "message_id": number})]
    for method, data in tries:
        try:
            msg = _api(method, {"chat_id": settings.ADMIN_CHAT_ID, "disable_notification": "true", **data})
        except RuntimeError as e:
            log.warning("Video olinmadi (%s, %s): %s", post_id, method, e)
            continue
        try:
            _api("deleteMessage", {"chat_id": settings.ADMIN_CHAT_ID, "message_id": msg["message_id"]}, retries=1)
        except RuntimeError:
            pass
        if msg.get("video"):
            log.info("Video olindi (%s, %s): %s s", post_id, method, msg["video"].get("duration"))
            return msg["video"]["file_id"]
    return None


def _keyboard(buttons: list[list[tuple[str, str]]]) -> str:
    return json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                           for row in buttons]})


def remove_buttons(chat_id: str, message_id: int) -> None:
    try:
        _api("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message_id,
                                        "reply_markup": json.dumps({"inline_keyboard": []})}, retries=1)
    except Exception:
        pass


def get_updates(offset: int | None = None, timeout: int = 0) -> list[dict]:
    data = {"timeout": timeout,
            "allowed_updates": json.dumps(["callback_query", "message", "chat_join_request"])}
    if offset is not None:
        data["offset"] = offset
    return _api("getUpdates", data, timeout=timeout + 30) or []


def approve_join(chat_id, user_id) -> bool:
    try:
        _api("approveChatJoinRequest", {"chat_id": chat_id, "user_id": user_id}, retries=2)
        return True
    except Exception as e:
        return "HIDE_REQUESTER_MISSING" in str(e) or "USER_ALREADY_PARTICIPANT" in str(e)


def answer_callback(callback_id: str, text: str = "") -> None:
    try:
        _api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text}, retries=1)
    except Exception:
        pass


def send_audio(chat_id: str, audio: bytes, filename: str, mime: str, title: str, performer: str,
               caption: str = "") -> dict:
    data = {"chat_id": chat_id}
    if caption:
        data.update(caption=caption, parse_mode="HTML")
    if mime in ("audio/mpeg", "audio/mp4"):  # Telegram pleyerida chiqadi
        data.update(title=title[:64], performer=performer[:64])
        return _api("sendAudio", data, {"audio": (filename, audio, mime)})
    return _api("sendDocument", data, {"document": (filename, audio, mime)})


def notify_admin(text: str) -> None:
    """Admin'ga xabar. Xato bo'lsa jim o'tadi — asosiy jarayonni to'xtatmaydi."""
    if not (settings.ADMIN_CHAT_ID and settings.TELEGRAM_BOT_TOKEN):
        return
    try:
        send_message(settings.ADMIN_CHAT_ID, text, html=False)
    except Exception:
        pass
