# 實作計畫（交接給本機 Claude Code）

規格與決策理由見 [DESIGN.md](DESIGN.md)。本文件是**怎麼做**：每階段的檔案、行為、驗收條件。依序執行，每階段測試通過即 commit，再進下一階段。

目前進度：第 0–5 階段全部完成並實測（登入、查詢、LINE 卡片）；v0.1.0 已發布。隔天 09:00 的自動查詢待使用者觀察。

---

## 第 0 步：公開 repo 前的安全檢查與發布設定

1. 掃描**整個 git 歷史**（含第一個 commit）有無秘密或個資：Cookie 值、LINE token、真實姓名、會員編號、報表內容、email。可用 `git log -p | grep` 加上 `gitleaks`（若可安裝）。目前預期是乾淨的（測試只用「匿名甲／member-a」）。若發現問題，停下來告訴使用者，不要自行改寫歷史。
2. 把本 repo 的 commit 作者改為使用者的 GitHub 帳號與 **noreply email**（`<id>+<user>@users.noreply.github.com`，向使用者確認或用 `gh api user` 取得）。前兩個 commit 是暫用的 `JK0526 <JK0526@users.noreply.github.com>`；如需改寫作者，在第一次 push 前做（`git rebase --root --exec 'git commit --amend --no-edit --reset-author'`）。
3. 新增：
   - `LICENSE`（MIT，著作權人：使用者的 GitHub 名稱）
   - `hacs.json`：`{"name": "美安季度歸零預警", "render_readme": true, "homeassistant": "<測試用的最低 HA 版本>"}`
   - `.github/workflows/validate.yml`：`hassfest`、`hacs/action`（category: integration）、unittest／pytest
4. 用 `gh repo create JK0526/ha-unf-alerts --public --source . --push`。

驗收：GitHub 上可見 repo；Actions 綠燈（hassfest 可能要等第 2 階段有 manifest 後才會過，第 0 步先只加 workflow 檔也可以）。

---

## 第 2 階段：HA 整合本體

### 檔案

```
custom_components/unf_alerts/
  manifest.json        domain unf_alerts；config_flow true；iot_class cloud_polling；
                       requirements ["beautifulsoup4>=4.12"]；dependencies ["webhook"]；
                       version、documentation、issue_tracker、codeowners
  const.py
  __init__.py          async_setup_entry／unload；建立 Session、Scheduler；註冊 webhook 與服務
  config_flow.py       設定流程、選項流程、重新驗證流程
  session.py           aiohttp ClientSession（自有 CookieJar）→ 包成 core.report 需要的 http(url, params, headers)
  storage.py           HA Store 包裝（見下）
  scheduler.py         每日流程與重試（見下）
  sensor.py  binary_sensor.py  button.py
  services.yaml
  strings.json  translations/zh-Hant.json  translations/en.json
```

`core/` 保持不 import HA。HA 端程式只能透過 `core.report` 與 `core.rules` 使用網站與規則。

### 設定流程（config flow）

- 使用者步驟欄位：
  - LINE Channel access token（必填；用 `GET https://api.line.me/v2/bot/info` 驗證，失敗顯示錯誤）
  - 管理者 LINE userId（選填；`U` 開頭 33 字元；給「傳給我」用，可在 LINE Developers → channel → Basic settings → Your user ID 找到）
- 建立時產生 `webhook_id`（`webhook.async_generate_id()`），存在 entry.data。
- 設定完成頁與選項流程說明文字中顯示 **webhook 網址**（`webhook.async_generate_url(hass, webhook_id, allow_external=False, allow_ip=True)`），讓使用者貼到 Mac 工具。
- 選項流程（options）：
  - 系統警示通知服務（下拉選單，列出 `notify.*` 服務；可留空 → 改用 persistent_notification）
  - 保持連線開關（預設開）
  - 登入檢查時間（預設 08:30）、查詢時間（預設 09:00）
- 只允許一個 entry（`single_config_entry`）。
- 重新驗證流程（reauth）：`ConfigEntryAuthFailed` 不要用（會讓整合停擺、無法接收 webhook）。改為：登入失效時 `entry.async_start_reauth(hass)`，reauth 步驟只顯示說明「請在 Mac 雙擊『美安重新登入.command』」與 webhook 網址；webhook 收到有效 Cookie 後，主動 abort 進行中的 reauth flow 並 dismiss 通知。

