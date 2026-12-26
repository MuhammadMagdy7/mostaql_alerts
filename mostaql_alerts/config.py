"""Settings: secrets come from the environment or .env, everything else from config.toml."""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    pass


@dataclass
class Config:
    listing_urls: list[str]
    interval: int
    delay: float
    max_age_hours: float
    first_run_projects: int
    user_agent: str
    min_score: int
    min_budget: float
    exclude_words: list[str]
    score_model: str
    proposal_model: str
    profile: str
    db_path: Path
    gemini_key: str
    telegram_token: str
    telegram_chat: str


def read_env_file(path: Path) -> dict[str, str]:
    values = {}
    if path.exists():
        for line in path.read_text("utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    return values


def load(root: Path = ROOT, need: tuple[str, ...] = ()) -> Config:
    env = read_env_file(root / ".env")
    secret = lambda name: os.environ.get(name) or env.get(name, "")
    missing = [name for name in need if not secret(name)]
    if missing:
        raise ConfigError("قيم ناقصة في ملف .env: " + "، ".join(missing))
    data = tomllib.loads((root / "config.toml").read_text("utf-8-sig"))
    site, rules, gemini = data["mostaql"], data["filter"], data["gemini"]
    return Config(
        listing_urls=site["listing_urls"],
        interval=max(120, site["interval_seconds"]),
        delay=max(1, site["delay_seconds"]),
        max_age_hours=site["max_age_hours"],
        first_run_projects=site["first_run_projects"],
        user_agent=site["user_agent"],
        min_score=rules["min_score"],
        min_budget=rules["min_budget_usd"],
        exclude_words=rules["exclude_words"],
        score_model=gemini["score_model"],
        proposal_model=gemini["proposal_model"],
        profile=(root / "profile.md").read_text("utf-8-sig"),
        db_path=root / "data" / "projects.db",
        gemini_key=secret("GEMINI_API_KEY"),
        telegram_token=secret("TELEGRAM_BOT_TOKEN"),
        telegram_chat=secret("TELEGRAM_CHAT_ID"),
    )
