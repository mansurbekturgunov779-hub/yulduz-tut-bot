from __future__ import annotations

import logging
import math
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.catalog import (
    GAME_MODES,
    INITIAL_BALANCE,
    INITIAL_LIVES,
    PAY_METHOD_MAP,
    PAY_METHODS,
    REFERRAL_LIFE_BONUS,
    REFERRAL_SCORE_SHARE,
    REWARD_MAP,
    REWARDS,
    STAR_PACK_MAP,
    STAR_PACKS,
    VIP_PLAN_MAP,
    VIP_PLANS,
    get_limits,
)
from app.config import Settings
from app.db import Database, format_profile_id, now_sec

logger = logging.getLogger(__name__)


class ServiceError(ValueError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _is_vip(user: dict[str, Any], ts: int | None = None) -> bool:
    cur = now_sec() if ts is None else ts
    return int(user.get("vip_until") or 0) > cur


def _parse_ref_id(start_param: str | None) -> int | None:
    if not start_param:
        return None
    s = start_param.strip()
    if s.startswith("ref_"):
        s = s[4:]
    if s.isdigit():
        val = int(s)
        return val if val > 0 else None
    return None


def validate_destination(reward: dict[str, Any], raw: str) -> str:
    v = raw.strip()
    if not v:
        raise ServiceError("Ma’lumotni kiriting.")
    rtype = reward.get("type")
    if rtype == "card":
        digits = re.sub(r"\D", "", v)
        if len(digits) != 16:
            raise ServiceError("Karta raqami 16 ta raqam bo‘lishi kerak.")
        return " ".join(digits[i : i + 4] for i in range(0, 16, 4))
    if rtype == "username":
        if not re.fullmatch(r"@?[a-zA-Z0-9_]{5,32}", v):
            raise ServiceError("To‘g‘ri @username kiriting.")
        return v if v.startswith("@") else f"@{v}"
    if rtype == "id":
        clean = re.sub(r"\s+", "", v)
        if not re.fullmatch(r"\d{5,15}", clean):
            raise ServiceError("To‘g‘ri raqamli Player ID kiriting.")
        return clean
    if len(v) < 4 or len(v) > 120:
        raise ServiceError("4–120 ta belgi oralig‘ida ma’lumot kiriting.")
    return v


class GameService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def today_key(self) -> str:
        tz = timezone(timedelta(hours=self.settings.tz_offset_hours))
        return datetime.now(tz).strftime("%Y-%m-%d")

    async def _refresh_daily_ads(self, user: dict[str, Any]) -> dict[str, Any]:
        today = self.today_key()
        if user.get("ads_date") != today:
            await self.db.execute(
                "UPDATE users SET ads_date = ?, ads_today = 0, updated_at = ? WHERE id = ?",
                (today, now_sec(), user["id"]),
            )
            await self.db.commit()
            user["ads_date"] = today
            user["ads_today"] = 0
        return user

    async def ensure_user(
        self,
        user_id: int,
        first_name: str = "O‘yinchi",
        username: str = "",
        ref_param: str | None = None,
    ) -> tuple[dict[str, Any], bool, int | None]:
        """Returns (user_dict, is_new, awarded_referrer_id)."""
        async with self.db.lock:
            existing = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            ts = now_sec()
            today = self.today_key()
            clean_name = (first_name or "O‘yinchi").strip()[:64]
            clean_username = (username or "").strip().lstrip("@")[:64]

            if existing is not None:
                if existing["first_name"] != clean_name or existing["username"] != clean_username:
                    await self.db.execute(
                        "UPDATE users SET first_name = ?, username = ?, updated_at = ? WHERE id = ?",
                        (clean_name, clean_username, ts, user_id),
                    )
                    await self.db.commit()
                    existing["first_name"] = clean_name
                    existing["username"] = clean_username
                existing = await self._refresh_daily_ads(existing)
                return existing, False, None

            ref_id = _parse_ref_id(ref_param)
            awarded_referrer: int | None = None
            if ref_id is not None and ref_id != user_id:
                ref_row = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (ref_id,))
                if ref_row is not None:
                    awarded_referrer = ref_id
                    ref_lim = get_limits(_is_vip(ref_row, ts))
                    new_ref_lives = min(ref_lim["maxLives"], int(ref_row["lives"]) + REFERRAL_LIFE_BONUS)
                    await self.db.execute(
                        "UPDATE users SET lives = ?, referral_count = referral_count + 1, updated_at = ? WHERE id = ?",
                        (new_ref_lives, ts, ref_id),
                    )

            await self.db.execute(
                """
                INSERT INTO users (
                    id, profile_id, username, first_name, lives, balance, weekly_score,
                    best_catcher, best_reflex, best_combo, games_played, total_stars, total_diamonds,
                    vip_until, ads_today, ads_date, last_daily, sound_on, referred_by,
                    referral_count, referral_bonus, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 1, 0, 0, 0, 0, 0, ?, '', 1, ?, 0, 0, ?, ?)
                """,
                (
                    user_id,
                    format_profile_id(user_id),
                    clean_username,
                    clean_name,
                    INITIAL_LIVES,
                    INITIAL_BALANCE,
                    today,
                    awarded_referrer,
                    ts,
                    ts,
                ),
            )
            await self.db.commit()
            created = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            assert created is not None
            return created, True, awarded_referrer

    async def get_public_config(self) -> dict[str, Any]:
        return {
            "botUsername": self.settings.bot_username,
            "adsgramBlockId": self.settings.adsgram_block_id,
            "adsMode": "adsgram" if self.settings.adsgram_block_id else ("dev" if self.settings.allow_dev_ads else "disabled"),
            "devMode": self.settings.dev_mode,
            "paymentCard": self.settings.payment_card_number,
            "paymentHolder": self.settings.payment_card_holder,
            "paymentNote": self.settings.payment_note,
            "payMethods": PAY_METHODS,
            "vipPlans": VIP_PLANS,
            "starPacks": STAR_PACKS,
            "rewards": REWARDS,
        }

    async def get_state(self, user_id: int) -> dict[str, Any]:
        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            user = await self._refresh_daily_ads(user)

        ts = now_sec()
        today = self.today_key()
        is_vip = _is_vip(user, ts)
        lim = get_limits(is_vip)

        channels = await self.db.fetchall(
            "SELECT id, handle, title, sub, url, lives_reward, points_reward FROM channels WHERE is_active = 1 ORDER BY sort_order ASC, id ASC"
        )
        claimed_rows = await self.db.fetchall("SELECT channel_id FROM channel_claims WHERE user_id = ?", (user_id,))
        claimed_ids = [r["channel_id"] for r in claimed_rows]

        top_rows = await self.db.fetchall(
            "SELECT id, first_name, username, weekly_score, vip_until FROM users ORDER BY weekly_score DESC, id ASC LIMIT 10"
        )
        rank_row = await self.db.fetchone(
            "SELECT COUNT(*) + 1 AS pos FROM users WHERE weekly_score > ? OR (weekly_score = ? AND id < ?)",
            (user["weekly_score"], user["weekly_score"], user_id),
        )
        my_rank = int(rank_row["pos"]) if rank_row else 1

        leaderboard = [
            {
                "name": r["first_name"] or (f"@{r['username']}" if r["username"] else f"YT-{r['id']}"),
                "score": int(r["weekly_score"]),
                "isVip": int(r["vip_until"] or 0) > ts,
                "me": int(r["id"]) == user_id,
            }
            for r in top_rows
        ]
        # Next player ahead of user for rank gap banner
        above_row = await self.db.fetchone(
            """
            SELECT first_name, username, weekly_score FROM users
            WHERE weekly_score > ? OR (weekly_score = ? AND id < ?)
            ORDER BY weekly_score ASC, id DESC LIMIT 1
            """,
            (user["weekly_score"], user["weekly_score"], user_id),
        )
        gap_info = None
        if above_row is not None:
            gap_info = {
                "targetName": above_row["first_name"] or (f"@{above_row['username']}" if above_row["username"] else "O‘yinchi"),
                "needed": max(1, int(above_row["weekly_score"]) - int(user["weekly_score"]) + 1),
                "targetRank": max(1, my_rank - 1),
            }

        wd_rows = await self.db.fetchall(
            "SELECT id, title, dest, cost, status, admin_note, created_at FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT 15",
            (user_id,),
        )
        pay_rows = await self.db.fetchall(
            "SELECT id, kind, item_id, title, days, stars_total, amount_uzs, amount_tg_stars, method, note, status, created_at FROM payments WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user_id,),
        )
        purchases = [
            {
                "id": p["id"],
                "totalStars": int(p["stars_total"]),
                "priceUzs": int(p["amount_uzs"]),
                "payLabel": PAY_METHOD_MAP.get(p["method"], {}).get("label", p["method"]),
                "status": p["status"],
                "createdAt": int(p["created_at"]),
            }
            for p in pay_rows
            if p["kind"] == "stars"
        ]
        vip_requests = [
            {
                "id": p["id"],
                "title": p["title"],
                "days": int(p["days"]),
                "priceUzs": int(p["amount_uzs"]),
                "payLabel": PAY_METHOD_MAP.get(p["method"], {}).get("label", p["method"]),
                "status": p["status"],
                "createdAt": int(p["created_at"]),
            }
            for p in pay_rows
            if p["kind"] == "vip"
        ]

        return {
            "user": {
                "id": int(user["id"]),
                "profileId": user["profile_id"],
                "firstName": user["first_name"],
                "username": user["username"],
                "lives": int(user["lives"]),
                "balance": int(user["balance"]),
                "weekly": int(user["weekly_score"]),
                "best": int(user["best_catcher"]),
                "bestReflex": int(user["best_reflex"]),
                "bestCombo": int(user["best_combo"]),
                "gamesPlayed": int(user["games_played"]),
                "totalStars": int(user["total_stars"]),
                "totalDiamonds": int(user["total_diamonds"]),
                "vipUntil": int(user["vip_until"] or 0),
                "isVip": is_vip,
                "adsToday": int(user["ads_today"]),
                "adsDate": user["ads_date"],
                "dailyClaimed": user["last_daily"] == today,
                "soundOn": bool(user["sound_on"]),
                "referralCount": int(user["referral_count"]),
                "referralBonus": int(user["referral_bonus"]),
                "referralLink": f"https://t.me/{self.settings.bot_username}?start=ref_{user['id']}",
            },
            "limits": lim,
            "channels": [
                {
                    "id": ch["id"],
                    "handle": ch["handle"],
                    "title": ch["title"],
                    "sub": ch["sub"],
                    "url": ch["url"],
                    "lives": int(ch["lives_reward"]),
                    "points": int(ch["points_reward"]),
                    "claimed": ch["id"] in claimed_ids,
                }
                for ch in channels
            ],
            "leaderboard": leaderboard,
            "myRank": my_rank,
            "rankGap": gap_info,
            "history": [
                {
                    "id": w["id"],
                    "title": w["title"],
                    "dest": w["dest"],
                    "cost": int(w["cost"]),
                    "status": w["status"],
                    "adminNote": w["admin_note"],
                    "createdAt": int(w["created_at"]),
                }
                for w in wd_rows
            ],
            "purchases": purchases,
            "vipRequests": vip_requests,
            "config": await self.get_public_config(),
        }

    async def set_sound(self, user_id: int, sound_on: bool) -> dict[str, Any]:
        async with self.db.lock:
            await self.db.execute(
                "UPDATE users SET sound_on = ?, updated_at = ? WHERE id = ?",
                (1 if sound_on else 0, now_sec(), user_id),
            )
            await self.db.commit()
        return {"soundOn": bool(sound_on)}

    async def claim_daily_bonus(self, user_id: int) -> dict[str, Any]:
        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            today = self.today_key()
            if user["last_daily"] == today:
                raise ServiceError("Bugungi kunlik sovg‘a allaqachon olingan.", 409)
            ts = now_sec()
            lim = get_limits(_is_vip(user, ts))
            new_lives = min(lim["maxLives"], int(user["lives"]) + lim["dailyLives"])
            await self.db.execute(
                """
                UPDATE users
                SET lives = ?, balance = balance + ?, weekly_score = weekly_score + ?, last_daily = ?, updated_at = ?
                WHERE id = ? AND last_daily != ?
                """,
                (new_lives, lim["dailyPoints"], lim["dailyPoints"], today, ts, user_id, today),
            )
            await self.db.commit()
        return {
            "livesAdded": lim["dailyLives"],
            "pointsAdded": lim["dailyPoints"],
            "state": await self.get_state(user_id),
        }

    async def start_game(self, user_id: int, mode: str) -> dict[str, Any]:
        if mode not in GAME_MODES:
            raise ServiceError("Noto‘g‘ri o‘yin rejimi.")
        cfg = GAME_MODES[mode]
        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            if int(user["lives"]) <= 0:
                raise ServiceError("Jon tugadi! Reklama ko‘rib yoki kunlik bonusdan jon oling.", 400)

            cur = await self.db.execute(
                "UPDATE users SET lives = lives - 1, updated_at = ? WHERE id = ? AND lives > 0",
                (now_sec(), user_id),
            )
            if cur.rowcount == 0:
                raise ServiceError("Jon tugadi!", 400)

            # Close stale active sessions for this user
            await self.db.execute(
                "UPDATE game_sessions SET status = 'aborted', finished_at = ? WHERE user_id = ? AND status = 'active'",
                (time.time(), user_id),
            )

            session_id = uuid.uuid4().hex
            started_at = time.time()
            await self.db.execute(
                """
                INSERT INTO game_sessions (id, user_id, mode, status, started_at, duration_sec)
                VALUES (?, ?, ?, 'active', ?, ?)
                """,
                (session_id, user_id, mode, started_at, cfg["duration"]),
            )
            await self.db.commit()
            is_vip = _is_vip(user)

        return {
            "sessionId": session_id,
            "mode": mode,
            "duration": cfg["duration"],
            "startedAt": started_at,
            "isVip": is_vip,
            "state": await self.get_state(user_id),
        }

    async def finish_game(
        self,
        user_id: int,
        session_id: str,
        raw_score: int,
        stars_caught: int,
        diamonds_caught: int,
        bombs_hit: int,
        max_combo: int,
        mistakes: int = 0,
        hearts_caught: int = 0,
    ) -> dict[str, Any]:
        for name, val in (
            ("score", raw_score),
            ("stars", stars_caught),
            ("diamonds", diamonds_caught),
            ("bombs", bombs_hit),
            ("mistakes", mistakes),
            ("hearts", hearts_caught),
        ):
            if val < 0:
                raise ServiceError(f"Noto‘g‘ri qiymat: {name}.")

        async with self.db.lock:
            sess = await self.db.fetchone(
                "SELECT * FROM game_sessions WHERE id = ? AND user_id = ?",
                (session_id, user_id),
            )
            if sess is None:
                raise ServiceError("O‘yin sessiyasi topilmadi.", 404)
            if sess["status"] != "active":
                raise ServiceError("Bu o‘yin sessiyasi allaqachon yakunlangan.", 409)

            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)

            mode = sess["mode"]
            cfg = GAME_MODES[mode]
            now_f = time.time()
            elapsed = max(0.0, now_f - float(sess["started_at"]))
            if elapsed < cfg["min_elapsed"]:
                raise ServiceError("O‘yin juda tez yakunlandi (anti-cheat).", 400)
            if elapsed > cfg["duration"] + 3600:
                raise ServiceError("O‘yin sessiyasi muddati o‘tgan.", 400)

            clamped_elapsed = min(elapsed, float(cfg["duration"]) + 5.0)
            capped_hearts = min(int(hearts_caught), cfg["max_hearts"])
            capped_combo = max(1, min(3, int(max_combo)))

            total_items = stars_caught + diamonds_caught + capped_hearts
            max_rate = 5.0 if mode == "catcher" else 4.5
            if total_items > math.ceil(clamped_elapsed * max_rate) + 5:
                raise ServiceError("Natija shubhali (anti-cheat: predmetlar soni haddan ziyod).", 400)

            if mode == "catcher":
                max_possible = stars_caught * 18 + diamonds_caught * 48 + capped_hearts * 12
            else:
                max_possible = stars_caught * 12 + diamonds_caught * 30
            if raw_score > max_possible:
                raise ServiceError("Natija shubhali (anti-cheat: ball mos kelmadi).", 400)

            ts = now_sec()
            is_vip = _is_vip(user, ts)
            lim = get_limits(is_vip)

            # Calculate hearts gained vs overflow points
            current_lives = int(user["lives"])
            room = max(0, lim["maxLives"] - current_lives)
            hearts_to_lives = min(capped_hearts, room)
            new_lives = current_lives + hearts_to_lives

            vip_bonus = math.floor(raw_score * 0.25) if is_vip else 0
            total = int(raw_score) + vip_bonus

            prev_best = int(user["best_reflex"] if mode == "reflex" else user["best_catcher"])
            is_record = total > prev_best and total > 0

            await self.db.execute(
                """
                UPDATE game_sessions
                SET status = 'finished', finished_at = ?, raw_score = ?, vip_bonus = ?, total_score = ?,
                    stars_caught = ?, diamonds_caught = ?, bombs_hit = ?, max_combo = ?, mistakes = ?, hearts_caught = ?
                WHERE id = ? AND status = 'active'
                """,
                (
                    now_f,
                    raw_score,
                    vip_bonus,
                    total,
                    stars_caught,
                    diamonds_caught,
                    bombs_hit,
                    capped_combo,
                    mistakes,
                    capped_hearts,
                    session_id,
                ),
            )

            best_col = "best_reflex" if mode == "reflex" else "best_catcher"
            await self.db.execute(
                f"""
                UPDATE users
                SET lives = ?, balance = balance + ?, weekly_score = weekly_score + ?,
                    {best_col} = MAX({best_col}, ?),
                    best_combo = MAX(best_combo, ?),
                    games_played = games_played + 1,
                    total_stars = total_stars + ?,
                    total_diamonds = total_diamonds + ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_lives, total, total, total, capped_combo, stars_caught, diamonds_caught, ts, user_id),
            )

            # 5% referral bonus to inviter
            ref_id = user.get("referred_by")
            ref_bonus = math.floor(total * REFERRAL_SCORE_SHARE) if (ref_id and total > 0) else 0
            if ref_id and ref_bonus > 0:
                await self.db.execute(
                    "UPDATE users SET balance = balance + ?, referral_bonus = referral_bonus + ?, updated_at = ? WHERE id = ?",
                    (ref_bonus, ref_bonus, ts, ref_id),
                )

            await self.db.commit()

        return {
            "sessionId": session_id,
            "rawScore": raw_score,
            "vipBonus": vip_bonus,
            "totalScore": total,
            "isRecord": is_record,
            "heartsToLives": hearts_to_lives,
            "refBonus": ref_bonus,
            "state": await self.get_state(user_id),
        }

    async def record_adsgram_event(self, user_id: int, event_id: str, purpose: str) -> dict[str, Any]:
        if purpose not in {"life", "points", "double"}:
            raise ServiceError("Noto‘g‘ri reklama maqsadi.")
        if not event_id or len(event_id) > 128:
            raise ServiceError("Noto‘g‘ri event_id.")
        async with self.db.lock:
            exists = await self.db.fetchone("SELECT id FROM ad_events WHERE id = ?", (event_id,))
            if exists:
                return {"ok": True, "duplicate": True}
            user = await self.db.fetchone("SELECT id FROM users WHERE id = ?", (user_id,))
            if not user:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            await self.db.execute(
                "INSERT INTO ad_events (id, user_id, purpose, provider, used, created_at) VALUES (?, ?, ?, 'adsgram', 0, ?)",
                (event_id, user_id, purpose, now_sec()),
            )
            await self.db.commit()
        return {"ok": True, "duplicate": False}

    async def claim_ad_reward(
        self,
        user_id: int,
        purpose: str,
        session_id: str | None = None,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        if purpose not in {"life", "points", "double"}:
            raise ServiceError("Noto‘g‘ri reklama maqsadi.")

        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            user = await self._refresh_daily_ads(user)
            ts = now_sec()
            lim = get_limits(_is_vip(user, ts))

            if int(user["ads_today"]) >= lim["adsLimit"]:
                raise ServiceError("Kunlik reklama limiti tugadi!", 400)

            ad_row: dict[str, Any] | None = None
            if event_id:
                ad_row = await self.db.fetchone(
                    "SELECT * FROM ad_events WHERE id = ? AND user_id = ? AND used = 0",
                    (event_id, user_id),
                )
            elif not self.settings.allow_dev_ads:
                # Try picking any unused verified Adsgram event for this purpose
                ad_row = await self.db.fetchone(
                    "SELECT * FROM ad_events WHERE user_id = ? AND purpose = ? AND used = 0 ORDER BY created_at DESC LIMIT 1",
                    (user_id, purpose),
                )

            if ad_row is None and not self.settings.allow_dev_ads:
                raise ServiceError("Reklama ko‘rilgani server tomonidan tasdiqlanmadi. Adsgram sozlang yoki ALLOW_DEV_ADS=true yoqing.", 402)

            reward_payload: dict[str, Any] = {"purpose": purpose}

            if purpose == "life":
                new_lives = min(lim["maxLives"], int(user["lives"]) + lim["adLives"])
                await self.db.execute(
                    "UPDATE users SET lives = ?, ads_today = ads_today + 1, updated_at = ? WHERE id = ?",
                    (new_lives, ts, user_id),
                )
                reward_payload["livesAdded"] = lim["adLives"]
            elif purpose == "points":
                await self.db.execute(
                    "UPDATE users SET balance = balance + ?, weekly_score = weekly_score + ?, ads_today = ads_today + 1, updated_at = ? WHERE id = ?",
                    (lim["adPoints"], lim["adPoints"], ts, user_id),
                )
                reward_payload["pointsAdded"] = lim["adPoints"]
            else:
                if not session_id:
                    raise ServiceError("sessionId kerak.")
                sess = await self.db.fetchone(
                    "SELECT * FROM game_sessions WHERE id = ? AND user_id = ? AND status = 'finished'",
                    (session_id, user_id),
                )
                if sess is None:
                    raise ServiceError("O‘yin natijasi topilmadi.", 404)
                if int(sess["doubled"]) == 1:
                    raise ServiceError("Bu o‘yin ballari allaqachon 2x qilingan.", 409)
                bonus = int(sess["total_score"])
                if bonus <= 0:
                    raise ServiceError("0 ballni ikki barobar qilib bo‘lmaydi.", 400)
                await self.db.execute("UPDATE game_sessions SET doubled = 1 WHERE id = ?", (session_id,))
                await self.db.execute(
                    "UPDATE users SET balance = balance + ?, weekly_score = weekly_score + ?, ads_today = ads_today + 1, updated_at = ? WHERE id = ?",
                    (bonus, bonus, ts, user_id),
                )
                reward_payload["pointsAdded"] = bonus
                reward_payload["doubledTotal"] = bonus * 2

            if ad_row is not None:
                await self.db.execute(
                    "UPDATE ad_events SET used = 1, session_id = ? WHERE id = ?",
                    (session_id, ad_row["id"]),
                )
            else:
                dev_ev = f"dev_{uuid.uuid4().hex}"
                await self.db.execute(
                    "INSERT INTO ad_events (id, user_id, purpose, session_id, provider, used, created_at) VALUES (?, ?, ?, ?, 'dev', 1, ?)",
                    (dev_ev, user_id, purpose, session_id, ts),
                )

            await self.db.commit()

        reward_payload["state"] = await self.get_state(user_id)
        return reward_payload

    async def verify_and_claim_channel(self, user_id: int, channel_id: str, bot: Any | None) -> dict[str, Any]:
        ch = await self.db.fetchone("SELECT * FROM channels WHERE id = ? AND is_active = 1", (channel_id,))
        if ch is None:
            raise ServiceError("Kanal topilmadi.", 404)

        already = await self.db.fetchone(
            "SELECT 1 FROM channel_claims WHERE user_id = ? AND channel_id = ?",
            (user_id, channel_id),
        )
        if already:
            raise ServiceError("Bu kanal bonusi allaqachon olingan.", 409)

        # Real Telegram Bot API membership verification
        if bot is not None and self.settings.has_real_bot_token:
            try:
                member = await bot.get_chat_member(chat_id=ch["chat_id"], user_id=user_id)
                status = str(getattr(member, "status", ""))
                # aiogram enums may look like 'ChatMemberStatus.MEMBER' or 'member'
                status_val = getattr(member.status, "value", status).lower()
                if status_val not in {"member", "administrator", "creator", "owner"}:
                    raise ServiceError(f"Siz hali {ch['handle']} kanaliga obuna bo‘lmagansiz.")
            except ServiceError:
                raise
            except Exception as exc:
                logger.warning("get_chat_member failed for %s / %s: %s", ch["chat_id"], user_id, exc)
                raise ServiceError(
                    f"Obunani tekshirib bo‘lmadi. Bot {ch['handle']} kanalida admin ekanligiga ishonch hosil qiling.",
                    502,
                ) from exc
        elif not self.settings.dev_mode:
            raise ServiceError("Telegram Bot ulanmagan (BOT_TOKEN kerak).", 503)

        async with self.db.lock:
            exists = await self.db.fetchone(
                "SELECT 1 FROM channel_claims WHERE user_id = ? AND channel_id = ?",
                (user_id, channel_id),
            )
            if exists:
                raise ServiceError("Bu kanal bonusi allaqachon olingan.", 409)
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            ts = now_sec()
            lim = get_limits(_is_vip(user, ts))
            new_lives = min(lim["maxLives"], int(user["lives"]) + int(ch["lives_reward"]))
            pts = int(ch["points_reward"])
            await self.db.execute(
                "INSERT INTO channel_claims (user_id, channel_id, claimed_at) VALUES (?, ?, ?)",
                (user_id, channel_id, ts),
            )
            await self.db.execute(
                "UPDATE users SET lives = ?, balance = balance + ?, weekly_score = weekly_score + ?, updated_at = ? WHERE id = ?",
                (new_lives, pts, pts, ts, user_id),
            )
            await self.db.commit()

        return {
            "channelId": channel_id,
            "livesAdded": int(ch["lives_reward"]),
            "pointsAdded": pts,
            "state": await self.get_state(user_id),
        }

    async def create_withdrawal(self, user_id: int, reward_id: str, raw_dest: str) -> dict[str, Any]:
        reward = REWARD_MAP.get(reward_id)
        if reward is None:
            raise ServiceError("Sovrin topilmadi.", 404)
        dest = validate_destination(reward, raw_dest)
        cost = int(reward["cost"])

        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            if int(user["balance"]) < cost:
                raise ServiceError(f"Balans yetarli emas! Yana {cost - int(user['balance'])} ball kerak.", 400)

            ts = now_sec()
            cur = await self.db.execute(
                "UPDATE users SET balance = balance - ?, updated_at = ? WHERE id = ? AND balance >= ?",
                (cost, ts, user_id, cost),
            )
            if cur.rowcount == 0:
                raise ServiceError("Balans yetarli emas.", 400)

            cur = await self.db.execute(
                """
                INSERT INTO withdrawals (user_id, reward_id, title, category, cost, dest, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (user_id, reward_id, reward["title"], reward["category"], cost, dest, ts),
            )
            wd_id = int(cur.lastrowid)
            await self.db.commit()

        return {
            "withdrawal": {
                "id": wd_id,
                "userId": user_id,
                "profileId": user["profile_id"],
                "firstName": user["first_name"],
                "username": user["username"],
                "title": reward["title"],
                "cost": cost,
                "dest": dest,
                "status": "pending",
            },
            "state": await self.get_state(user_id),
        }

    async def resolve_withdrawal(
        self,
        withdrawal_id: int,
        approve: bool,
        admin_id: int,
        note: str = "",
    ) -> dict[str, Any]:
        async with self.db.lock:
            wd = await self.db.fetchone("SELECT * FROM withdrawals WHERE id = ?", (withdrawal_id,))
            if wd is None:
                raise ServiceError("So‘rov topilmadi.", 404)
            if wd["status"] != "pending":
                raise ServiceError(f"So‘rov allaqachon yakunlangan ({wd['status']}).", 409)

            new_status = "approved" if approve else "rejected"
            ts = now_sec()
            await self.db.execute(
                "UPDATE withdrawals SET status = ?, admin_id = ?, admin_note = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                (new_status, admin_id, note[:200], ts, withdrawal_id),
            )
            if not approve:
                await self.db.execute(
                    "UPDATE users SET balance = balance + ?, updated_at = ? WHERE id = ?",
                    (int(wd["cost"]), ts, int(wd["user_id"])),
                )
            await self.db.commit()
            wd["status"] = new_status
            return wd

    async def create_payment(
        self,
        user_id: int,
        kind: str,
        item_id: str,
        method: str,
        note: str = "",
    ) -> dict[str, Any]:
        if kind not in {"vip", "stars"}:
            raise ServiceError("Noto‘g‘ri to‘lov turi.")
        if method not in PAY_METHOD_MAP:
            raise ServiceError("Noto‘g‘ri to‘lov usuli.")

        if kind == "vip":
            item = VIP_PLAN_MAP.get(item_id)
            if item is None:
                raise ServiceError("VIP tarif topilmadi.", 404)
            title = f"{item['title']} VIP"
            days = int(item["days"])
            stars_total = 0
            amount_uzs = int(item["priceUzs"])
            amount_tg_stars = int(item["priceStars"])
        else:
            item = STAR_PACK_MAP.get(item_id)
            if item is None:
                raise ServiceError("Yulduz paketi topilmadi.", 404)
            stars_total = int(item["stars"]) + int(item["bonus"])
            title = f"{stars_total} ★ ({item['badge']})"
            days = 0
            amount_uzs = int(item["priceUzs"])
            amount_tg_stars = int(item["priceStars"])

        nonce = secrets.token_hex(6)
        payload = f"yt:{kind}:{item_id}:{user_id}:{nonce}"
        clean_note = note.strip()[:120]

        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            ts = now_sec()
            cur = await self.db.execute(
                """
                INSERT INTO payments (
                    user_id, kind, item_id, title, days, stars_total, amount_uzs, amount_tg_stars,
                    method, note, payload, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (user_id, kind, item_id, title, days, stars_total, amount_uzs, amount_tg_stars, method, clean_note, payload, ts),
            )
            pay_id = int(cur.lastrowid)
            await self.db.commit()

        return {
            "id": pay_id,
            "userId": user_id,
            "profileId": user["profile_id"],
            "firstName": user["first_name"],
            "username": user["username"],
            "kind": kind,
            "itemId": item_id,
            "title": title,
            "days": days,
            "starsTotal": stars_total,
            "amountUzs": amount_uzs,
            "amountTgStars": amount_tg_stars,
            "method": method,
            "payLabel": PAY_METHOD_MAP[method]["label"],
            "note": clean_note,
            "payload": payload,
            "status": "pending",
        }

    async def _apply_payment_benefit(self, payment: dict[str, Any], ts: int) -> None:
        uid = int(payment["user_id"])
        if payment["kind"] == "vip":
            user = await self.db.fetchone("SELECT vip_until, lives FROM users WHERE id = ?", (uid,))
            if user is None:
                return
            base = max(ts, int(user["vip_until"] or 0))
            new_until = base + int(payment["days"]) * 86400
            new_lives = min(get_limits(True)["maxLives"], int(user["lives"]) + 2)
            await self.db.execute(
                "UPDATE users SET vip_until = ?, lives = ?, updated_at = ? WHERE id = ?",
                (new_until, new_lives, ts, uid),
            )
        else:
            await self.db.execute(
                "UPDATE users SET balance = balance + ?, updated_at = ? WHERE id = ?",
                (int(payment["stars_total"]), ts, uid),
            )

    async def mark_stars_payment_paid(
        self,
        payload: str,
        tg_charge_id: str,
        total_amount: int,
    ) -> dict[str, Any]:
        async with self.db.lock:
            existing_charge = await self.db.fetchone(
                "SELECT * FROM payments WHERE tg_charge_id = ?", (tg_charge_id,)
            )
            if existing_charge:
                return existing_charge

            payment = await self.db.fetchone("SELECT * FROM payments WHERE payload = ?", (payload,))
            if payment is None:
                raise ServiceError("To‘lov topilmadi.", 404)
            if payment["status"] == "paid":
                return payment
            if int(payment["amount_tg_stars"]) != int(total_amount):
                raise ServiceError("To‘lov summasi mos kelmadi.", 400)

            ts = now_sec()
            await self.db.execute(
                "UPDATE payments SET status = 'paid', tg_charge_id = ?, resolved_at = ? WHERE id = ?",
                (tg_charge_id, ts, int(payment["id"])),
            )
            await self._apply_payment_benefit(payment, ts)
            await self.db.commit()
            payment["status"] = "paid"
            payment["tg_charge_id"] = tg_charge_id
            return payment

    async def resolve_manual_payment(
        self,
        payment_id: int,
        approve: bool,
        admin_id: int,
    ) -> dict[str, Any]:
        async with self.db.lock:
            payment = await self.db.fetchone("SELECT * FROM payments WHERE id = ?", (payment_id,))
            if payment is None:
                raise ServiceError("To‘lov so‘rovi topilmadi.", 404)
            if payment["status"] != "pending":
                raise ServiceError(f"Bu to‘lov allaqachon yakunlangan ({payment['status']}).", 409)

            new_status = "paid" if approve else "rejected"
            ts = now_sec()
            await self.db.execute(
                "UPDATE payments SET status = ?, admin_id = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                (new_status, admin_id, ts, payment_id),
            )
            if approve:
                await self._apply_payment_benefit(payment, ts)
            await self.db.commit()
            payment["status"] = new_status
            return payment

    async def grant_vip(self, user_id: int, days: int) -> dict[str, Any]:
        if days <= 0 or days > 3650:
            raise ServiceError("Kunlar soni 1–3650 oralig‘ida bo‘lishi kerak.")
        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            ts = now_sec()
            base = max(ts, int(user["vip_until"] or 0))
            new_until = base + days * 86400
            await self.db.execute(
                "UPDATE users SET vip_until = ?, updated_at = ? WHERE id = ?",
                (new_until, ts, user_id),
            )
            await self.db.commit()
            return {"userId": user_id, "vipUntil": new_until}

    async def add_stars(self, user_id: int, amount: int) -> dict[str, Any]:
        async with self.db.lock:
            user = await self.db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
            if user is None:
                raise ServiceError("Foydalanuvchi topilmadi.", 404)
            new_balance = max(0, int(user["balance"]) + int(amount))
            await self.db.execute(
                "UPDATE users SET balance = ?, updated_at = ? WHERE id = ?",
                (new_balance, now_sec(), user_id),
            )
            await self.db.commit()
            return {"userId": user_id, "balance": new_balance}

    async def reset_weekly_scores(self) -> int:
        async with self.db.lock:
            cur = await self.db.execute("UPDATE users SET weekly_score = 0, updated_at = ?", (now_sec(),))
            await self.db.commit()
            return cur.rowcount

    async def get_admin_stats(self) -> dict[str, Any]:
        ts = now_sec()
        users_cnt = (await self.db.fetchone("SELECT COUNT(*) AS c FROM users"))["c"]
        vip_cnt = (await self.db.fetchone("SELECT COUNT(*) AS c FROM users WHERE vip_until > ?", (ts,)))["c"]
        games_cnt = (await self.db.fetchone("SELECT COUNT(*) AS c FROM game_sessions WHERE status = 'finished'"))["c"]
        pending_wd = (await self.db.fetchone("SELECT COUNT(*) AS c FROM withdrawals WHERE status = 'pending'"))["c"]
        pending_pay = (await self.db.fetchone("SELECT COUNT(*) AS c FROM payments WHERE status = 'pending'"))["c"]
        paid_uzs = (
            await self.db.fetchone(
                "SELECT COALESCE(SUM(amount_uzs), 0) AS s FROM payments WHERE status = 'paid' AND method != 'stars'"
            )
        )["s"]
        paid_stars = (
            await self.db.fetchone(
                "SELECT COALESCE(SUM(amount_tg_stars), 0) AS s FROM payments WHERE status = 'paid' AND method = 'stars'"
            )
        )["s"]
        return {
            "users": int(users_cnt),
            "activeVip": int(vip_cnt),
            "gamesFinished": int(games_cnt),
            "pendingWithdrawals": int(pending_wd),
            "pendingPayments": int(pending_pay),
            "paidUzs": int(paid_uzs),
            "paidTgStars": int(paid_stars),
        }

    async def list_pending(self) -> dict[str, list[dict[str, Any]]]:
        wds = await self.db.fetchall(
            """
            SELECT w.*, u.profile_id, u.first_name, u.username
            FROM withdrawals w JOIN users u ON u.id = w.user_id
            WHERE w.status = 'pending' ORDER BY w.id ASC LIMIT 10
            """
        )
        pays = await self.db.fetchall(
            """
            SELECT p.*, u.profile_id, u.first_name, u.username
            FROM payments p JOIN users u ON u.id = p.user_id
            WHERE p.status = 'pending' AND p.method != 'stars' ORDER BY p.id ASC LIMIT 10
            """
        )
        return {"withdrawals": wds, "payments": pays}
