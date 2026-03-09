"""
tiktok_scraper.py
-----------------
Downloads TikTok posts (videos + photo carousels) using yt-dlp with cookie
authentication so private / login-gated profiles work.

Cookie files are loaded automatically from:
  - cookies.json  (Netscape JSON array – the format exported by the
                   "Get cookies.txt LOCALLY" browser extension)
  - cookies.txt   (Netscape HTTP cookie file)
"""

import asyncio
import json
import logging
import os
import tempfile
import time
from pathlib import Path

import yt_dlp

log = logging.getLogger("scraper")

COOKIES_JSON = "cookies.json"
COOKIES_TXT  = "cookies.txt"
DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "tiktok_dl"


# ── Cookie helpers ─────────────────────────────────────────────────────────────

def _json_cookies_to_netscape(json_path: str, txt_path: str):
    """Convert the JSON cookie array to a Netscape cookie file yt-dlp can use."""
    with open(json_path) as fh:
        cookies = json.load(fh)

    lines = ["# Netscape HTTP Cookie File\n"]
    for c in cookies:
        domain      = c.get("domain", "")
        flag        = "TRUE" if domain.startswith(".") else "FALSE"
        path        = c.get("path", "/")
        secure      = "TRUE" if c.get("secure") else "FALSE"
        expiry      = str(int(c.get("expirationDate", 0)))
        name        = c.get("name", "")
        value       = c.get("value", "")
        lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expiry}\t{name}\t{value}\n")

    with open(txt_path, "w") as fh:
        fh.writelines(lines)
    log.info("Converted %s → %s (%d cookies)", json_path, txt_path, len(cookies))


def _resolve_cookie_file() -> str | None:
    """Return path to a Netscape cookie file, converting JSON if needed."""
    if os.path.exists(COOKIES_JSON):
        converted = COOKIES_JSON.replace(".json", "_converted.txt")
        _json_cookies_to_netscape(COOKIES_JSON, converted)
        return converted
    if os.path.exists(COOKIES_TXT):
        return COOKIES_TXT
    log.warning("No cookie file found – private profiles may not be accessible.")
    return None


# ── Scraper class ──────────────────────────────────────────────────────────────

class TikTokScraper:
    def __init__(self):
        self._cookie_file: str | None = None
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    async def start(self):
        self._cookie_file = _resolve_cookie_file()
        log.info("Scraper ready. Cookie file: %s", self._cookie_file)

    # ── Public API ─────────────────────────────────────────────────────────────

    async def get_all_posts(self, username: str, max_posts: int = 0) -> list[dict]:
        """
        Return a list of post dicts, each with keys:
            id    – TikTok video/post ID (str)
            type  – "video" | "images"
            files – list of local file paths
        Posts are ordered newest-first.
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._fetch_profile, username, max_posts)

    # ── Internal (sync, runs in thread pool) ──────────────────────────────────

    def _ydl_opts(self, out_template: str) -> dict:
        opts = {
            "outtmpl":          out_template,
            "quiet":            True,
            "no_warnings":      True,
            "retries":          5,
            "fragment_retries": 5,
            "ignoreerrors":     True,
            "geo_bypass":       True,
            "http_headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                )
            },
        }
        if self._cookie_file:
            opts["cookiefile"] = self._cookie_file
        return opts

    def _fetch_profile(self, username: str, max_posts: int) -> list[dict]:
        profile_url = f"https://www.tiktok.com/@{username}"
        out_dir = DOWNLOAD_DIR / username
        out_dir.mkdir(parents=True, exist_ok=True)

        # ── Step 1: collect all entry URLs ────────────────────────────────────
        opts = self._ydl_opts(str(out_dir / "%(id)s.%(ext)s"))
        opts["extract_flat"] = "in_playlist"   # don't download yet
        opts["playlistend"]  = max_posts if max_posts else None

        entries = []
        with yt_dlp.YoutubeDL(opts) as ydl:
            try:
                info = ydl.extract_info(profile_url, download=False)
            except Exception as exc:
                log.error("extract_info failed for %s: %s", username, exc)
                return []

            if not info:
                return []

            raw_entries = info.get("entries") or []
            if max_posts:
                raw_entries = raw_entries[:max_posts]

            for e in raw_entries:
                if e:
                    entries.append(e)

        log.info("Found %d entries for @%s", len(entries), username)

        # ── Step 2: download each entry ────────────────────────────────────────
        posts = []
        for entry in entries:
            post = self._download_entry(entry, out_dir)
            if post:
                posts.append(post)

        return posts

    def _download_entry(self, entry: dict, out_dir: Path) -> dict | None:
        entry_id  = str(entry.get("id", ""))
        entry_url = entry.get("url") or entry.get("webpage_url") or ""

        if not entry_url:
            return None

        log.info("Downloading entry %s", entry_id)

        out_template = str(out_dir / f"{entry_id}.%(ext)s")
        opts = self._ydl_opts(out_template)

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(entry_url, download=True)
        except Exception as exc:
            log.error("Download failed for %s: %s", entry_id, exc)
            return None

        if not info:
            return None

        # Detect whether this is a photo carousel or a video
        # TikTok photo posts: requested_downloads may be absent but
        # info['_type'] == 'playlist' with image entries, or
        # info.get('images') is set
        return self._classify_and_collect(info, entry_id, out_dir)

    def _classify_and_collect(self, info: dict, entry_id: str, out_dir: Path) -> dict | None:
        # Photo carousel posted as a yt-dlp playlist of images
        if info.get("_type") == "playlist":
            image_paths = []
            for sub in info.get("entries") or []:
                p = self._find_file(out_dir, str(sub.get("id", "")))
                if p:
                    image_paths.append(str(p))
            if image_paths:
                return {"id": entry_id, "type": "images", "files": image_paths}
            return None

        # Single video (most common)
        ext  = info.get("ext", "mp4")
        path = out_dir / f"{entry_id}.{ext}"
        if not path.exists():
            # try to find whatever was written
            found = self._find_file(out_dir, entry_id)
            if found:
                path = found
            else:
                log.warning("Output file not found for %s", entry_id)
                return None

        return {"id": entry_id, "type": "video", "files": [str(path)]}

    @staticmethod
    def _find_file(directory: Path, stem: str) -> Path | None:
        """Glob for any file whose stem matches the given id."""
        for f in directory.glob(f"{stem}*"):
            if f.is_file():
                return f
        return None
