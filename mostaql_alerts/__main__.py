import argparse
import logging
import sys

from . import config as settings
from .app import App
from .gemini import Gemini, GeminiError
from .site import Site, SiteError
from .store import Store
from .telegram import Telegram, TelegramError, messages

SECRETS = ("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
SAMPLE = {
    "id": 0,
    "url": "https://mostaql.com/projects",
    "title": "تجربة: ربط متجر سلة بلوحة مبيعات يومية",
    "budget": "$250.00 - $500.00",
    "duration": "10 أيام",
    "skills": ["بايثون", "تحليل البيانات"],
    "description": "لدي متجر على سلة وأريد سحب الطلبات يومياً إلى قاعدة بيانات، ولوحة تعرض المبيعات "
                   "والمنتجات الأكثر ربحاً، مع تنبيه عند انخفاض المخزون.",
}


def main() -> int:
    parser = argparse.ArgumentParser(prog="mostaql_alerts", description="تنبيهات مشاريع مستقل على تليجرام")
    parser.add_argument("command", choices=["chat-id", "check", "once", "run", "log"], help=(
        "chat-id: يعرض رقم محادثتك. check: يختبر المفاتيح وقراءة الموقع ويرسل تنبيهاً تجريبياً. "
        "once: جولة واحدة. run: تشغيل مستمر. log: آخر المشاريع وسبب تجاهل كل منها."))
    command = parser.parse_args().command
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        if command == "chat-id":
            config = settings.load(need=("TELEGRAM_BOT_TOKEN",))
            chats = Telegram(config.telegram_token).chats()
            for chat_id, name in chats.items():
                print(f"TELEGRAM_CHAT_ID={chat_id}   ({name})")
            if not chats:
                print("أرسل أي رسالة إلى البوت في تليجرام ثم أعد الأمر.")
            return 0

        config = settings.load(need=() if command == "log" else SECRETS)
        store = Store(config.db_path)
        if command == "log":
            for status, note, project in store.recent():
                print(f"{status:8} {project['id']} {project['title']}  {note}")
            return 0

        site = Site(config.user_agent, config.delay)
        gemini = Gemini(config.gemini_key, config.score_model, config.proposal_model)
        telegram = Telegram(config.telegram_token, config.telegram_chat)
        app = App(config, site, gemini, telegram, store)
        if command == "check":
            return check(config, site, gemini, telegram)
        app.round() if command == "once" else app.run()
        return 0
    except KeyboardInterrupt:
        return 0
    except (settings.ConfigError, SiteError, GeminiError, TelegramError) as error:
        print(error, file=sys.stderr)
        return 1


def check(config, site, gemini, telegram) -> int:
    failed = False

    def step(name, action):
        nonlocal failed
        try:
            print(f"✓ {name}: {action()}")
        except (SiteError, GeminiError, TelegramError) as error:
            failed = True
            print(f"✗ {name}: {error}")

    def read_site():
        projects = site.listing(config.listing_urls[0])
        detail = site.detail(projects[0]["url"])
        return f"{len(projects)} مشروعاً، ووصف أحدثها {len(detail['description'])} حرفاً"

    def ask_gemini():
        sample["score"] = gemini.score(config.profile, sample)
        sample["proposal"] = gemini.propose(config.profile, sample)
        return f"التقييم {sample['score']['score']}/100 وكُتب العرض"

    def send():
        for text in messages(sample):
            telegram.send(text)
        return "وصلتك رسالة تجريبية"

    sample = dict(SAMPLE)
    step("مستقل", read_site)
    step("Gemini", ask_gemini)
    step("تليجرام", send)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
