from __future__ import annotations

from typing import Any

PAY_METHODS: list[dict[str, str]] = [
    {"id": "click", "label": "Click/Payme"},
    {"id": "card", "label": "Humo/Uzcard"},
    {"id": "stars", "label": "TG Stars"},
]
PAY_METHOD_MAP: dict[str, dict[str, str]] = {m["id"]: m for m in PAY_METHODS}

VIP_PLANS: list[dict[str, Any]] = [
    {"id": "vip_7d", "title": "7 kunlik", "days": 7, "badge": "Maxsus", "priceUzs": 19000, "priceStars": 90},
    {"id": "vip_30d", "title": "30 kunlik", "days": 30, "badge": "Premium", "priceUzs": 49000, "priceStars": 220},
    {"id": "vip_90d", "title": "90 kunlik", "days": 90, "badge": "Elita", "priceUzs": 119000, "priceStars": 540},
]
VIP_PLAN_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in VIP_PLANS}

STAR_PACKS: list[dict[str, Any]] = [
    {"id": "st_250", "stars": 250, "bonus": 0, "badge": "Boshlang‘ich", "priceUzs": 7000, "priceStars": 30},
    {"id": "st_750", "stars": 750, "bonus": 50, "badge": "Ommabop", "priceUzs": 19000, "priceStars": 85},
    {"id": "st_2000", "stars": 2000, "bonus": 200, "badge": "Pro", "priceUzs": 45000, "priceStars": 200},
    {"id": "st_5000", "stars": 5000, "bonus": 600, "badge": "VIP paket", "priceUzs": 99000, "priceStars": 450},
    {"id": "st_10000", "stars": 10000, "bonus": 1500, "badge": "Elita", "priceUzs": 179000, "priceStars": 800},
]
STAR_PACK_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in STAR_PACKS}

REWARDS: list[dict[str, Any]] = [
    {"id": "card_10k", "category": "card", "badge": "Karta", "title": "10 000 so‘m", "sub": "Humo / Uzcard kartaga", "cost": 3500, "label": "Karta raqami (16 ta raqam)", "ph": "8600 0000 0000 0000", "type": "card"},
    {"id": "card_25k", "category": "card", "badge": "Karta", "title": "25 000 so‘m", "sub": "Humo / Uzcard kartaga", "cost": 8000, "label": "Karta raqami (16 ta raqam)", "ph": "9860 0000 0000 0000", "type": "card"},
    {"id": "stars_50", "category": "stars", "badge": "Stars", "title": "50 Telegram Stars", "sub": "Telegram akkauntingizga", "cost": 4200, "label": "Telegram @username", "ph": "@username", "type": "username"},
    {"id": "stars_100", "category": "stars", "badge": "Stars", "title": "100 Telegram Stars", "sub": "Telegram akkauntingizga", "cost": 8000, "label": "Telegram @username", "ph": "@username", "type": "username"},
    {"id": "pubg_60uc", "category": "coupon", "badge": "PUBG", "title": "PUBG Mobile — 60 UC", "sub": "Redeem kupon / Player ID", "cost": 5000, "label": "PUBG Player ID", "ph": "5123456789", "type": "id"},
    {"id": "ff_100", "category": "coupon", "badge": "Free Fire", "title": "Free Fire — 100 Olmos", "sub": "Kupon kodi / ID", "cost": 4800, "label": "Free Fire ID", "ph": "1234567890", "type": "id"},
    {"id": "mlbb_86", "category": "coupon", "badge": "MLBB", "title": "MLBB — 86 Olmos", "sub": "User ID (Zone ID)", "cost": 5200, "label": "MLBB ID (Zone ID)", "ph": "12345678 (1234)", "type": "text"},
    {"id": "steam_5usd", "category": "coupon", "badge": "Steam", "title": "Steam — $5 kupon", "sub": "Wallet Gift Code", "cost": 18000, "label": "Telegram @username", "ph": "@username", "type": "username"},
]
REWARD_MAP: dict[str, dict[str, Any]] = {r["id"]: r for r in REWARDS}

DEFAULT_CHANNELS: list[dict[str, Any]] = [
    {
        "id": "ch_main",
        "handle": "@yulduz_tut_rasmiy",
        "chat_id": "@yulduz_tut_rasmiy",
        "title": "Asosiy kanal",
        "sub": "Yangiliklar va promo-kodlar",
        "url": "https://t.me/yulduz_tut_rasmiy",
        "lives_reward": 2,
        "points_reward": 20,
        "sort_order": 1,
    },
    {
        "id": "ch_wins",
        "handle": "@yulduz_tut_sovrinlar",
        "chat_id": "@yulduz_tut_sovrinlar",
        "title": "Sovrinlar kanali",
        "sub": "G‘oliblar va to‘lov isbotlari",
        "url": "https://t.me/yulduz_tut_sovrinlar",
        "lives_reward": 1,
        "points_reward": 15,
        "sort_order": 2,
    },
    {
        "id": "ch_chat",
        "handle": "@yulduz_tut_chat",
        "chat_id": "@yulduz_tut_chat",
        "title": "Hamjamiyat chati",
        "sub": "O‘yinchilar bilan suhbat",
        "url": "https://t.me/yulduz_tut_chat",
        "lives_reward": 1,
        "points_reward": 10,
        "sort_order": 3,
    },
]

GAME_MODES: dict[str, dict[str, Any]] = {
    "catcher": {"duration": 35, "min_elapsed": 5.0, "max_hearts": 2},
    "reflex": {"duration": 30, "min_elapsed": 2.0, "max_hearts": 0},
}

INITIAL_LIVES = 5
INITIAL_BALANCE = 0
REFERRAL_LIFE_BONUS = 1
REFERRAL_SCORE_SHARE = 0.05


def get_limits(is_vip: bool) -> dict[str, Any]:
    return {
        "isVip": is_vip,
        "maxLives": 12 if is_vip else 8,
        "adsLimit": 15 if is_vip else 10,
        "dailyLives": 2 if is_vip else 1,
        "dailyPoints": 15 if is_vip else 5,
        "adLives": 2 if is_vip else 1,
        "adPoints": 15 if is_vip else 10,
        "vipBonusRate": 0.25 if is_vip else 0.0,
    }
