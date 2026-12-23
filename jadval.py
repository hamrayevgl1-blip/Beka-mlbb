"""Post va yangiliklar jadvali. join.py har daqiqada tick() ni chaqiradi.

GitHub cron'i ishlarni soatlab kechiktiradi yoki tashlab ketadi, shuning uchun vaqti kelganda
ishni o'zimiz ishga tushiramiz. O'sha vaqtdan beri ish boshlangan bo'lsa, qayta ishga tushirilmaydi.

2026-12-23 dan asosiy jadval telefonda (~/beka-join/jadval_phone.py), bu esa zaxira: PHONE_FIRST kutadi.
"""
import os
from datetime import datetime, timedelta, timezone

import requests

TASHKENT = timezone(timedelta(hours=5))
PHONE_FIRST = timedelta(minutes=5)  # telefonga ulgurish uchun vaqt
WINDOW = timedelta(minutes=30)  # join ishlari almashayotganda o'tib ketgan vaqtni quvib yetish uchun
API = "https://api.github.com/repos/hamrayevgl1-blip/Beka-mlbb/actions/workflows/"

NEWS = ("news.yml", None, {"dry_run": "false"})
# (soat, daqiqa) Toshkent vaqti: (workflow, run-name oxiri, inputs)
SLOTS = {
    (10, 7): NEWS, (14, 7): NEWS, (17, 7): NEWS, (22, 7): NEWS,
    (19, 35): ("daily-post.yml", "item", {"kind": "item", "scheduled": "true"}),
    (20, 35): ("daily-post.yml", "meta", {"kind": "meta", "scheduled": "true"}),
}
_done = set()


def _started(workflow, title, since, headers):
    created = since.astimezone(timezone.utc).strftime(">=%Y-%m-%dT%H:%M:%SZ")
    r = requests.get(f"{API}{workflow}/runs", params={"created": created, "per_page": 50},
                     headers=headers, timeout=20)
    r.raise_for_status()
    return any(title is None or run.get("display_title", "").endswith(title)
               for run in r.json()["workflow_runs"])


def tick(now=None):
    now = now or datetime.now(TASHKENT)
    headers = {"Authorization": f"Bearer {os.environ.get('GH_TOKEN', '')}"}
    for (hour, minute), (workflow, title, inputs) in SLOTS.items():
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if not at + PHONE_FIRST <= now < at + WINDOW or at in _done:
            continue
        try:
            if not _started(workflow, title, at, headers):
                requests.post(f"{API}{workflow}/dispatches", json={"ref": "main", "inputs": inputs},
                              headers=headers, timeout=20).raise_for_status()
                print(f"Jadval: {workflow} {title or ''} ishga tushirildi", flush=True)
            _done.add(at)
        except (requests.RequestException, ValueError, KeyError) as e:
            print(f"Jadval xatosi ({workflow}): {type(e).__name__}", flush=True)  # keyingi daqiqada qayta
