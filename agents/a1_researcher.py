"""1-agent: kun predmeti uchun ma'lumot yig'adi.

Asosiy yo'l — darslar ketma-ketligi (data/items_order.json): botinkadan boshlab navbatdagi predmet,
faktlar MLBB Wiki + mlbbhub.com dan. Ro'yxat tugasa — rubrika bo'yicha yangi mavzu qidiradi.
"""
import json
import logging
import re

from clients import gemini, media, web
from config import ROOT, settings

log = logging.getLogger("agent1.researcher")

SYSTEM = (
    "You are a Mobile Legends: Bang Bang (MLBB) research analyst. "
    "You always use Google Search to check the CURRENT patch, season and meta before answering. "
    "Facts (item stats, prices, passives, cooldowns, hero names) must come from search results, "
    "never from memory. If sources disagree, prefer the newest official or patch-notes source."
)

PROMPT = """Telegram kanal rubrikasi: "{rubric}"
O'yin: Mobile Legends: Bang Bang. Bugungi sana: {today}.

Vazifa:
1. Google qidiruvi orqali hozirgi patch/mavsum va meta haqida ma'lumot top.
2. Rubrikaga mos 5 ta nomzod mavzu taklif qil (masalan, rubrika predmet haqida bo'lsa — 5 ta turli predmet).
3. Quyidagilar YAQINDA chiqqan, ularni TAKRORLAMA: {recent}
4. Har bir nomzod uchun aniq faktlarni yig'.

Javobni FAQAT shu JSON formatida ber (boshqa matnsiz):
{{
  "patch": "hozirgi patch/mavsum nomi yoki raqami",
  "candidates": [
    {{
      "name": "mavzu nomi (inglizcha rasmiy nomi bilan, masalan: Blade of Despair)",
      "category": "masalan: Attack / Magic / Defense / Movement / Roam / Jungle",
      "why_now": "nega aynan hozir dolzarb (meta, patch o'zgarishi)",
      "facts": ["aniq raqamli faktlar: narx, statlar, passiv, kuldaun"],
      "best_for": ["qaysi geroylar/rollar uchun"],
      "tips": ["amaliy maslahatlar: qachon olish, nima bilan birga, kimga qarshi"],
      "avoid": ["qachon olmaslik kerak"]
    }}
  ],
  "best_index": 0
}}"""


NO_SEARCH_NOTE = """
DIQQAT: Google qidiruv hozir mavjud emas. O'z bilimingdan foydalan, lekin faqat ishonchli bo'lgan
faktlarni yoz; aniq bilmagan raqamlarni (narx, statlar) "facts" ga YOZMA — umumiy tavsif bilan cheklan."""

WIKI_FACTS = """Quyida MLBB Wiki dan "{title}" sahifasining matni (wikitext) berilgan.
Undan shu mavzu uchun aniq faktlarni ajratib ol. Faqat matnda bor narsani yoz.

{text}

Javob FAQAT JSON: {{"facts": ["narx, statlar, passiv, kuldaun..."], "best_for": ["..."], "tips": ["..."], "avoid": ["..."]}}"""


def _pick(data: dict, recent_topics: list[str]) -> dict:
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("1-agent hech qanday mavzu topmadi")
    recent_lower = {t.lower().strip() for t in recent_topics}
    order = [data.get("best_index", 0)] + list(range(len(candidates)))
    for i in order:
        if isinstance(i, int) and 0 <= i < len(candidates):
            if candidates[i].get("name", "").lower().strip() not in recent_lower:
                return candidates[i]
    raise RuntimeError("Barcha topilgan mavzular avval chiqqan — rubrikani kengaytiring")


def _enrich_from_wiki(topic: dict) -> list[dict]:
    """Faktlarni MLBB Wiki dan to'ldiradi. Manbalar ro'yxatini qaytaradi."""
    try:
        page = media.wiki_page_text(topic.get("name", ""))
    except Exception as e:
        log.warning("Wiki dan faktlar olinmadi: %s", e)
        return []
    if not page:
        return []
    title, text = page
    try:
        extra = gemini.parse_json(gemini.generate_text(
            WIKI_FACTS.format(title=title, text=text), json_mode=True, temperature=0.1))
    except Exception as e:
        log.warning("Wiki matnidan faktlar ajratilmadi: %s", e)
        return []
    for key in ("facts", "best_for", "tips", "avoid"):
        if extra.get(key):
            topic[key] = extra[key]
    log.info("Faktlar MLBB Wiki dan olindi: %s", title)
    url = "https://mobile-legends.fandom.com/wiki/" + title.replace(" ", "_")
    return [{"title": f"MLBB Wiki — {title}", "url": url}]


ORDER_FILE = ROOT / "data" / "items_order.json"

