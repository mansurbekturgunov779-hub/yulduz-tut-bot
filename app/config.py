from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_admin_ids(raw: str | None) -> frozenset[int]:
    if not raw:
        return frozenset()
    ids: set[int] = set()
    for part in raw.split(","):
        s = part.strip()
        if s.isdigit() or (s.startswith("-") and s[1:].isdigit()):
            ids.add(int(s))
    return frozenset(ids)


@dataclass(slots=True)
class Settings:
    bot_token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", "").strip())
    bot_username: str = field(default_factory=lambda: os.getenv("BOT_USERNAME", "yulduz_tut_bot").strip().lstrip("@"))
    webapp_url: str = field(default_factory=lambda: os.getenv("WEBAPP_URL", "http://localhost:8080/webapp/").strip())
    admin_ids: frozenset[int] = field(default_factory=lambda: _parse_admin_ids(os.getenv("ADMIN_IDS")))
    payment_card_number: str = field(default_factory=lambda: os.getenv("PAYMENT_CARD_NUMBER", "8600 0000 0000 0000").strip())
    payment_card_holder: str = field(default_factory=lambda: os.getenv("PAYMENT_CARD_HOLDER", "Admin").strip())
    payment_note: str = field(default_factory=lambda: os.getenv("PAYMENT_NOTE", "To‘lov izohiga Profil ID ni yozing").strip())
    adsgram_block_id: str = field(default_factory=lambda: os.getenv("ADSGRAM_BLOCK_ID", "68861").strip())
    adsgram_secret: str = field(default_factory=lambda: os.getenv("ADSGRAM_SECRET", "").strip())
    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0").strip())
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8080")))
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", str(BASE_DIR / "data" / "yulduz_tut.db")).strip())
    dev_mode: bool = field(default_factory=lambda: _parse_bool(os.getenv("DEV_MODE"), False))
    allow_dev_ads: bool = field(default_factory=lambda: _parse_bool(os.getenv("ALLOW_DEV_ADS"), False))
    tz_offset_hours: int = field(default_factory=lambda: int(os.getenv("TIMEZONE_OFFSET_HOURS", "5")))
    init_data_max_age_sec: int = field(default_factory=lambda: int(os.getenv("INIT_DATA_MAX_AGE_SEC", "86400")))

    @property
    def has_real_bot_token(self) -> bool:
        return bool(self.bot_token) and "CHANGE_ME" not in self.bot_token and ":" in self.bot_token

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else (BASE_DIR / p)


def load_settings() -> Settings:
    return Settings()
