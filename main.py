import asyncio
import json
import logging
import os
import re
import sqlite3
import tempfile
import time
from pathlib import Path

from pyrogram import Client, filters
from pyrogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)

from tiktok_scraper import TikTokScraper

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("bot")

# ── Config ────────────────────────────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8016113422:AAHFvPFb_s388rITlt7-0TFJuZ5v1PMHgo0")
API_ID    = int(os.environ.get("API_ID", "28795512"))   # public test creds – replace with yours
API_HASH  = os.environ.get("API_HASH", "df7d0c636c08fd29bd6ace0e03fd0c76")

POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "600"))  # seconds between follow checks

# ── Database ──────────────────────────────────────────────────────────────────
DB_PATH = "bot.db"

def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS follows (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER NOT NULL,
            username    TEXT    NOT NULL,
            last_post   TEXT    DEFAULT NULL,
            UNIQUE(chat_id, username)
        )
    """)
    con.commit()
    con.close()

def db_add_follow(chat_id: int, username: str):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "INSERT OR IGNORE INTO follows (chat_id, username) VALUES (?, ?)",
        (chat_id, username.lower()),
    )
    con.commit()
    con.close()

def db_get_follows():
    con = sqlite3.connect(DB_PATH)
    rows = con.execute("SELECT chat_id, username, last_post FROM follows").fetchall()
    con.close()
    return rows

def db_update_last_post(chat_id: int, username: str, post_id: str):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "UPDATE follows SET last_post=? WHERE chat_id=? AND username=?",
        (post_id, chat_id, username.lower()),
    )
    con.commit()
    con.close()

# ── Helpers ───────────────────────────────────────────────────────────────────
def extract_username(text: str) -> str | None:
    """Return bare TikTok username from a profile URL or @handle."""
    text = text.strip()
    # URL patterns: tiktok.com/@username  or  vm.tiktok.com/...
    url_match = re.search(r"tiktok\.com/@([A-Za-z0-9_.]+)", text)
    if url_match:
        return url_match.group(1)
    # bare @username or just username
    handle_match = re.match(r"^@?([A-Za-z0-9_.]{1,50})$", text)
    if handle_match:
        return handle_match.group(1)
    return None

# ── Pyrogram app ──────────────────────────────────────────────────────────────
app = Client(
    "tiktok_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)

scraper: TikTokScraper | None = None

# ── Handlers ──────────────────────────────────────────────────────────────────
@app.on_message(filters.command("start"))
async def cmd_start(client: Client, message: Message):
    await message.reply(
        "👋 **TikTok Downloader Bot**\n\n"
        "Send me a TikTok username or profile link and I'll let you:\n"
        "• **Follow** – get notified when they post\n"
        "• **All Videos** – download every video now\n\n"
        "Example: `@charlidamelio` or `https://tiktok.com/@charlidamelio`",
        parse_mode="markdown",
    )

@app.on_message(filters.text & ~filters.command(["start"]))
async def handle_text(client: Client, message: Message):
    username = extract_username(message.text)
    if not username:
        await message.reply("❌ Couldn't recognise a TikTok username. Try `@username` or a profile URL.")
        return

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👁 Follow",     callback_data=f"follow:{username}"),
            InlineKeyboardButton("⬇️ All Videos", callback_data=f"all:{username}"),
        ]
    ])
    await message.reply(
        f"Found profile: **@{username}**\nWhat would you like to do?",
        reply_markup=keyboard,
        parse_mode="markdown",
    )

@app.on_callback_query()
async def handle_callback(client: Client, callback_query):
    data    = callback_query.data
    chat_id = callback_query.message.chat.id

    if data.startswith("follow:"):
        username = data.split(":", 1)[1]
        db_add_follow(chat_id, username)
        await callback_query.answer(f"✅ Now following @{username}")
        await callback_query.message.reply(
            f"✅ You're now following **@{username}**.\n"
            "I'll notify you when they post something new!",
            parse_mode="markdown",
        )

    elif data.startswith("all:"):
        username = data.split(":", 1)[1]
        await callback_query.answer("Starting download…")
        status = await callback_query.message.reply(
            f"🔄 Fetching all posts for **@{username}**…", parse_mode="markdown"
        )
        await download_and_send_all(client, chat_id, username, status)

async def download_and_send_all(
    client: Client, chat_id: int, username: str, status_msg=None
):
    try:
        posts = await scraper.get_all_posts(username)
    except Exception as exc:
        log.exception("Failed to fetch posts for %s", username)
        if status_msg:
            await status_msg.edit_text(f"❌ Error fetching posts: {exc}")
        return

    if not posts:
        if status_msg:
            await status_msg.edit_text(f"No posts found for @{username}.")
        return

    total = len(posts)
    if status_msg:
        await status_msg.edit_text(f"Found **{total}** posts. Downloading…", parse_mode="markdown")

    for idx, post in enumerate(posts, 1):
        try:
            await send_post(client, chat_id, post, caption=f"@{username} ({idx}/{total})")
        except Exception as exc:
            log.error("Failed to send post %s: %s", post.get("id"), exc)
        await asyncio.sleep(1)   # be gentle to Telegram rate limits

    await client.send_message(chat_id, f"✅ Done! Sent {total} posts from @{username}.")

async def send_post(client: Client, chat_id: int, post: dict, caption: str = ""):
    """Route a single post to the correct Telegram send method."""
    ptype  = post.get("type")   # "video" | "images"
    files  = post.get("files")  # list of local file paths

    if ptype == "video" and files:
        path = files[0]
        await client.send_video(
            chat_id,
            video=path,
            caption=caption,
            supports_streaming=True,
        )
        Path(path).unlink(missing_ok=True)

    elif ptype == "images" and files:
        if len(files) == 1:
            await client.send_photo(chat_id, photo=files[0], caption=caption)
            Path(files[0]).unlink(missing_ok=True)
        else:
            media = [
                InputMediaPhoto(f, caption=caption if i == 0 else "")
                for i, f in enumerate(files)
            ]
            await client.send_media_group(chat_id, media)
            for f in files:
                Path(f).unlink(missing_ok=True)

# ── Follow polling ─────────────────────────────────────────────────────────────
async def poll_follows(client: Client):
    """Background task: check followed accounts for new posts."""
    await asyncio.sleep(30)   # let bot start first
    while True:
        rows = db_get_follows()
        for chat_id, username, last_post in rows:
            try:
                posts = await scraper.get_all_posts(username, max_posts=5)
                if not posts:
                    continue
                newest = posts[0]
                newest_id = str(newest.get("id", ""))
                if newest_id and newest_id != last_post:
                    db_update_last_post(chat_id, username, newest_id)
                    if last_post is not None:   # don't blast on first follow
                        await client.send_message(
                            chat_id, f"🆕 New post from **@{username}**!", parse_mode="markdown"
                        )
                        await send_post(client, chat_id, newest, caption=f"@{username}")
            except Exception as exc:
                log.error("Poll error for %s/%s: %s", chat_id, username, exc)
            await asyncio.sleep(2)

        await asyncio.sleep(POLL_INTERVAL)

# ── Entry point ───────────────────────────────────────────────────────────────
async def main():
    global scraper
    init_db()

    scraper = TikTokScraper()
    await scraper.start()

    async with app:
        log.info("Bot running…")
        asyncio.create_task(poll_follows(app))
        await asyncio.Event().wait()   # keep running forever

if __name__ == "__main__":
    asyncio.run(main())
