from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.config import Settings
from app.services import GameService, ServiceError

logger = logging.getLogger(__name__)


def _fmt(num: int) -> str:
    return f"{int(num):,}".replace(",", " ")


def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_ids


def withdrawal_kb(wd_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"wd_ok:{wd_id}"),
            InlineKeyboardButton(text="❌ Rad etish (qaytarish)", callback_data=f"wd_no:{wd_id}"),
        ]]
    )


def payment_kb(pay_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"pay_ok:{pay_id}"),
            InlineKeyboardButton(text="❌ Rad etish", callback_data=f"pay_no:{pay_id}"),
        ]]
    )


async def notify_admins_withdrawal(bot: Bot | None, settings: Settings, wd: dict[str, Any]) -> None:
    if bot is None or not settings.has_real_bot_token:
        return
    uname = f"@{wd['username']}" if wd.get("username") else "—"
    text = (
        f"🎁 <b>Yangi sovrin so‘rovi #{wd['id']}</b>\n\n"
        f"O‘yinchi: <b>{wd.get('firstName', 'O‘yinchi')}</b> ({uname})\n"
        f"Profil ID: <code>{wd['profileId']}</code>\n"
        f"Sovrin: <b>{wd['title']}</b>\n"
        f"Yechilgan ball: <b>{_fmt(wd['cost'])} ★</b>\n"
        f"Rekvizit: <code>{wd['dest']}</code>"
    )
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, text, reply_markup=withdrawal_kb(int(wd["id"])))
        except Exception as exc:
            logger.warning("Failed to notify admin %s about withdrawal %s: %s", admin_id, wd["id"], exc)


async def notify_admins_payment(bot: Bot | None, settings: Settings, pay: dict[str, Any]) -> None:
    if bot is None or not settings.has_real_bot_token:
        return
    uname = f"@{pay['username']}" if pay.get("username") else "—"
    note_line = f"\nIzoh: <code>{pay['note']}</code>" if pay.get("note") else ""
    text = (
        f"💳 <b>Yangi to‘lov so‘rovi #{pay['id']}</b>\n\n"
        f"O‘yinchi: <b>{pay['firstName']}</b> ({uname})\n"
        f"Profil ID: <code>{pay['profileId']}</code>\n"
        f"Turi: <b>{pay['title']}</b>\n"
        f"Summa: <b>{_fmt(pay['amountUzs'])} so‘m</b>\n"
        f"Usul: <b>{pay['payLabel']}</b>{note_line}"
    )
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, text, reply_markup=payment_kb(int(pay["id"])))
        except Exception as exc:
            logger.warning("Failed to notify admin %s about payment %s: %s", admin_id, pay["id"], exc)


