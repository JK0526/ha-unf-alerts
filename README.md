# 美安季度歸零預警 · UnFranchise Alerts

Home Assistant 自訂整合：每天查詢美安後台「歸零預警」報表，在歸零日前用 LINE 提醒，避免夥伴被歸零。

> 這是個人工具，與美安公司無關。結果請以官方後台為準。

## 功能

- 每天 09:00 自動查詢，失敗每 30 分鐘重試到 21:00；HA 重啟或重新登入後若當天未成功會立即補查。
- 一天最多一則 LINE 廣播（合併成一張 Flex 卡片）；沒有事件就不發。
- 提醒規則：新增、原因變更、歸零前 8–14 天一次、7 天到 1 天每天、最後一天、預警解除。歸零日已過只在 HA 標記。
- HA 實體：預警人數（屬性含名單）、上次成功查詢、登入狀態、登入維持天數、立即查詢按鈕。
- 登入失效、查詢失敗、報表格式異常、LINE 發送失敗，只推播到 HA App（不走 LINE 廣播）。

## 安裝（HACS）

1. HACS → 右上選單 → 自訂存放庫 → 填 `https://github.com/JK0526/ha-unf-alerts`，類別選 **Integration**。
2. 下載後重啟 HA。
3. 設定 → 裝置與服務 → 新增整合 →「美安季度歸零預警」。

## LINE 設定

1. 到 [LINE Developers](https://developers.line.biz/) 建立 Provider 與 **Messaging API** channel。
2. 在 Messaging API 分頁發行 **Channel access token**（長期），貼到整合設定。
3. 管理者 userId（選填，用於「傳給我」）：Basic settings → Your user ID（`U` 開頭 33 字元）。
4. 讓夥伴加入這個官方帳號為好友，廣播才會送達。

輕用量方案每月 200 則，廣播成本＝則數 × 好友數；一天最多一則，請留意好友數。

## 第一次登入

美安登入有 reCAPTCHA，**本工具不會也不能自動登入、不儲存密碼**。登入一律由你本人完成：

1. 在 Mac 雙擊 `mac-login/美安重新登入.command`（需要 Python 3 與 Google Chrome）。
2. 第一次貼上整合設定頁顯示的 Webhook 網址。
3. 在開啟的 Chrome 視窗自己登入並勾選「記住我」。
4. 成功後 Cookie 會送進 HA（Webhook 僅限區域網路），HA 驗證通過才採用。

細節見 [mac-login/README.md](mac-login/README.md)。

### 不在家時重新登入（Tailscale）

HA 預設只接受區網（`10.x`／`172.16–31.x`／`192.168.x`）的登入請求，Tailscale 的 `100.x` 不算區網。若 Mac 與 HA 主機都在 Tailscale 上：

1. 整合 → 設定，勾選「允許從區網以外登入」。
2. 在 Mac 的登入工具貼上 `http://<HA 主機的 Tailscale 位址或 MagicDNS 名稱>:8123/api/webhook/...`（把設定頁顯示的位址換掉；要重設可刪除 `~/.unf-alerts/config.json`）。
3. 不要為這個 webhook 開放公網路徑（例如 Cloudflare Tunnel）；網址裡的隨機 ID 是唯一的鑰匙。

## 選項

整合 → 設定：允許從區網以外登入（預設關；人在外面時搭配 Tailscale 使用，見下）、系統警示通知服務（例如 `notify.mobile_app_xxx`，留空則用 HA 內建通知）、保持連線（每 15 分鐘一次輕量請求，預設開）、登入檢查時間（08:30）、查詢時間（09:00）。

## 服務

- `unf_alerts.query_now`：立即查詢並更新顯示；不廣播、不影響提醒紀錄。`send_to_me: true` 會把結果推播給管理者。
- `unf_alerts.send_to_me`：把最近一次結果用 LINE 推給管理者。

## 範例

- [儀表板卡片](docs/dashboard-example.yaml)
- [看門狗自動化](docs/automation-watchdog.yaml)（每天 10:30 檢查，防止整合本身沒有執行）
- [卡片範例 JSON](docs/card-example.json)，可貼到 LINE Flex Message Simulator 預覽

## 常見問題

**登入失效怎麼辦？** HA 會通知你，並出現「需要重新登入」提示。在 Mac 雙擊「美安重新登入.command」即可，提示會自動消失。保持連線開著可以延長登入維持時間，實際天數看 `登入已維持天數` 實體。

**為什麼不能自動登入？** 登入頁有 reCAPTCHA 與裝置識別，繞過它不恰當也不穩定。所以登入由你本人完成，工具只轉交登入後的 Cookie。

**今天沒收到 LINE？** 沒有新事件、也不在倒數期間就不會發。可看 `預警人數` 實體或按「立即查詢」。

## 隱私

Token、Cookie、名單與基準只存在你自己 HA 的 `.storage`。本 repo 不含任何秘密或個資，log 只記人數與錯誤類型。請勿把 Cookie、LINE token、報表或日誌貼進 issue。

## 開發

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-ha-test.txt
.venv/bin/python -B -m unittest discover -s tests   # core 與 Mac 工具，不需 HA
.venv/bin/python -m pytest                           # HA 整合（Python 3.13）
```

規格見 [docs/DESIGN.md](docs/DESIGN.md)，實作計畫見 [docs/PLAN.md](docs/PLAN.md)。2026-12-17 以前的 Mac launchd 版本保留在 git 歷史，檢討紀錄見 [docs/2026-12-17-review.md](docs/2026-12-17-review.md)。

## 授權

MIT
