"""Anonymous preview only. No messaging endpoint, credentials or file access."""
from datetime import date
from typing import Optional

from .rules import Summary


def message_quota_footer(token, client):
    """LINE monthly estimate, before the message under construction."""
    endpoint = "https://api.line.me/v2/bot/message/quota"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        info = client.get(endpoint, headers=headers, timeout=4, allow_redirects=False)
        if info.status_code != 200:
            raise ValueError("quota unavailable")
        quota = info.json()
        if quota.get("type") == "none":
            return "本月剩餘發送額度（發送前）：未設上限"
        limit = quota.get("value")
        if quota.get("type") != "limited" or type(limit) is not int or limit < 0:
            raise ValueError("unexpected quota")
        info = client.get(endpoint + "/consumption", headers=headers, timeout=4, allow_redirects=False)
        if info.status_code != 200:
            raise ValueError("usage unavailable")
        used = info.json().get("totalUsage")
        if type(used) is not int or used < 0:
            raise ValueError("unexpected usage")
        return f"本月剩餘發送額度（發送前估算）：{max(0, limit-used):,} 則"
    except (OSError, ValueError, TypeError, AttributeError):
        return "本月剩餘發送額度（發送前）：暫無法取得"


def preview(day: date, summary: Optional[Summary], *, quota: Optional[tuple] = None) -> str:
    lines = [f"【季度歸零預警｜{day}】"]
    if summary is None:
        lines.append("今日查詢未完成，無法確認是否有新預警，請以官方後台為準。")
    else:
        if summary.baseline:
            lines.append("已建立本期查詢基準。")
        elif summary.added or summary.changed or summary.resolved:
            lines.append(f"新增 {summary.added} 人，變更 {summary.changed} 人，解除 {summary.resolved} 人。")
        elif not summary.reminders:
            lines.append("今日查詢完成，沒有新事件。")
        if summary.reminders:
            lines.append(f"有 {summary.reminders} 人達到倒數提醒門檻。")
        lines.append(f"目前預警名單共 {summary.count} 人。")
    lines.append(message_quota_footer(*quota) if quota else "本月剩餘發送額度（發送前）：未查詢")
    return "\n".join(lines)


if __name__ == "__main__":
    demo_day = date(2026, 12, 17)
    print(preview(demo_day, Summary(2, False, 0, 0, 0, 0)))
