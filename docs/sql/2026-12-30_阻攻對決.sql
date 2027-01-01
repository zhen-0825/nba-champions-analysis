-- 在 Supabase SQL Editor 驗證：本季全聯盟阻攻比對手多／少的場數與勝率（和網頁第 34 節第一張長條圖比對）
with g as (
  select a.game_id, a.abbreviation, a.blk - b.blk as diff, (a.wl = 'W')::int as win
  from recap_team_games a
  join recap_team_games b on a.game_id = b.game_id and a.abbreviation <> b.abbreviation
  where a.season = (select max(season) from recap_team_games)
    and a.season_type = 'Regular Season' and a.wl is not null
    and a.blk is not null and b.blk is not null
)
select case when diff > 0 then '阻攻較多' when diff < 0 then '阻攻較少' else '一樣多' end as 對決,
       count(*) as 隊場次, sum(win) as 贏, round(avg(win)::numeric, 3) as 勝率
from g group by 1 order by 1;