### 儲存（`.storage/unf_alerts.<entry_id>`，`Store` version 1）

```json
{
  "cookies": {"CFID": "...", "...": "..."},
  "login": {"since": "ISO 時間", "history": [{"since": "...", "until": "...", "days": 3.5}]},
  "baseline": { core.codec.encode(...) 的結果 },
  "last_success": "YYYY-MM-DD",
  "last_result": { 給實體顯示用的最新名單與分類，含 checked_at、manual: true/false },
  "outbox": [{"kind": "broadcast|push", "retry_key": "uuid4", "message": {Flex JSON}, "created": "..."}],
  "alerts_sent": {"YYYY-MM-DD": ["login", "query_failed", "format", "line_failed"]}
}
```

- `history` 只留最近 20 筆。
- 基準與 outbox 必須**同一次存檔**寫入（先存，再發送）：避免「基準已更新、訊息沒送」或「訊息送了、基準沒更新、隔天重複」。

### 每日流程（scheduler.py）

用 `async_track_time_change` 與 `async_track_time_interval`，全部以 `Asia/Taipei` 判斷日期（不要依賴 HA 的時區設定，用 `zoneinfo`）。

| 時間 | 動作 |
| --- | --- |
| 每 15 分鐘（保持連線開啟時） | `core.report.check_login`。失效 → 登入失效處理。網路錯誤忽略。 |
| 登入檢查時間（08:30） | `check_login`。失效 → 登入失效處理。 |
| 查詢時間（09:00） | 若今天尚未成功 → 執行每日查詢。 |
| 每 30 分鐘，查詢時間到 21:00 | 若今天尚未成功且登入有效 → 重試每日查詢。 |
| HA 啟動完成、或 webhook 收到新 Cookie | 若已過查詢時間且今天尚未成功 → 立即執行每日查詢。 |
| 每次觸發開頭 | outbox 非空 → 先重送。 |

**每日查詢**：
1. `fetch_report` → `compare(report, today, baseline)`。
2. `has_news` 為真 → 產生 Flex 卡片放入 outbox（retry_key 為新的 uuid4）。
3. 同一次存檔：baseline、last_success=today、last_result、outbox。
4. 發送 outbox。
5. 更新實體。

**錯誤處理**：
- `LoginRequired` → 登入失效處理：binary_sensor 設為未登入、記錄 history 的 until、系統警示（每天一次）、`async_start_reauth`。不再重試查詢，直到 webhook 收到新 Cookie。
- `NetworkFailure`／`aiohttp.ClientError`／逾時 → 等下一次 30 分鐘重試；10:00 後仍未成功 → 系統警示「查詢失敗」（每天一次）。
- `ReportFormatError`／其他 `ValueError` → 立即系統警示「報表格式異常，可能網站改版」（每天一次）；當天仍按排程重試（網站可能只是暫時異常）。
- 任何失敗都**不**更新 baseline。

**系統警示**：呼叫選項中的 notify 服務；未設定時用 `persistent_notification`。文字為繁體中文，內含「上次成功查詢：日期」。

### 實體

| 實體 | 狀態 | 屬性 |
| --- | --- | --- |
| `sensor.unf_alerts_warnings` | 目前預警人數（未過歸零日） | `people`：[{name, reasons, due, days_left, status: active/last_day/expired}]，依天數排序；`checked_at`；`manual` |
| `sensor.unf_alerts_last_success` | timestamp | — |
| `sensor.unf_alerts_login_age` | 已維持天數（小數 1 位） | `since`、`history`（最近 5 筆維持天數） |
| `binary_sensor.unf_alerts_login` | on = 已登入 | device_class: connectivity |
| `button.unf_alerts_query_now` | — | 按下 = 手動查詢（見下） |

### 服務

