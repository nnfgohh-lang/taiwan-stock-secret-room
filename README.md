# 會議紀錄研究站

以 Google Sheet 作為即時資料來源的 Streamlit 網站，可依 Ticker（大盤為 `9999`）與產業關鍵字搜尋，產生跨期摘要並以新到舊時間軸呈現會議紀錄。

網站預設登入密碼為 `2026`。部署後可在 Streamlit Secrets 加入 `APP_PASSWORD = "新密碼"`，不必修改程式即可換密碼。

## 本機啟動

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Google Sheet 欄位

程式會自動辨識常見中文或英文欄名，也可在左側手動指定。建議至少包含：

- 日期
- Ticker／股票代號
- 公司名稱
- 產業
- 會議內容
- 會議名稱（選填）
- 原始資料連結（選填）

公開 Sheet：將共用權限設為「知道連結的任何人可查看」。程式每 60 秒重新抓取一次，也可按「立即重新整理」。

私人 Sheet：建立 Google Cloud service account、啟用 Google Sheets API，並把 Sheet 分享給 service account 的 `client_email`，再到 Streamlit App Settings → Secrets 設定服務帳號。公開 Sheet 不需要這一步。

## AI 摘要

在 Streamlit Secrets 設定 `GEMINI_API_KEY` 後，系統會透過 Gemini 整理過往到最新的變化、亮點、預估數字、產能及客戶合作。沒有 Key 時仍會顯示規則式基本摘要。

預設優先使用 `gemini-3.5-flash-lite`；遇到暫時性流量或額度錯誤時，會自動改試其他 Flash-Lite 模型，全部不可用時才顯示基本摘要。

AI 輸入會完整標記日期、來源、Ticker、公司與紀錄編號。輸出採結構化 JSON，網站會再次核對公司、Ticker 及逐字原文；沒有通過核對的 AI 結論不會顯示。多公司頁面僅整理每家公司最新一筆，個股頁面才進行跨期摘要，以避免不同公司的數字互相錯置。

## 部署到 Streamlit Community Cloud

1. 將本資料夾推送到 GitHub repository。
2. 登入 Streamlit Community Cloud，建立 App 並選擇該 repository。
3. Main file path 填入 `app.py`。
4. 在 App Settings → Secrets 貼上所需設定，例如 `GEMINI_API_KEY = "你的 Gemini API Key"`。
5. Deploy。

> 不要把 API Key 或密碼提交到 GitHub；請一律放在 Streamlit App Settings → Secrets。
