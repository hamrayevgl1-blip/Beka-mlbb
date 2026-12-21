"""1-agent (meta rubrikasi): geroylar holati, reyting va turnir statistikasini internetdan yig'adi.

Manba: mlbbhub.com (reyting statistikasi har kuni yangilanadi; MPL turnirlari; patch tarixi).
Ishga tushadi: har META_EVERY_DAYS kunda yoki yangi patch chiqqanda.
"""
import logging
import re

from clients import gemini, web
from config import settings

log = logging.getLogger("agent1.meta")

BASE = "https://mlbbhub.com"
MPL_NAMES = {"ph": "MPL Philippines", "id": "MPL Indonesia", "my": "MPL Malaysia"}

EXTRACT = """Quyida MLBB statistikasi berilgan (reyting o'yinlari, MPL turnirlari, so'nggi patch).
Bugungi sana: {today}. Joriy patch: {patch}.

=== REYTING STATISTIKASI ({ranked_url}) ===
{ranked}

=== TIER LIST ===
{tier}

=== TURNIRLAR ===
{tournaments}

=== SO'NGGI PATCH O'ZGARISHLARI ({patch}) ===
{patch_notes}

Vazifa: faqat yuqoridagi matnda BOR raqamlardan foydalanib, meta holatini JSON qilib ber.
Raqam to'qib chiqarma. Turnirda faqat pick/ban SONI berilgan bo'lsa — sonni yoz, foizga aylantirma.

Javob FAQAT JSON:
{{
  "patch": "versiya",
  "patch_changes": ["eng muhim 3-5 o'zgarish: kim kuchaydi/kuchsizlandi"],
  "ranked": {{
    "period": "masalan: so'nggi 7 kun, barcha ranglar",
    "top_ban": [{{"hero": "...", "ban_rate": "68.1%", "pick_rate": "...", "win_rate": "..."}}],
    "top_pick": [{{"hero": "...", "pick_rate": "...", "win_rate": "..."}}],
    "top_win": [{{"hero": "...", "win_rate": "...", "pick_rate": "..."}}]
  }},
  "tournaments": [
    {{"name": "MPL Philippines Season 18", "top_picks": [{{"hero": "...", "picks": 127}}],
      "top_bans": [{{"hero": "...", "bans": 148}}], "note": "qisqa kuzatuv"}}
  ],
  "meta_heroes": [{{"hero": "...", "role": "...", "why": "reyting + turnir raqamlariga asoslangan sabab"}}],
  "falling": ["metadan tushayotgan geroylar (agar ma'lumot bo'lsa)"],
  "image_subject": "rasm uchun eng asosiy meta geroy nomi (inglizcha)"
}}
Har ro'yxatda 3-5 ta element yetarli."""


def _num(v) -> float:
    try:
        return float(str(v).replace("%", "").replace(",", ".").strip())
    except ValueError:
        return 0.0


PICKS_PER_MATCH = 10  # har o'yinda 10 ta geroy tanlanadi


def match_pct(share) -> str:
    """Sayt pick foizi — barcha tanlovlar ichidagi ulush (yig'indisi 100%).
    O'quvchiga tushunarli ko'rinish: o'yinlarning necha foizida tanlanadi (ulush × 10)."""
    v = _num(share)
    return f"{min(100.0, v * PICKS_PER_MATCH):.1f}%" if v else str(share)


def normalize_pick_rates(data: dict) -> dict:
    ranked = data.get("ranked") or {}
    for key in ("top_ban", "top_pick", "top_win"):
        for h in ranked.get(key) or []:
            if h.get("pick_rate") and not h.get("_pick_converted"):
                h["pick_share"] = h["pick_rate"]
                h["pick_rate"] = match_pct(h["pick_rate"])
                h["_pick_converted"] = True
    if ranked:
        ranked["pick_rate_meaning"] = ("pick_rate — o'yinlarning necha foizida shu geroy tanlanadi "
                                       "(masalan 24.2% = har 4 o'yindan birida). ban_rate — o'yinlarning "
                                       "necha foizida ban qilinadi.")
    return data


