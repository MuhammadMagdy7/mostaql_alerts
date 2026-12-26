"""Telegram messages."""
import time
from html import escape

import requests

API = "https://api.telegram.org"
LIMIT = 4096


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, token: str, chat: str = "", api: str = API):
        self.url, self.chat = f"{api}/bot{token}", chat

    def call(self, method: str, **params):
        for attempt in range(3):
            try:
                payload = requests.post(f"{self.url}/{method}", json=params, timeout=30).json()
            except (requests.RequestException, ValueError) as error:
                # The exception text holds the URL, and the URL holds the token.
                raise TelegramError(f"تعذر الاتصال بتليجرام ({type(error).__name__})") from None
            if payload.get("ok"):
                return payload["result"]
            wait = payload.get("parameters", {}).get("retry_after")
            if wait is None or wait > 60 or attempt == 2:
                raise TelegramError(f"تليجرام: {payload.get('description', 'خطأ غير معروف')}")
            time.sleep(wait)

    def send(self, html: str, button: tuple[str, str] | None = None) -> None:
        params = {"chat_id": self.chat, "text": html, "parse_mode": "HTML",
                  "link_preview_options": {"is_disabled": True}}
        if button:
            params["reply_markup"] = {"inline_keyboard": [[{"text": button[0], "url": button[1]}]]}
        self.call("sendMessage", **params)

    def chats(self) -> dict[int, str]:
        found = {}
        for update in self.call("getUpdates"):
            chat = update.get("message", {}).get("chat")
            if chat:
                found[chat["id"]] = chat.get("title") or chat.get("first_name", "")
        return found


def cut(text: str, size: int) -> str:
    text = str(text)
    return text if len(text) <= size else text[: size - 1] + "…"


def bullets(items: list, size: int = 220, count: int = 6) -> str:
    return "\n".join(f"• {escape(cut(item, size))}" for item in items[:count])


def number(value) -> str:
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def alert(project: dict) -> str:
    score = project.get("score")
    lines = [f"<b>{escape(cut(project['title'], 200))}</b>", ""]
    if score:
        lines += [f"🎯 التوافق {score['score']}/100", escape(cut(score["reason"], 400)), ""]
    else:
        lines += ["⚠️ تعذر التقييم عبر Gemini، فراجع المشروع بنفسك.", ""]
    for name, key in (("💰 الميزانية", "budget"), ("⏱ المدة", "duration"), ("👥 العروض", "offers"),
                      ("🤝 معدل توظيف العميل", "hire_rate")):
        if project.get(key):
            lines.append(f"{name}: {escape(cut(project[key], 100))}")
    if project.get("skills"):
        lines.append("🛠 " + escape(cut("، ".join(project["skills"]), 300)))
    if score and score["concerns"]:
        lines += ["", "<b>انتبه إلى</b>", bullets(score["concerns"])]
    if score and not project.get("proposal"):
        lines += ["", "⚠️ تعذرت كتابة العرض عبر Gemini."]
    return "\n".join(lines)


def offer(project: dict) -> str:
    p = project["proposal"]
    text = (f"✍️ <b>نص العرض</b> (اضغط عليه لنسخه)\n"
            f"السعر المقترح: {number(p['price_usd'])}$، المدة بالأيام: {number(p['days'])}\n\n"
            f"<code>{escape(cut(p['offer'].strip(), 3000))}</code>")
    if p.get("contact_removed"):
        text += "\n\n⚠️ حُذف رابط أو وسيلة تواصل من النص، فراجعه."
    return text


def plan(project: dict) -> str:
    p = project["proposal"]
    stages = [f"{s['name']} (الأيام: {number(s['days'])})" for s in p["stages"]]
    parts = ["📋 <b>المقترح التفصيلي</b>"]
    for heading, items in (("ما يستلمه العميل", p["deliverables"]), ("مراحل التنفيذ", stages),
                           ("افتراضات وحدود", p["assumptions"]), ("أسئلة للعميل", p["questions"])):
        if items:
            parts.append(f"<b>{heading}</b>\n{bullets(items, 150)}")
    return "\n\n".join(parts)


def messages(project: dict) -> list[str]:
    return [alert(project)] + ([offer(project), plan(project)] if project.get("proposal") else [])
