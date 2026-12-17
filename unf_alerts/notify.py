"""Notifiers. Messages are anonymous summaries; a notifier raises if delivery was not accepted."""
import uuid
from datetime import datetime
from pathlib import Path

PUSH = "https://api.line.me/v2/bot/message/push"


class LogNotifier:
    """Append to a private log file. Always available, so a run is never silent."""

    def __init__(self, path):
        self.path = Path(path)

    def __call__(self, text: str) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(f"--- {datetime.now().isoformat(timespec='seconds')}\n{text}\n")


class LinePush:
    """Push to ONE explicit recipient (the administrator). Never broadcasts.

    The retry key is derived from the text, so a retried message is not delivered twice."""

    def __init__(self, token: str, to: str, client):
        self.token, self.to, self.client = token, to, client

    def __call__(self, text: str) -> None:
        reply = self.client.post(
            PUSH, timeout=(5, 15), allow_redirects=False,
            headers={"Authorization": f"Bearer {self.token}",
                     "X-Line-Retry-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, text))},
            json={"to": self.to, "messages": [{"type": "text", "text": text}]})
        if reply.status_code not in (200, 409):  # 409: this retry key was already accepted
            raise OSError(f"push rejected: {reply.status_code}")


class Chain:
    """Send through every notifier; fail only if none was accepted."""

    def __init__(self, *notifiers):
        self.notifiers = notifiers

    def __call__(self, text: str) -> None:
        errors = []
        for notifier in self.notifiers:
            try:
                notifier(text)
            except Exception as error:  # noqa: BLE001
                errors.append(error)
        if len(errors) == len(self.notifiers):
            raise OSError("no notifier accepted the message")
