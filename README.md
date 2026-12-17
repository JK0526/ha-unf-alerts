# 美安季度歸零預警 · UnFranchise Alerts

Home Assistant 自訂整合：每天查詢美安後台「歸零預警」報表，在歸零日前用 LINE 提醒，避免夥伴被歸零。

**狀態：開發中（第 0、1、2 階段完成）。** HA 整合本體已可載入；Mac 重新登入工具與 LINE 卡片完整版尚未完成。規格見 [docs/DESIGN.md](docs/DESIGN.md)，實作計畫見 [docs/PLAN.md](docs/PLAN.md)。

## 執行測試

核心模組不依賴 Home Assistant，只需 Beautiful Soup：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -B -m unittest discover -s tests -v
```

HA 整合測試（需 Python 3.13）：

```sh
.venv/bin/python -m pip install -r requirements-ha-test.txt
.venv/bin/python -m pytest
```

## 隱私

基準與名單只存在 HA 的 `.storage`。請勿把 Cookie、LINE token、報表或日誌放進本 repo。

## 歷史

2026-12-17 以前的 Mac launchd 版本保留在 git 歷史（第一個 commit），檢討紀錄見 [docs/2026-12-17-review.md](docs/2026-12-17-review.md)。
