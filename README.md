# Yulduz Tut v3 — Telegram Bot & Mini App

`aiogram 3` + `FastAPI` + `SQLite (aiosqlite)` asosidagi to‘liq tayyor Telegram Bot va Mini App loyihasi.

## Imkoniyatlar
- **2 ta mini o‘yin (Canvas):** `Savat` (35s) va `Yulduz Ovchisi` (30s)
- **Server-side anti-cheat:** `game_sessions` orqali o‘yin boshlanishi, vaqt va ball tekshiruvi, replay himoyasi
- **Telegram WebApp autentifikatsiya:** `initData` HMAC-SHA256 imzo tekshiruvi
- **To‘lovlar:**
  - **Telegram Stars (`XTR`):** `create_invoice_link` + `pre_checkout_query` + `successful_payment` (avtomatik)
  - **Click / Payme / Humo / Uzcard:** adminga inline `✅ Tasdiqlash` / `❌ Rad etish` tugmalari bilan so‘rov yuborish
- **Kanallarga obuna tekshiruvi:** real Telegram Bot API (`getChatMember`)
- **Sovrin yechib olish:** rekvizit validatsiyasi, balansdan atomik yechish, rad etilsa avtomatik qaytarish
- **Referal tizimi:** `+1 ♥ jon` va do‘st ballaridan `5%` bonus
- **Adsgram integratsiya:** `/api/ads/adsgram-callback` tayyor endpoint + `window.Adsgram`
- **Admin buyruqlari:** `/admin`, `/stats`, `/pending`, `/addstars`, `/setvip`, `/reset_weekly`, `/broadcast`

## Tez ishga tushirish

```bash
cd yulduz-tut-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` faylini to‘ldiring:
1. `BOT_TOKEN` — `@BotFather` dan olingan token
2. `BOT_USERNAME` — bot username (`@` siz)
3. `WEBAPP_URL` — HTTPS domen (masalan `https://sizning-domen.uz/webapp/`)
4. `ADMIN_IDS` — admin Telegram ID raqamlari (vergul bilan)
5. `PAYMENT_CARD_NUMBER` / `PAYMENT_CARD_HOLDER` — Click/Payme/Humo rekvizitlari
6. (Ixtiyoriy) `ADSGRAM_BLOCK_ID` va `ADSGRAM_SECRET`

Ishga tushirish:
```bash
python run.py
```

## Lokal brauzerda Telegramsiz test qilish
`.env` faylida quyidagilarni yoqing:
```env
DEV_MODE=true
ALLOW_DEV_ADS=true
```
So‘ng `python run.py` ni ishga tushirib `http://localhost:8080/webapp/` manzilini oching. **Production’da albatta `false` qiling!**

## BotFather va kanallar sozlamasi
1. `@BotFather` → `/setmenubutton` orqali Mini App URL (`https://.../webapp/`) ni ulang.
2. Obuna tekshiriladigan kanallarga botni **admin** qilib qo‘shing (`getChatMember` ishlashi uchun).
3. Adsgram callback URL: `https://sizning-domen.uz/api/ads/adsgram-callback?userid=[userId]&eventid=[eventId]&purpose=points&secret=YOUR_SECRET`

## Railway / Render ga deploy qilish

### Railway
1. GitHub reposini Railway’ga ulang (**New Project → Deploy from GitHub Repo**).
2. [railway.json](railway.json) avtomatik `Dockerfile` ni ishlatadi.
3. **Volume** qo‘shing: mount path `/app/data` (SQLite ma’lumotlari restart’da o‘chib ketmasligi uchun).
4. **Variables** bo‘limida `.env.example` dagi o‘zgaruvchilarni kiriting (`DB_PATH=/app/data/yulduz_tut.db`, `DEV_MODE=false`, `ALLOW_DEV_ADS=false`, `WEBAPP_URL=https://<domen>/webapp/`).

### Render
1. GitHub reposini Render’ga ulang (**New → Blueprint**) — [render.yaml](render.yaml) avtomatik o‘qiladi.
2. So‘ralgan env o‘zgaruvchilarni (`BOT_TOKEN`, `BOT_USERNAME`, `WEBAPP_URL`, `ADMIN_IDS`, karta rekvizitlari) kiriting.
3. `WEBAPP_URL` ni Render bergan `https://<service>.onrender.com/webapp/` manziliga qo‘yib qayta deploy qiling.

## Testlarni ishga tushirish
```bash
pytest -v
```
