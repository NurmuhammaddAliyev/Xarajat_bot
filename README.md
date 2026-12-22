# Xarajat bot

Kundalik xarajat va kirimlarni daftar o'rniga Telegram'da yozib boradigan shaxsiy bot.
Bot faqat `.env` dagi `ALLOWED_USER_ID` ro'yxatidagi odamlarga javob beradi, boshqalarni e'tiborsiz qoldiradi. Har kimning yozuvlari, limiti va eslatma sozlamasi alohida.

## Foydalanish

| Yozasiz | Bot nima qiladi |
|---|---|
| `non 8000`, `benzin 150 000`, `obed 45 ming`, `taksi 25k` | Xarajatni yozadi, kategoriyasini ko'rsatadi |
| `+5 000 000 oylik` | Kirim sifatida yozadi va shu oy qancha qolganini ko'rsatadi |
| bir xabarda bir nechta qator yoki `non 8000, sut 12000` | Har birini alohida yozadi |
| `/bugun`, `/hafta`, `/oy` | Jami summa va kategoriyalar bo'yicha taqsimot. `/oy` da kirim, qoldiq, limit va o'tgan oy bilan farq ham chiqadi |
| `/oy 11`, `/oy noyabr` | O'tgan oy hisoboti |
| `/solishtir` | Bu oy va o'tgan oy, kategoriyalar bo'yicha |
| `/limit 3 000 000` | Oylik limit; 80% ga yetganda va oshganda ogohlantiradi. `/limit` — holat, `/limit 0` — o'chirish |
| `/excel` (`/excel 11`) | Oylik ro'yxat Excel faylda (xarajatlar, jamlanma, kirimlar) |
| `/oxirgi` | Oxirgi 10 ta yozuv — xatosini o'chirish uchun |
| `/eslatma` | Kechki eslatmani yoqish/o'chirish |

