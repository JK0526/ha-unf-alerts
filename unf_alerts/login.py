"""Session cookie update. The user logs in in a normal browser; this only imports and verifies
the resulting cookies. It never sees or stores a password.

    python -m unf_alerts.login --clipboard      # Cookie header copied from browser dev tools
    python -m unf_alerts.login --file cookie.txt
    python -m unf_alerts.login < cookie.txt     # or paste via stdin
"""
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from .source import CRITERIA, LoginRequired, authorized_response, criteria_parameters
from .state import Store, default_home

DOMAIN = "tw.unfranchise.com"
NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
VALUE = re.compile(r"[\x21-\x7e]*")  # printable, no spaces or control characters


def parse_cookies(text: str) -> dict:
    """Accept a JSON object, or a 'Cookie: a=b; c=d' header line."""
    text = text.strip()
    if text.startswith("{"):
        data = json.loads(text)
        pairs = data.items() if isinstance(data, dict) else ()
    else:
        text = re.sub(r"^cookie:\s*", "", text, flags=re.I)
        if "\n" in text or "\r" in text:
            raise ValueError("expected a single Cookie header line")
        pairs = (part.strip().partition("=")[::2] for part in text.split(";") if part.strip())
    cookies = {}
    for name, value in pairs:
        if not isinstance(value, str) or not NAME.fullmatch(name) or not VALUE.fullmatch(value):
            raise ValueError("malformed cookie")
        cookies[name] = value
    if not cookies:
        raise ValueError("no cookies found")
    return cookies


def make_session(cookies: dict):
    import requests

    session = requests.Session()
    for name, value in cookies.items():
        session.cookies.set(name, value, domain=DOMAIN)
    return session


def check_session(session) -> None:
    """One read-only GET of the report criteria page. Raises LoginRequired if not logged in."""
    criteria_parameters(authorized_response(
        session.get(CRITERIA, timeout=(5, 20), allow_redirects=False)).content)


def read_cookie_file(path: Path):
    if not path.exists():
        return None
    if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise PermissionError(f"{path.name} must be private (chmod 600)")
    return json.loads(path.read_text("utf-8"))


def write_cookie_file(path: Path, cookies: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".cookies-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cookies, handle)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def import_cookies(text: str, store: Store, verify=check_session) -> int:
    """Replace cookies.json only after the new session is proven to work."""
    cookies = parse_cookies(text)
    verify(make_session(cookies))
    write_cookie_file(store.root / "cookies.json", cookies)
    return len(cookies)


def main(argv) -> int:
    store = Store(default_home())
    if "--clipboard" in argv:
        text = subprocess.run(["pbpaste"], capture_output=True, text=True, check=True).stdout
    elif "--file" in argv:
        text = Path(argv[argv.index("--file") + 1]).read_text("utf-8")
    else:
        text = sys.stdin.read()
    try:
        count = import_cookies(text, store)
    except LoginRequired:
        print("驗證失敗：這組 Cookie 尚未登入或已過期，未覆蓋原檔。請重新登入後再複製。")
        return 2
    except (ValueError, OSError) as error:
        print(f"匯入失敗（{type(error).__name__}），未覆蓋原檔。")
        return 1
    print(f"已驗證並更新 {count} 個 Cookie。下次排程會自動恢復查詢。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
