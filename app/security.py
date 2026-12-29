from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl


class AuthError(ValueError):
    """Raised when Telegram WebApp initData fails verification."""


@dataclass(slots=True)
class VerifiedUser:
    id: int
    first_name: str
    last_name: str = ""
    username: str = ""
    language_code: str = "uz"
    start_param: str = ""
    is_dev: bool = False


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    max_age_sec: int = 86400,
    now_ts: int | None = None,
) -> VerifiedUser:
    if not init_data or not bot_token:
        raise AuthError("initData yoki BOT_TOKEN bo‘sh.")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise AuthError("initData ichida hash yo‘q.")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        raise AuthError("initData imzosi noto‘g‘ri.")

    auth_date_raw = pairs.get("auth_date", "")
    try:
        auth_date = int(auth_date_raw)
    except ValueError as exc:
        raise AuthError("auth_date noto‘g‘ri.") from exc

    now = int(time.time()) if now_ts is None else int(now_ts)
    if max_age_sec > 0 and (now - auth_date) > max_age_sec:
        raise AuthError("initData muddati eskirgan. Mini App’ni qayta oching.")

    raw_user = pairs.get("user")
    if not raw_user:
        raise AuthError("initData ichida foydalanuvchi ma’lumoti yo‘q.")

    try:
        user_obj: dict[str, Any] = json.loads(raw_user)
    except json.JSONDecodeError as exc:
        raise AuthError("user JSON noto‘g‘ri.") from exc

    user_id = user_obj.get("id")
    if not isinstance(user_id, int) or user_id <= 0:
        raise AuthError("user.id noto‘g‘ri.")

    return VerifiedUser(
        id=user_id,
        first_name=str(user_obj.get("first_name") or "O‘yinchi")[:64],
        last_name=str(user_obj.get("last_name") or "")[:64],
        username=str(user_obj.get("username") or "").lstrip("@")[:64],
        language_code=str(user_obj.get("language_code") or "uz")[:16],
        start_param=str(pairs.get("start_param") or "")[:64],
    )
