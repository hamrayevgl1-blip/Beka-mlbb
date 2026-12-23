"""Beka MLBB — kanalga kirish so'rovlarini avtomatik qabul qilish (GitHub Actions uchun).

Bir ishga tushganda RUN_SECONDS davomida so'rovlarni kutadi va darhol qabul qiladi.
Kechki post jarayoni (Beka-mlbb, "Daily MLBB post") ishlayotganda kutib turadi:
bitta bot bilan ikki joyda getUpdates qilib bo'lmaydi.

2026-12-23 dan so'rovlarni telefon (Termux, ~/beka-join) qabul qiladi, bu ish faqat jadvalni
(jadval.py) yuritadi. Telefon ishlamay qolsa: ACCEPT_JOINS standart qiymatini "true" qiling.
"""
import json
import os
import time

import requests

import jadval

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL_ID = os.environ["CHANNEL_ID"]
RUN_SECONDS = int(os.environ.get("RUN_SECONDS") or 50)
ACCEPT_JOINS = os.environ.get("ACCEPT_JOINS", "false").lower() == "true"
API = f"https://api.telegram.org/bot{TOKEN}/"
POST_RUNS = "https://api.github.com/repos/hamrayevgl1-blip/Beka-mlbb/actions/runs"
# shu jarayonlar ham getUpdates qiladi (va so'rovlarni o'zlari qabul qiladi)
POLLERS = ("daily-post.yml", "news.yml")
WELCOME = os.environ.get("WELCOME_MESSAGE") or (
    "Salom! 👋 <b>Beka MLBB</b> kanaliga xush kelibsiz 🎮\n\n"
    "Har kuni 20:00 da yangi predmet darsi, har 3 kunda meta tahlili 🔥\n\n"
    "💎 Olmosni arzon olish: <a href=\"https://t.me/Bekdonatbot\">@Bekdonatbot</a>")


def call(method, **data):
    try:
        return requests.post(API + method, data=data, timeout=60).json()
    except (requests.RequestException, ValueError) as e:
        # xato matnida token bo'lishi mumkin, shuning uchun faqat turini qaytaramiz
        return {"ok": False, "description": type(e).__name__}


def post_job_running():
    try:
        r = requests.get(POST_RUNS, params={"status": "in_progress", "per_page": 20}, timeout=20,
                         headers={"Authorization": f"Bearer {os.environ.get('GH_TOKEN', '')}"}
                         if os.environ.get("GH_TOKEN") else {})
        return any(run.get("path", "").endswith(POLLERS) for run in r.json().get("workflow_runs", []))
    except (requests.RequestException, ValueError):
        return False


def main():
    me = call("getMe").get("result", {})
    chat = call("getChat", chat_id=CHANNEL_ID)
    if not chat.get("ok"):
        raise SystemExit(f"Kanal topilmadi: {chat.get('description')}")
    channel_id = chat["result"]["id"]
    member = call("getChatMember", chat_id=channel_id, user_id=me.get("id")).get("result", {})
    print(f"Bot: @{me.get('username')} | Kanal: {chat['result'].get('title')} | "
          f"holati: {member.get('status')}, odam qo'shish huquqi: {member.get('can_invite_users')}", flush=True)

    offset, approved, end = 0, 0, time.time() + RUN_SECONDS
    while time.time() < end:
        jadval.tick()
        if not ACCEPT_JOINS or post_job_running():
            time.sleep(60)
            continue
        res = call("getUpdates", offset=offset, timeout=50,
                   allowed_updates=json.dumps(["chat_join_request"]))
        if not res.get("ok"):
            print("getUpdates xato:", res.get("description"), flush=True)
            time.sleep(15)
            continue
        for u in res["result"]:
            offset = u["update_id"] + 1
            req = u.get("chat_join_request")
            if not req or req["chat"]["id"] != channel_id:
                continue
            user = req["from"]
            r = call("approveChatJoinRequest", chat_id=channel_id, user_id=user["id"])
            if r.get("ok"):
                approved += 1
                print(f"Qabul qilindi (jami {approved})", flush=True)
                call("sendMessage", chat_id=req.get("user_chat_id", user["id"]), text=WELCOME,
                     parse_mode="HTML", disable_web_page_preview="true")
            else:
                print("Qabul qilinmadi:", r.get("description"), flush=True)
    if offset:
        call("getUpdates", offset=offset, timeout=0)  # ko'rilganlarni tasdiqlash
    print(f"Jami qabul qilindi: {approved}")


if __name__ == "__main__":
    main()