- `unf_alerts.query_now`：手動查詢。`fetch_report` + `compare(..., baseline)` 只用來**顯示**：更新 `last_result`（manual: true）與實體；**不存 baseline、不改提醒紀錄、不廣播**。選填 `send_to_me: true` → 把同格式卡片 push 給管理者 userId。
- `unf_alerts.send_to_me`：把 `last_result` 做成卡片 push 給管理者（未設定 userId 時報錯）。

### 驗收（第 2 階段）

- `pytest`（`pytest-homeassistant-custom-component`）：設定流程（token 驗證成功／失敗）、選項流程、每日流程各情境（成功、無事件、登入失效、網路失敗後同日恢復、格式異常、HA 重啟後補查、outbox 重送不重複）、手動查詢不影響 baseline。用 `aioclient_mock` 模擬網站與 LINE。
- `core` 的 unittest 繼續通過。
- hassfest 通過。

---

## 第 3 階段：Mac 重新登入工具與 webhook

### HA 端 webhook（`__init__.py`）

- `webhook.async_register(..., local_only=True, allowed_methods=["POST"])`。
- 請求：`{"cookies": {"name": "value", ...}}`（只接受 `tw.unfranchise.com` 的 cookie 名稱與值；名稱值格式沿用舊版 `parse_cookies` 的檢查規則）。
- 用新 Cookie 建立暫時的 session 呼叫 `check_login`：
  - 成功 → 存入 Store、`login.since = now`、binary_sensor on、abort reauth、回 `200 {"ok": true, "message": "已更新登入"}`，並觸發「若今天尚未成功就查詢」。
  - `LoginRequired` → `400 {"ok": false, "message": "這組登入無效或已過期"}`，舊 Cookie 不動。
  - 其他錯誤 → `502 {"ok": false, "message": "HA 無法連到美安網站"}`。

### Mac 端 `mac-login/`

```
mac-login/
  美安重新登入.command   bash：cd 到自身目錄；確保 ~/.unf-alerts/venv 存在且裝好 playwright；執行 login_helper.py；結束前「按 Enter 關閉」
  login_helper.py
  README.md
```

`login_helper.py`：
1. 設定檔 `~/.unf-alerts/config.json`（chmod 600）：`{"webhook_url": "..."}`。不存在時在終端機提示貼上 HA 設定頁顯示的網址（`http://<HA>:8123/api/webhook/...`），驗證格式後儲存。
2. `playwright` `launch_persistent_context(user_data_dir="~/.unf-alerts/browser-profile", channel="chrome", headless=False)`。用使用者已安裝的 Chrome，**不下載** Playwright 瀏覽器。找不到 Chrome 時顯示清楚的錯誤。
3. 開 `https://tw.unfranchise.com/index.cfm?action=main.unfLogin`，終端機顯示「請在開啟的視窗登入，並勾選『記住我』」。
4. **不自動填寫、不自動點擊**任何登入欄位或驗證；只等待。等待條件：網址離開 `main.unfLogin`，且 `context.request.get(報表條件頁, max_redirects=0)` 回 200 且不是登入頁。最多等 5 分鐘。
5. 取 `context.cookies("https://tw.unfranchise.com")`，POST 到 webhook。顯示 HA 回應的 message。
6. 成功後 3 秒自動關閉瀏覽器；失敗則保留視窗與錯誤訊息。
7. 不在任何地方印出或記錄 Cookie 值。

舊版的教訓：不要用 stdin 傳整段 Python 再呼叫 `input()`；`.command` 直接執行 `.py` 檔。

### 驗收（第 3 階段）

- 單元測試：webhook 的三種回應、Cookie 格式檢查、login_helper 的設定檔處理（不需真的開瀏覽器）。
- **使用者操作一次**：雙擊 `.command` → 登入 → HA 的 `binary_sensor.unf_alerts_login` 變為 on，且接下來的查詢成功（若第一次查詢就回登入失效，代表 session 綁 IP，停下來回報使用者，不要自行加備案）。

---

## 第 4 階段：LINE Flex 卡片與發送（`line.py`）

### 發送

- 廣播：`POST https://api.line.me/v2/bot/message/broadcast`
- 推播給自己：`POST https://api.line.me/v2/bot/message/push`（`to` = 管理者 userId）
- Header：`Authorization: Bearer <token>`、`X-Line-Retry-Key: <outbox 項目的 uuid4>`
- 回應 200 或 409（同一 retry key 已被接受）→ 自 outbox 移除。其他 → 保留、系統警示「LINE 發送失敗」（每天一次），下次觸發重送（retry key 不變，確保不重複送達）。
- 不查詢額度。