def build_infographic(data: dict, patch: str) -> dict | None:
    """Meta post rasmi: reytingda top ban va top pick geroy + MPL dagi ban diagrammasi."""
    ranked = data.get("ranked") or {}
    ban = (ranked.get("top_ban") or [None])[0]
    pick = (ranked.get("top_pick") or [None])[0]
    panels = []
    if ban:
        panels.append({"label": "Reytingda top ban", "color": (239, 83, 80), "hero": ban["hero"],
                       "value": ban.get("ban_rate", ""),
                       "note": f"o'yinlarda ban · Win {ban.get('win_rate', '-')}"})
    if pick:
        panels.append({"label": "Reytingda top pick", "color": (102, 220, 140), "hero": pick["hero"],
                       "value": pick.get("pick_rate", ""),
                       "note": f"o'yinlarda pick · Win {pick.get('win_rate', '-')}"})
    if len(panels) < 2:
        return None
    totals: dict[str, float] = {}
    for t in data.get("tournaments") or []:
        for b in t.get("top_bans") or []:
            totals[b["hero"]] = totals.get(b["hero"], 0) + _num(b.get("bans"))
    if totals:
        bars = sorted(totals.items(), key=lambda x: -x[1])[:3]
        bars_title, unit = "MPL'da eng ko'p ban (jami)", "ban"
    else:
        bars = [(h["hero"], _num(h.get("ban_rate"))) for h in (ranked.get("top_ban") or [])[:3]]
        bars_title, unit = "Reytingda top ban", "%"
    return {"title": f"Meta · patch {patch}", "subtitle": "Reyting (so'nggi 7 kun) + MPL turnirlari",
            "panels": panels, "bars_title": bars_title, "bars": [list(b) for b in bars], "bar_unit": unit}


def latest_patch() -> str | None:
    """mlbbhub patch ro'yxatidagi eng yangi (original server) versiya."""
    raw = web.get(f"{BASE}/patch-notes")
    m = re.search(r"/patch-notes/original/([0-9]+\.[0-9]+\.[0-9]+[a-z]?)", raw)
    return m.group(1) if m else None


def _safe(url: str, max_chars: int) -> str:
    try:
        return web.fetch_text(url, max_chars)
    except Exception as e:
        log.warning("O'qib bo'lmadi %s: %s", url, e)
        return ""


def run(today: str, patch: str | None = None) -> dict:
    patch = patch or (latest_patch() or "noma'lum")
    log.info("Meta ma'lumotlari yig'ilmoqda (patch %s)", patch)

    ranked_url = f"{BASE}/md/statistics"
    ranked = _safe(ranked_url, 14000)
    tier = _safe(f"{BASE}/md/tier-list", 6000)
    tournaments, sources = [], []
    if ranked:
        sources.append({"title": "mlbbhub.com — reyting statistikasi", "url": f"{BASE}/statistics"})
    for region in [r.strip() for r in settings.META_MPL_REGIONS.split(",") if r.strip()]:
        url = f"{BASE}/mpl/{region}/stats"
        text = _safe(url, 9000)
        if text:
            tournaments.append(f"--- {MPL_NAMES.get(region, region)} ({url}) ---\n{text}")
            sources.append({"title": f"mlbbhub.com — {MPL_NAMES.get(region, region)}", "url": url})
    notes = _safe(f"{BASE}/patch-notes/original/{patch}", 8000) if patch != "noma'lum" else ""

    if not ranked and not tournaments:
        raise RuntimeError("Meta statistikasi yuklanmadi (mlbbhub.com ochilmadi)")

    data = gemini.parse_json(gemini.generate_text(
        EXTRACT.format(today=today, patch=patch, ranked_url=ranked_url, ranked=ranked or "(yo'q)",
                       tier=tier or "(yo'q)", tournaments="\n\n".join(tournaments) or "(yo'q)",
                       patch_notes=notes or "(yo'q)"),
        json_mode=True, temperature=0.1))
    data.setdefault("patch", patch)
    normalize_pick_rates(data)
    data["source_credit"] = "mlbbhub.com"
    log.info("Meta tayyor: %s", ", ".join(h.get("hero", "") for h in data.get("meta_heroes", [])[:5]))
    return {"rubric": "Meta tahlili: geroylar holati, reyting va turnirlar", "kind": "meta",
            "patch": patch, "topic": data, "infographic": build_infographic(data, patch),
            "image_subject": data.get("image_subject") or
            (data.get("meta_heroes") or [{}])[0].get("hero", ""),
            "sources": sources}
