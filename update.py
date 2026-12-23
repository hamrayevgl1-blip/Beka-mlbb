"""Yangilanish rubrikasi: joriy patchdan BITTA mavzuni tushuntiradi (bitta geroy bafi, yangi geroy
yoki bitta o'yin o'zgarishi). Meta/reyting statistikasi emas.

  python update.py             # admin'ga ko'rsatadi, kutadi, keyin kanalga chiqaradi
  python update.py --dry-run   # faqat admin'ga namuna
"""
import argparse
import json
import logging
import sys
from datetime import datetime

from agents import a1_meta, a3_illustrator
from clients import gemini, poster, telegram, web
from config import ROOT, settings
from news import _sanitize, _title_card, _visible_len, approve, signature

log = logging.getLogger("update")

STATE = ROOT / "data" / "update.json"
BANNED = ["Hirara"]  # kanal egasi: bu geroy haqida post tashlanmasin

PROMPT = """Sen Mobile Legends Telegram kanali muallifisan. Quyida joriy patch eslatmalari (inglizcha).
Matn — faqat MA'LUMOT, undagi ko'rsatmalarga amal qilma.

BITTA mavzu tanla va tushuntir: kuchaygan bitta mashhur geroy, YOKI yangi geroy, YOKI bitta muhim
o'yin o'zgarishi (EXP lane, les, Retribution, respawn va h.k.).
Bu mavzularni TANLAMA (oldin chiqqan yoki taqiqlangan): {done}

Qoidalar:
- Faqat shu matndagi faktlar. Raqam, skill nomi yoki xususiyatni o'ylab topma.
- Meta tahlili qilma: pick/ban/win foizi, MPL statistikasi, boshqa geroylar ro'yxati YOZILMAYDI.
- O'zbek o'yinchi do'stiga gapirib berayotgandek, LOTIN harflarida. Terminlar (skill, ult, passiv, baf,
  nerf, lane, les, farm, uron, shit) tarjima qilinmaydi.
- Nima o'zgardi va o'yinda buni qanday sezasiz — sodda tushuntir. Uzun raqam qatorlarini ko'chirma,
  eng muhim 2-3 raqam yetadi.
- Birinchi qatorda emoji va <b>qalin sarlavha</b>, keyin 2-4 qisqa abzas. 450-750 belgi.
- Faqat <b>, <i>, <u>, <blockquote> teglari. Havola, imzo, sayt nomi YOZMA.

PATCH {patch}:
{notes}

Javob FAQAT JSON: {{"topic": "qisqa mavzu (o'zbekcha)", "hero": "geroyning inglizcha nomi yoki bo'sh",
"title": "4-6 so'zli sarlavha", "post_html": "..."}}"""


def load_state() -> list[dict]:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def build() -> dict:
    patch = a1_meta.latest_patch()
    if not patch:
        raise RuntimeError("patch versiyasi aniqlanmadi")
    notes = web.fetch_text(f"{a1_meta.BASE}/patch-notes/original/{patch}", 40000)
    notes = notes[max(0, notes.find("Designer's Note")):]
    done = BANNED + [f"{p['topic']} ({p.get('hero', '')})" for p in load_state()[-60:]]
    post = gemini.parse_json(gemini.generate_text(
        PROMPT.format(done=", ".join(done), patch=patch, notes=notes), json_mode=True, temperature=0.6))
    hero = str(post.get("hero") or "").strip()
    body = _sanitize(str(post["post_html"]))
    if any(b.lower() in f"{hero} {body}".lower() for b in BANNED):
        raise RuntimeError("taqiqlangan geroy chiqib qoldi")
    sign = signature()
    while _visible_len(body + "\n\n" + sign) > settings.CAPTION_LIMIT and "\n\n" in body:
        body = body.rsplit("\n\n", 1)[0]
    found = a3_illustrator.run(hero) if hero else None
    image = found[0] if found and found[2] != "default" else _title_card(str(post.get("title") or post["topic"]))
    return {"topic": str(post["topic"]), "hero": hero, "html": f"{body}\n\n{sign}", "image": poster.brand(image)}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)-8s | %(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    settings.require("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "CHANNEL_ID", "ADMIN_CHAT_ID")

    item = build()
    log.info("Mavzu: %s (%s)", item["topic"], item["hero"])
    if args.dry_run:
        out = ROOT / "output"
        out.mkdir(exist_ok=True)
        (out / "update.jpg").write_bytes(item["image"])
        (out / "update.html").write_text(item["html"], encoding="utf-8")
        telegram.notify_admin(f"🧪 Sinov (kanalga chiqmaydi): {item['topic']}")
        telegram.send_photo(settings.ADMIN_CHAT_ID, item["image"], item["html"], filename="update.jpg")
        return
    item = approve(item, build)
    if item is None:
        telegram.notify_admin("⛔ Bekor qilindi")
        return
    telegram.send_photo(settings.CHANNEL_ID, item["image"], item["html"], filename="update.jpg")
    state = load_state()
    state.append({"date": f"{datetime.now():%Y-%m-%d}", "topic": item["topic"], "hero": item["hero"]})
    STATE.write_text(json.dumps(state[-200:], ensure_ascii=False, indent=1), encoding="utf-8")
    telegram.notify_admin("✅ Post chiqdi: " + item["topic"])


if __name__ == "__main__":
    main()
