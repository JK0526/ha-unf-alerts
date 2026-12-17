# CLAUDE.md

美安季度歸零預警：Home Assistant 自訂整合（HACS，公開 repo `JK0526/ha-unf-alerts`）。

## 先讀

1. `docs/DESIGN.md`：目的、已定案的規格與理由。
2. `docs/PLAN.md`：實作計畫。**依階段順序執行**，從尚未完成的第一步開始（目前：第 0 步，然後第 2 階段）。

## 工作方式

- 使用者以繁體中文溝通；對使用者的訊息、HA 介面文字、README、LINE 卡片都用繁體中文。程式碼與註解用英文。
- 每階段：實作 → 測試全過 → commit（訊息寫明階段）→ 簡短回報 → 下一階段。
- 只有 PLAN.md 標明「使用者操作一次」的地方需要停下來等使用者。其他決策若 PLAN.md 沒寫到，選較保守、可輕易修改的做法，並在回報中說明。
- 遇到與 PLAN.md 衝突的實際情況（例如網站行為不同、HA API 已改變），先回報再改計畫，不要默默偏離。

## 測試

```sh
python3 -B -m unittest discover -s tests          # core（不需 HA）
pytest tests_ha                                     # HA 整合（第 2 階段起）
```

`core/` 不得 import `homeassistant`。

## 絕對不要

- 自動登入、儲存密碼、處理或繞過 reCAPTCHA。登入一律由使用者本人在瀏覽器完成。
- 把 Cookie、LINE token、真實姓名、會員編號、報表內容或日誌放進 repo、測試資料或 log。測試只用匿名資料（「匿名甲」「member-a」）。
- 改寫已 push 的 git 歷史、強制 push。