- **Kechki eslatma:** soat 21:00 da (Toshkent vaqti), agar o'sha kuni hech narsa yozilmagan bo'lsa, bot eslatadi. Odatda yoqilgan.
- **Kategoriyalar** nomdan avtomatik aniqlanadi (`categories.py` dagi ro'yxat): oziq-ovqat, kafe, transport, kommunal, sog'liq, kiyim, uy-ro'zg'or, ta'lim, to'y va sovg'alar. Ro'yxatda yo'q nomlar «Boshqa» ga tushadi. Kirill yozuvi ham tushuniladi: `нон 8000`.
- **Solishtirish:** oy hali tugamagan bo'lsa, o'tgan oyning xuddi shu kunlari olinadi. Masalan, 1–21 dekabr 1–21 noyabr bilan solishtiriladi.

Har bir yozuv ostida «❌ O'chirish» tugmasi bor. U bosilganda bot avval so'raydi, keyin o'chiradi.

## Kompyuterda ishga tushirish (Windows)

1. `.env` faylini ochib, to'ldiring:
   ```
   BOT_TOKEN=<@BotFather bergan token>
   ALLOWED_USER_ID=<foydalanuvchining Telegram ID raqami>
   DATABASE_URL=<Neon manzili — pastdagi «Baza: Neon» bo'limiga qarang>
   ```
   ID raqamni bilmasangiz, `ALLOWED_USER_ID` ni bo'sh qoldirib botni ishga tushiring va botga yozing — bot ID raqamni aytadi. Keyin uni `.env` ga yozib, botni qayta ishga tushiring.

   Botdan bir necha kishi foydalansa, ID'larni vergul bilan yozing: `ALLOWED_USER_ID=111,222`. Har biri botga avval `/start` yozishi kerak, aks holda bot unga eslatma yubora olmaydi. Ro'yxatda yo'q odam botga yozsa, uning ID raqami logda ko'rinadi.
2. Ishga tushirish (loyiha papkasida):
   ```
   .venv\Scripts\python main.py
   ```
   To'xtatish: `Ctrl+C`. Bot faqat shu oyna ochiq turganda ishlaydi.

Yangi kompyuterda kutubxonalarni o'rnatish: `.venv\Scripts\python -m pip install -r requirements.txt`

## Baza: Neon (PostgreSQL)

Ma'lumotlar [Neon](https://neon.com) dagi bepul PostgreSQL bazasida saqlanadi. Bu bazaning muddati tugamaydi, joyi 1 GB, bir kishining xarajatlari uchun bu juda ko'p.
Jadvallarni bot birinchi ishga tushganda o'zi yaratadi.

### Neon'da baza ochish (bir marta)

1. [neon.com](https://neon.com) saytiga kiring va ro'yxatdan o'ting (Google yoki GitHub orqali ham bo'ladi).
2. Yangi loyiha (**project**) yarating: nomini `xarajat` deb qo'ying. Hududni (**region**) **AWS Europe Central 1 (Frankfurt)** qilib tanlang — Render'dagi bot ham Frankfurt'da turadi.
3. Loyiha sahifasida **Connect** tugmasini bosing. **Connection pooling** yoqilgan bo'lsin (manzilda `-pooler` so'zi bo'ladi).
4. `postgresql://...` bilan boshlanadigan manzilni to'liq nusxalang. Uning ichida parol bor — hech kimga yubormang, chatga ham yozmang.
5. Loyiha papkasidagi `.env` faylini oching va manzilni shu qatorga qo'ying (qo'shtirnoqsiz):
   ```
   DATABASE_URL=postgresql://...neon.tech/neondb?sslmode=require&channel_binding=require
   ```
6. Botni qayta ishga tushiring: `.venv\Scripts\python main.py`. Logda `Baza: PostgreSQL (DATABASE_URL)` chiqsa, bot Neon'ga ulangan.

Eslatmalar:
- Neon bazasi 5 daqiqa ishlatilmasa, "uxlab" qoladi. Keyingi xabarda bir-ikki soniyada uyg'onadi — bu normal holat.
- `DATABASE_URL` bo'sh qolsa, bot kompyuterda sinash uchun `xarajatlar.db` (SQLite) faylini ishlatadi. Bu fayldagi yozuvlar Neon'ga o'tmaydi.
- Render'da `DATABASE_URL` bo'lmasa, bot ishga tushmaydi: u yerda SQLite fayli saqlanmaydi.

## Testlar

```
.venv\Scripts\python -m unittest discover -s tests -v
```
Testlar Telegram'ga ulanmaydi va haqiqiy bazaga tegmaydi. PostgreSQL bilan ham tekshirish uchun **alohida, bo'sh test bazasi** manzilini bering. Undagi `entries` va `settings` jadvallari o'chirib qayta yaratiladi, shuning uchun bu Neon'dagi asosiy baza **bo'lmasin**:
```
set TEST_DATABASE_URL=postgresql://postgres:PAROL@localhost:5432/xarajat_test
.venv\Scripts\python -m unittest discover -s tests -v
```

## Render'ga joylash (bepul reja)

Bot Render'ning bepul veb-servisida webhook rejimida ishlaydi. Baza Neon'da turadi, Render o'zi baza yaratmaydi.
Render'da `RENDER_EXTERNAL_URL` bo'lgani uchun bot webhook rejimiga o'zi o'tadi. Manzillar:
- `/telegram` — Telegram xabarlari (maxfiy belgi bilan himoyalangan)
- `/health` — `ok` qaytaradi. Render tekshiruvi va kechki uyg'otish shu manzilni ishlatadi.

### 1. Kod GitHub'da (private repo)
`.env`, `.venv`, `*.db` fayllari `.gitignore` da, ular GitHub'ga chiqmaydi.

### 2. Render'da servis ochish
1. [render.com](https://render.com) ga **GitHub orqali** kiring va Render'ga repo'ni ko'rishga ruxsat bering.
2. **New → Blueprint** ni bosing va `Xarajat_bot` repo'sini tanlang. Render `render.yaml` ni o'qiydi.
3. So'ralgan uch qiymatni kiriting:
   - `BOT_TOKEN`
   - `ALLOWED_USER_ID` — bir nechta bo'lsa, vergul bilan: `111,222`
   - `DATABASE_URL` — `.env` dagi Neon manzilining aynan o'zi
4. **Apply / Deploy** ni bosing. Bir necha daqiqada holat **Live** bo'ladi. Logda `Webhook tayyor` qatori chiqadi.
5. Tekshirish:
   - brauzerda `https://<servis-nomi>.onrender.com/health` ni oching — `ok` chiqishi kerak;
   - Telegram'da botga `/bugun` deb yozing.

### 3. Kechki eslatma uchun uyg'otish (cron-job.org, bepul)
Bepul Render bot 15 daqiqa jim tursa uxlaydi, uxlab yotganda soat 21:00 dagi eslatma yuborilmaydi. Shuning uchun bot har kuni kechqurun uyg'otib qo'yiladi:
1. [cron-job.org](https://cron-job.org) da bepul ro'yxatdan o'ting.
2. Yangi vazifa (**Create cronjob**) oching:
   - **URL:** `https://<servis-nomi>.onrender.com/health`
   - **Jadval:** har kuni soat **20:50** va **20:55**. Custom jadvalda daqiqa `50,55`, soat `20` qilib qo'yiladi.
   - **Vaqt mintaqasi (Time zone):** `Asia/Tashkent`
   - Xato haqidagi xatlarni (**notify on failure**) o'chirib qo'ying.
3. Saqlang.

20:50 dagi so'rov botni uyg'otadi. Bot uyg'onishi ~1 daqiqa olgani uchun bu so'rov ba'zan "timeout" bo'lishi mumkin, bu normal holat. 20:55 dagi so'rov bot uyg'oqligini tasdiqlaydi. Bot keyingi 15 daqiqa uxlamaydi, shuning uchun 21:00 dagi eslatma yuboriladi.

### Muhim
- **Bot Render'da ishlay boshlagach, uni kompyuterda (`python main.py`) ishga tushirmang.** Kompyuterdagi bot webhook'ni o'chirib, xabarlarni o'ziga oladi va Render'dagi bot jim qoladi. Agar adashib ishga tushirgan bo'lsangiz, uni to'xtating va Render panelida servisni qayta ishga tushiring (**Restart service**).
- Bepul bot 15 daqiqa jim tursa uxlaydi. Shundan keyingi birinchi xabarga javob ~1 daqiqa kechikadi, lekin xabar yo'qolmaydi.
- Bepul veb-servisga oyiga 750 soat beriladi. Bitta bot uchun bu yetadi.
