"""Oddiy veb o'qish: sahifani yuklab, toza matnga aylantiradi."""
import html
import re

import requests

HEADERS = {"User-Agent": "BekaMLBB-Autopost/1.0 (Telegram channel bot; cites sources)",
           "Accept": "text/markdown, text/html;q=0.9, */*;q=0.5"}


def get(url: str, timeout: int = 40) -> str:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.text


def to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|head)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table|section)>", "\n", raw)
    raw = re.sub(r"(?i)</t[dh]>", " | ", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n", raw)
    return raw.strip()


def fetch_text(url: str, max_chars: int = 15000) -> str:
    return to_text(get(url))[:max_chars]