def create_admin_router(service: GameService, settings: Settings) -> Router:
    router = Router(name="admin")

    @router.message(Command("admin"))
    async def cmd_admin(message: Message) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        await message.answer(
            "🛠 <b>Admin panel</b>\n\n"
            "/stats — Statistika\n"
            "/pending — Kutilayotgan to‘lov va sovrin so‘rovlari\n"
            "/addstars &lt;user_id&gt; &lt;son&gt; — Ball qo‘shish/ayirish\n"
            "/setvip &lt;user_id&gt; &lt;kun&gt; — VIP berish/uzaytirish\n"
            "/reset_weekly — Haftalik reytingni nolga tushirish\n"
            "/broadcast &lt;matn&gt; — Barcha foydalanuvchilarga xabar"
        )

    @router.message(Command("stats"))
    async def cmd_stats(message: Message) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        st = await service.get_admin_stats()
        await message.answer(
            f"📊 <b>Bot statistikasi</b>\n\n"
            f"Foydalanuvchilar: <b>{_fmt(st['users'])}</b>\n"
            f"Faol VIP: <b>{_fmt(st['activeVip'])}</b>\n"
            f"Tugatilgan o‘yinlar: <b>{_fmt(st['gamesFinished'])}</b>\n"
            f"Kutilayotgan sovrin so‘rovlari: <b>{st['pendingWithdrawals']}</b>\n"
            f"Kutilayotgan to‘lovlar: <b>{st['pendingPayments']}</b>\n"
            f"Tasdiqlangan tushum: <b>{_fmt(st['paidUzs'])} so‘m</b> · <b>{_fmt(st['paidTgStars'])} XTR</b>"
        )

    @router.message(Command("pending"))
    async def cmd_pending(message: Message) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        data = await service.list_pending()
        if not data["payments"] and not data["withdrawals"]:
            await message.answer("✅ Hozircha kutilayotgan so‘rovlar yo‘q.")
            return
        for p in data["payments"]:
            await message.answer(
                f"💳 <b>To‘lov #{p['id']}</b>\n"
                f"O‘yinchi: {p['first_name']} (<code>{p['profile_id']}</code>)\n"
                f"Xarid: <b>{p['title']}</b> · <b>{_fmt(p['amount_uzs'])} so‘m</b> ({p['method']})\n"
                f"Izoh: <code>{p['note'] or '—'}</code>",
                reply_markup=payment_kb(int(p["id"])),
            )
        for w in data["withdrawals"]:
            await message.answer(
                f"🎁 <b>Sovrin #{w['id']}</b>\n"
                f"O‘yinchi: {w['first_name']} (<code>{w['profile_id']}</code>)\n"
                f"Sovrin: <b>{w['title']}</b> ({_fmt(w['cost'])} ★)\n"
                f"Rekvizit: <code>{w['dest']}</code>",
                reply_markup=withdrawal_kb(int(w["id"])),
            )

    @router.message(Command("addstars"))
    async def cmd_addstars(message: Message, command: CommandObject, bot: Bot) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        args = (command.args or "").split()
        if len(args) != 2:
            await message.answer("Foydalanish: <code>/addstars &lt;user_id&gt; &lt;miqdor&gt;</code>")
            return
        try:
            uid, amount = int(args[0]), int(args[1])
            res = await service.add_stars(uid, amount)
        except (ValueError, ServiceError) as exc:
            await message.answer(f"Xato: {exc}")
            return
        await message.answer(f"✅ Foydalanuvchi <code>YT-{uid}</code> yangi balansi: <b>{_fmt(res['balance'])} ★</b>")
        try:
            sign = "+" if amount >= 0 else ""
            await bot.send_message(uid, f"★ Admin tomonidan balansingiz yangilandi: <b>{sign}{_fmt(amount)} ★</b>\nYangi balans: <b>{_fmt(res['balance'])} ★</b>")
        except Exception:
            pass

    @router.message(Command("setvip"))
    async def cmd_setvip(message: Message, command: CommandObject, bot: Bot) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        args = (command.args or "").split()
        if len(args) != 2:
            await message.answer("Foydalanish: <code>/setvip &lt;user_id&gt; &lt;kun&gt;</code>")
            return
        try:
            uid, days = int(args[0]), int(args[1])
            await service.grant_vip(uid, days)
        except (ValueError, ServiceError) as exc:
            await message.answer(f"Xato: {exc}")
            return
        await message.answer(f"👑 <code>YT-{uid}</code> ga <b>{days} kunlik VIP</b> berildi.")
        try:
            await bot.send_message(uid, f"👑 Tabriklaymiz! Sizga <b>{days} kunlik VIP maqom</b> faollashtirildi!")
        except Exception:
            pass

    @router.message(Command("reset_weekly"))
    async def cmd_reset_weekly(message: Message) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        cnt = await service.reset_weekly_scores()
        await message.answer(f"♻️ Haftalik reyting nolga tushirildi ({cnt} ta foydalanuvchi).")

    @router.message(Command("broadcast"))
    async def cmd_broadcast(message: Message, command: CommandObject, bot: Bot) -> None:
        if message.from_user is None or not _is_admin(message.from_user.id, settings):
            return
        text = (command.args or "").strip()
        if not text:
            await message.answer("Foydalanish: <code>/broadcast Xabar matni</code>")
            return
        users = await service.db.fetchall("SELECT id FROM users")
        sent = failed = 0
        for row in users:
            try:
                await bot.send_message(int(row["id"]), text)
                sent += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.05)
        await message.answer(f"📢 Yuborildi: <b>{sent}</b> · Xato: <b>{failed}</b>")

    @router.callback_query(F.data.startswith("wd_ok:") | F.data.startswith("wd_no:"))
    async def cb_withdrawal(call: CallbackQuery, bot: Bot) -> None:
        if not _is_admin(call.from_user.id, settings):
            await call.answer("Ruxsat yo‘q.", show_alert=True)
            return
        action, raw_id = (call.data or "").split(":", 1)
        approve = action == "wd_ok"
        try:
            wd = await service.resolve_withdrawal(int(raw_id), approve=approve, admin_id=call.from_user.id)
        except ServiceError as exc:
            await call.answer(exc.message, show_alert=True)
            return

        status_label = "✅ BAJARILDI" if approve else "❌ RAD ETILDI (ball qaytarildi)"
        if call.message is not None:
            try:
                await call.message.edit_text(f"{call.message.html_text}\n\n<b>{status_label}</b>", reply_markup=None)
            except Exception:
                pass
        try:
            if approve:
                await bot.send_message(
                    int(wd["user_id"]),
                    f"✅ <b>Sovrin so‘rovingiz bajarildi!</b>\n"
                    f"Sovrin: <b>{wd['title']}</b>\n"
                    f"Rekvizit: <code>{wd['dest']}</code>",
                )
            else:
                await bot.send_message(
                    int(wd["user_id"]),
                    f"❌ <b>Sovrin so‘rovingiz rad etildi.</b>\n"
                    f"Sovrin: <b>{wd['title']}</b>\n"
                    f"<b>+{_fmt(wd['cost'])} ★</b> balansingizga qaytarildi.",
                )
        except Exception:
            pass
        await call.answer("Yangilandi!")

    @router.callback_query(F.data.startswith("pay_ok:") | F.data.startswith("pay_no:"))
    async def cb_payment(call: CallbackQuery, bot: Bot) -> None:
        if not _is_admin(call.from_user.id, settings):
            await call.answer("Ruxsat yo‘q.", show_alert=True)
            return
        action, raw_id = (call.data or "").split(":", 1)
        approve = action == "pay_ok"
        try:
            pay = await service.resolve_manual_payment(int(raw_id), approve=approve, admin_id=call.from_user.id)
        except ServiceError as exc:
            await call.answer(exc.message, show_alert=True)
            return

        status_label = "✅ TASDIQLANDI" if approve else "❌ RAD ETILDI"
        if call.message is not None:
            try:
                await call.message.edit_text(f"{call.message.html_text}\n\n<b>{status_label}</b>", reply_markup=None)
            except Exception:
                pass
        try:
            if approve:
                if pay["kind"] == "vip":
                    txt = f"👑 <b>To‘lovingiz tasdiqlandi!</b>\n<b>{pay['title']}</b> faollashtirildi (+2 ♥ bonus)."
                else:
                    txt = f"★ <b>To‘lovingiz tasdiqlandi!</b>\nBalansingizga <b>+{_fmt(pay['stars_total'])} ★</b> qo‘shildi."
                await bot.send_message(int(pay["user_id"]), txt)
            else:
                await bot.send_message(
                    int(pay["user_id"]),
                    f"❌ <b>To‘lov so‘rovingiz rad etildi.</b>\n"
                    f"Xarid: <b>{pay['title']}</b> ({_fmt(pay['amount_uzs'])} so‘m)\n"
                    f"Savol bo‘lsa admin bilan bog‘laning.",
                )
        except Exception:
            pass
        await call.answer("Yangilandi!")

    return router
