from __future__ import annotations

import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)

from app.config import Settings
from app.services import GameService, ServiceError

logger = logging.getLogger(__name__)


def build_main_keyboard(settings: Settings, user_id: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if settings.webapp_url.startswith("https://"):
        rows.append([
            InlineKeyboardButton(
                text="🎮 Yulduz Tut — O‘ynash",
                web_app=WebAppInfo(url=settings.webapp_url),
            )
        ])
    rows.append([
        InlineKeyboardButton(text="👤 Profil", callback_data="menu:profile"),
        InlineKeyboardButton(text="🏆 Reyting", callback_data="menu:top"),
    ])
    ref_link = f"https://t.me/{settings.bot_username}?start=ref_{user_id}"
    rows.append([
        InlineKeyboardButton(
            text="👥 Do‘st taklif qilish (+1 ♥)",
            url=f"https://t.me/share/url?url={ref_link}&text=Yulduz%20Tut%20o‘yinida%20yulduz%20yig‘ib%20sovrinlar%20yutib%20oling!",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _fmt(num: int) -> str:
    return f"{int(num):,}".replace(",", " ")


def create_user_router(service: GameService, settings: Settings) -> Router:
    router = Router(name="user")

    @router.message(CommandStart())
    async def cmd_start(message: Message, command: CommandObject, bot: Bot) -> None:
        if message.from_user is None:
            return
        u = message.from_user
        user, is_new, ref_id = await service.ensure_user(
            user_id=u.id,
            first_name=u.first_name or "O‘yinchi",
            username=u.username or "",
            ref_param=command.args,
        )
        if is_new and ref_id:
            try:
                await bot.send_message(
                    ref_id,
                    f"🎉 Yangi do‘stingiz <b>{u.first_name}</b> sizning havolangiz orqali qo‘shildi!\n"
                    f"Sizga <b>+1 ♥ jon</b> va uning o‘yin ballaridan <b>5% bonus</b> beriladi.",
                )
            except Exception:
                pass

        extra = ""
        if not settings.webapp_url.startswith("https://"):
            extra = f"\n\n<i>Mini App havolasi (test): {settings.webapp_url}</i>"

        await message.answer(
            f"Assalomu alaykum, <b>{user['first_name']}</b>! ★\n\n"
            f"<b>Yulduz Tut v3</b> ga xush kelibsiz!\n"
            f"• 2 ta mini o‘yin: <b>Savat</b> va <b>Yulduz Ovchisi</b>\n"
            f"• Kunlik sovg‘alar, kanallarga obuna bonusi va haftalik reyting\n"
            f"• Ballarni karta, Telegram Stars va o‘yin kuponlariga almashtiring\n\n"
            f"Profil ID: <code>{user['profile_id']}</code>\n"
            f"Jonlar: <b>{user['lives']} ♥</b> · Balans: <b>{_fmt(user['balance'])} ★</b>"
            f"{extra}",
            reply_markup=build_main_keyboard(settings, u.id),
        )

    @router.message(Command("play"))
    async def cmd_play(message: Message) -> None:
        if message.from_user is None:
            return
        text = "O‘yinni boshlash uchun quyidagi tugmani bosing:"
        if not settings.webapp_url.startswith("https://"):
            text += f"\n(Hozircha HTTPS sozlanmagan: {settings.webapp_url})"
        await message.answer(text, reply_markup=build_main_keyboard(settings, message.from_user.id))

    @router.message(Command("profile"))
    async def cmd_profile(message: Message) -> None:
        if message.from_user is None:
            return
        await service.ensure_user(message.from_user.id, message.from_user.first_name or "O‘yinchi", message.from_user.username or "")
        st = await service.get_state(message.from_user.id)
        await message.answer(_render_profile_text(st), reply_markup=build_main_keyboard(settings, message.from_user.id))

    @router.message(Command("top"))
    async def cmd_top(message: Message) -> None:
        if message.from_user is None:
            return
        await service.ensure_user(message.from_user.id, message.from_user.first_name or "O‘yinchi", message.from_user.username or "")
        st = await service.get_state(message.from_user.id)
        await message.answer(_render_top_text(st), reply_markup=build_main_keyboard(settings, message.from_user.id))

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        if message.from_user is None:
            return
        await message.answer(
            "<b>Yulduz Tut — Yordam</b>\n\n"
            "/start — Bosh menyu\n"
            "/play — O‘yinni ochish\n"
            "/profile — Balans, jon va statistikangiz\n"
            "/top — Haftalik reyting (Top 10)\n\n"
            "Savol yoki muammo bo‘lsa admin bilan bog‘laning.",
            reply_markup=build_main_keyboard(settings, message.from_user.id),
        )

    @router.callback_query(F.data == "menu:profile")
    async def cb_profile(call: CallbackQuery) -> None:
        if call.message is None:
            await call.answer()
            return
        await service.ensure_user(call.from_user.id, call.from_user.first_name or "O‘yinchi", call.from_user.username or "")
        st = await service.get_state(call.from_user.id)
        await call.message.answer(_render_profile_text(st), reply_markup=build_main_keyboard(settings, call.from_user.id))
        await call.answer()

    @router.callback_query(F.data == "menu:top")
    async def cb_top(call: CallbackQuery) -> None:
        if call.message is None:
            await call.answer()
            return
        await service.ensure_user(call.from_user.id, call.from_user.first_name or "O‘yinchi", call.from_user.username or "")
        st = await service.get_state(call.from_user.id)
        await call.message.answer(_render_top_text(st), reply_markup=build_main_keyboard(settings, call.from_user.id))
        await call.answer()

    @router.pre_checkout_query()
    async def on_pre_checkout(query: PreCheckoutQuery) -> None:
        payload = query.invoice_payload or ""
        payment = await service.db.fetchone("SELECT * FROM payments WHERE payload = ?", (payload,))
        if payment is None:
            await query.answer(ok=False, error_message="To‘lov topilmadi. Mini App’dan qayta urinib ko‘ring.")
            return
        if payment["status"] != "pending":
            await query.answer(ok=False, error_message="Bu to‘lov allaqachon yakunlangan.")
            return
        if int(payment["amount_tg_stars"]) != int(query.total_amount):
            await query.answer(ok=False, error_message="To‘lov summasi mos kelmadi.")
            return
        await query.answer(ok=True)

    @router.message(F.successful_payment)
    async def on_successful_payment(message: Message, bot: Bot) -> None:
        sp = message.successful_payment
        if sp is None or message.from_user is None:
            return
        try:
            payment = await service.mark_stars_payment_paid(
                payload=sp.invoice_payload,
                tg_charge_id=sp.telegram_payment_charge_id,
                total_amount=sp.total_amount,
            )
        except ServiceError as exc:
            logger.error("Failed to fulfill stars payment: %s", exc.message)
            await message.answer(
                f"To‘lov qabul qilindi, lekin tasdiqlashda xatolik: {exc.message}\n"
                f"Admin bilan bog‘laning. Charge ID: <code>{sp.telegram_payment_charge_id}</code>"
            )
            return

        if payment["kind"] == "vip":
            msg_text = (
                f"👑 <b>To‘lov muvaffaqiyatli!</b>\n\n"
                f"<b>{payment['title']}</b> faollashtirildi va sizga <b>+2 ♥ bonus jon</b> qo‘shildi!"
            )
        else:
            msg_text = (
                f"★ <b>To‘lov muvaffaqiyatli!</b>\n\n"
                f"Balansingizga <b>+{_fmt(payment['stars_total'])} ★</b> qo‘shildi!"
            )
        await message.answer(msg_text, reply_markup=build_main_keyboard(settings, message.from_user.id))

        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(
                    admin_id,
                    f"⭐ <b>TG Stars to‘lov qabul qilindi!</b>\n"
                    f"Foydalanuvchi: {message.from_user.first_name} (<code>YT-{message.from_user.id}</code>)\n"
                    f"Xarid: <b>{payment['title']}</b>\n"
                    f"Summa: <b>{sp.total_amount} XTR</b>\n"
                    f"Charge ID: <code>{sp.telegram_payment_charge_id}</code>",
                )
            except Exception:
                pass

    return router


def _render_profile_text(st: dict[str, Any]) -> str:
    u = st["user"]
    lim = st["limits"]
    vip_line = "👑 FAOL" if u["isVip"] else "Oddiy"
    return (
        f"👤 <b>Sizning profilingiz</b>\n\n"
        f"Profil ID: <code>{u['profileId']}</code>\n"
        f"Maqom: <b>{vip_line}</b>\n"
        f"Jonlar: <b>{u['lives']}/{lim['maxLives']} ♥</b>\n"
        f"Balans: <b>{_fmt(u['balance'])} ★</b>\n"
        f"Haftalik ball: <b>{_fmt(u['weekly'])}</b> (O‘rin: #{st['myRank']})\n"
        f"Savat rekord: <b>{_fmt(u['best'])}</b> · Refleks: <b>{_fmt(u['bestReflex'])}</b>\n"
        f"Do‘stlar: <b>{u['referralCount']}</b> (Bonus: {_fmt(u['referralBonus'])} ball)\n\n"
        f"Referal havola:\n<code>{u['referralLink']}</code>"
    )


def _render_top_text(st: dict[str, Any]) -> str:
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Haftalik reyting (Top 10)</b>\n"]
    for i, r in enumerate(st["leaderboard"]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        vip = " 👑" if r["isVip"] else ""
        me = " ← siz" if r["me"] else ""
        lines.append(f"{prefix} <b>{r['name']}</b>{vip} — {_fmt(r['score'])} ball{me}")
    lines.append(f"\nSizning o‘rningiz: <b>#{st['myRank']}</b>")
    return "\n".join(lines)
