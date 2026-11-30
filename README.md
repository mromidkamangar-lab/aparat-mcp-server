<div align="center">

# 🎬 Aparat MCP Server | سرور MCP آپارات

**آپلود خودکار ویدیو، مدیریت پلی‌لیست‌ها و کنترل کامل کانال آپارات از طریق پروتکل MCP (Model Context Protocol)**

*An open-source Model Context Protocol (MCP) server for automating video uploads, playlists, channel verification, and embed code generation on [Aparat.com](https://www.aparat.com) via Streamable HTTP.*

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Streamable HTTP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6B46C1)](https://modelcontextprotocol.io/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

---

## 📖 معرفی (Overview)

**Aparat MCP Server** یک سرویس مبتنی بر **Model Context Protocol (MCP)** با ترنسپورت **Streamable HTTP** است که به ایجنت‌های هوش مصنوعی (مانند Claude، Cursor، Antigravity، n8n و ربات‌های اتوماسیون) اجازه می‌دهد بدون نیاز به دخالت دستی مرورگر، ویدیوها را به‌صورت خودکار در کانال آپارات آپلود، دسته‌بندی، پیش‌نویس یا منتشر کنند و بلافاصله **لینک ویدیو** و **کدهای Embed (`iframe` و `script`)** را دریافت نمایند.

این پروژه ترکیبی از **API رسمی آپارات** و **Playwright Headless Chromium** (با ذخیره نشست/کوکی) است تا پایداری کامل در ورود، آپلود فایل‌های محلی یا URL، انتخاب دسته‌بندی، برچسب‌ها (Tags)، کاور و حذف ویدیو را تضمین کند.

---

## ✨ ویژگی‌های کلیدی (Features)

- 🚀 **پروتکل استاندارد MCP (Streamable HTTP):** آماده اتصال به کلاینت‌های مدرن هوش مصنوعی و ابزارهای اتوماسیون از راه دور روی HTTPS.
- 🔐 **امنیت با `X-API-Key`:** تمام درخواست‌های MCP با کلید اختصاصی محافظت می‌شوند (به‌جز مسیر `/health` برای مانیتورینگ).
- ✅ **تأیید کانال قبل و بعد از آپلود (`verify_channel`):** پیش از آپلود و پس از آن هویت کانال فعال را بررسی می‌کند تا ویدیو اشتباهاً روی کانال دیگری نرود.
- 🔁 **جلوگیری از آپلود تکراری (`list_my_videos`):** جستجو بر اساس عنوان در ویدیوهای کانال قبل از ارسال.
- 📥 **پشتیبانی از فایل محلی و لینک مستقیم (URL):** دریافت فایل ویدیو یا تصویر کاور از مسیر سرور یا دانلود خودکار از URL و پاک‌سازی فایل‌های موقت پس از اتمام.
- 📝 **انتشار یا پیش‌نویس (`draft` / `public`):** امکان ذخیره به‌صورت پیش‌نویس برای بررسی نهایی و انتشار با تأیید اپراتور.
- 🧩 **خروجی آماده برای وب‌سایت و وردپرس:** دریافت مستقیم `uid`، لینک آپارات، کد `embed_iframe` و `embed_script`.
- 🐳 **آماده اجرا در Docker:** شامل `Dockerfile` و `docker-compose.yml` با `restart: unless-stopped` و مدیریت حجم لاگ‌ها.

---

## 🎯 کاربردها (Use Cases)

- **اتوماسیون انتشار محتوای آموزشی و انتشارات:** آپلود خودکار ویدیوهای دوره‌ها، معرفی کتاب‌ها و دسته‌بندی منظم آن‌ها در پلی‌لیست‌های اختصاصی (مثلاً بر اساس هر سری کتاب یا دوره).
- **یکپارچه‌سازی با وردپرس و فروشگاه‌های اینترنتی:** تولید ویدیو، آپلود خودکار در آپارات و دریافت کد `iframe` / `script` برای درج در صفحه محصول یا مقاله.
- **پایپ‌لاین‌های تولید محتوای هوش مصنوعی (AI Video Pipelines):** اتصال مستقیم خروجی ابزارهای تولید ویدیو (مانند FFmpeg، Google Vids، n8n) به کانال آپارات شرکت.
- **مدیریت چندمرحله‌ای با تایید انسانی (Human-in-the-loop):** آپلود ویدیوها در حالت پیش‌نویس (`draft`) توسط ایجنت و انتشار عمومی تنها پس از تایید مدیر محتوا.

---

## 🛠️ ابزارهای MCP (Available Tools)

| نام ابزار | توضیح | پارامترها |
|---|---|---|
| `verify_channel` | بررسی و تأیید نام، نام کاربری و شناسه کانال فعال | — |
| `whoami` | نام مستعار برای `verify_channel` | — |
| `list_categories` | دریافت لیست دسته‌بندی‌های رسمی آپارات (ID و نام) | — |
| `list_my_videos` | لیست ویدیوهای کانال و جستجو بر اساس عنوان | `limit: int = 50`, `search_title: str = ""` |
| `list_playlists` | دریافت لیست پلی‌لیست‌های کانال | — |
| `create_playlist` | ساخت پلی‌لیست جدید در کانال | `title: str`, `description: str = ""` |
| `upload_video` | آپلود ویدیو (از مسیر سرور یا URL) همراه با متادیتا، توضیحات نرمال‌شده یا ساختاریافته (`description_parts`)، تگ، دسته‌بندی، کاور و وضعیت | `file_path_or_url: str`, `title: str`, `description: str = ""`, `tags: list[str] \| str = ""`, `category_id: str \| int = "3"`, `playlist_id: str \| None = None`, `cover_path_or_url: str \| None = None`, `status: str = "draft"`, `description_parts: dict \| None = None`, `append_defaults: bool = False` |
| `get_video_status` | بررسی وضعیت پردازش ویدیو و دریافت لینک، آدرس کاور و کدهای Embed | `uid: str` |
| `update_video` | تغییر وضعیت (`public`/`draft`)، عنوان یا توضیحات نرمال‌شده/`description_parts` ویدیوی موجود | `uid: str`, `status: str \| None = None`, `title: str \| None = None`, `description: str \| None = None`, `description_parts: dict \| None = None`, `append_defaults: bool = False` |
| `publish_video` | انتشار عمومی ویدیوی پیش‌نویس و بازگشت لینک عمومی، `cover_url` و کدهای Embed | `uid: str` |
| `get_channel_defaults` | دریافت بخش‌ها و پاورقی پیش‌فرض ذخیره‌شده برای کانال | `channel: str \| None = None` |
| `set_channel_defaults` | ذخیره بخش‌ها و پاورقی پیش‌فرض کانال برای استفاده با `append_defaults=true` | `footer: str = ""`, `sections: list[dict] \| None = None`, `channel: str \| None = None` |
| `delete_video` | حذف ویدیو از کانال با استفاده از `uid` | `uid: str` |

---

## ⚙️ آموزش نصب و راه‌اندازی (Installation & Setup)

### ۱. دریافت سورس پروژه
```bash
git clone https://github.com/mromidkamangar-lab/aparat-mcp-server.git
cd aparat-mcp-server
```

### ۲. ساخت فایل `.env` و کلید امنیتی
فایل نمونه را کپی کرده و اطلاعات حساب آپارات خود را وارد کنید (این فایل در `.gitignore` قرار دارد و هرگز نباید وارد گیت شود):

```bash
cp .env.example .env
chmod 600 .env
```

برای ساخت یک کلید امنیتی تصادفی جهت `MCP_API_KEY`:
```bash
openssl rand -hex 24
```

محتوای `.env`:
```env
APARAT_USERNAME=your-email@example.com
APARAT_PASSWORD=your-strong-password
APARAT_CHANNEL_NAME=your_channel_username
MCP_API_KEY=your-generated-random-key
```

### ۳. اجرا با Docker Compose
```bash
mkdir -p data tmp_uploads
docker compose up -d --build
```

بررسی سلامت سرویس روی سرور:
```bash
curl http://127.0.0.1:8797/health
```
خروجی مورد انتظار:
```json
{"status":"ok","service":"aparat-mcp","transport":"streamable-http","credentials_configured":true}
```

### ۴. انتشار پشت Nginx و Cloudflare (اختیاری ولی پیشنهادی)
یک نمونه کامل تنظیمات در فایل [`nginx.conf.example`](nginx.conf.example) قرار دارد. پس از افزودن بلوک `location /aparat-mcp/` به تنظیمات دامنه خود:
```bash
nginx -t && systemctl reload nginx
```

> **نکته برای دامنه‌های پشت Cloudflare:** برخی کلاینت‌های خط فرمان اگر `User-Agent` استاندارد مرورگر ارسال نکنند ممکن است توسط فایروال Cloudflare مسدود شوند؛ بنابراین در هدر درخواست‌ها `User-Agent` مرورگر قرار دهید.

---

## 🔌 نحوه اتصال کلاینت‌های MCP

### نمونه تنظیمات JSON (برای کلاینت‌های پشتیبان Streamable HTTP)
```json
{
  "mcpServers": {
    "aparat": {
      "type": "streamable-http",
      "url": "https://your-domain.com/aparat-mcp/",
      "headers": {
        "X-API-Key": "YOUR_MCP_API_KEY",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      }
    }
  }
}
```

### تست سریع با `curl`
```bash
curl -X POST "https://your-domain.com/aparat-mcp/" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "X-API-Key: YOUR_MCP_API_KEY" \
  -H "User-Agent: Mozilla/5.0" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

---

## 🚀 پشتیبانی از Obscura (مرورگر فوق‌سبک Rust/CDP)

این پروژه از **[Obscura](https://github.com/h4ckf0r0day/obscura)** (موتور مرورگر بدون سر نوشته‌شده با Rust و V8، مصرف رم حدود **۳۰ مگابایت** به جای ۲۰۰+ مگابایت کروم، همراه با **Anti-Detect / Stealth** داخلی) پشتیبانی می‌کند:

1. **نصب و اجرای Obscura روی سرور:**
   ```bash
   curl -fsSL -LO https://github.com/h4ckf0r0day/obscura/releases/latest/download/obscura-x86_64-linux.tar.gz
   tar xzf obscura-x86_64-linux.tar.gz && chmod +x obscura && mv obscura /usr/local/bin/
   obscura serve --host 127.0.0.1 --port 9222 --stealth --workers 2
   ```
2. **اتصال به Aparat MCP:** کافیست متغیر محیطی `APARAT_CDP_URL=http://127.0.0.1:9222` (یا `http://host.docker.internal:9222` در Docker) را در `.env` قرار دهید. در صورت در دسترس نبودن CDP، سیستم به‌صورت خودکار به Chromium داخلی fallback می‌کند.

---

## 🔒 نکات امنیتی (Security Best Practices)

1. هرگز فایل‌های `.env`، `api_key.txt` و پوشه `data/` (شامل `pw_storage_state.json`) را در مخزن گیت یا محیط عمومی قرار ندهید.
2. پورت کانتینر به‌صورت پیش‌فرض فقط روی `127.0.0.1:8797` باز است و دسترسی خارجی باید از طریق Reverse Proxy با SSL (HTTPS) انجام شود.
3. برای عملیات خودکار، ابتدا با `status="draft"` آپلود کنید و پس از بررسی `verify_channel` و `get_video_status` منتشر نمایید.

---

## 📄 مجوز (License)

این پروژه تحت مجوز [MIT License](LICENSE) منتشر شده است.

---

<details>
<summary>🌐 English Summary (for Search & Global Developers)</summary>

**Aparat MCP Server** is a Python-based **Model Context Protocol (MCP)** server using `MCPServer` (Streamable HTTP transport), **FastAPI**, **httpx**, and **Playwright**. It enables AI agents and automation workflows to upload videos to [Aparat.com](https://www.aparat.com) (Iran's leading video-sharing platform) from local paths or URLs, manage playlists, fetch official categories, check transcoding status, retrieve iframe/script embed codes, verify channel identity before/after uploads, and delete videos—all secured behind an `X-API-Key` header and packaged for Docker Compose.

**Keywords:** `aparat-mcp`, `aparat-api`, `aparat-uploader`, `model-context-protocol`, `mcp-server`, `streamable-http`, `fastmcp`, `playwright-automation`, `iran-video-platform`, `persian-ai-tools`.

</details>
