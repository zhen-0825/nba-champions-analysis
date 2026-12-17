-- =============================================================
-- 2026-12-07　大勝與大敗：每隊每季贏了幾場大勝、輸了幾場被打爆
--
-- 為什麼要這份 SQL：
--   奪冠列車第 13 節要拿本季各隊「被打爆（輸 15 分以上）」的比例，和歷屆冠軍奪冠那季比。
--   歷年比賽的 team_games 沒有每場得分，要從 player_game_stats（幾十萬筆球員逐場）
--   加總出兩隊的分數，網站自己算太慢，所以請資料庫先算好，存成一張「預先算好的彙總表」
--   team_margin_mv（一隊一季一種比賽一列，約 1,300 列，網站一下就讀完）。
--
-- 用法：Supabase → SQL Editor → ＋ New snippet → 整份貼上 → Run（第一次大約幾十秒）
-- 不會刪除或修改任何原本的資料表；不需要改 load_to_supabase.py。
-- 每天的自動重算：11/06 那份 SQL 已經把 refresh_season_stats() 改成「所有 _mv 都重算」，
-- 所以這張表會自動跟著更新，不用再改函式。
-- =============================================================

drop materialized view if exists team_margin_mv;
create materialized view team_margin_mv as
with game_tot as (            -- 一隊一場一列：這隊所有球員的得分加起來
  select s.game_id, s.team_id, sum(s.pts) as pts
  from player_game_stats s
  group by s.game_id, s.team_id
),
g as (                        -- 同一場的另一隊＝對手；margin＝自己得分 − 對手得分
  select a.team_id, gm.season, gm.season_type, a.pts - b.pts as margin
  from game_tot a
  join game_tot b on b.game_id = a.game_id and b.team_id <> a.team_id
  join games gm on gm.game_id = a.game_id
)
select g.team_id, t.abbreviation, g.season, g.season_type,
       count(*)                                         as games,
       count(*) filter (where margin > 0)               as w,
       count(*) filter (where margin >= 15)             as big_w,     -- 大勝：贏 15 分以上
       count(*) filter (where margin <= -15)            as big_l,     -- 被打爆：輸 15 分以上
       count(*) filter (where margin between -5 and -1) as close_l,   -- 險敗：輸 5 分以內
       coalesce(sum(-margin) filter (where margin < 0), 0) as loss_pts -- 輸球場一共輸了幾分
from g
join teams t on t.team_id = g.team_id
group by g.team_id, t.abbreviation, g.season, g.season_type;

grant select on team_margin_mv to anon, authenticated;

-- 執行完可以用這幾行確認：
-- select count(*) from team_margin_mv;               -- 大約 1,300 列（30 隊 × 20 季 × 例行賽／季後賽…）
-- select * from team_margin_mv
--   where abbreviation = 'GSW' and season = '2016-17' and season_type = 'Regular Season';
--   -- 1 列：games 82、w 67；big_l 應該只有個位數
