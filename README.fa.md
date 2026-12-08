<div align="center">
  <img src="assets/logo.svg" alt="GeoForge Logo" width="108" height="108" />
  <h1>GeoForge</h1>
  <p><strong>سرویس فوق‌سریع تشخیص موقعیت جغرافیایی آی‌پی (IPv4 و IPv6) روی Cloudflare Workers همراه با پنل مدیریت، کنترل دسترسی کشورها و آپدیت خودکار هفتگی.</strong></p>

  <p>
    <a href="README.md">🇬🇧 English</a> ·
    <a href="README.fa.md"><strong>🇮🇷 فارسی (Persian)</strong></a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Cloudflare-Workers-F38020?style=flat-square&logo=cloudflare&logoColor=white" alt="Cloudflare Workers" />
    <img src="https://img.shields.io/badge/IPv4%20%2B%20IPv6-پشتیبانی%20کامل-3b82f6?style=flat-square" alt="IPv4 and IPv6" />
    <img src="https://img.shields.io/badge/آپدیت%20خودکار-هفتگی-10b981?style=flat-square" alt="Weekly Auto Update" />
    <img src="https://img.shields.io/badge/License-Source--Available-64748b?style=flat-square" alt="License" />
  </p>
</div>

---

## 📸 پیش‌نمایش پنل مدیریت

<div align="center">
  <img src="assets/preview.svg" alt="پیش‌نمایش دسکتاپ و موبایل پنل GeoForge" width="900" />
</div>

---

## ✨ امکانات کلیدی

- **سرعت در حد میکروثانیه در RAM:** استفاده از فایل‌های باینری فشرده (`Uint32Array` + جدول پرش `/8` برای IPv4 و `BigUint64Array` برای IPv6) بدون نیاز به دیتابیس خارجی.
- **پشتیبانی از IPv4، IPv6، دامنه و لینک کامل:** اگر دامنه (`google.com`) یا لینک (`https://google.com/test`) بفرستید، هاست استخراج و از طریق DoH به IP تبدیل می‌شود.
- **خروجی استاندارد GeoIP JSON:** ساختار تمیز با فیلدهای `success`، `ip`، `query`، `type`، `continent`، `continent_code`، `country`، `country_code` و ایموجی پرچم `flag` (بدون افزایش حجم دیتابیس).
- **پنل مدیریت پیشرفته (`/admin`):** داشبورد مدرن با آمار زنده، تست تکی و دسته‌جمعی (`POST /batch` تا ۵۰۰ مورد / ~۴۸ دامنه یکتا) و تولید خودکار کدهای `cURL`، `JS`، `PHP` و `Python`.
- **آمار جهانی ترافیک (اختیاری):** متصل به Cloudflare Workers Analytics Engine با نمودار ۲۴ ساعته / ۷ روزه / ۳۰ روزه، نرخ موفقیت و لیست پربازدیدترین کشورها، توکن‌ها و دیتاسنترهای کلودفلر.
- **کنترل دسترسی کشورها برای هر توکن:** محدود کردن هر اپلیکیشن به یک یا چند کشور دلخواه (مثلاً فقط `IR` یا `IR,DE,TR`)، انتخاب **فیلدهای خروجی مجاز (`allowedFields`)** برای سرعت بیشتر، تاریخ انقضا، توقف و بازتولید (Regenerate) کلید.
- **امنیت پویا:** دکمه ساخت خودکار برای مسیر مخفی پنل (`/cp-xxxx`) و رمز عبور قوی، تنظیم Cache TTL و امکان فعال/غیرفعال کردن اجباری بودن توکن.
- **اتوماسیون کامل هفتگی:** هر دوشنبه فایل‌های CSV جدید دانلود، تبدیل به `.bin`، در GitHub Releases تاریخ‌دار منتشر و روی Cloudflare Deploy می‌شوند.

---

## 🚀 آموزش کامل راه‌اندازی از صفر تا صد (بدون نیاز به ترمینال)

> کل پروژه روی **پلن رایگان کلودفلر** و **GitHub Actions** اجرا می‌شود.

