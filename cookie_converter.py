#!/usr/bin/env python3
"""
cookie_converter.py
-------------------
Standalone helper: converts cookies.json (browser extension JSON export)
to cookies.txt (Netscape format) for use with yt-dlp.

Usage:
    python cookie_converter.py              # converts cookies.json → cookies.txt
    python cookie_converter.py in.json out.txt
"""

import json
import sys


def convert(src: str = "cookies.json", dst: str = "cookies.txt"):
    with open(src) as fh:
        cookies = json.load(fh)

    lines = ["# Netscape HTTP Cookie File\n"]
    for c in cookies:
        domain = c.get("domain", "")
        flag   = "TRUE" if domain.startswith(".") else "FALSE"
        path   = c.get("path", "/")
        secure = "TRUE" if c.get("secure") else "FALSE"
        expiry = str(int(c.get("expirationDate", 0)))
        name   = c.get("name", "")
        value  = c.get("value", "")
        lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expiry}\t{name}\t{value}\n")

    with open(dst, "w") as fh:
        fh.writelines(lines)

    print(f"✅ Converted {len(cookies)} cookies: {src} → {dst}")


if __name__ == "__main__":
    args = sys.argv[1:]
    convert(args[0] if args else "cookies.json", args[1] if len(args) > 1 else "cookies.txt")
