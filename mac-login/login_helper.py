#!/usr/bin/env python3
"""Re-login helper: you log in by hand in Chrome; this only forwards the resulting
cookies to your Home Assistant webhook. It never fills in, clicks or stores any
password, and never prints cookie values."""
from __future__ import annotations

import json
import os
import re
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path(os.environ.get("UNF_ALERTS_HOME", Path.home() / ".unf-alerts"))
SITE = "https://tw.unfranchise.com"
LOGIN_URL = SITE + "/index.cfm?action=main.unfLogin"
CRITERIA = SITE + "/index.cfm?action=reports.unfReportCriteria&reportName=purgeWarning"
WAIT_SECONDS = 300
WEBHOOK_PATH = re.compile(r"^/api/webhook/[A-Za-z0-9_\-]{8,}$")


def valid_webhook_url(url: str) -> bool:
    parts = urlsplit(url.strip())
    return (parts.scheme in ("http", "https") and bool(parts.hostname)
            and WEBHOOK_PATH.match(parts.path) is not None and not parts.query)


def load_config(path: Path) -> dict | None:
    if not path.exists():
        return None
    if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        path.chmod(0o600)
    data = json.loads(path.read_text("utf-8"))
    return data if valid_webhook_url(str(data.get("webhook_url", ""))) else None


def save_config(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(config, handle)
    path.chmod(0o600)


def site_cookies(raw: list[dict]) -> dict[str, str]:
    return {c["name"]: c["value"] for c in raw
            if c.get("domain", "").lstrip(".").endswith("unfranchise.com")}


def looks_logged_in(status: int, body: str) -> bool:
    text = body.lower()
    return status == 200 and not ("unflogin-process" in text and 'type="password"' in text)


def post_cookies(url: str, cookies: dict[str, str], timeout: float = 60) -> tuple[bool, str]:
    request = urllib.request.Request(
        url, data=json.dumps({"cookies": cookies}).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            body = json.loads(reply.read() or b"{}")
            return bool(body.get("ok")), str(body.get("message", ""))
    except urllib.error.HTTPError as error:
        try:
            message = str(json.loads(error.read()).get("message", ""))
        except ValueError:
            message = ""
        return False, message or f"HA 回應 {error.code}"
    except (urllib.error.URLError, OSError, ValueError) as error:
        return False, f"無法連到 HA（{type(error).__name__}）"


def ask_webhook(config_path: Path) -> dict:
    print("第一次使用：請貼上 HA 整合設定頁顯示的 Webhook 網址")
    print("（格式 http://<HA 位址>:8123/api/webhook/...）")
    while True:
        url = input("網址：").strip()
        if valid_webhook_url(url):
            config = {"webhook_url": url}
            save_config(config_path, config)
            return config
        print("格式不正確，請再貼一次。")


def wait_for_login(context, page) -> bool:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        page.wait_for_timeout(2000)
        if "main.unflogin" in page.url.lower():
            continue
        try:
            reply = context.request.get(CRITERIA, max_redirects=0)
            if looks_logged_in(reply.status, reply.text()):
                return True
        except Exception:  # noqa: BLE001 - still logging in, keep waiting
            continue
    return False


CHROME_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))


def find_chrome() -> str | None:
    return next((p for p in CHROME_PATHS if os.access(p, os.X_OK)), None)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def chrome_command(chrome: str, profile: Path, port: int) -> list[str]:
    """A normal Chrome (no automation flags) with a private profile; the debug port is
    only reachable from this Mac and is used to read the cookies after you log in."""
    return [chrome, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--remote-debugging-address=127.0.0.1", "--no-first-run",
            "--no-default-browser-check", LOGIN_URL]


def wait_for_port(port: int, process, seconds: float = 30) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and process.poll() is None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2):
                return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)
    return False


def main() -> int:
    config_path = HOME / "config.json"
    try:
        config = load_config(config_path) or ask_webhook(config_path)
    except (ValueError, OSError):
        config = ask_webhook(config_path)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("缺少 playwright 套件，請透過「美安重新登入.command」執行。")
        return 1
    chrome = find_chrome()
    if not chrome:
        print("找不到 Google Chrome，請先安裝 Chrome 後再執行。")
        return 1
    port = free_port()
    process = subprocess.Popen(chrome_command(chrome, HOME / "browser-profile", port))
    if not wait_for_port(port, process):
        print("無法連上 Chrome。若已有一個用同一設定檔開啟的 Chrome 視窗，請先關閉它再重試。")
        return 1
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        print("請在開啟的視窗登入，並勾選「記住我」。最多等待 5 分鐘。")
        if not wait_for_login(context, page):
            print("等待逾時，未偵測到登入。視窗保留，請重新執行。")
            browser.close()
            return 1
        cookies = site_cookies(context.cookies(SITE))
        ok, message = post_cookies(config["webhook_url"], cookies)
        print(("成功：" if ok else "失敗：") + message)
        browser.close()
    if ok:
        time.sleep(3)
        process.terminate()
        return 0
    print("瀏覽器視窗保留；解決問題後可重新執行。")
    input("按 Enter 關閉…")
    return 1


if __name__ == "__main__":
    sys.exit(main())
