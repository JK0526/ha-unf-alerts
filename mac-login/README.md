# Mac 重新登入工具

登入失效時（HA 會通知你），在 Mac 上雙擊 `美安重新登入.command`。

1. 第一次會要你貼上 HA 整合設定頁顯示的 Webhook 網址（存在 `~/.unf-alerts/config.json`，權限 600）。
2. 用你已安裝的 Google Chrome（一般視窗、專用設定檔 `~/.unf-alerts/browser-profile`）開啟美安登入頁；Chrome 的存密碼、登入 Google 帳號都能用，由你自己決定。**請自己登入並勾選「記住我」**；本工具不會填寫任何欄位，也不會處理驗證。
3. 偵測到登入成功後，把 Cookie 送到你的 HA（只在區域網路內有效）。HA 驗證通過才會採用。
4. 成功後視窗自動關閉。

需要 macOS、Python 3、Google Chrome。工具不會下載瀏覽器，也不會印出或記錄 Cookie，也不處理密碼。本工具只在本機 `127.0.0.1` 開一個臨時除錯連線來讀取 Cookie，結束即關閉。若重跑時提示無法連上 Chrome，請先關閉用同一設定檔開啟的 Chrome 視窗。
