---
title: NBA Champions Analysis
emoji: 🏆
colorFrom: blue
colorTo: yellow
sdk: docker
app_port: 8501
pinned: false
---

# 🏆 NBA 冠軍球隊數據分析

比較 2019～2026 八屆 NBA 冠軍（暴龍、湖人、公鹿、勇士、金塊、塞爾提克、雷霆、尼克）近 20 季（2006-07 起）的表現，並以全聯盟 30 隊數據作為對照。

分析問題：
1. 奪冠的最佳因素是什麼？
2. 三分球時代是否造就了近年的冠軍？
3. 為什麼 2019～2026 連續 8 年冠軍都不同？

## 架構

```
NBA 官方數據（nba_api）
      │  load_to_supabase.py：依起訖日期抓取，寫入資料庫
      ▼
Supabase（PostgreSQL）：schema.sql、schema_league.sql 建表，views.sql 建彙總檢視表
      │  app.py：從資料庫讀取
      ▼
Streamlit 網頁：球季趨勢、球隊 × 球季交叉分析、冠軍球季比較、球員跨球季分析
```

## 檔案說明

| 檔案 | 用途 |
|---|---|
| `fetch_nba.py` | 向 NBA 官網抓取球員逐場數據，並存成本機快取 |
| `load_to_supabase.py` | 依起訖日期抓取八隊球員逐場與全聯盟球隊數據，寫入 Supabase |
| `schema.sql` | 資料庫結構：6 張表與 RLS 安全規則 |
| `schema_league.sql` | 全聯盟球隊每季數據表（含攻守效率、對手數據） |
| `load_extra.py` | 抓取 2016-17 起的投籃分布、戰術使用（Synergy）、5 人陣容、跑動距離，寫入 Supabase |
| `schema_extra.sql` | 上述四種進階數據的資料表 |
| `daily_update.py` / `daily_update.bat` | 每日自動更新：抓進行中球季的最新數據寫進 Supabase |
| `setup_schedule.ps1` | 建立 Windows 工作排程，每天 15:30 自動執行更新 |
| `views.sql` | 彙總檢視表（球隊球季、球員球季） |
| `app.py` | Streamlit 網頁，從 Supabase 讀資料呈現 |
| `load_recap.py` / `schema_recap.sql` | 每日戰報：全聯盟本季每場比分與球員數據（每天自動更新） |
| `schema_schedule.sql` | 未來 7 天賽程表（每日戰報的下一場預測用） |
| `predict.py` / `save_predictions.py` / `schema_predictions.sql` | 每天比賽前存下預測，隔天自動對答案（每日戰報的「預測準不準」） |

## 本機執行

1. `pip install -r requirements.txt`
2. 複製 `.env.example` 為 `.env`，填入 Supabase 金鑰
3. 寫入資料：`python load_to_supabase.py`
4. 開啟網頁：`streamlit run app.py`

資料來源：NBA 官方數據（nba_api）

## 新聞、傷病與數據查核（2026-11-29）

- `load_news.py`（每日更新會自動跑）：ESPN NBA 新聞 RSS、YouTube 頻道影片標題、NBA 官方傷病報告 → `news_items`、`injury_reports`
- 第一次使用：Supabase SQL Editor 執行 `schema_news.sql`；`pip install pypdf`
- `factcheck.py`：從新聞與影片標題挑出「某人 40 分」「七連敗」這類數字說法，用逐場數據核對；也回顧一週前的「爆發中」「近況變好」現在還成不成立
- 新聞只存標題、官方摘要和連結，網站上點連結看原文

### YouTube API 金鑰（免費）
1. 到 https://console.cloud.google.com/ 用 Google 帳號登入，建立一個專案
2. 「API 和服務」→「程式庫」→ 搜尋 **YouTube Data API v3** → 啟用
3. 「API 和服務」→「憑證」→「建立憑證」→「API 金鑰」，複製金鑰
4. 在電腦的 `.env` 加一行：`YOUTUBE_API_KEY=你的金鑰`（`.env` 不會上傳到 GitHub）
5. 想追蹤的頻道改 `load_news.py` 最上面的 `YT_CHANNELS`
