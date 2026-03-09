# TikTok Telegram Downloader Bot

A Telegram bot that downloads TikTok videos and photo posts, supports private profiles via session cookies, and can follow accounts and notify you of new posts.

---

## Features

| Feature | Details |
|---|---|
| 🔐 Cookie auth | Loads `cookies.json` automatically — private profiles work out of the box |
| ⬇️ All Videos | Downloads **every** video/photo post from a profile and sends them to you |
| 📸 Photo carousels | Sends multi-image posts as Telegram albums |
| 👁 Follow | Saves a username and checks for new posts every 10 minutes |
| 🚀 Railway-ready | Push to GitHub → deploy on Railway in one click |

---

## Quick Start (Local)

```bash
# 1. Clone / download the project
cd tiktok-telegram-bot

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set environment variables (or edit main.py directly)
export BOT_TOKEN="your_telegram_bot_token"
export API_ID="your_telegram_api_id"
export API_HASH="your_telegram_api_hash"

# 4. Run
python main.py
```

> The included `cookies.json` is already populated with your TikTok session.  
> It is converted to Netscape format automatically at startup.

---

## Deploy to Railway

1. Push this folder to a **GitHub repository**.
2. Go to [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo**.
3. Select your repository.
4. Add these environment variables in Railway's dashboard:

| Variable | Value |
|---|---|
| `BOT_TOKEN` | `8016113422:AAHFvPFb_s388rITlt7-0TFJuZ5v1PMHgo0` |
| `API_ID` | Your Telegram API ID (from my.telegram.org) |
| `API_HASH` | Your Telegram API Hash |
| `POLL_INTERVAL` | `600` (seconds between follow checks, default 10 min) |

5. Railway will detect `Procfile` and start the bot automatically.

> **Note:** `cookies.json` is committed to the repo so Railway can read it.  
> Refresh cookies by updating the file and redeploying when they expire.

---

## Getting Telegram API credentials

1. Visit https://my.telegram.org/auth
2. Log in with your phone number
3. Go to **API development tools**
4. Create a new application → copy `App api_id` and `App api_hash`

---

## Refreshing Cookies

TikTok session cookies expire. When the bot can no longer access private profiles:

1. Log in to TikTok in your browser.
2. Export cookies using the **"Get cookies.txt LOCALLY"** Chrome extension (JSON format).
3. Replace `cookies.json` in the project.
4. Redeploy (or restart locally).

---

## Project Structure

```
tiktok-telegram-bot/
├── main.py              # Telegram bot (Pyrogram)
├── tiktok_scraper.py    # yt-dlp based TikTok downloader
├── cookie_converter.py  # Standalone JSON→Netscape cookie converter
├── cookies.json         # Your TikTok session cookies (auto-loaded)
├── requirements.txt
├── Procfile             # Railway / Heroku start command
├── railway.json         # Railway configuration
├── runtime.txt          # Python version hint
└── .gitignore
```

---

## Bot Commands

| Input | Response |
|---|---|
| `/start` | Welcome message |
| `@username` | Shows Follow / All Videos buttons |
| TikTok profile URL | Shows Follow / All Videos buttons |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `BOT_TOKEN` | (hardcoded) | Telegram bot token |
| `API_ID` | 28795512 | Telegram API ID |
| `API_HASH` | (hardcoded) | Telegram API hash |
| `POLL_INTERVAL` | `600` | Seconds between follow checks |