### قدم ۱: آماده‌سازی مخزن گیت‌هاب
1. مخزن **`NetForgeDev/GeoForge`** را Fork کنید یا کدهای آن را در یک مخزن جدید روی اکانت گیت‌هاب خودتان قرار دهید.
2. *(اختیاری)* اگر نمی‌خواهید کسی سورس کد پروژه شما را ببیند، در **Settings** مخزن را **Private** کنید (مخازن Private هم ماهانه ۲,۰۰۰ دقیقه GitHub Actions رایگان دارند و این پروژه در کل ماه فقط ~۴ دقیقه مصرف می‌کند).

### قدم ۲: برداشتن ۳ کد از سایت کلودفلر
وارد [dash.cloudflare.com](https://dash.cloudflare.com) شوید و این ۳ مورد را بردارید:
1. **ساخت KV و کپی `CLOUDFLARE_KV_ID`:**
   - از منوی چپ: **Storage & Databases ← KV ← Create a namespace**.
   - نام را `GEOIP_KV` بگذارید و **Add** را بزنید.
   - شناسه **Namespace ID** (رشته ۳۲ کاراکتری) را کپی کنید.
2. **کپی کردن `CLOUDFLARE_ACCOUNT_ID`:**
   - از منوی چپ: **Compute (Workers) ← Workers & Pages**.
   - از ستون سمت راست **Account ID** را کپی کنید (و مطمئن شوید ساب‌دامین `*.workers.dev` شما در این صفحه ثبت شده باشد).
3. **ساخت توکن انتشار (`CLOUDFLARE_API_TOKEN`):**
   - روی آیکون پروفایل بالا سمت راست بزنید ← **My Profile ← API Tokens ← Create Token**.
   - روبه‌روی **Edit Cloudflare Workers** روی **Use template** کلیک کنید ← پایین صفحه **Continue to summary ← Create Token** و توکن را کپی کنید.

### قدم ۳: ثبت Secretها در گیت‌هاب
در مخزن گیت‌هابتان بروید به **Settings ← Secrets and variables ← Actions ← New repository secret** و این ۳ مورد را دقیقاً با همین نام‌ها بسازید:

| نام Secret | مقدار |
| :--- | :--- |
| `CLOUDFLARE_KV_ID` | شناسه KV از مرحله ۲.۱ |
| `CLOUDFLARE_ACCOUNT_ID` | Account ID از مرحله ۲.۲ |
| `CLOUDFLARE_API_TOKEN` | توکن API از مرحله ۲.۳ |

### قدم ۴: اولین اجرا از تب Actions
1. در گیت‌هاب وارد تب **Actions** شوید ← **GeoForge Build & Deploy** ← **Run workflow**.
2. حالت **`all`** را انتخاب کرده و دکمه سبز **Run workflow** را بزنید.
3. حدود ۱ دقیقه صبر کنید تا تیک سبز ✅ بخورد.

### قدم ۵: ورود به پنل و امن‌سازی اولیه
1. آدرس `https://geoforge.<your-subdomain>.workers.dev/admin` را باز کنید.
2. با رمز پیش‌فرض **`0000`** وارد شوید.
3. بلافاصله وارد تب **Settings & Security** شوید:
   - جلوی **New Admin Password** دکمه **Generate** را بزنید و رمز جدید را کپی و ذخیره کنید.
   - جلوی **Admin Panel Path** دکمه **Generate** را بزنید تا آدرس `/admin` به یک مسیر مخفی تغییر کند.
   - دکمه **Save Settings** را بزنید.
4. از تب **Apps & Country Access** برای اپلیکیشن‌هایتان توکن بسازید.
5. *(اختیاری)* برای مشاهده آمار جهانی داخل پنل، بخش **Workers Analytics Engine** را در کلودفلر فعال کنید، یک Variable با نام `ENABLE_ANALYTICS` و مقدار `true` در گیت‌هاب بسازید، و سپس یک توکن کلودفلر با دسترسی **Account ← Account Analytics ← Read** همراه با **Account ID** در تب **Settings ← Global Analytics Engine** وارد کنید.

---

## 🔄 حالت‌های اجرای دستی در GitHub Actions

اکشن علاوه بر اجرای خودکار هفتگی (دوشنبه‌ها ساعت 03:00 UTC)، سه حالت دستی دارد:
- **`all`** — ساخت دیتابیس، انتشار Release تاریخ‌دار و دیپلوی ورکر.
- **`db_only`** — فقط ساخت فایل‌های `.bin` و آپلود در Releases (بدون دیپلوی ورکر).
- **`deploy_only`** — دانلود `GeoForge.Global-IPv4_IPv6.zip` از آخرین Release (یا `UPSTREAM_REPO`) و استخراج فقط فایل‌های سبک مورد نیاز ورکر (`v4/v6-ranges`, `country`, `asn`, `state`, `dict.json`, `meta.json`). در Releases فقط **۲ پکیج ماژولار V3** (`GeoForge.Global-IPv4_IPv6.zip` و `GeoForge.Iran-IPv4_IPv6.zip`) به همراه گزارش کامل منابع (`BUILD_INFO`) و جدول خودکار در متن Release منتشر می‌شوند.

> **نکته (فقط ساخت دیتابیس در اجرای هفتگی):** اگر می‌خواهید کرون هفتگی فقط فایل‌های `.bin` و Release را بسازد و به کلودفلر دیپلوی نکند، در مسیر **Settings ← Secrets and variables ← Actions ← Variables** یک متغیر به نام `WEEKLY_MODE` با مقدار `db_only` اضافه کنید.
>
> **نکته (استفاده مستقیم از ریلیزهای آماده اصلی بدون ساخت مجدد دیتابیس):** اگر مخزن را Fork کرده‌اید و می‌خواهید ورکر شما هر هفته بدون اجرای پایتون و ساخت دیتابیس، مستقیماً از فایل‌های آماده `NetForgeDev/GeoForge` آپدیت شود، این دو متغیر را در Variables بسازید: `WEEKLY_MODE` = `deploy_only` و `UPSTREAM_REPO` = `NetForgeDev/GeoForge`.

---

## 📡 راهنمای استفاده از API

### ارسال توکن احراز هویت
در صورت فعال بودن احراز هویت، توکن را به یکی از روش‌های زیر ارسال کنید:
- **مسیر آدرس (پیش‌فرض):** `/tk_.../8.8.8.8` (یا `/token/tk_.../8.8.8.8`)
- **پارامتر آدرس (GET):** `?token=tk_...`
- **هدر (Header):** `X-API-Key: tk_...` یا `Authorization: Bearer tk_...`
- **بدنه POST:** `{"token":"tk_...","ip":"8.8.8.8"}`

### استعلام تکی (`GET` یا `POST`)
```bash
curl "https://geoforge.<subdomain>.workers.dev/tk_your_token/8.8.8.8"
```
پشتیبانی از تمام مدل‌های ورودی: `?ip=8.8.8.8` (یا `query`/`q`/`address`/`host`/`domain`)، بدون کلید `GET /?8.8.8.8`، مستقیم در مسیر `GET /8.8.8.8` یا `GET /google.com`، ارسال با `POST /` (به‌صورت JSON، فرم یا متن ساده)، با پورت (`8.8.8.8:443`) یا بدون پارامتر برای آی‌پی خود کاربر.

**نمونه خروجی موفق (`200 OK`):**
```json
{
  "success": true,
  "ip": "8.8.8.8",
  "query": "8.8.8.8",
  "type": "IPv4",
  "continent": "North America",
  "continent_code": "NA",
  "country": "United States",
  "country_code": "US",
  "flag": "🇺🇸",
  "region": "California",
  "timezone": "America/Los_Angeles",
  "asn": "AS15169",
  "isp": "Google LLC",
  "is_datacenter": true
}
```

### استعلام دسته‌جمعی (`POST /batch`)
ارسال هم‌زمان تا **۵۰۰ مورد** (`IPv4`، `IPv6` یا دامنه). دامنه‌های تکراری حذف و حداکثر ~۴۸ دامنه یکتا در هر درخواست تبدیل می‌شوند تا سقف ساب‌ریکوئست کلودفلر رد نشود:
```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"ips":["8.8.8.8","1.1.1.1","google.com","2001:4860:4860::8888"]}' \
  "https://geoforge.<subdomain>.workers.dev/tk_your_token/batch"
```

---

## 📦 کتابخانه‌های آماده و استاندارد (`sdk/`)

در پوشه `sdk/` فایل‌های آماده و بدون وابستگی برای زبان‌های **PHP** (`sdk/php/GeoForge.php`)، **Python** (`sdk/python/geoforge.py`) و **JavaScript** (`sdk/js/geoforge.js`) قرار دارند:

- **حالت اتصال به API کلودفلر:** متدهای آماده `lookup`، `lookupBatch`، `isCountry`، `allowOnly` و `isBlocked` (در صورت مطابقت نداشتن کشور یا محدودیت دسترسی، مقدار `false` برمی‌گرداند).
- **حالت آفلاین ماژولار V3 (در PHP و پایتون):** کافیست مسیر پوشه استخراج‌شده جهانی یا ایران را به `GeoForge::fromDirectory('./db')` یا `GeoForgeBinary('./db')` بدهید؛ به‌صورت خودکار ستون‌های موجود را می‌شناسد و هم **جستجوی مستقیم** (با فقط ۱ بار Binary Search) و هم **جستجوی معکوس (`reverse`)** بر اساس کشور، ASN، ISP، استان، تایم‌زون و شهر را با فایل‌های `*.idx.bin` در چند میلی‌ثانیه انجام می‌دهد.

### راهنمای فایل‌های ماژولار V3 (کدام اجباری و کدام قابل حذف هستند؟)
در SDK جدید هیچ نیازی به آدرس‌دهی تک‌تک فایل‌ها نیست؛ فقط فایل‌های دلخواه را در یک پوشه بگذارید. اگر هر فایل اختیاری را حذف کنید، کلیدهای آن بخش دیگر در خروجی JSON نمی‌آیند (و فقط در صورت وجود فایل و پیدا نشدن رکورد، مقدار `null` برمی‌گردد):

| فایل(ها) | کاربرد | وضعیت |
| :--- | :--- | :--- |
| `dict.json` | دیکشنری کشورها، ASNها و استان‌ها | اجباری (مگر استفاده مستقل از `cities.json`) |
| `v4-ranges.bin` / `v6-ranges.bin` | جدول مرجع `start_ip` | اجباری برای استعلام IPv4 / IPv6 |
| `v4-country.bin` / `v6-country.bin` | کشور، کد کشور، قاره و پرچم | اختیاری |
| `v4-asn.bin` / `v6-asn.bin` | فیلدهای `asn`, `isp`, `is_datacenter` | اختیاری |
| `v4-state.bin` | فیلدهای `region` (استان) و `timezone` | اختیاری |
| `*-city-ranges.bin`, `*-city.bin`, `cities.json` | شهر و مختصات (`city`, `latitude`, `longitude`) | اختیاری (حذف برای صرفه‌جویی ~۱۳۰MB) |
| `*.idx.bin` (مثل `v4-country.idx.bin`) | **فقط برای جستجوی معکوس (`reverse`)** | اختیاری (در صورت عدم نیاز قابل حذف است) |
| `BUILD_INFO.*`, `meta.json` | گزارش منابع و آمار ساخت | فقط اطلاع‌رسانی |

```php
// PHP (خواندن از پوشه + جستجوی معکوس)
require_once 'sdk/php/GeoForge.php';
$geo = GeoForge::fromDirectory(__DIR__ . '/db');
$info = $geo->lookup('8.8.8.8');
$iranIps = $geo->reverse('country', 'IR', 'v4'); // نیازمند v4-country.idx.bin
```

```python
# Python (خواندن از پوشه + جستجوی معکوس)
from sdk.python.geoforge import GeoForgeBinary
geo = GeoForgeBinary('./db')
info = geo.lookup('8.8.8.8')
google_cidrs = geo.reverse('asn', 'AS15169', as_cidr=True)  # نیازمند v4/v6-asn.idx.bin
```

---

## 💻 اجرای لوکال برای توسعه
```bash
cp wrangler.example.jsonc wrangler.jsonc   # شناسه KV خود را جایگزین کنید
python scripts/build_db.py                 # ساخت فایل‌های .bin
npm install && npx wrangler dev            # اجرای سرور تست محلی
```

---

## 📜 لایسنس و منابع
- **کد پروژه:** تمامی حقوق برای **NetForgeDev** محفوظ است. استفاده شخصی/داخلی آزاد، ولی انتشار مجدد، تغییر برند یا فروش تجاری بدون اجازه ممنوع است — فایل [LICENSE](LICENSE) را ببینید.
- **داده‌های جغرافیایی:** دیتابیس‌های باینری شامل داده‌های GeoLite2 شرکت **MaxMind** ([maxmind.com](https://www.maxmind.com)) تحت لایسنس [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) هستند که از مخازن `datasets/geoip2-ipv4` و `sapics/ip-location-db` دریافت می‌شوند.