LESSON_FACTS = """MLBB predmeti: "{item}" ({category}). Bugun: {today}.
Quyida shu predmet haqidagi manbalar berilgan. Faqat manbalarda BOR raqamlarni yoz (narx, statlar,
passiv, kuldaun). Manbalar bo'sh bo'lsa — o'z bilimingdan umumiy tavsif ber, lekin aniq bilmagan
raqamlarni yozma.

=== MLBB Wiki ===
{wiki}

=== mlbbhub.com (predmetlar) ===
{hub}

Javob FAQAT JSON:
{{"name": "{item}", "ru_name": "rus tilidagi o'yindagi rasmiy nomi, LOTIN harflarida (masalan: Klinok otchayaniya, Botinki voina)",
  "category": "{category}", "facts": ["..."], "best_for": ["geroylar/rollar"],
  "tips": ["qachon olish, nima bilan birga, kimga qarshi"], "avoid": ["qachon olmaslik"],
  "beginner_note": "yangi o'yinchi uchun bir jumlalik sodda tushuntirish"}}"""


def curriculum() -> list[tuple[str, str]]:
    try:
        data = json.loads(ORDER_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return [(item, g.get("category", "")) for g in data.get("groups", []) for item in g.get("items", [])]


def next_lesson(published_items: list[str]) -> tuple[int, str, str, list[str]] | None:
    """(dars raqami, predmet, kategoriya, oldingi 3 predmet) yoki None (ro'yxat tugagan)."""
    done = {t.lower().strip() for t in published_items}
    order = curriculum()
    for i, (item, cat) in enumerate(order):
        if item.lower() not in done:
            prev = [it for it, _ in order[:i]][-3:]
            return i + 1, item, cat, prev
    return None


def _hub_excerpt(item: str) -> str:
    try:
        text = web.fetch_text("https://mlbbhub.com/md/items", 400_000)
    except Exception as e:
        log.warning("mlbbhub predmetlar sahifasi ochilmadi: %s", e)
        return ""
    idx = text.lower().find(item.lower())
    return text[max(0, idx - 200): idx + 2500] if idx != -1 else ""


def lesson(item: str, category: str, number: int, previous: list[str], today: str) -> dict:
    log.info("Dars %d: %s (%s)", number, item, category)
    wiki_text, sources = "", []
    try:
        page = media.wiki_page_text(item, 12000)
        if page:
            wiki_text = page[1]
            sources.append({"title": f"MLBB Wiki — {page[0]}",
                            "url": "https://mobile-legends.fandom.com/wiki/" + page[0].replace(" ", "_")})
            if item.lower() not in page[0].lower():
                log.warning("Wiki da '%s' o'rniga '%s' topildi — predmet nomini tekshiring", item, page[0])
    except Exception as e:
        log.warning("Wiki ochilmadi: %s", e)
    hub = _hub_excerpt(item)
    if hub:
        sources.append({"title": "mlbbhub.com — predmetlar", "url": "https://mlbbhub.com/items"})
    if not wiki_text and not hub:
        log.warning("Manbalar ochilmadi — faktlar model bilimidan (raqamsiz)")
    topic = gemini.parse_json(gemini.generate_text(
        LESSON_FACTS.format(item=item, category=category, today=today, wiki=wiki_text or "(yo'q)",
                            hub=hub or "(yo'q)"), json_mode=True, temperature=0.2))
    topic["name"] = item
    topic["lesson"] = {"number": number, "category": category, "previous_lessons": previous,
                       "series": "Kun predmeti — botinkadan boshlab, oddiydan murakkabga"}
    return {"rubric": f"Kun predmeti — {number}-dars", "patch": "", "topic": topic, "sources": sources,
            "alternatives": []}


def run(rubric: str, recent_topics: list[str], today: str) -> dict:
    nxt = next_lesson(recent_topics)
    if nxt:
        number, item, category, previous = nxt
        return lesson(item, category, number, previous, today)
    log.info("Darslar ro'yxati tugadi — yangi mavzu qidiriladi")
    recent = ", ".join(recent_topics[-60:]) or "hali hech narsa"
    prompt = PROMPT.format(rubric=rubric, today=today, recent=recent)
    log.info("Internetdan mavzular qidirilmoqda: %s", rubric)

    sources: list[dict] = []
    data = None
    try:
        for _ in range(2):
            text, sources = gemini.search_text(prompt, system=SYSTEM)
            try:
                data = gemini.parse_json(text)
                break
            except ValueError:
                continue
    except gemini.QuotaError:
        log.warning("Google qidiruv kalitingiz tarifiga kirmaydi — Wiki + model bilimi ishlatiladi")
    if data is None:
        data = gemini.parse_json(gemini.generate_text(
            prompt + NO_SEARCH_NOTE, system=SYSTEM, json_mode=True, temperature=0.7))
        sources = []

    chosen = _pick(data, recent_topics)
    sources = _enrich_from_wiki(chosen) + sources

    log.info("Tanlangan mavzu: %s", chosen.get("name"))
    return {"rubric": rubric, "patch": data.get("patch", ""), "topic": chosen,
            "alternatives": [c.get("name") for c in data.get("candidates", []) if c is not chosen],
            "sources": sources[:8]}
