# 美安季度歸零預警 · UnFranchise Alerts

**2026-12-17 檢討版**　目前以匿名資料驗證功能，沒有常駐服務、排程或 LINE 發送入口。舊的 Mac 與 HA 專案都不需安裝。設計取捨與恢復服務前的驗收項目見 [專案檢討](REVIEW.md)。

## 離線預覽

在此目錄使用 Python 3.9 以上版本執行。顯示的是固定日期與虛構人數，完全不連網。

```sh
python3 -B -m unf_alerts.preview
```

## 執行測試

若現有環境已有 Beautiful Soup，直接使用最後一行的測試指令並換成該環境的 Python。建立獨立環境時，安裝套件需要網路，測試僅使用匿名資料和模擬回應。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
```

## 目前保留的功能

| 模組 | 用途與限制 |
| --- | --- |
| `unf_alerts/source.py` | 由呼叫者提供已登入的 HTTP 連線才可查詢報表。辨識登入轉向，檢查查詢條件，必要時輪詢報表。沒有登入或儲存 Cookie 的程式。 |
| `unf_alerts/rules.py` | 依編號合併分中心的 B、F 原因。比較同一範圍的新增、變更、解除、倒數 14／7／3／1／0 日。首次與跨季建立基準。 |
| `unf_alerts/preview.py` | 預覽匿名人數、沒有新事件和查詢未完成三種結果。只有明確提供額度查詢參數時才讀取 LINE 發送前估算值。 |
| `tests/test_review.py` | 測試重複列、同名不同人、壞資料、登入失效、額度、基準及跨季行為。 |

程式只在記憶體中建立候選基準。基準含會員編號，不可當成公開摘要或存進共用目錄。額度和點數都不代表已送達人數。請勿將舊版設定、憑證、姓名、報表、瀏覽器設定檔或日誌放進本專案。

## 每日執行（穩定版）

`python -m unf_alerts.run` 可被排程器頻繁觸發（建議每 30 分鐘）：台北時間 09:00 前不動作；當天查詢成功後不再查詢；失敗會當日重試，睡眠或重開機後的第一次觸發自動補跑。查詢失敗不更新基準；通知失敗會保留訊息，下次重送。登入失效或查詢失敗每天只警示一次，內容含「上次成功查詢」日期。`--status` 可查看健康狀態。

| 項目 | 說明 |
| --- | --- |
| 私密目錄 | `$UNF_HOME`（預設 `~/.unf-alerts`），程式拒絕使用本專案資料夾。含 `cookies.json`（必須 chmod 600）、選用 `line.json`、`state.json`、`run.log`。 |
| 通知 | 一律寫入 `run.log`；有 `line.json` 時另推送給單一指定收件者（管理者），不做全體廣播。 |
| 登入 | 程式不處理密碼。登入失效時會警示，依下方「更新登入」重新匯入 Cookie。 |
| 排程 | 範本在 `deploy/`。放在「文件」資料夾的程式可能被 macOS 隱私權限擋下，建議將程式複製到 `~/Library/Application Support/unf-alerts` 後再安裝。 |

## 更新登入

1. 在瀏覽器登入美安後台，開啟任一頁後按 F12 → Network → 點選任一對 `tw.unfranchise.com` 的請求 → Request Headers → 複製 `Cookie:` 那一整行的值。
2. 執行下列指令（讀取剪貼簿）。程式會先用這組 Cookie 讀一次報表條件頁驗證，通過才覆蓋 `cookies.json`；失敗則保留舊檔。

```sh
python3 -m unf_alerts.login --clipboard
```

也可用 `--file 檔案` 或標準輸入。Cookie 等同登入身分，用完請清除剪貼簿，不要貼到聊天、共用資料夾或雲端筆記。匯入後不必手動執行查詢，下一次排程觸發會自動補跑。
