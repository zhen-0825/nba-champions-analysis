-- =============================================================
-- 2027-01-01　球隊起伏：每隊每季「每場淨勝分」的平均與起伏（標準差）
--
-- 為什麼要這份 SQL：
--   奪冠列車第 36 節「起伏」要拿本季各隊的「每場淨勝分起伏」，和歷屆冠軍奪冠那季比。
--   歷年比賽的 team_games 沒有每場得分，要從 player_game_stats 加總出兩隊的分數，
--   網站自己算太慢，所以請資料庫先算好，存成預先算好的彙總表 team_volatility_mv
--   （一隊一季一種比賽一列，約 1,300 列）。
--   如果不執行這份 SQL：第 36 節還是看得到「本季各隊的起伏」，只是沒有「歷屆冠軍」的對照，畫面會提示。
--
-- 用法：Supabase → SQL Editor → ＋ New snippet → 整份貼上 → Run（第一次大約幾十秒）
-- 不會刪除或修改任何原本的資料表；不需要改 load_to_supabase.py。
-- 每天的自動重算：11/06 那份 SQL 已經把 refresh_season_stats() 改成「所有 _mv 都重算」，
-- 所以這張表會自動跟著更新（若發現沒有更新，先問我，不要自己改函式）。
-- =============================================================

drop materialized view if exists team_volatility_mv;
create materialized view team_volatility_mv as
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
       count(*)                      as games,
       count(*) filter (where margin > 0) as w,
       avg(margin)::numeric(6,2)     as avg_margin,   -- 每場平均淨勝分
       stddev_samp(margin)::numeric(6,2) as sd_margin -- 每場淨勝分的起伏（標準差）：越小＝每場結果越接近
from g
join teams t on t.team_id = g.team_id
group by g.team_id, t.abbreviation, g.season, g.season_type;

grant select on team_volatility_mv to anon, authenticated;

-- 執行完可以用這幾行確認：
-- select count(*) from team_volatility_mv;          -- 大約 1,300 列
-- select * from team_volatility_mv
--   where abbreviation = 'GSW' and season = '2016-17' and season_type = 'Regular Season';
--   -- 1 列：games 82、w 67；avg_margin 約 +11；sd_margin 約 12～14
