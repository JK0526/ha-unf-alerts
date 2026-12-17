# Mac 重新登入工具

登入失效時（HA 會通知你），在 Mac 上雙擊 `美安重新登入.command`。

1. 第一次會要你貼上 HA 整合設定頁顯示的 Webhook 網址（存在 `~/.unf-alerts/config.json`，權限 600）。
2. 用你已安裝的 Google Chrome 開啟美安登入頁。**請自己登入並勾選「記住我」**；本工具不會填寫任何欄位，也不會處理驗證。
3. 偵測到登入成功後，把 Cookie 送到你的 HA（只在區域網路內有效）。HA 驗證通過才會採用。
4. 成功後視窗自動關閉。

需要 macOS、Python 3、Google Chrome。工具不會下載瀏覽器，也不會印出或記錄 Cookie。
