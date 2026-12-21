"""Gemini API (REST) uchun yengil klient: matn, Google qidiruv, JSON, rasm tahlili."""
import base64
import json
import re
import time

import logging

import requests

from config import settings

log = logging.getLogger("gemini")

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class QuotaError(RuntimeError):
    """Kalit kvotasi tugagan yoki funksiya (masalan, Google qidiruv) tarifga kirmaydi."""


def _call(model: str, body: dict, timeout: int = 180, retries: int = 4) -> dict:
    url = f"{BASE_URL}/{model}:generateContent"
    headers = {"x-goog-api-key": settings.GEMINI_API_KEY, "Content-Type": "application/json"}
    for attempt in range(retries):
        try:
            r = requests.post(url, headers=headers, json=body, timeout=timeout)
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise RuntimeError(f"Gemini bilan aloqa yo'q: {e}") from e
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code == 429 and "quota" in r.text.lower():
            raise QuotaError(f"Gemini ({model}) kvota: {r.text[:300]}")
        if r.status_code in RETRY_STATUSES and attempt < retries - 1:
            time.sleep(8 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini ({model}) xato {r.status_code}: {r.text[:600]}")
        return r.json()
    raise RuntimeError("Gemini javob bermadi")


_exhausted: set[str] = set()


def _models() -> list[str]:
    chain = [settings.GEMINI_TEXT_MODEL] + [m.strip() for m in settings.GEMINI_FALLBACK_MODELS.split(",") if m.strip()]
    return [m for m in dict.fromkeys(chain) if m not in _exhausted]


def _call_text(body: dict, search: bool = False) -> dict:
    """Matn modellari zanjiri: kvota tugasa — keyingi model."""
    last = None
    for model in _models():
        try:
            return _call(model, body)
        except QuotaError as e:
            if search:          # qidiruv kvotasi — modelni almashtirish yordam bermaydi
                raise
            log.warning("%s kunlik limiti tugadi — keyingi modelga o'tilmoqda", model)
            _exhausted.add(model)
            last = e
        except RuntimeError as e:   # 503 (band) va boshqa xatolar — keyingi modelni sinash
            if search:
                raise
            log.warning("%s ishlamadi (%s) — keyingi modelga o'tilmoqda", model, str(e)[:80])
            last = e
    raise last or QuotaError("Barcha Gemini modellarining bugungi limiti tugadi")


def _parts(resp: dict) -> list:
    candidates = resp.get("candidates") or []
    if not candidates:
        reason = resp.get("promptFeedback", {}).get("blockReason", "noma'lum")
        raise RuntimeError(f"Gemini bo'sh javob qaytardi (sabab: {reason})")
    return candidates[0].get("content", {}).get("parts", []) or []


def _body(prompt: str, system: str | None, temperature: float, images: list[tuple[bytes, str]] | None):
    parts: list[dict] = [{"text": prompt}]
    for data, mime in images or []:
        parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    return body


def generate_text(prompt: str, *, system: str | None = None, temperature: float = 0.8,
                  json_mode: bool = False, images: list[tuple[bytes, str]] | None = None) -> str:
    body = _body(prompt, system, temperature, images)
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    resp = _call_text(body)
    return "".join(p.get("text", "") for p in _parts(resp) if not p.get("thought"))


def search_text(prompt: str, *, system: str | None = None, temperature: float = 0.7) -> tuple[str, list[dict]]:
    """Google qidiruvi bilan javob (grounding). (matn, manbalar) qaytaradi."""
    body = _body(prompt, system, temperature, None)
    body["tools"] = [{"google_search": {}}]
    resp = _call_text(body, search=True)
    text = "".join(p.get("text", "") for p in _parts(resp) if not p.get("thought"))
    sources, seen = [], set()
    meta = resp["candidates"][0].get("groundingMetadata") or {}
    for chunk in meta.get("groundingChunks", []):
        web = chunk.get("web") or {}
        uri = web.get("uri")
        if uri and uri not in seen:
            seen.add(uri)
            sources.append({"title": web.get("title", ""), "url": uri})
    return text, sources


def parse_json(text: str) -> dict:
    """Model javobidan JSON ajratib oladi (```json ...``` bo'lsa ham)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise
