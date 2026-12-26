"""Read public Mostaql pages. No login, and no attempt to get around a refusal."""
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

BASE = "https://mostaql.com"
PROJECT_ID = re.compile(r"/project/(\d+)")
LABELS = {
    "حالة المشروع": "status",
    "الميزانية": "budget",
    "مدة التنفيذ": "duration",
    "معدل التوظيف": "hire_rate",
    "المشاريع المفتوحة": "open_projects",
    "تاريخ التسجيل": "client_since",
}


class SiteError(Exception):
    """A page could not be read this time."""


class Blocked(SiteError):
    """The site refused us. Slow down and tell the owner."""


class LayoutChanged(SiteError):
    """The page loaded but does not look like it used to."""


def clean(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def parse_listing(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    projects = []
    for row in soup.select("tr.project-row"):
        link = row.select_one('h2 a[href*="/project/"], a.details-url[href*="/project/"]')
        if not link:
            continue
        project_id = PROJECT_ID.search(link["href"])
        if not project_id:
            continue
        when = row.select_one("time[datetime]")
        offers = next(
            (t for t in map(clean, row.select(".project__meta li")) if "عرض" in t or "عروض" in t), ""
        )
        projects.append({
            "id": int(project_id[1]),
            "url": f"{BASE}/project/{project_id[1]}",
            "title": clean(link),
            "brief": clean(row.select_one(".project__brief")),
            "published": when["datetime"] if when else "",
            "offers": offers,
        })
    if not projects:
        raise LayoutChanged("لم أجد أي مشروع في صفحة القائمة")
    return projects


def parse_detail(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("#projectDetailsTab .text-wrapper-div, #project-brief .text-wrapper-div, "
                           ".text-wrapper-div.carda__content")
    if not body:
        raise LayoutChanged("لم أجد وصف المشروع في صفحته")
    for br in body.find_all("br"):
        br.replace_with("\n")
    detail = {"description": re.sub(r"\n\s*\n+", "\n", body.get_text()).strip()}
    for row in soup.select(".meta-row, table tr"):
        cells = row.select(".meta-label, .meta-value") or row.find_all("td")
        if len(cells) >= 2:
            key = LABELS.get(clean(cells[0]).rstrip(": "))
            if key:
                detail.setdefault(key, clean(cells[1]))
    skills = [clean(s) for s in soup.select("ul.skills bdi")]
    detail["skills"] = list(dict.fromkeys(s for s in skills if s))
    return detail


def max_budget(text: str) -> float | None:
    """Highest number in a range such as "$250.00 - $500.00"."""
    numbers = re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))
    return max(map(float, numbers)) if numbers else None


def age_hours(published: str, now: datetime | None = None) -> float | None:
    try:
        when = datetime.fromisoformat(published)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - when).total_seconds() / 3600


class Site:
    def __init__(self, user_agent: str, delay: float):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "ar"})
        self.agent, self.delay = user_agent, delay
        self.last = 0.0
        self.robots: RobotFileParser | None = None

    def _get(self, url: str) -> requests.Response:
        time.sleep(max(0.0, self.last + self.delay - time.monotonic()))
        try:
            response = self.session.get(url, timeout=30)
        except requests.RequestException as error:
            raise SiteError(f"تعذر الاتصال بمستقل ({type(error).__name__})") from error
        finally:
            self.last = time.monotonic()
        if response.status_code in (401, 403, 429):
            raise Blocked(f"رفض مستقل الطلب برمز {response.status_code}")
        return response

    def get(self, url: str) -> str:
        if self.robots is None:
            response = self._get(urljoin(BASE, "/robots.txt"))
            if response.status_code >= 500:
                raise SiteError("تعذرت قراءة robots.txt")
            robots = RobotFileParser()
            robots.parse(response.text.splitlines() if response.ok else [])
            self.robots = robots
        if not self.robots.can_fetch(self.agent, url):
            raise Blocked("ملف robots.txt في مستقل لا يسمح بقراءة هذه الصفحة")
        response = self._get(url)
        if not response.ok:
            raise SiteError(f"رد مستقل برمز {response.status_code}")
        return response.text

    def listing(self, url: str) -> list[dict]:
        return parse_listing(self.get(url))

    def detail(self, url: str) -> dict:
        return parse_detail(self.get(url))