### 卡片內容（一天一張 bubble）

- `altText`（鎖定畫面預覽）：依最緊急的事件組成，例如「🚨 1 人今天最後一天、2 人倒數中」「🆕 新增 1 人預警」「✅ 1 人預警解除」。
- Header：標題「美安事業提醒」，右側日期「12/17（三）」。色條：有最後一天 → 紅色 `#D93025`；否則深藍 `#1F3A8A`。
- 區塊（只顯示有內容的，依序）：
  1. 🚨 今天是最後一天：姓名＋原因
  2. ⏰ 倒數提醒：姓名、「剩 N 天」、原因（依天數由少到多）
  3. 🆕 新增預警：姓名、歸零日（M/D）、剩 N 天、原因；新的一期時區塊標題改為「🆕 本期預警名單」
  4. 🔄 原因變更：姓名、新原因、歸零日
  5. ✅ 預警解除：姓名（綠色）
- 原因寫完整說明：B「未達個人點數要求」、F「尚未完成季度 1000 表格」（來自 `core.rules.REASONS`）。兩者都有就分兩行列出。
- Footer：「目前預警 N 人 · 請以官方後台為準」，加上一顆 URI 按鈕「開啟美安後台」→ `https://tw.unfranchise.com/`。
- 人數多時：單一 bubble 超過 12 列（或接近 LINE 的大小上限）→ 改成 carousel，每頁一個 bubble，header 加上「1/2」。
- 產生卡片的函式必須是純函式（輸入 `DayResult` 與日期，輸出 Flex JSON），放在 `core/card.py`，有單元測試，並另存一份範例 JSON 到 `docs/card-example.json`（匿名資料），可貼到 LINE Flex Message Simulator 檢視。

### 驗收（第 4 階段）

- 單元測試：各區塊組合、altText、顏色、新的一期標題、carousel 切分、retry key 重送、409 視為成功。
- **使用者操作一次**：呼叫 `unf_alerts.send_to_me` → 使用者在 LINE 確認卡片外觀。依回饋調整後再進第 5 階段。

---

## 第 5 階段：上線收尾

1. 保持連線、登入天數、登入歷史（若第 2–3 階段已完成部分，補齊測試）。
2. `docs/automation-watchdog.yaml`：HA 自動化範例，每天 10:30 若 `sensor.unf_alerts_last_success` 不是今天 → 呼叫 notify（防止整合本身沒有執行）。
3. `docs/dashboard-example.yaml`：markdown 卡片，顯示名單（姓名、剩幾天、原因、狀態）、登入狀態與維持天數、上次成功時間，加上「立即查詢」按鈕。
4. README（繁體中文）：功能、HACS 安裝（自訂存放庫）、LINE 設定（Messaging API channel、token、userId）、第一次登入、儀表板與看門狗範例、常見問題（登入失效怎麼辦、為什麼不能自動登入）。
5. 更新 `DESIGN.md` 的實作階段打勾；`manifest.json` version `0.1.0`；建立 GitHub Release `v0.1.0`。
6. 使用者用 HACS 安裝 → 設定 → 第一次登入 → 第二天 09:00 確認運作。

---

## 變更紀錄

- 2026-12-17：第 3 階段的瀏覽器由 `launch_persistent_context`（帶自動化旗標，Google 登入與存密碼被擋）改為自行啟動一般 Chrome + `connect_over_cdp`（僅 127.0.0.1）。使用者同意。

---

## 不要做的事

- 不做自動登入、不存密碼、不處理或繞過 reCAPTCHA／裝置識別。
- 不把 Cookie、token、姓名、會員編號、報表或日誌放進 repo、測試或 log（log 只記人數與錯誤類型）。
- 不在沒有事件的日子廣播；系統警示不走 LINE 廣播。
- 不要用整天固定頻率以外的方式加重對網站的請求（保持連線 15 分鐘、重試 30 分鐘為上限）。
