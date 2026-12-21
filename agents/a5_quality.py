"""5-agent: postni sifat nazoratidan o'tkazadi (texnik tekshiruv + AI muharrir)."""
import json
import logging
import re
from html.parser import HTMLParser

from clients import gemini
from config import settings

log = logging.getLogger("agent5.quality")

ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre",
                "a", "blockquote", "tg-spoiler", "span"}

SYSTEM = (
    "You are a strict chief editor and MLBB expert doing final quality control before publishing. "
    "You check factual accuracy against the provided research, style-guide compliance, grammar and "
    "spelling of the post language, usefulness of the advice, and whether the image fits the topic. "
    "You are strict but fair: minor taste issues are not reasons to reject."
)

PROMPT = """Post tili: {language}

=== Faktlar (1-agent) ===
{research}

=== Kanal uslubi ===
{style}

=== Tekshiriladigan post (Telegram HTML) ===
{post}

{audio}

Tekshir:
1. Faktlar to'g'rimi, faktlarda yo'q raqam/stat to'qib chiqarilmaganmi?
2. Uslub va format talablariga mosmi (tuzilma, emoji, hashtaglar, ohang)?
3. Imlo va grammatika ({language}) to'g'rimi?
4. Maslahat foydali va amaliymi?
{extra_checks}
7. Emoji joyidami (4–8 ta, takrorlanmaydi), shriftlar xilma-xilmi (qalin, kursiv, tagiga chizilgan,
   iqtibos bloki) va ular o'qishni osonlashtiryaptimi?
Uslub faylida audio yoki rasm haqida yozilgan bo'lsa-yu, ular quyida berilmagan bo'lsa — bu kamchilik EMAS.

Javob FAQAT JSON:
{{"score": 1-10, "approved": true/false,
  "text_issues": ["post yoki audio matnidagi aniq kamchiliklar"],
  "image_issues": ["rasmdagi aniq kamchiliklar"],
  "summary": "bir jumlalik xulosa"}}"""


class _TagChecker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.text_len = 0

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f"Telegram qo'llamaydigan teg: <{tag}>")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"Teg noto'g'ri yopilgan: </{tag}>")
        else:
            self.stack.pop()

    def handle_data(self, data):
        self.text_len += len(data)


def technical_check(post: dict, image: bytes | None, audio: bytes | None) -> list[str]:
    issues = []
    checker = _TagChecker()
    checker.feed(post["post_html"])
    checker.close()
    issues += checker.errors
    if checker.stack:
        issues.append("Yopilmagan teglar: " + ", ".join(checker.stack))
    visible = len(re.sub(r"&[a-z]+;", "x", re.sub(r"<[^>]+>", "", post["post_html"])))
    if visible > settings.CAPTION_LIMIT:
        issues.append(f"Post juda uzun: {visible} belgi (chegara {settings.CAPTION_LIMIT}). Qisqartir.")
    body = re.sub(r'<a href="[^"]*">[^<]*</a>\s*$', "", post["post_html"].strip())
    emojis = re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]", body)
    if len(emojis) < 3:
        issues.append(f"Emoji juda kam ({len(emojis)} ta) — 4–8 ta emoji qo'sh (bo'lim boshida yoki urg'u uchun).")
    elif len(emojis) > 10:
        issues.append(f"Emoji juda ko'p ({len(emojis)} ta) — 8 tadan oshmasin.")
    tags = {t for t in re.findall(r"<(b|strong|i|em|u|ins|blockquote|code|tg-spoiler)\b", body)}
    tags = {{"strong": "b", "em": "i", "ins": "u"}.get(t, t) for t in tags}
    if len(tags) < 3:
        issues.append(f"Shriftlar bir xil ({', '.join(sorted(tags)) or 'yo`q'}) — kamida 3 xil teg ishlat: "
                      "<b>, <i>, <u>, <blockquote>, <code>.")
    if audio is not None:
        issues.append("Postga audio qo'shilgan — audio yuborilmasin.")
    cyr = re.findall(r"[\u0400-\u04FF]", post["post_html"])
    if cyr:
        issues.append(f"Postda kirill harflari bor ({''.join(cyr[:10])}...) — faqat lotin harflarida yoz.")
    if image is not None and len(image) < 1_000:
        issues.append("Rasm fayli juda kichik yoki buzilgan.")
    if audio is not None and len(audio) < 1_000:
        issues.append("Audio fayli juda kichik yoki buzilgan.")
    return issues


def run(research: dict, post: dict, image: tuple[bytes, str] | None, audio: bytes | None,
        style: str) -> dict:
    tech = technical_check(post, image[0] if image else None, audio)

    prompt = PROMPT.format(
        language=settings.LANGUAGE, style=style, post=post["post_html"],
        audio=("Postga audio fayl ham qo'shiladi (internetdan topilgan)." if audio else ""),
        extra_checks="\n".join(
            (["6. Ilova qilingan rasm (internetdan topilgan) aynan shu mavzuni ko'rsatadimi? Boshqa predmet/geroy bo'lsa — image_issues ga yoz."] if image else [])),
        research=json.dumps(research["topic"], ensure_ascii=False, indent=2))
    images = [image] if image else None
    try:
        verdict = gemini.parse_json(
            gemini.generate_text(prompt, system=SYSTEM, json_mode=True, temperature=0.2, images=images))
    except Exception as e:  # muharrir ishlamasa ham texnik tekshiruv natijasi qoladi
        log.warning("AI muharrir javob bermadi: %s", e)
        verdict = {"score": 0, "approved": False, "text_issues": [f"AI tekshiruv xatosi: {e}"],
                   "image_issues": [], "summary": "AI tekshiruv bajarilmadi"}

    score = int(verdict.get("score") or 0)
    text_issues = tech + list(verdict.get("text_issues") or [])
    image_issues = list(verdict.get("image_issues") or [])
    approved = bool(verdict.get("approved")) and score >= settings.QC_MIN_SCORE and not tech

    result = {"approved": approved, "score": score, "text_issues": text_issues,
              "image_issues": image_issues, "summary": verdict.get("summary", "")}
    log.info("Sifat nazorati: %s, ball %s/10 — %s",
             "✅ o'tdi" if approved else "❌ o'tmadi", score, result["summary"])
    return result
