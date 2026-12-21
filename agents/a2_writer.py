"""2-agent: maslahatni tanlab, berilgan uslub va formatda post yozadi."""
import json
import logging
import re

from clients import gemini
from config import settings

log = logging.getLogger("agent2.writer")

SYSTEM = (
    "You are the head copywriter of a Mobile Legends: Bang Bang Telegram channel. "
    "You write short, punchy, accurate posts that gamers save and share. "
    "You follow the channel style guide exactly. You never invent stats: use only the provided facts."
)

PROMPT = """Kanal: {channel}
Post tili: {language}
Rubrika: {rubric}
Post turi: {kind_label} — uslub faylidagi "{format_heading}" bo'limi formatida yoz.
Patch: {patch}

=== 1-agent topgan ma'lumotlar ===
{research}

=== KANAL USLUBI VA FORMATI (qat'iy amal qil) ===
{style}

=== TEXNIK TALABLAR ===
{requirements}

Javob FAQAT JSON: {json_shape}"""

REVISE = """Quyidagi post sifat nazoratidan o'tmadi. Kamchiliklarni tuzat, qolgan yaxshi joylarini saqla.
Kamchiliklar:
{issues}

Avvalgi qoralama (JSON):
{draft}

Talablar avvalgidek. Javob FAQAT JSON, xuddi shu kalitlar bilan."""


def load_style() -> str:
    return settings.STYLE_FILE.read_text(encoding="utf-8")


def _keys() -> list[str]:
    return ["title", "post_html"]


def _requirements(kind: str) -> str:
    lines = [
        '- "post_html": Telegram HTML formatida (faqat <b>, <i>, <u>, <s>, <code>, <blockquote>, '
        '<tg-spoiler>, <a href> teglari).',
        f"  Post rasm ostida izoh bo'lib chiqadi: teglar hisobga olinmaganda {settings.CAPTION_LIMIT} belgidan "
        "QAT'IYAN OSHMASIN. Ideal: 650–900 belgi. Sig'masa — eng kam foydali qatorlarni qisqartir.",
        '- "title": qisqa sarlavha (60 belgigacha).',
        "- Rasm va audio alohida topiladi — matnda ularga ishora qilma.",
        "- Emoji: 4–8 ta, bo'lim boshida yoki urg'u uchun, takrorlanmasin. Shriftlar: kamida 3 xil teg "
        "(<b>, <i>, <u>, <blockquote>, <code>) — uslub faylidagi qoidaga qara. 'Demak,' xulosasini "
        "<blockquote> ichiga ol.",
        "- Oxiriga imzo/kanal nomi/havola QO'SHMA — dastur o'zi qo'shadi. Uzunlikka ~25 belgi qoldir.",
        "- FAQAT LOTIN harflarida yoz (o', g', sh, ch). Kirill harfi bitta ham bo'lmasin.",
        "- Predmet nomini RUSCHA nomida yoz (ma'lumotdagi ru_name, lotincha). O'yin terminlarini "
        "(uron, zashita, skorost, otkat, krit...) tarjima qilma — uslub faylidagi 'Til' bo'limiga qara.",
    ]
    if kind in ("meta", "stat"):
        lines.append("- pick_rate — o'yinlarning necha foizida geroy tanlanishi. Postda shunday yoz: "
                     "'o'yinlarning 24.2% ida tanlanadi' yoki 'har 4 o'yindan birida'. ban_rate ham "
                     "'o'yinlarning X% ida ban qilinadi'. Foizni o'zing qayta hisoblama.")
        lines.append("- Rasm infografika: unda reytingdagi top ban va top pick geroylar ko'rsatilgan. "
                     "Birinchi jumla shu geroylardan biriga bog'liq bo'lsin.")
        lines.append("- Raqamlarni (foiz, pick/ban soni) faqat berilgan ma'lumotdan ol, yaxlitlama. "
                     "Manba yoki sayt nomini YOZMA.")
    return "\n".join(lines)


KINDS = {"item": ("Kun predmeti", "Format: Kun predmeti"),
         "meta": ("Meta tahlili", "Format: Meta tahlili"),
         "stat": ("Statistika", "Format: Statistika")}


def _prompt(research: dict) -> str:
    kind = research.get("kind", "item")
    kind_label, format_heading = KINDS.get(kind, KINDS["item"])
    shape = "{" + ", ".join(f'"{k}": "..."' for k in _keys()) + "}"
    return PROMPT.format(
        channel=settings.CHANNEL_NAME, language=settings.LANGUAGE, rubric=research["rubric"],
        kind_label=kind_label, format_heading=format_heading, patch=research.get("patch", ""),
        research=json.dumps(research["topic"], ensure_ascii=False, indent=2),
        style=load_style(), requirements=_requirements(kind), json_shape=shape)


def signature() -> str:
    return f'<a href="{settings.SIGNATURE_URL}">{settings.SIGNATURE_TEXT}</a>'


def _with_signature(html_text: str) -> str:
    """Model qo'shgan imzolarni olib tashlab, oxiriga to'g'ri imzoni qo'yadi."""
    lines = [ln for ln in html_text.rstrip().splitlines() if not re.search(r"manba\s*:|mlbbhub", ln, re.I)]
    while lines and (not lines[-1].strip() or re.search(
            r"beka\s*mlbb|bekdonatbot|arzon donat", lines[-1], re.I)):
        lines.pop()
    return "\n".join(lines).rstrip() + "\n\n" + signature()


def _validate(data: dict) -> dict:
    for key in _keys():
        if not str(data.get(key, "")).strip():
            raise RuntimeError(f"2-agent javobida '{key}' yo'q")
    out = {k: str(data[k]).strip() for k in _keys()}
    out["post_html"] = _with_signature(out["post_html"])
    return out


def run(research: dict) -> dict:
    log.info("Post yozilmoqda: %s", research["topic"].get("name") or research.get("rubric"))
    text = gemini.generate_text(_prompt(research), system=SYSTEM, json_mode=True, temperature=0.9)
    return _validate(gemini.parse_json(text))


def revise(research: dict, draft: dict, issues: list[str]) -> dict:
    log.info("Post qayta yozilmoqda (%d ta kamchilik)", len(issues))
    prompt = _prompt(research) + "\n\n" + REVISE.format(
        issues="\n".join(f"- {i}" for i in issues),
        draft=json.dumps(draft, ensure_ascii=False, indent=2))
    text = gemini.generate_text(prompt, system=SYSTEM, json_mode=True, temperature=0.7)
    return _validate(gemini.parse_json(text))
