"""One round: read the listing, score what is new, write an offer for what fits, send it."""
import logging
import time

from . import telegram as tg
from .gemini import GeminiError
from .site import Blocked, LayoutChanged, SiteError, age_hours, max_budget
from .telegram import TelegramError

log = logging.getLogger("mostaql_alerts")
GEMINI_ATTEMPTS = 3
PAGE_ATTEMPTS = 5
MAX_WAIT = 3600


class App:
    def __init__(self, config, site, gemini, telegram, store):
        self.config, self.site, self.gemini = config, site, gemini
        self.telegram, self.store = telegram, store

    def round(self) -> None:
        # Work left from the last round goes first: it is saved, so it does not need the listing.
        site_error = None
        try:
            self.discover()
        except SiteError as error:
            site_error = error
        for project, attempts in self.store.pending():
            try:
                self.process(project, attempts)
            except (SiteError, GeminiError) as error:
                log.warning("المشروع %s: %s", project["id"], error)
                self.store.failed(project, str(error))
                if isinstance(error, Blocked):
                    raise
            # TelegramError ends the round. Everything written so far is saved for the next one.
        if site_error:
            raise site_error

    def discover(self) -> None:
        first_run = self.store.is_empty()
        found = {}
        for url in self.config.listing_urls:
            for project in self.site.listing(url):
                found[project["id"]] = project
        for rank, project in enumerate(sorted(found.values(), key=lambda p: -p["id"])):
            age = age_hours(project["published"])
            old = age is not None and age > self.config.max_age_hours
            skip = old or (first_run and rank >= self.config.first_run_projects)
            if self.store.add(project, "old" if skip else "pending") and not skip:
                log.info("مشروع جديد %s: %s", project["id"], project["title"])

    def rejected_by_rules(self, project: dict) -> str:
        text = f"{project['title']} {project['description']}"
        for word in self.config.exclude_words:
            if word in text:
                return f"كلمة مستبعدة: {word}"
        budget = max_budget(project.get("budget", ""))
        if budget is not None and budget < self.config.min_budget:
            return f"الميزانية {budget:g}$ أقل من الحد"
        if project.get("status") and "مفتوح" not in project["status"]:
            return f"حالة المشروع: {project['status']}"
        return ""

    def process(self, project: dict, attempts: int) -> None:
        if "description" not in project:
            try:
                project.update(self.site.detail(project["url"]))
            except Blocked:
                raise
            except SiteError as error:
                if attempts + 1 >= PAGE_ATTEMPTS:
                    self.store.finish(project, "error", str(error))
                    return
                raise
            self.store.save(project)

        reason = self.rejected_by_rules(project)
        if reason:
            self.store.finish(project, "skipped", reason)
            return

        # After a few failures send the alert without the missing part: a late alert is worth little.
        give_up = attempts + 1 >= GEMINI_ATTEMPTS
        try:
            if "score" not in project:
                project["score"] = self.gemini.score(self.config.profile, project)
                self.store.save(project)
            if project["score"]["score"] < self.config.min_score:
                self.store.finish(project, "skipped", f"توافق {project['score']['score']}: {project['score']['reason']}")
                return
            if "proposal" not in project:
                project["proposal"] = self.gemini.propose(self.config.profile, project)
                self.store.save(project)
        except GeminiError as error:
            if not give_up:
                raise
            log.warning("المشروع %s يُرسل دون Gemini: %s", project["id"], error)

        button = ("افتح المشروع وقدّم عرضك", project["url"])
        for index, text in enumerate(tg.messages(project)):
            if index >= project.get("sent", 0):
                self.telegram.send(text, button if index == 0 else None)
                project["sent"] = index + 1
                self.store.save(project)
        self.store.finish(project, "sent")
        log.info("أُرسل تنبيه المشروع %s", project["id"])

    def notify_problem(self, error: Exception) -> None:
        try:
            self.telegram.send(f"⚠️ توقفت قراءة مستقل: {tg.escape(str(error))}\nسأعيد المحاولة بفواصل أطول.")
        except TelegramError as failure:
            log.error("%s", failure)

    def run(self) -> None:
        wait, reported, failures = self.config.interval, False, 0
        while True:
            try:
                self.round()
                if reported:
                    self.telegram.send("✅ عادت قراءة مستقل للعمل.")
                wait, reported, failures = self.config.interval, False, 0
            except TelegramError as error:
                log.error("%s", error)
            except SiteError as error:
                log.error("%s", error)
                failures += 1
                wait = min(wait * 2, MAX_WAIT)
                serious = isinstance(error, (Blocked, LayoutChanged)) or failures >= 3
                if serious and not reported:
                    self.notify_problem(error)
                    reported = True
            time.sleep(wait)
