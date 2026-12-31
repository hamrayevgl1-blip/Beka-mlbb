"""Internetdan media topish: MLBB Wiki (Fandom) va lokal media/ papka.

Tartib:
  1. media/ papkada qo'lda qo'yilgan fayl (masalan media/blade-of-despair.png) — eng ustun
  2. MLBB Wiki (mobile-legends.fandom.com) — sahifaning asosiy rasmi / audio fayllari
"""
import logging
import re
from pathlib import Path

import requests

from config import ROOT

log = logging.getLogger("media")

WIKI_API = "https://mobile-legends.fandom.com/api.php"
HEADERS = {"User-Agent": "BekaMLBB-Autopost/1.0 (Telegram channel bot)"}
MEDIA_DIR = ROOT / "media"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
AUDIO_EXT = (".mp3", ".ogg", ".m4a", ".wav")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
        ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".wav": "audio/wav"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def local_file(name: str, exts: tuple[str, ...]) -> Path | None:
    for ext in exts:
        p = MEDIA_DIR / f"{slug(name)}{ext}"
        if p.exists():
            return p
    return None


def _wiki(**params) -> dict:
    params.update(format="json", formatversion="2")
    r = requests.get(WIKI_API, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def download(url: str, max_mb: int = 20) -> tuple[bytes, str]:
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    if len(r.content) > max_mb * 1024 * 1024:
        raise RuntimeError(f"Fayl juda katta: {len(r.content) // 1024 // 1024} MB")
    mime = r.headers.get("Content-Type", "").split(";")[0] or "application/octet-stream"
    return r.content, mime


def wiki_page_text(name: str, max_chars: int = 15000) -> tuple[str, str] | None:
    """Wiki sahifasining matni (wikitext). (sarlavha, matn) yoki None."""
    data = _wiki(action="query", list="search", srsearch=name, srlimit=1)
    hits = data.get("query", {}).get("search", [])
    if not hits:
        return None
    title = hits[0]["title"]
    parsed = _wiki(action="parse", page=title, prop="wikitext", redirects=1)
    text = (parsed.get("parse") or {}).get("wikitext", "")
    return (title, text[:max_chars]) if text else None


def wiki_file_url(filename: str) -> tuple[str, int, int] | None:
    d = _wiki(action="query", titles=f"File:{filename}", prop="imageinfo", iiprop="url|size")
    pages = d.get("query", {}).get("pages", [])
    ii = (pages[0].get("imageinfo") or [None])[0] if pages else None
    return (ii["url"], ii.get("width", 0), ii.get("height", 0)) if ii else None


def wiki_best_image(name: str) -> str | None:
    """Predmet ikonkasi (File:<nom>.png) yoki geroyning eng yaxshi splash/portret rasmi URL i."""
    for fn in (f"{name}.png", f"{name}.jpg"):
        hit = wiki_file_url(fn)
        if hit:
            log.info("Wiki rasm: %s (%dx%d)", fn, hit[1], hit[2])
            return hit[0]
    d = _wiki(action="query", list="allimages", aiprefix=name.replace(" ", "_"), ailimit=300,
              aiprop="url|size")
    best, best_score = None, -1
    for im in d.get("query", {}).get("allimages", []):
        n, w, h = im["name"].lower(), im.get("width", 0), im.get("height", 0)
        if not n.endswith((".jpg", ".jpeg", ".png")) or w < 400 or w + h > 9000:
            continue
        if any(bad in n for bad in ("leak", "comic", "lore", "got_you", "icon", "emote", "sticker")):
            continue
        score = (3 if "splash" in n else 0) + (2 if "(" in n else 0) + (1 if w >= 800 else 0) + (1 if w > h else 0)
        if score > best_score:
            best, best_score = im, score
    if best:
        log.info("Wiki rasm: %s (%dx%d)", best["name"], best.get("width"), best.get("height"))
        return best["url"]
    return None


def wiki_splash(name: str) -> str | None:
    """Geroyning KATTA rasmiy arti (splash) URL i. Ikonka va kichik portretlar olinmaydi."""
    d = _wiki(action="query", list="allimages", aiprefix=name.replace(" ", "_"), ailimit=500, aiprop="url|size")
    best, best_score = None, -1
    for im in d.get("query", {}).get("allimages", []):
        n, w, h = im["name"].lower(), im.get("width", 0), im.get("height", 0)
        rest = n[len(name):]
        if not n.endswith((".jpg", ".jpeg", ".png", ".webp")) or min(w, h) < 500 or w + h > 9000 or rest[:1].isalpha():
            continue
        if any(bad in n for bad in ("leak", "comic", "lore", "got_you", "icon", "emote", "sticker", "skill",
                                    "model", "map", "border", "recall", "old")):
            continue
        score = (4 if "splash" in n else 0) + (2 if "(" in n else 0) + (2 if w > h else 0) + (1 if w >= 1000 else 0)
        if score > best_score:
            best, best_score = im, score
    if best:
        log.info("Wiki art: %s (%dx%d)", best["name"], best.get("width"), best.get("height"))
    return best["url"] if best else None


def wiki_skin(hero: str, skin: str) -> str | None:
    """Aynan shu skinning arti: fayl nomida skinning to'liq nomi bo'lishi shart, o'xshashi olinmaydi."""
    d = _wiki(action="query", list="allimages", aiprefix=hero.replace(" ", "_"), ailimit=500, aiprop="url|size")
    want = slug(skin)
    hits = [im for im in d.get("query", {}).get("allimages", [])
            if im["name"].lower().endswith(IMAGE_EXT) and f"-{want}-" in f"-{slug(im['name'].rsplit('.', 1)[0])}-"
            and min(im.get("width", 0), im.get("height", 0)) >= 500 and im["width"] + im["height"] <= 9000]
    if not want or not hits:
        return None
    best = max(hits, key=lambda im: (im["width"] > im["height"], im["width"]))
    log.info("Wiki skin: %s (%dx%d)", best["name"], best["width"], best["height"])
    return best["url"]


def wiki_page_image(name: str) -> str | None:
    """Wiki sahifasining asosiy rasmi (predmet ikonkasi, geroy portreti) URL i."""
    url = wiki_best_image(name)
    if url:
        return url
    data = _wiki(action="query", generator="search", gsrsearch=name, gsrlimit=3,
                 prop="pageimages", piprop="original", redirects=1)
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 99))
    for page in pages:
        src = (page.get("original") or {}).get("source")
        if src:
            log.info("Wiki rasm: %s → %s", page.get("title"), src)
            return src
    return None


def wiki_audio_files(name: str, limit: int = 1) -> list[str]:
    """Sahifa (yoki uning /Audio, /Voice Lines kichik sahifalari) dagi audio fayllar URL lari."""
    titles = [name, f"{name}/Audio", f"{name}/Voice Lines", f"{name}/Voicelines"]
    data = _wiki(action="query", titles="|".join(titles), prop="images", imlimit=500, redirects=1)
    files = []
    for page in data.get("query", {}).get("pages", []):
        for img in page.get("images", []):
            if img["title"].lower().endswith(AUDIO_EXT):
                files.append(img["title"])
    if not files:
        return []
    info = _wiki(action="query", titles="|".join(files[:limit * 5]), prop="imageinfo", iiprop="url")
    urls = [p["imageinfo"][0]["url"] for p in info.get("query", {}).get("pages", []) if p.get("imageinfo")]
    return urls[:limit]
