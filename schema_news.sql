-- =============================================================
-- 新聞與傷病（2026-11-29）：給每日戰報、球員專題、球隊專題的「新聞怎麼說」「傷病名單」
-- 用法：在 Supabase SQL Editor 開新的 snippet，整份貼上 → Run（可以重複執行）
-- 資料由電腦上的 load_news.py 每天寫入（用 secret 金鑰）；網站只能讀
-- =============================================================

-- 1. 新聞（目前來源：ESPN NBA RSS）。只存標題、官方提供的摘要和連結，不存全文
create table if not exists news_items (
  id            text primary key,        -- 連結的雜湊值（同一則新聞不會重複）
  source        text,                    -- 來源，例如 ESPN
  published_at  timestamptz,             -- 發布時間
  title         text,
  summary       text,                    -- RSS 裡官方提供的一兩句摘要
  link          text,
  teams         text,                    -- 提到的球隊縮寫，逗號分隔，例如 LAL,MIA
  players       text,                    -- 提到的球員全名，｜分隔
  saved_at      timestamptz default now()
);
create index if not exists idx_news_time on news_items(published_at desc);

-- 2. 傷病名單（來源：NBA 官方傷病報告 PDF）：每天存最新一份，同一天同一人只留最新狀態
create table if not exists injury_reports (
  game_date     date   not null,         -- 比賽日（美國時間）
  team_abbr     text   not null,
  player_name   text   not null,         -- 名在前、姓在後，例如 Jalen Smith
  matchup       text,                    -- 例如 CHA@CHI
  status        text,                    -- Out / Doubtful / Questionable / Probable / Available
  reason        text,                    -- 官方寫的原因，例如 Injury/Illness - Right Calf; Strain
  report_time   text,                    -- 哪一份報告，例如 2026-11-29 05:00PM ET
  primary key (game_date, team_abbr, player_name)
);
create index if not exists idx_injury_date on injury_reports(game_date);

-- 安全設定：所有人只能讀
alter table news_items     enable row level security;
alter table injury_reports enable row level security;
drop policy if exists "public read" on news_items;
drop policy if exists "public read" on injury_reports;
create policy "public read" on news_items     for select to anon, authenticated using (true);
create policy "public read" on injury_reports for select to anon, authenticated using (true);
