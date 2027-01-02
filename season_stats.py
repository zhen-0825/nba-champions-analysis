"""
本季數據的計算（奪冠列車、焦點人物、首頁本季故事共用）

只用 pandas，不用 Streamlit；網站 app.py 讀完資料庫後把表格丟進來，這裡負責算。
所有數字都來自資料庫裡每天更新的 recap_team_games、recap_player_games、pbp_events，
歷屆冠軍的標準來自 league_team_seasons 和 champions。
"""

import numpy as np
import pandas as pd

# 雷達圖的六個角：（名稱, 欄位, 數字越大越好?）
TEAM_AXES = [
    ("進攻", "off_rating", True),     # 每 100 回合得幾分
    ("防守", "def_rating", False),    # 每 100 回合讓對手得幾分（越低越好）
    ("三分", "fg3_pct", True),        # 三分命中率
    ("籃板", "reb_pct", True),        # 進攻籃板率與防守籃板率的平均
    ("助攻", "ast_ratio", True),      # 投進的球裡，有幾成是助攻來的
    ("失誤", "tov_pct", False),       # 每回合失誤比例（越低越好）
]
PLAYER_AXES = [
    ("進攻", "pts", True),            # 場均得分
    ("防守", "stocks", True),         # 場均抄截＋阻攻
    ("三分", "fg3m", True),           # 場均三分命中
    ("籃板", "reb", True),
    ("助攻", "ast", True),
    ("失誤", "tov", False),           # 場均失誤（越少越好）
]
NUM = ["pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "reb", "ast", "stl", "blk",
       "tov", "pf", "plus_minus", "min"]


def _num(df, cols):
    d = df.copy()
    for c in cols:
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
    return d


def percentile(s, higher_better=True):
    """聯盟百分等級 0～100：100＝這一項全聯盟最好，0＝最差（同分給一樣的分數）"""
    s = pd.to_numeric(s, errors="coerce")
    n = s.notna().sum()
    if n <= 1:
        return pd.Series(50.0, index=s.index)
    r = s.rank(ascending=higher_better, method="average")
    return (r - 1) / (n - 1) * 100


def rank_of(s, higher_better=True):
    """聯盟第幾名（1＝最好）"""
    return pd.to_numeric(s, errors="coerce").rank(ascending=not higher_better, method="min")


# ---------------------------------------------------------------------
# 球隊
# ---------------------------------------------------------------------
def team_table(tg):
    """本季每隊一列：戰績、攻守效率、六角數據與聯盟排名。tg＝recap_team_games（一場 × 一隊一列）"""
    if tg is None or tg.empty:
        return pd.DataFrame()
    d = _num(tg, NUM + ["opp_pts"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    keep = ["game_id", "team_id", "fga", "fta", "oreb", "dreb", "tov"]
    opp = d[keep].rename(columns={c: f"o_{c}" for c in keep if c != "game_id"})
    m = d.merge(opp, on="game_id")
    m = m[m["team_id"] != m["o_team_id"]]
    m["win"] = (m["wl"] == "W").astype(int)
    cols = ["win", "pts", "opp_pts", "fgm", "fga", "fg3m", "fg3a", "fta", "oreb", "dreb", "ast", "tov",
            "o_fga", "o_fta", "o_oreb", "o_dreb", "o_tov"]
    t = m.groupby("abbreviation", as_index=False).agg(g=("game_id", "nunique"), **{c: (c, "sum") for c in cols})
    t["l"] = t["g"] - t["win"]
    poss = t["fga"] - t["oreb"] + t["tov"] + 0.44 * t["fta"]          # 回合數（常用估算公式）
    o_poss = t["o_fga"] - t["o_oreb"] + t["o_tov"] + 0.44 * t["o_fta"]
    t["off_rating"] = t["pts"] / poss * 100
    t["def_rating"] = t["opp_pts"] / o_poss * 100
    t["net_rating"] = t["off_rating"] - t["def_rating"]
    t["fg3_pct"] = t["fg3m"] / t["fg3a"].where(t["fg3a"] > 0)
    t["reb_pct"] = (t["oreb"] / (t["oreb"] + t["o_dreb"]) + t["dreb"] / (t["dreb"] + t["o_oreb"])) / 2
    t["ast_ratio"] = t["ast"] / t["fgm"].where(t["fgm"] > 0)
    t["tov_pct"] = t["tov"] / poss
    t["win_pct"] = t["win"] / t["g"]
    for name, col, hb in TEAM_AXES + [("淨效率", "net_rating", True)]:
        t[f"p_{col}"] = percentile(t[col], hb)
        t[f"rk_{col}"] = rank_of(t[col], hb)
    # 最近 10 場的淨勝分 vs 整季
    m = m.sort_values("game_date")
    m["margin"] = m["pts"] - m["opp_pts"]
    last = m.groupby("abbreviation").tail(10).groupby("abbreviation")["margin"].mean()
    t["margin"] = (t["pts"] - t["opp_pts"]) / t["g"]
    t["margin_l10"] = t["abbreviation"].map(last)
    t["trend"] = t["margin_l10"] - t["margin"]
    return t


def league_profiles(league):
    """全聯盟每隊每季（例行賽）的六角數據，加上同季百分等級 p_ 與名次 rk_（球隊故事、冠軍標準共用）"""
    if league is None or league.empty:
        return pd.DataFrame()
    lg = league[league["season_type"] == "Regular Season"].copy()
    for c in ["off_rating", "def_rating", "net_rating", "fg3m", "fg3a", "oreb_pct", "dreb_pct", "ast", "fgm",
              "tm_tov_pct", "w", "l", "gp"]:
        if c in lg:
            lg[c] = pd.to_numeric(lg[c], errors="coerce")
    lg["fg3_pct"] = lg["fg3m"] / lg["fg3a"].where(lg["fg3a"] > 0)
    lg["reb_pct"] = (lg["oreb_pct"] + lg["dreb_pct"]) / 2
    lg["ast_ratio"] = lg["ast"] / lg["fgm"].where(lg["fgm"] > 0)
    lg["tov_pct"] = lg["tm_tov_pct"]
    for _, col, hb in TEAM_AXES + [("淨效率", "net_rating", True)]:
        lg[f"p_{col}"] = lg.groupby("season")[col].transform(lambda s, hb=hb: percentile(s, hb))
        lg[f"rk_{col}"] = lg.groupby("season")[col].rank(ascending=not hb, method="min")
    return lg


def champion_profiles(league, champs):
    """歷屆冠軍在例行賽的六角百分等級（每季和當季 30 隊比）。回傳 (每位冠軍一列, 冠軍平均)"""
    if league is None or league.empty or champs is None or champs.empty:
        return pd.DataFrame(), pd.Series(dtype=float)
    lg = league_profiles(league)
    ch = lg.merge(champs[["season", "team_id"]], on=["season", "team_id"])
    pcols = [f"p_{c}" for _, c, _ in TEAM_AXES]
    return ch, ch[pcols].mean()


def team_history(league, abbr, champs, players=None, before=None):
    """一支球隊每一季一列（例行賽戰績、淨效率與名次、季後賽贏了幾輪、是否奪冠、隊上得分王）。
    季後賽每贏一輪剛好贏 4 場，所以「贏幾輪」＝季後賽勝場 ÷ 4 取整數；before＝只取這一季之前（不含本季）"""
    lgp = league_profiles(league)
    if lgp.empty or "abbreviation" not in lgp:
        return pd.DataFrame()
    h = lgp[lgp["abbreviation"] == abbr].copy()
    if before:
        h = h[h["season"] < before]
    if h.empty:
        return h
    po = league[(league["season_type"] == "Playoffs") & (league["abbreviation"] == abbr)][["season", "gp", "w"]].copy()
    po["gp"], po["w"] = pd.to_numeric(po["gp"], errors="coerce"), pd.to_numeric(po["w"], errors="coerce")
    po = po.rename(columns={"gp": "po_gp", "w": "po_w"})
    h = h.merge(po, on="season", how="left")
    h["po_gp"], h["po_w"] = h["po_gp"].fillna(0), h["po_w"].fillna(0)
    h["made_po"] = h["po_gp"] > 0
    h["rounds"] = (h["po_w"] // 4).clip(upper=4).astype(int)
    ch = set(champs["season"][champs["abbreviation"] == abbr]) if champs is not None and "abbreviation" in champs else set()
    h["champion"] = h["season"].isin(ch)
    h.loc[h["champion"], "rounds"] = 4
    h["win_pct"] = h["w"] / (h["w"] + h["l"])
    if players is not None and not players.empty:
        pl = players[(players["abbreviation"] == abbr) & (players["season_type"] == "Regular Season")].copy()
        pl["gp"], pl["pts"] = pd.to_numeric(pl["gp"], errors="coerce"), pd.to_numeric(pl["pts"], errors="coerce")
        pl = pl[pl["gp"] >= 20]
        pl["ppg"] = pl["pts"] / pl["gp"]
        top = pl.sort_values("ppg").groupby("season").tail(1).set_index("season")
        h["top_name"] = h["season"].map(top["player_name"])
        h["top_ppg"] = h["season"].map(top["ppg"])
    return h.sort_values("season").reset_index(drop=True)


def champion_index(t, champ_avg):
    """冠軍指數 0～100：六項裡，每一項只要不輸給「歷屆冠軍平均」就不扣分；輸多少扣多少，六項平均"""
    if t.empty or champ_avg.empty:
        return pd.Series(np.nan, index=t.index)
    short = pd.DataFrame({c: (champ_avg[f"p_{c}"] - t[f"p_{c}"]).clip(lower=0) for _, c, _ in TEAM_AXES})
    return (100 - short.mean(axis=1)).round(0)


def most_like(row, champs_p):
    """六角輪廓最接近哪一位冠軍（歐氏距離最小）。回傳 (球季, 球隊縮寫, 距離)"""
    if champs_p.empty:
        return None
    pcols = [f"p_{c}" for _, c, _ in TEAM_AXES]
    v = row[pcols].astype(float).values
    dist = np.sqrt(((champs_p[pcols].astype(float).values - v) ** 2).sum(axis=1))
    i = int(np.nanargmin(dist))
    r = champs_p.iloc[i]
    return r["season"], r.get("abbreviation", ""), float(dist[i])


# ---------------------------------------------------------------------
# 球員
# ---------------------------------------------------------------------
def player_table(pg, tg, min_games=None):
    """本季每位球員一列：傳統數據（場均）、進階數據、六角百分等級。pg＝recap_player_games"""
    if pg is None or pg.empty:
        return pd.DataFrame()
    d = _num(pg, NUM)
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[d["min"] > 0]
    d = d.sort_values("game_date")
    g = d.groupby("player_id")
    p = g[NUM].sum()
    p["gp"] = g["game_id"].nunique()
    p["player_name"] = g["player_name"].last()
    p["abbreviation"] = g["abbreviation"].last()
    p["last_game"] = g["game_date"].max()
    # 使用率要用「他上場那幾場」的全隊數字
    if tg is not None and not tg.empty:
        tt = _num(tg, ["fga", "fta", "tov", "min"])[["game_id", "team_id", "fga", "fta", "tov", "min"]]
        tt = tt.rename(columns={"fga": "t_fga", "fta": "t_fta", "tov": "t_tov", "min": "t_min"})
        dd = d.merge(tt, on=["game_id", "team_id"], how="left")
        tsum = dd.groupby("player_id")[["t_fga", "t_fta", "t_tov", "t_min"]].sum()
        p = p.join(tsum)
    p = p.reset_index()
    gp = p["gp"]
    for c in NUM:
        p[f"{c}_g"] = p[c] / gp
    p["mpg"] = p["min"] / gp
    p["stocks"] = (p["stl"] + p["blk"]) / gp
    for c in ["pts", "reb", "ast", "tov", "fg3m"]:
        p[c + "_avg"] = p[f"{c}_g"]
    tsa = 2 * (p["fga"] + 0.44 * p["fta"])
    p["ts"] = p["pts"] / tsa.where(tsa > 0)
    p["efg"] = (p["fgm"] + 0.5 * p["fg3m"]) / p["fga"].where(p["fga"] > 0)
    p["fg_pct"] = p["fgm"] / p["fga"].where(p["fga"] > 0)
    p["fg3_pct"] = p["fg3m"] / p["fg3a"].where(p["fg3a"] > 0)
    p["ft_pct"] = p["ftm"] / p["fta"].where(p["fta"] > 0)
    p["tpar"] = p["fg3a"] / p["fga"].where(p["fga"] > 0)
    p["ftr"] = p["fta"] / p["fga"].where(p["fga"] > 0)
    p["ast_to"] = p["ast"] / p["tov"].where(p["tov"] > 0)
    for c in ["pts", "reb", "ast", "stl", "blk", "fg3m", "tov"]:
        p[f"{c}_36"] = p[c] / p["min"].where(p["min"] > 0) * 36
    if "t_fga" in p:
        den = p["min"] * (p["t_fga"] + 0.44 * p["t_fta"] + p["t_tov"])
        p["usg"] = (p["fga"] + 0.44 * p["fta"] + p["tov"]) * (p["t_min"] / 5) / den.where(den > 0)
    # 最近 5 場
    l5 = d.groupby("player_id").tail(5).groupby("player_id")[["pts", "reb", "ast", "min"]].mean()
    p = p.merge(l5.add_suffix("_l5"), left_on="player_id", right_index=True, how="left")
    # 夠格的球員才排名：出賽至少本季球隊場數的 40%（最少 5 場）、場均 15 分鐘以上
    team_g = d.groupby("abbreviation")["game_id"].nunique().max() if len(d) else 0
    need = min_games or max(5, int(round(team_g * 0.4)))
    p["qualified"] = (p["gp"] >= need) & (p["mpg"] >= 15)
    q = p["qualified"]
    for name, col, hb in PLAYER_AXES:
        src = p[col] if col == "stocks" else p[f"{col}_g"]
        p[f"p_{col}"] = np.nan
        p.loc[q, f"p_{col}"] = percentile(src[q], hb)
        p.loc[q, f"rk_{col}"] = rank_of(src[q], hb)
    return p


def player_games(pg, player_id):
    """某位球員本季每一場（畫最近走勢用）"""
    d = _num(pg[pg["player_id"] == player_id], NUM)
    return d[d["min"] > 0].sort_values("game_date")


def with_without(pg, tg, p, min_off=5):
    """有他 vs 沒他的球隊勝率：從他第一次上場之後算，他沒上場的球隊比賽＝缺陣
    min_off：至少缺陣幾場才列入（1127-2：由 3 場改成 5 場，3 場的勝率太靠運氣）"""
    if p.empty or tg is None or tg.empty:
        return pd.DataFrame()
    tgr = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    tgr = tgr[["game_id", "game_date", "abbreviation", "wl"]]
    played = pg[pd.to_numeric(pg["min"], errors="coerce") > 0][["game_id", "player_id"]]
    rows = []
    for r in p[p["qualified"] & (p["mpg"] >= 25)].itertuples():
        team = tgr[tgr["abbreviation"] == r.abbreviation]
        mine = set(played[played["player_id"] == r.player_id]["game_id"])
        first = team[team["game_id"].isin(mine)]["game_date"].min()
        team = team[team["game_date"] >= first]
        on = team[team["game_id"].isin(mine)]
        off = team[~team["game_id"].isin(mine)]
        if len(on) >= 5 and len(off) >= min_off:
            w_on, w_off = (on["wl"] == "W").mean(), (off["wl"] == "W").mean()
            rows.append({"player_id": r.player_id, "player_name": r.player_name, "abbreviation": r.abbreviation,
                         "g_on": len(on), "g_off": len(off), "w_on": w_on, "w_off": w_off, "drop": w_on - w_off})
    return pd.DataFrame(rows).sort_values("drop", ascending=False) if rows else pd.DataFrame()


def clutch_table(ev):
    """本季關鍵時刻（第四節或延長賽最後 5 分鐘、分差 5 分以內）每位球員的得分"""
    if ev is None or ev.empty:
        return pd.DataFrame()
    e = ev.copy()
    e["points"] = pd.to_numeric(e["points"], errors="coerce").fillna(0)
    out = e.groupby(["player_id", "player_name", "team_abbr"], as_index=False).agg(
        pts=("points", "sum"), games=("game_id", "nunique"))
    return out.sort_values("pts", ascending=False)


def hot_players(p, n=5):
    """爆發中：最近 5 場比本季平均多得幾分（夠格、最近 10 天有上場）"""
    if p.empty:
        return pd.DataFrame()
    q = p[p["qualified"]].copy()
    if q.empty:
        return q
    recent = q["last_game"] >= q["last_game"].max() - pd.Timedelta(days=10)
    q = q[recent]
    q["hot"] = q["pts_l5"] - q["pts_avg"]
    return q.sort_values("hot", ascending=False).head(n)


# ---------------------------------------------------------------------
# 本季故事（2026-11-24 起，每天一則；每一則都對照一頁冠軍故事）
# ---------------------------------------------------------------------
def bounce_table(tg):
    """輸球之後（11/24）：每隊輸球後下一場的勝率、比整季高多少（反彈）、最長連敗、目前連勝／連敗。
    對照冠軍故事「輸球之後」。只看例行賽。"""
    if tg is None or tg.empty:
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).sort_values(["abbreviation", "game_date", "game_id"])
    rows = []
    for abbr, x in d.groupby("abbreviation"):
        win = (x["wl"] == "W").astype(int).tolist()
        after = [w for prev, w in zip(win[:-1], win[1:]) if prev == 0]   # 上一場輸 → 這一場
        best = cur = 0
        for w in win:
            cur = 0 if w else cur + 1
            best = max(best, cur)
        run = 1
        while run < len(win) and win[-1 - run] == win[-1]:
            run += 1
        rows.append({"abbreviation": abbr, "g": len(win), "win_pct": float(np.mean(win)) if win else np.nan,
                     "n_after": len(after), "after_loss": float(np.mean(after)) if after else np.nan,
                     "max_losing": best, "streak": f"{run} 連{'勝' if win and win[-1] else '敗'}" if win else ""})
    out = pd.DataFrame(rows)
    out["bounce"] = (out["after_loss"] - out["win_pct"]) * 100      # 百分點
    return out


def schedule_load(sched, tg, days=7):
    """賽程來了（11/25）：未來 days 天每隊幾場、幾組背靠背、幾場客場。
    sched＝recap_schedule（一場一列）；tg 用來找每隊最後一場已打完的日期。對照冠軍故事「賽程與休息」。
    回傳 (每隊一列, 每隊每場一列)"""
    if sched is None or sched.empty or tg is None or tg.empty:
        return pd.DataFrame(), pd.DataFrame()
    s = sched.copy()
    s["game_date"] = pd.to_datetime(s["game_date"])
    start = pd.to_datetime(tg["game_date"]).max()
    end = start + pd.Timedelta(days=days)
    s = s[(s["game_date"] > start) & (s["game_date"] <= end)].drop_duplicates("game_id")
    if s.empty:
        return pd.DataFrame(), pd.DataFrame()
    home = pd.DataFrame({"abbreviation": s["home_abbr"], "game_date": s["game_date"], "is_home": True, "opp": s["away_abbr"]})
    away = pd.DataFrame({"abbreviation": s["away_abbr"], "game_date": s["game_date"], "is_home": False, "opp": s["home_abbr"]})
    g = pd.concat([home, away]).dropna(subset=["abbreviation"]).sort_values(["abbreviation", "game_date"])
    last = pd.to_datetime(tg["game_date"]).groupby(tg["abbreviation"]).max()
    g["prev"] = g.groupby("abbreviation")["game_date"].shift(1)
    g["prev"] = g["prev"].fillna(g["abbreviation"].map(last))
    g["b2b"] = (g["game_date"] - g["prev"]).dt.days == 1
    out = g.groupby("abbreviation").agg(games=("game_date", "size"), b2b=("b2b", "sum"),
                                        away=("is_home", lambda x: int((~x.astype(bool)).sum()))).reset_index()
    out = out.sort_values(["b2b", "games", "away"], ascending=False).reset_index(drop=True)
    return out, g.reset_index(drop=True)


def b2b_record(tg):
    """本季到目前：背靠背第二場 vs 有休息（休息 1 天以上）的勝率。回傳 (背靠背勝率, 場數, 有休息勝率, 場數)"""
    if tg is None or tg.empty:
        return None
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).sort_values(["abbreviation", "game_date"]).copy()
    d["rest"] = (d["game_date"] - d.groupby("abbreviation")["game_date"].shift(1)).dt.days - 1
    b, r = d[d["rest"] == 0], d[d["rest"] >= 1]
    if len(b) == 0 or len(r) == 0:
        return None
    return (b["wl"] == "W").mean(), len(b), (r["wl"] == "W").mean(), len(r)


def beat_the_odds(preds, tg, close=5):
    """比預期多贏（本季故事 11/28）：預測 vs 實際。對照冠軍故事「冠軍密碼」（冠軍最一致的是淨效率＝實力）。
    preds＝recap_predictions（一場一列：home_abbr、away_abbr、p_home＝主隊勝率）；tg＝recap_team_games。
    預期勝場＝這一隊每一場賽前的預測勝率加起來（例如 0.6＋0.3＋0.8＝1.7 場）；多贏＝實際勝場 − 預期勝場。
    回傳 (每隊一列, 依把握度分組的猜對率)；資料不夠時回傳兩張空表格"""
    if preds is None or preds.empty or tg is None or tg.empty:
        return pd.DataFrame(), pd.DataFrame()
    p = preds.dropna(subset=["home_abbr", "away_abbr"]).copy()
    p["p_home"] = pd.to_numeric(p["p_home"], errors="coerce")
    p = p.dropna(subset=["p_home"]).drop_duplicates("game_id")
    # 一場拆成兩列：主隊拿 p_home，客隊拿 1 − p_home
    two = pd.concat([
        pd.DataFrame({"game_id": p["game_id"], "abbreviation": p["home_abbr"], "p_win": p["p_home"]}),
        pd.DataFrame({"game_id": p["game_id"], "abbreviation": p["away_abbr"], "p_win": 1 - p["p_home"]}),
    ])
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = _num(d.dropna(subset=["wl"]), ["plus_minus"])[["game_id", "abbreviation", "wl", "plus_minus"]]
    m = two.merge(d, on=["game_id", "abbreviation"], how="inner")      # 只留已經打完的比賽
    if m.empty:
        return pd.DataFrame(), pd.DataFrame()
    m["win"] = (m["wl"] == "W").astype(int)
    m["close"] = m["plus_minus"].abs() <= close                         # 5 分以內＝險勝或惜敗
    m["close_win"] = m["close"] & (m["win"] == 1)
    out = m.groupby("abbreviation").agg(
        g=("win", "size"), act_w=("win", "sum"), exp_w=("p_win", "sum"),
        close_w=("close_win", "sum"), close_g=("close", "sum")).reset_index()
    out["diff"] = out["act_w"] - out["exp_w"]
    out["close_l"] = out["close_g"] - out["close_w"]
    # 模型準不準：每場只看主隊那一列（避免同一場算兩次），看好的一方有沒有贏
    h = m.merge(p[["game_id", "home_abbr"]], left_on=["game_id", "abbreviation"], right_on=["game_id", "home_abbr"])
    h["conf"] = h["p_win"].where(h["p_win"] >= 0.5, 1 - h["p_win"])     # 把握度：看好的一方的勝率
    h["right"] = (h["p_win"] >= 0.5) == (h["win"] == 1)
    h["band"] = pd.cut(h["conf"], [0.5, 0.6, 0.7, 1.0], labels=["五五波（50～60%）", "有點看好（60～70%）", "很看好（70% 以上）"],
                       include_lowest=True)
    cal = h.groupby("band", observed=False).agg(n=("right", "size"), acc=("right", "mean"), conf=("conf", "mean")).reset_index()
    return out.sort_values("diff", ascending=False).reset_index(drop=True), cal


def steady_scorers(pg, p, min_pts=18, min_gp=8):
    """穩定得分手（11/26）：夠格、場均 min_pts 分以上的主力，每場得分的起伏（標準差 ÷ 場均）與低迷場
    （不到自己場均六成）。對照冠軍故事「得分穩定度」。只看例行賽。"""
    if pg is None or pg.empty or p is None or p.empty:
        return pd.DataFrame()
    q = p[p["qualified"] & (p["pts_g"] >= min_pts) & (p["gp"] >= min_gp)]
    if q.empty:
        return pd.DataFrame()
    d = _num(pg, ["pts", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[(d["min"] > 0) & d["player_id"].isin(q["player_id"])]
    g = d.groupby("player_id")["pts"]
    out = pd.DataFrame({"sd": g.std(ddof=0), "ppg": g.mean(), "gp": g.size(), "lo": g.min(), "hi": g.max()})
    low = d.merge(out["ppg"], left_on="player_id", right_index=True)
    out["low_games"] = (low["pts"] < 0.6 * low["ppg"]).groupby(low["player_id"]).sum()
    out = out.join(q.set_index("player_id")[["player_name", "abbreviation"]]).reset_index()
    out["cv"] = out["sd"] / out["ppg"]
    out["rk_cv"] = out["cv"].rank(method="min")
    return out.sort_values("cv").reset_index(drop=True)


def champ_top_scorer_cv(spread, champs, min_gp=40):
    """歷屆冠軍頭號得分手（例行賽場均最高、出賽 40 場以上）的得分起伏中位數。spread＝player_scoring_spread_mv"""
    if spread is None or spread.empty or champs is None or champs.empty:
        return None
    s = _num(spread, ["gp", "ppg", "sd_pts"])
    s = s[(s["season_type"] == "Regular Season") & (s["gp"] >= min_gp) & (s["ppg"] > 0)]
    s = s.merge(champs[["season", "team_id"]], on=["season", "team_id"])
    if s.empty:
        return None
    top = s.sort_values("ppg", ascending=False).drop_duplicates(["season", "team_id"])
    return {"champ": float((top["sd_pts"] / top["ppg"]).median()), "n": len(top)}


def second_stars(pg, p, t=None):
    """第二主角（11/27）：每隊本季場均得分第 2 名（夠格球員），他的得分佔全隊幾 %、是頭號得分手的幾成。
    對照冠軍故事「二號與三號得分手」。只看例行賽、夠格球員（出賽至少本季場數 4 成、場均 15 分鐘以上）。
    t＝team_table 的結果（有的話接上冠軍指數 champ_idx，依列車順序排）。"""
    if pg is None or pg.empty or p is None or p.empty:
        return pd.DataFrame()
    d = _num(pg, ["pts", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    team_pts = d.groupby("abbreviation")["pts"].sum()                   # 全隊本季總得分
    q = p[p["qualified"]].copy()
    # 季中被交易的球員：player_table 只記最後一隊；他在這隊的得分要用「替這隊打的比賽」算
    own = d[d["min"] > 0].groupby(["player_id", "abbreviation"])["pts"].sum().rename("pts_team")
    q = q.merge(own, left_on=["player_id", "abbreviation"], right_index=True, how="left")
    q["rk_team"] = q.groupby("abbreviation")["pts_g"].rank(ascending=False, method="first")
    one = q[q["rk_team"] == 1].set_index("abbreviation")
    two = q[q["rk_team"] == 2].set_index("abbreviation")
    if two.empty:
        return pd.DataFrame()
    out = pd.DataFrame({
        "abbreviation": two.index,
        "player_name": two["player_name"].values, "player_id": two["player_id"].values,
        "ppg": two["pts_g"].values, "gp": two["gp"].values,
        "share": (two["pts_team"] / two.index.map(team_pts)).values,      # 得分佔全隊比例
        "star_name": two.index.map(one["player_name"]), "star_ppg": two.index.map(one["pts_g"]),
    })
    out["star_share"] = out["abbreviation"].map(one["pts_team"]) / out["abbreviation"].map(team_pts)
    out["ratio"] = out["ppg"] / out["star_ppg"]                            # 是頭號得分手的幾成
    out["rk_share"] = out["share"].rank(ascending=False, method="min")     # 30 位二號得分手裡第幾
    if t is not None and not t.empty and "champ_idx" in t:
        out = out.merge(t[["abbreviation", "champ_idx", "win", "l"]], on="abbreviation", how="left")
        out = out.sort_values("champ_idx", ascending=False)
    return out.reset_index(drop=True)


def champ_second_share(sup, champs):
    """歷屆冠軍的二號得分手：例行賽得分佔全隊比例、場均、是頭號的幾成（中位數）。
    sup＝support_round_mv（一隊一季一輪一位得分手一列；例行賽數字每一輪都一樣，所以先去重）"""
    if sup is None or sup.empty or champs is None or champs.empty:
        return None
    s = _num(sup, ["scorer_rk", "reg_g", "reg_pts", "team_reg_pts"])
    s = s.merge(champs[["season", "team_id"]], on=["season", "team_id"])
    s = s.drop_duplicates(["season", "team_id", "scorer_rk"])
    s["ppg"] = s["reg_pts"] / s["reg_g"].where(s["reg_g"] > 0)
    s["share"] = s["reg_pts"] / s["team_reg_pts"].where(s["team_reg_pts"] > 0)
    one = s[s["scorer_rk"] == 1].set_index(["season", "team_id"])
    two = s[s["scorer_rk"] == 2].set_index(["season", "team_id"])
    two = two.join(one[["ppg"]].rename(columns={"ppg": "star_ppg"}), how="inner")
    if two.empty:
        return None
    ratio = two["ppg"] / two["star_ppg"]
    return {"share": float(two["share"].median()), "ppg": float(two["ppg"].median()),
            "ratio": float(ratio.median()), "n": len(two),
            "share_lo": float(two["share"].min()), "share_hi": float(two["share"].max())}


def team_scorers(pg, tg, abbr):
    """球隊關鍵人物（11/27 使用者要求）：一支球隊本季每位球員一列——得分佔全隊幾 %、當過幾場全隊得分王、
    其中幾場球隊贏球。看這隊是「很多人都能跳出來」還是「一人球隊」。只看例行賽。
    回傳 (每位球員一列, 球隊摘要 dict)"""
    if pg is None or pg.empty or tg is None or tg.empty:
        return pd.DataFrame(), {}
    d = _num(pg, ["pts", "min"])
    d = d[(d["abbreviation"] == abbr) & (d["min"] > 0)]
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    if d.empty:
        return pd.DataFrame(), {}
    wl = tg[tg["abbreviation"] == abbr].drop_duplicates("game_id").set_index("game_id")["wl"]
    d = d.assign(win=d["game_id"].map(wl).eq("W"))
    # 全隊得分王：那一場得分最多的人（同分就都算）
    d["lead"] = d["pts"] == d.groupby("game_id")["pts"].transform("max")
    g = d.groupby("player_id")
    out = pd.DataFrame({"player_name": g["player_name"].last(), "gp": g["game_id"].nunique(),
                        "pts": g["pts"].sum(), "ppg": g["pts"].mean(),
                        "lead_g": g["lead"].sum(), "lead_w": d[d["lead"] & d["win"]].groupby("player_id").size()})
    out["lead_w"] = out["lead_w"].fillna(0)
    out["share"] = out["pts"] / out["pts"].sum()
    out = out.sort_values("pts", ascending=False).reset_index()
    n_games = d["game_id"].nunique()
    top = out.iloc[0]
    summary = {
        "games": n_games, "wins": int(wl.eq("W").sum()),
        "top_name": top["player_name"], "top_share": float(top["share"]),
        "eff_n": float(1 / (out["share"] ** 2).sum()),                        # 有效得分人數：等於幾個人平分
        "n_leaders": int((out["lead_g"] >= 1).sum()),                          # 當過全隊得分王的人數
        "n_leaders2": int((out["lead_g"] >= 2).sum()),
        "not_top_lead": float(1 - top["lead_g"] / n_games) if n_games else np.nan,   # 頭號以外的人當得分王的比例
    }
    return out, summary


def league_scorer_spread(pg):
    """全聯盟 30 隊的頭號得分佔比、有效得分人數（給「聯盟第幾」用）。只看例行賽"""
    if pg is None or pg.empty:
        return pd.DataFrame()
    d = _num(pg, ["pts", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[d["min"] > 0]
    pp = d.groupby(["abbreviation", "player_id"])["pts"].sum()
    sh = pp / pp.groupby(level=0).transform("sum")
    out = pd.DataFrame({"top_share": sh.groupby(level=0).max(), "eff_n": 1 / (sh ** 2).groupby(level=0).sum()})
    out["rk_top"] = out["top_share"].rank(ascending=False, method="min")     # 1＝最依賴頭號
    out["rk_eff"] = out["eff_n"].rank(ascending=False, method="min")         # 1＝得分最分散
    return out.reset_index()


def champ_scorer_spread(player_seasons, champs):
    """歷屆冠軍（例行賽）的頭號得分佔比、有效得分人數，和冠軍故事「陣容深度」同一個定義。
    player_seasons＝player_season_stats（一位球員一隊一季一種比賽一列）"""
    if player_seasons is None or player_seasons.empty or champs is None or champs.empty:
        return pd.DataFrame()
    p = _num(player_seasons, ["pts"])
    p = p[p["season_type"] == "Regular Season"].merge(champs[["season", "team_id"]], on=["season", "team_id"])
    if p.empty:
        return pd.DataFrame()
    tot = p.groupby(["season", "team_id"])["pts"].transform("sum")
    p = p.assign(share=p["pts"] / tot.where(tot > 0))
    g = p.sort_values("share", ascending=False).groupby(["season", "team_id"])
    out = g.agg(abbreviation=("abbreviation", "first"), top_name=("player_name", "first"),
                top_share=("share", "max"), eff_n=("share", lambda s: 1 / (s ** 2).sum())).reset_index()
    return out.sort_values("top_share", ascending=False).reset_index(drop=True)


def b2b_split(tg):
    """背靠背：只有自己累 vs 兩隊都累（11/29）。每一場依「自己、對手」有沒有背靠背分四種情況。
    背靠背＝和自己前一場只差 1 天（休息 0 天）；每隊本季第一場不知道休息幾天，不算。只看例行賽、已打完的比賽。
    回傳 (一隊一場一列，含 case 欄位, 每隊一列：只有自己背靠背的勝敗)"""
    if tg is None or tg.empty:
        return pd.DataFrame(), pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).sort_values(["abbreviation", "game_date"]).copy()
    d["rest"] = (d["game_date"] - d.groupby("abbreviation")["game_date"].shift(1)).dt.days - 1
    d = d[["game_id", "abbreviation", "wl", "rest"]]
    # 同一個 game_id 的另一隊＝對手
    m = d.merge(d.rename(columns={"abbreviation": "opp", "wl": "opp_wl", "rest": "opp_rest"}), on="game_id")
    m = m[(m["abbreviation"] != m["opp"])].dropna(subset=["rest", "opp_rest"])
    if m.empty:
        return pd.DataFrame(), pd.DataFrame()
    me, op = m["rest"] == 0, m["opp_rest"] == 0
    m["case"] = np.select([me & op, me & ~op, ~me & op], ["兩隊都背靠背", "只有自己背靠背", "只有對手背靠背"],
                          default="兩隊都有休息")
    m["win"] = (m["wl"] == "W").astype(int)
    solo = m[m["case"] == "只有自己背靠背"].groupby("abbreviation")["win"].agg(n_solo="size", w_solo="sum")
    allg = m.groupby("abbreviation")["win"].agg(n_all="size", w_all="sum")
    per = allg.join(solo, how="left").fillna(0).reset_index()
    per["pct_all"] = per["w_all"] / per["n_all"]
    per["pct_solo"] = per["w_solo"] / per["n_solo"].where(per["n_solo"] > 0)
    return m.reset_index(drop=True), per


def big_three(pg, t=None):
    """第三主角（11/30）：每隊本季替這隊得分最多的 3 個人，各佔全隊得分幾 %、三人合計幾 %。
    和冠軍故事「陣容深度」同一個定義（依得分總數排前 3 名，不是依場均）；只看例行賽、有上場的比賽。
    t＝team_table 的結果（有的話接上冠軍指數 champ_idx，依列車順序排）。"""
    if pg is None or pg.empty:
        return pd.DataFrame()
    d = _num(pg, ["pts", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[d["min"] > 0]
    if d.empty:
        return pd.DataFrame()
    # 一隊一位球員一列：他「替這一隊」得的總分（季中被交易的球員分在兩隊）
    pp = d.groupby(["abbreviation", "player_id"]).agg(player_name=("player_name", "last"),
                                                     pts=("pts", "sum")).reset_index()
    tot = pp.groupby("abbreviation")["pts"].transform("sum")
    pp["share"] = pp["pts"] / tot.where(tot > 0)
    pp["rk"] = pp.groupby("abbreviation")["pts"].rank(ascending=False, method="first")
    top = pp[pp["rk"] <= 3]
    sh = top.pivot(index="abbreviation", columns="rk", values="share").reindex(columns=[1.0, 2.0, 3.0]).fillna(0)
    sh.columns = ["s1", "s2", "s3"]
    nm = top.pivot(index="abbreviation", columns="rk", values="player_name").reindex(columns=[1.0, 2.0, 3.0])
    nm.columns = ["n1", "n2", "n3"]
    nm = nm.fillna("—")                                                 # 球員不到 3 人的隊
    out = sh.join(nm)
    out["top3"] = out["s1"] + out["s2"] + out["s3"]                       # 前三號合計佔全隊幾 %
    out["rk_top3"] = out["top3"].rank(ascending=False, method="min")      # 1＝最靠前三號
    out["rk_s3"] = out["s3"].rank(ascending=False, method="min")          # 1＝第三號扛最多
    out = out.reset_index()
    if t is not None and not t.empty and "champ_idx" in t:
        out = out.merge(t[["abbreviation", "champ_idx"]], on="abbreviation", how="left")
        out = out.sort_values("champ_idx", ascending=False)
    return out.reset_index(drop=True)


def champ_big_three(player_seasons, champs):
    """歷屆冠軍（例行賽）的前三號得分手合計佔全隊幾 %、第三號佔幾 %，和冠軍故事「陣容深度」同一個定義。
    player_seasons＝player_season_stats（一位球員一隊一季一種比賽一列）；一位冠軍一列"""
    if player_seasons is None or player_seasons.empty or champs is None or champs.empty:
        return pd.DataFrame()
    p = _num(player_seasons, ["pts"])
    p = p[p["season_type"] == "Regular Season"].merge(champs[["season", "team_id"]], on=["season", "team_id"])
    if p.empty:
        return pd.DataFrame()
    keys = ["season", "team_id"]
    tot = p.groupby(keys)["pts"].transform("sum")
    p = p.assign(share=p["pts"] / tot.where(tot > 0))
    p["rk"] = p.groupby(keys)["pts"].rank(ascending=False, method="first")
    top = p[p["rk"] <= 3].sort_values("rk")
    out = top.groupby(keys).agg(abbreviation=("abbreviation", "first"), top3=("share", "sum"))
    third = top[top["rk"] == 3].set_index(keys)
    out["s3"] = third["share"]
    out["n3"] = third["player_name"]
    return out.reset_index().sort_values("top3", ascending=False).reset_index(drop=True)
# ===== 12/01 新增：主場與客場（複製下面全部，貼在你的 season_stats.py 最後面）=====


def _home_flag(s):
    """is_home 可能是 True/False，也可能是 'true'、'1' 這種文字；一律換成 True/False"""
    return s.map(lambda v: str(v).strip().lower() in ("true", "t", "1"))


def home_road(tg):
    """主場與客場（12/01）：每隊本季例行賽的主場、客場各幾勝幾敗，主場優勢＝主場勝率 − 客場勝率。
    客場勝率同時換成「30 隊裡第幾」，讀者不用記百分比。只看已打完的比賽。"""
    if tg is None or tg.empty or "is_home" not in tg:
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy()
    if d.empty:
        return pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    g = d.groupby(["abbreviation", "home"])["win"].agg(["sum", "size"]).unstack("home")
    out = pd.DataFrame({
        "h_w": g[("sum", True)], "h_g": g[("size", True)],
        "r_w": g[("sum", False)], "r_g": g[("size", False)]}).fillna(0).reset_index()
    out["home_pct"] = out["h_w"] / out["h_g"].where(out["h_g"] > 0)
    out["road_pct"] = out["r_w"] / out["r_g"].where(out["r_g"] > 0)
    out["adv"] = (out["home_pct"] - out["road_pct"]) * 100              # 百分點
    out["rk_road"] = out["road_pct"].rank(ascending=False, method="min")
    return out


def champ_home_road(tgh, champs):
    """歷屆冠軍奪冠那一季例行賽的主場勝率、客場勝率、主場優勢（百分點）。tgh＝team_games 加上 games 的日期與球季。"""
    if tgh is None or tgh.empty or champs is None or champs.empty:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"])
    if d.empty:
        return pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    g = d.groupby(["season", "abbreviation", "home"])["win"].mean().unstack("home")
    out = pd.DataFrame({"home_pct": g.get(True), "road_pct": g.get(False)}).dropna().reset_index()
    out["adv"] = (out["home_pct"] - out["road_pct"]) * 100
    return out.sort_values("season").reset_index(drop=True)


def clutch_teams(flow, ev=None):
    """關鍵時刻（12/02）：每隊本季「關鍵時刻比賽」（最後 5 分鐘分差還在 5 分以內）的勝敗，和關鍵時刻裡自己得幾分、對手得幾分。
    flow＝pbp_game_flow（一場一列）、ev＝pbp_events 裡 is_clutch 的得分。只看例行賽、比分對得上官方的比賽。
    回傳 (每隊一列, 有逐回合紀錄的例行賽場數)。"""
    if flow is None or flow.empty or "clutch_game" not in flow:
        return pd.DataFrame(), 0
    f = flow[flow["season_type"] == "Regular Season"].copy() if "season_type" in flow else flow.copy()
    if "score_check" in f:                       # 逐回合加總和官方比分不一樣的比賽不算（勝負可能算錯）
        f = f[f["score_check"].isna() | _home_flag(f["score_check"])]
    f = _num(f, ["home_pts", "away_pts"])
    f = f[(f["home_pts"] + f["away_pts"]) > 0]               # 比分是空的（還沒算好）不算
    f = f.drop_duplicates("game_id")
    n_games = len(f)
    f = f[_home_flag(f["clutch_game"])]
    if f.empty:
        return pd.DataFrame(), n_games
    # 一場拆成兩列：主隊、客隊各一列
    rows = pd.concat([
        pd.DataFrame({"game_id": f["game_id"], "abbreviation": f["home_abbr"], "win": (f["home_pts"] > f["away_pts"]).astype(int)}),
        pd.DataFrame({"game_id": f["game_id"], "abbreviation": f["away_abbr"], "win": (f["away_pts"] > f["home_pts"]).astype(int)}),
    ], ignore_index=True)
    # 關鍵時刻裡每隊得幾分；同一場兩隊的分數加起來，減掉自己的就是對手的
    rows["pts_for"] = 0.0
    if ev is not None and not ev.empty and {"game_id", "team_abbr", "points"} <= set(ev.columns):
        e = ev[ev["game_id"].isin(set(f["game_id"]))].copy()
        if "is_clutch" in e:
            e = e[_home_flag(e["is_clutch"])]
        e["points"] = pd.to_numeric(e["points"], errors="coerce").fillna(0)
        got = e.groupby(["game_id", "team_abbr"])["points"].sum()
        rows["pts_for"] = [float(got.get((g, a), 0)) for g, a in zip(rows["game_id"], rows["abbreviation"])]
    game_total = rows.groupby("game_id")["pts_for"].transform("sum")
    rows["pts_against"] = game_total - rows["pts_for"]
    out = rows.groupby("abbreviation", as_index=False).agg(
        c_g=("game_id", "nunique"), c_w=("win", "sum"), c_for=("pts_for", "sum"), c_against=("pts_against", "sum"))
    out["c_l"] = out["c_g"] - out["c_w"]
    out["c_pct"] = out["c_w"] / out["c_g"]
    out["c_net"] = out["c_for"] - out["c_against"]          # 關鍵時刻淨得分（整季加總）
    out["c_net_pg"] = out["c_net"] / out["c_g"]               # 平均每一場關鍵時刻比賽淨得幾分
    out["rk_clutch"] = out["c_pct"].rank(ascending=False, method="min")
    return out.sort_values(["c_pct", "c_net"], ascending=False).reset_index(drop=True), n_games

def go_ahead_shots(ev, tg, pg=None):
    """最後一擊（12/03）：關鍵時刻比賽裡，最後一次讓球隊「超前、之後再也沒被追平」的那一球是誰投進的。
    ev＝pbp_events 的關鍵時刻得分（is_clutch）、tg＝recap_team_games、pg＝recap_player_games（用來找各隊頭號得分手）。
    回傳 (每一球一列, 每位球員一列, 摘要字典)；資料不夠時回傳空表格。"""
    empty = (pd.DataFrame(), pd.DataFrame(), {})
    if ev is None or ev.empty or tg is None or tg.empty:
        return empty
    e = _num(ev, ["points", "score_home", "score_away", "elapsed_sec", "action_number", "period", "clock_sec"])
    if "season_type" in e:
        e = e[e["season_type"] == "Regular Season"]
    t = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    home = dict(zip(t.loc[_home_flag(t["is_home"]), "game_id"], t.loc[_home_flag(t["is_home"]), "abbreviation"]))
    winner = dict(zip(t.loc[t["wl"] == "W", "game_id"], t.loc[t["wl"] == "W", "abbreviation"]))
    e = e[e["game_id"].isin(home) & e["game_id"].isin(winner)].copy()
    if e.empty:
        return empty
    sign = (e["team_abbr"] == e["game_id"].map(home)).map({True: 1, False: -1})
    e["lead_after"] = sign * (e["score_home"] - e["score_away"])        # 進球後，投進的這一隊領先幾分
    e["lead_before"] = e["lead_after"] - e["points"]                    # 進球前：0＝平手、負數＝落後
    e = e.sort_values(["game_id", "elapsed_sec", "action_number"])
    take = e[(e["lead_before"] <= 0) & (e["lead_after"] > 0)]          # 這一球讓球隊從「沒領先」變成「領先」
    last = take.groupby("game_id").tail(1)                              # 每場最後一次超前
    shots = last[last["team_abbr"] == last["game_id"].map(winner)].copy()   # 而且是贏球的那一隊＝之後再也沒被追平
    n_games = int(e["game_id"].nunique())
    if shots.empty:
        return pd.DataFrame(), pd.DataFrame(), {"games": n_games, "shots": 0}
    # 各隊頭號得分手：本季替這隊得分最多的人（和「第三主角」同一個定義）
    top_ids = set()
    if pg is not None and not pg.empty:
        d = _num(pg, ["pts", "min"])
        d = d[(d["season_type"] == "Regular Season") & (d["min"] > 0)] if "season_type" in d else d[d["min"] > 0]
        tot = d.groupby(["abbreviation", "player_id"])["pts"].sum().reset_index()
        top_ids = set(tot.sort_values("pts").groupby("abbreviation").tail(1)["player_id"])
    shots["is_top"] = shots["player_id"].isin(top_ids)
    shots["kind"] = shots["points"].map({1: "罰球", 2: "兩分", 3: "三分"}).fillna("兩分")
    by = shots.groupby(["player_id", "player_name", "team_abbr"], as_index=False).agg(
        n=("game_id", "nunique"), n3=("points", lambda s: int((s == 3).sum())),
        nft=("points", lambda s: int((s == 1).sum())), is_top=("is_top", "max"))
    by = by.sort_values(["n", "n3"], ascending=False).reset_index(drop=True)
    summ = {"games": n_games, "shots": len(shots), "top_share": float(shots["is_top"].mean()) if top_ids else None,
            "three_share": float((shots["points"] == 3).mean()), "ft_share": float((shots["points"] == 1).mean())}
    return shots.reset_index(drop=True), by, summ

# ===== 12/04 新增：開季步調（複製下面全部，貼在你的 season_stats.py 最後面）=====


def first_n_record(tg, n=20):
    """開季步調（12/04）：每隊本季例行賽「前 n 場」贏幾場，和目前整季戰績並列。
    n 會自動縮成「30 隊都打滿」的場數，大家才站在同一條起跑線上比。回傳 (每隊一列, 實際用的 n)"""
    if tg is None or tg.empty:
        return pd.DataFrame(), 0
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).sort_values(["abbreviation", "game_date", "game_id"]).copy()
    if d.empty:
        return pd.DataFrame(), 0
    d["win"] = (d["wl"] == "W").astype(int)
    n = int(min(n, d.groupby("abbreviation").size().min()))       # 打最少場的那一隊打了幾場
    if n <= 0:
        return pd.DataFrame(), 0
    d["k"] = d.groupby("abbreviation").cumcount() + 1               # 這是這隊本季第幾場
    first = d[d["k"] <= n].groupby("abbreviation")["win"].sum().rename("w_n")
    out = d.groupby("abbreviation")["win"].agg(w_all="sum", g_all="size").join(first).reset_index()
    out["pct_n"] = out["w_n"] / n
    out["pct_all"] = out["w_all"] / out["g_all"]
    out["rk_n"] = out["w_n"].rank(ascending=False, method="min")    # 前 n 場勝場 30 隊第幾（同場數同名次）
    return out, n


def champ_first_n(tgh, champs, n=20):
    """歷屆冠軍奪冠那一季例行賽「前 n 場」贏幾場、整季勝率幾成（12/04）。
    tgh＝team_games 加上 games 的日期與球季（load_team_games_all 讀出來的表）；一位冠軍一列"""
    if tgh is None or tgh.empty or champs is None or champs.empty or n <= 0:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].dropna(subset=["wl"]).copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"])                       # 只留冠軍奪冠的那一季
    if d.empty:
        return pd.DataFrame()
    d = d.sort_values(["season", "game_date", "game_id"])
    d["win"] = (d["wl"] == "W").astype(int)
    d["k"] = d.groupby("season").cumcount() + 1
    keys = ["season", "abbreviation"]
    first = d[d["k"] <= n].groupby(keys)["win"].agg(w_n="sum", g_n="size")
    out = d.groupby(keys)["win"].agg(w_all="sum", g_all="size").join(first).reset_index()
    out = out[out["g_n"] == n].copy()                              # 資料不完整的球季不算
    out["pct_n"] = out["w_n"] / n
    out["pct_all"] = out["w_all"] / out["g_all"]
    return out.sort_values("season").reset_index(drop=True)

# ===== 12/05 新增：打強隊（複製下面全部，貼在你的 season_stats.py 最後面）=====
OLD_ABBR = {"NJN": "BKN", "SEA": "OKC", "NOH": "NOP", "NOK": "NOP", "CHH": "CHA", "VAN": "MEM"}


def vs_strong(tg, cut=0.5):
    """打強隊（12/05）：每隊本季例行賽對「勝率五成以上的球隊」、對「五成以下的球隊」各幾勝幾敗。
    對手強弱用對手到今天為止的本季勝率；同一個 game_id 的另一隊＝對手。只看已打完的比賽。"""
    if tg is None or tg.empty:
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"])[["game_id", "abbreviation", "wl"]].copy()
    if d.empty:
        return pd.DataFrame()
    d["win"] = (d["wl"] == "W").astype(int)
    pct = d.groupby("abbreviation")["win"].mean()                      # 每隊目前的勝率
    m = d.merge(d[["game_id", "abbreviation"]].rename(columns={"abbreviation": "opp"}), on="game_id")
    m = m[m["abbreviation"] != m["opp"]].copy()
    m["strong"] = m["opp"].map(pct) >= cut                             # 對手勝率五成以上＝強隊
    g = m.groupby(["abbreviation", "strong"])["win"].agg(["sum", "size"]).unstack("strong")
    out = pd.DataFrame({"s_w": g.get(("sum", True)), "s_g": g.get(("size", True)),
                        "k_w": g.get(("sum", False)), "k_g": g.get(("size", False))}).fillna(0).reset_index()
    out["s_pct"] = out["s_w"] / out["s_g"].where(out["s_g"] > 0)          # 對強隊勝率
    out["k_pct"] = out["k_w"] / out["k_g"].where(out["k_g"] > 0)          # 對弱隊勝率
    out["pct"] = out["abbreviation"].map(pct)                           # 整季勝率
    out["rk_s"] = out["s_pct"].rank(ascending=False, method="min")      # 對強隊勝率 30 隊第幾
    return out


def champ_vs_strong(tgh, champs, league, cut=0.5):
    """歷屆冠軍奪冠那一季例行賽，對「整季勝率五成以上的球隊」幾勝幾敗（12/05）。
    tgh＝team_games 加上 games 的日期與球季（有 matchup）；對手＝matchup 最後一段的縮寫，舊隊名換成現在的
    （例如 NJN → BKN、SEA → OKC），再到 league_team_seasons 查對手那一季的勝率。一位冠軍一列。"""
    if any(x is None or x.empty for x in (tgh, champs, league)) or "matchup" not in tgh:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"]).dropna(subset=["wl"])
    if d.empty:
        return pd.DataFrame()
    d["opp"] = d["matchup"].astype(str).str.split().str[-1].replace(OLD_ABBR)
    lg = _num(league[league["season_type"] == "Regular Season"], ["w", "gp"])
    lg = lg.assign(opp_pct=lg["w"] / lg["gp"].where(lg["gp"] > 0))[["season", "abbreviation", "opp_pct"]]
    d = d.merge(lg.rename(columns={"abbreviation": "opp"}), on=["season", "opp"], how="left")
    d["win"] = (d["wl"] == "W").astype(int)
    d["strong"] = d["opp_pct"] >= cut
    keys = ["season", "abbreviation"]
    s = d[d["strong"]].groupby(keys)["win"].agg(s_w="sum", s_g="size")
    out = d.groupby(keys)["win"].agg(pct="mean", g="size").join(s).fillna({"s_w": 0, "s_g": 0})
    out["miss"] = d[d["opp_pct"].isna()].groupby(keys).size()           # 查不到對手勝率的場數
    out["miss"] = out["miss"].fillna(0)
    out["s_pct"] = out["s_w"] / out["s_g"].where(out["s_g"] > 0)
    out = out.reset_index()
    out = out[out["miss"] <= out["g"] * 0.1]                            # 超過一成查不到對手的球季不算
    return out.sort_values("season").reset_index(drop=True)

# ===== 12/06 本季故事：淨勝分換算的勝場（畢氏勝率）=====
PYTH_EXP = 14   # NBA 常用的次方（Daryl Morey 算過約 13.91，取整數 14）


def _pyth(pts, opp):
    """畢氏勝率：得分^14 ÷（得分^14 ＋ 失分^14）。只看得分和失分，推算「照這個得分差，應該贏幾成」"""
    pts = pd.to_numeric(pts, errors="coerce").astype(float)
    opp = pd.to_numeric(opp, errors="coerce").astype(float)
    r = (opp / pts.where(pts > 0)) ** PYTH_EXP          # 先算失分 ÷ 得分，數字才不會大到溢位
    return 1 / (1 + r)


def pythag(tg):
    """淨勝分換算（12/06）：每隊本季例行賽實際勝場 vs 用得分、失分換算的勝場（畢氏勝率），差多少；
    另外算場均淨勝分（第幾名）和 5 分以內的勝敗，看多贏的勝場是不是來自險勝。"""
    need = {"abbreviation", "wl", "pts", "opp_pts"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl", "pts", "opp_pts"]).copy()
    if d.empty:
        return pd.DataFrame()
    for c in ["pts", "opp_pts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["win"] = (d["wl"] == "W").astype(int)
    d["margin"] = d["pts"] - d["opp_pts"]
    d["close"] = d["margin"].abs() <= 5
    out = d.groupby("abbreviation").agg(g=("win", "size"), w=("win", "sum"), pts=("pts", "sum"),
                                        opp=("opp_pts", "sum"), margin=("margin", "mean")).reset_index()
    cl = d[d["close"]].groupby("abbreviation")["win"].agg(["sum", "size"])
    out["close_w"] = out["abbreviation"].map(cl["sum"]).fillna(0).astype(int)
    out["close_g"] = out["abbreviation"].map(cl["size"]).fillna(0).astype(int)
    out["pct"] = out["w"] / out["g"]
    out["pyth_pct"] = _pyth(out["pts"], out["opp"])
    out["exp_w"] = out["pyth_pct"] * out["g"]
    out["luck"] = out["w"] - out["exp_w"]                                # 正＝比得分差該有的多贏
    out["rk_margin"] = out["margin"].rank(ascending=False, method="min")
    return out


def champ_pythag(league_tbl, champs):
    """歷屆冠軍奪冠那季（例行賽）：場均淨勝分、實際勝率、畢氏勝率，以及「每 82 場比換算多贏幾場」。"""
    if league_tbl is None or league_tbl.empty or champs is None or champs.empty:
        return pd.DataFrame()
    need = {"season", "season_type", "team_id", "w", "gp", "pts", "opp_pts"}
    if not need.issubset(league_tbl.columns):
        return pd.DataFrame()
    lg = league_tbl[league_tbl["season_type"] == "Regular Season"][list(need)].copy()
    for c in ["team_id", "w", "gp", "pts", "opp_pts"]:
        lg[c] = pd.to_numeric(lg[c], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = lg.merge(c, on=["season", "team_id"]).dropna(subset=["gp", "pts", "opp_pts"])
    d = d[d["gp"] > 0]
    if d.empty:
        return pd.DataFrame()
    d["pct"] = d["w"] / d["gp"]
    d["pyth_pct"] = _pyth(d["pts"], d["opp_pts"])
    d["margin"] = (d["pts"] - d["opp_pts"]) / d["gp"]
    d["luck82"] = (d["pct"] - d["pyth_pct"]) * 82
    return d[["season", "abbreviation", "pct", "pyth_pct", "margin", "luck82"]].sort_values("season").reset_index(drop=True)


def luck_next_season(league_tbl, cut=3):
    """驗證「多贏的會還回去」：歷年 30 隊，這季比換算多贏 cut 場以上（每 82 場）／少贏 cut 場以上的隊，
    下一季勝率平均變多少（百分點）。用 team_id 接下一季，搬家改名也算同一隊。"""
    need = {"season", "season_type", "team_id", "w", "gp", "pts", "opp_pts"}
    if league_tbl is None or league_tbl.empty or not need.issubset(league_tbl.columns):
        return pd.DataFrame()
    d = league_tbl[league_tbl["season_type"] == "Regular Season"][list(need)].copy()
    for c in ["team_id", "w", "gp", "pts", "opp_pts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[d["gp"] > 0].dropna(subset=["pts", "opp_pts"])
    if d.empty:
        return pd.DataFrame()
    d["pct"] = d["w"] / d["gp"]
    d["luck82"] = (d["pct"] - _pyth(d["pts"], d["opp_pts"])) * 82
    d["y"] = pd.to_numeric(d["season"].str[:4], errors="coerce")
    nxt = d[["team_id", "y", "pct"]].rename(columns={"pct": "next_pct"})
    nxt["y"] = nxt["y"] - 1
    m = d.merge(nxt, on=["team_id", "y"])
    m["chg"] = (m["next_pct"] - m["pct"]) * 100
    m["grp"] = np.where(m["luck82"] >= cut, "多贏", np.where(m["luck82"] <= -cut, "少贏", "差不多"))
    return m.groupby("grp").agg(n=("chg", "size"), chg=("chg", "mean")).reindex(["多贏", "差不多", "少贏"]).dropna()

# ===== 12/07 新增：大勝與大敗（複製下面全部，貼在你的 season_stats.py 最後面）=====
BIG = 15      # 輸贏 15 分以上＝大勝／被打爆


def blowouts(tg, cut=BIG):
    """大勝與大敗（12/07）：每隊本季例行賽被打爆（輸 cut 分以上）幾場、佔全部比賽幾成、輸球平均輸幾分。
    被打爆率也換成「30 隊裡第幾少」，讀者不用記百分比。只看已打完的比賽。"""
    if tg is None or tg.empty or not {"pts", "opp_pts"} <= set(tg.columns):
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy()
    d["pts"] = pd.to_numeric(d["pts"], errors="coerce")
    d["opp_pts"] = pd.to_numeric(d["opp_pts"], errors="coerce")
    d = d.dropna(subset=["pts", "opp_pts"])
    if d.empty:
        return pd.DataFrame()
    d["margin"] = d["pts"] - d["opp_pts"]
    d["lost_by"] = (-d["margin"]).where(d["margin"] < 0)          # 只有輸球場有值
    out = d.groupby("abbreviation").agg(
        g=("margin", "size"), w=("margin", lambda m: int((m > 0).sum())),
        big_w=("margin", lambda m: int((m >= cut).sum())), big_l=("margin", lambda m: int((m <= -cut).sum())),
        close_l=("margin", lambda m: int(((m < 0) & (m >= -5)).sum())), loss_avg=("lost_by", "mean")).reset_index()
    out["l"] = out["g"] - out["w"]
    out["big_l_rate"] = out["big_l"] / out["g"]                    # 每一場被打爆的機率
    out["rk_big_l"] = out["big_l_rate"].rank(method="min")         # 1＝最少被打爆
    return out.sort_values("big_l_rate").reset_index(drop=True)


def champ_blowouts(mv, champs, league_ts=None):
    """歷屆冠軍奪冠那季（例行賽）被打爆的比例；另外算「其他強隊」（勝率六成以上、沒奪冠）和全聯盟，當對照組。
    mv＝team_margin_mv（docs/sql/2026-12-07_大勝與大敗.sql 建立）。回傳 (每位冠軍的表, 三組的中位數 dict)。"""
    if mv is None or mv.empty or champs is None or champs.empty:
        return pd.DataFrame(), {}
    d = mv[mv["season_type"] == "Regular Season"].copy()
    for c in ["team_id", "games", "w", "big_w", "big_l", "close_l", "loss_pts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[d["games"] >= 40]                                          # 本季還沒打完的不算
    if d.empty:
        return pd.DataFrame(), {}
    c = champs[["season", "team_id"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c.assign(champ=True), on=["season", "team_id"], how="left")
    d["champ"] = d["champ"].fillna(False).astype(bool)
    d["pct"] = d["w"] / d["games"]
    d["big_l_rate"] = d["big_l"] / d["games"]
    d["loss_avg"] = d["loss_pts"] / (d["games"] - d["w"]).where(d["games"] > d["w"])
    grp = np.where(d["champ"], "冠軍", np.where(d["pct"] >= 0.6, "其他強隊", "其他球隊"))
    d["grp"] = grp
    med = {k: float(v) for k, v in d.groupby("grp")["big_l_rate"].median().items()}
    med["全聯盟"] = float(d["big_l_rate"].median())
    ch = d[d["champ"]].sort_values("season").reset_index(drop=True)
    return ch, med

# ===== 12/08 新增：主力負荷（複製下面全部，貼在你的 season_stats.py 最後面）=====


def star_minutes(pg, t=None):
    """主力負荷（12/08）：每隊本季頭號得分手（替這隊得分最多的人）每場打幾分鐘、打滿 40 分鐘以上幾場。
    頭號的定義和「第三主角」相同（依替這隊得的總分排第 1）；只看例行賽、有上場的比賽。
    t＝team_table 的結果（有的話接上冠軍指數 champ_idx，依列車順序排）。"""
    if pg is None or pg.empty:
        return pd.DataFrame()
    d = _num(pg, ["pts", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[d["min"] > 0]
    if d.empty:
        return pd.DataFrame()
    team_g = d.groupby("abbreviation")["game_id"].nunique().rename("team_g")
    pp = d.groupby(["abbreviation", "player_id"]).agg(
        player_name=("player_name", "last"), pts=("pts", "sum"), mins=("min", "sum"),
        gp=("game_id", "nunique"), g40=("min", lambda m: int((m >= 40).sum()))).reset_index()
    pp["rk"] = pp.groupby("abbreviation")["pts"].rank(ascending=False, method="first")
    out = pp[pp["rk"] == 1].drop(columns="rk").merge(team_g, on="abbreviation", how="left")
    out["mpg"] = out["mins"] / out["gp"]                                   # 他有上場的比賽，每場幾分鐘
    out["ppg"] = out["pts"] / out["gp"]
    out["rk_mpg"] = out["mpg"].rank(ascending=False, method="min")         # 1＝30 隊裡打最多
    if t is not None and not t.empty and "champ_idx" in t:
        out = out.merge(t[["abbreviation", "champ_idx"]], on="abbreviation", how="left")
        out = out.sort_values("champ_idx", ascending=False)
    return out.reset_index(drop=True)


def champ_star_minutes(player_seasons, champs, min_gp=20):
    """歷屆冠軍奪冠那季（例行賽）的頭號得分手每場打幾分鐘；頭號＝替這隊得分最多、至少上場 min_gp 場。一位冠軍一列"""
    if player_seasons is None or player_seasons.empty or champs is None or champs.empty:
        return pd.DataFrame()
    p = _num(player_seasons, ["pts", "min", "gp"])
    p = p[(p["season_type"] == "Regular Season") & (p["gp"] >= min_gp)]
    p = p.merge(champs[["season", "team_id"]], on=["season", "team_id"])
    if p.empty:
        return pd.DataFrame()
    p["rk"] = p.groupby(["season", "team_id"])["pts"].rank(ascending=False, method="first")
    top = p[p["rk"] == 1].copy()
    top["mpg"] = top["min"] / top["gp"]
    top["ppg"] = top["pts"] / top["gp"]
    cols = ["season", "abbreviation", "player_name", "gp", "mpg", "ppg"]
    return top[cols].sort_values("mpg", ascending=False).reset_index(drop=True)

def three_point(tg):
    """三分球（12/09）：每隊本季例行賽的三分出手佔比（三分出手 ÷ 全部出手）、三分命中率、三分得分佔全隊得分幾 %，各換成 30 隊第幾。"""
    need = {"abbreviation", "fg3m", "fg3a", "fga", "pts", "wl"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy()
    for c in ["fg3m", "fg3a", "fga", "pts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["fg3m", "fg3a", "fga", "pts"])
    if d.empty:
        return pd.DataFrame()
    d["win"] = (d["wl"] == "W").astype(int)
    out = d.groupby("abbreviation").agg(g=("win", "size"), w=("win", "sum"), fg3m=("fg3m", "sum"),
                                        fg3a=("fg3a", "sum"), fga=("fga", "sum"), pts=("pts", "sum")).reset_index()
    out["rate"] = out["fg3a"] / out["fga"].where(out["fga"] > 0)        # 三分出手佔比
    out["pct"] = out["fg3m"] / out["fg3a"].where(out["fg3a"] > 0)       # 三分命中率
    out["share"] = out["fg3m"] * 3 / out["pts"].where(out["pts"] > 0)   # 三分得分佔全隊得分
    out["win_pct"] = out["w"] / out["g"]
    out["rk_rate"] = out["rate"].rank(ascending=False, method="min")
    out["rk_pct"] = out["pct"].rank(ascending=False, method="min")
    out["rk_share"] = out["share"].rank(ascending=False, method="min")
    return out.sort_values("pct", ascending=False).reset_index(drop=True)


def champ_three_point(league, champs):
    """歷屆冠軍奪冠那一季例行賽：三分出手佔比、三分命中率各是同一季聯盟第幾（和同一季的球隊比，排除三分越投越多的年代差異）。"""
    need = {"season", "season_type", "team_id", "fg3m", "fg3a", "fga"}
    if league is None or league.empty or champs is None or champs.empty or not need.issubset(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][list(need)].copy()
    for c in ["fg3m", "fg3a", "fga", "team_id"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["fg3m", "fg3a", "fga", "team_id"])
    d = d[(d["fga"] > 0) & (d["fg3a"] > 0)]
    d["rate"] = d["fg3a"] / d["fga"]
    d["pct"] = d["fg3m"] / d["fg3a"]
    d["n_teams"] = d.groupby("season")["team_id"].transform("size")
    d = d[d["n_teams"] >= 20]                                           # 只看資料完整的球季
    d["rk_rate"] = d.groupby("season")["rate"].rank(ascending=False, method="min")
    d["rk_pct"] = d.groupby("season")["pct"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d.merge(c, on=["season", "team_id"])
    cols = ["season", "abbreviation", "rate", "pct", "rk_rate", "rk_pct", "n_teams"]
    return out[cols].sort_values("season").reset_index(drop=True)

# ===== 12/10 新增：三分防守（複製這一段，貼在 season_stats.py 最後面）=====


def three_defense(tg):
    """三分防守（12/10）：每隊本季例行賽讓對手投進幾成三分、對手出手裡有幾成是三分；
    再把每隊的比賽切成前半段、後半段，看這兩個數字在前後半段像不像。回傳 (每隊一列的表, 穩定度字典)"""
    need = ["game_id", "abbreviation", "game_date", "wl", "fg3m", "fg3a", "fga"]
    if tg is None or tg.empty or not set(need) <= set(tg.columns):
        return pd.DataFrame(), {}
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d[need].dropna(subset=["wl"]).copy()
    for c in ["fg3m", "fg3a", "fga"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["fg3m", "fg3a", "fga"])
    # 同一場比賽（game_id 一樣）的另一隊＝對手
    opp = d[["game_id", "abbreviation", "fg3m", "fg3a", "fga"]].rename(
        columns={"abbreviation": "opp", "fg3m": "o3m", "fg3a": "o3a", "fga": "oa"})
    m = d[["game_id", "abbreviation", "game_date", "wl"]].merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]].sort_values(["abbreviation", "game_date", "game_id"])
    if m.empty:
        return pd.DataFrame(), {}
    m["win"] = (m["wl"] == "W").astype(int)
    out = m.groupby("abbreviation", as_index=False).agg(
        g=("win", "size"), w=("win", "sum"), o3m=("o3m", "sum"), o3a=("o3a", "sum"), oa=("oa", "sum"))
    out = out[(out["o3a"] > 0) & (out["oa"] > 0)].copy()
    out["pct"] = out["o3m"] / out["o3a"]
    out["rate"] = out["o3a"] / out["oa"]
    out["rk_pct"] = out["pct"].rank(method="min")        # 第 1＝對手投得最差
    out["rk_rate"] = out["rate"].rank(method="min")      # 第 1＝讓對手投最少三分
    out = out.sort_values("pct").reset_index(drop=True)
    # 穩定度：每隊前半段 vs 後半段（每段至少 8 場才算）
    no = m.groupby("abbreviation").cumcount()
    size = m.groupby("abbreviation")["game_id"].transform("size")
    m["half"] = np.where(no < size // 2, "a", "b")
    h = m[size >= 16].groupby(["abbreviation", "half"])[["o3m", "o3a", "oa"]].sum()
    if h.empty:
        return out, {}
    pct = (h["o3m"] / h["o3a"]).unstack("half").dropna()
    rate = (h["o3a"] / h["oa"]).unstack("half").dropna()
    if len(pct) < 15 or len(rate) < 15:
        return out, {}
    return out, {"r_pct": pct["a"].corr(pct["b"]), "r_rate": rate["a"].corr(rate["b"]), "n": len(pct)}


def champ_three_defense(league, champs):
    """歷屆冠軍奪冠那一季的三分防守：對手三分命中率、對手三分出手佔比，在同一季排第幾低（第 1＝最低）"""
    need = ["season", "season_type", "team_id", "opp_fg3m", "opp_fg3a", "opp_fga"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[(d["opp_fg3a"] > 0) & (d["opp_fga"] > 0)]
    d["pct"] = d["opp_fg3m"] / d["opp_fg3a"]
    d["rate"] = d["opp_fg3a"] / d["opp_fga"]
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk_pct"] = by["pct"].rank(method="min")
    d["rk_rate"] = by["rate"].rank(method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out.sort_values("season").reset_index(drop=True)

# ---------- 出手機會（本季故事 2026-12-11）----------
def shot_edge(tg):
    """出手機會（12/11）：每隊本季例行賽平均每場比對手多出手幾次，拆成失誤差（對手失誤 − 自己失誤）和進攻籃板差。
    同一個 game_id 的另一隊＝對手；只看已打完的例行賽。回傳 (每隊一列的表, 30 隊「出手差 × 勝率」的相關係數 r)"""
    need = {"game_id", "abbreviation", "wl", "fga", "tov", "oreb"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return pd.DataFrame(), None
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"])
    d = _num(d[["game_id", "abbreviation", "wl", "fga", "tov", "oreb"]], ["fga", "tov", "oreb"])
    opp = d[["game_id", "abbreviation", "fga", "tov", "oreb"]].rename(
        columns={"abbreviation": "opp", "fga": "o_fga", "tov": "o_tov", "oreb": "o_oreb"})
    m = d.merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]]                      # 丟掉「自己配自己」，剩下的就是對手
    if m.empty:
        return pd.DataFrame(), None
    m["win"] = (m["wl"] == "W").astype(int)
    m["fga_d"] = m["fga"] - m["o_fga"]                        # 比對手多出手幾次
    m["tov_d"] = m["o_tov"] - m["tov"]                        # 對手比自己多失誤幾次（正數＝自己比較少失誤）
    m["oreb_d"] = m["oreb"] - m["o_oreb"]                     # 自己比對手多搶幾個進攻籃板
    out = m.groupby("abbreviation").agg(g=("win", "size"), w=("win", "sum"), fga_d=("fga_d", "mean"),
                                         tov_d=("tov_d", "mean"), oreb_d=("oreb_d", "mean")).reset_index()
    out["win_pct"] = out["w"] / out["g"]
    out["rk"] = out["fga_d"].rank(ascending=False, method="min")         # 第 1＝每場多出手最多
    out["rk_tov"] = out["tov_d"].rank(ascending=False, method="min")
    out["rk_oreb"] = out["oreb_d"].rank(ascending=False, method="min")
    r = out["fga_d"].corr(out["win_pct"]) if len(out) >= 10 and out["fga_d"].std() > 0 else None
    return out, (None if r is None or pd.isna(r) else float(r))


def champ_shot_edge(league, champs, current=None):
    """歷屆冠軍奪冠季（例行賽）每場比對手多出手幾次、失誤差，以及在同一季排第幾；
    另外回傳歷年全聯盟「出手差 × 勝率」的相關係數（不含本季 current）。回傳 (冠軍表, r)"""
    need = {"season", "season_type", "team_id", "gp", "w", "fga", "opp_fga", "tov", "opp_tov"}
    if league is None or league.empty or champs is None or champs.empty or not need.issubset(league.columns):
        return pd.DataFrame(), None
    d = league[league["season_type"] == "Regular Season"][list(need)].copy()
    if current is not None:
        d = d[d["season"] != current]
    for c in ["team_id", "gp", "w", "fga", "opp_fga", "tov", "opp_tov"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["gp", "w", "fga", "opp_fga", "tov", "opp_tov", "team_id"])
    d = d[d["gp"] > 0]
    d["fga_d"] = (d["fga"] - d["opp_fga"]) / d["gp"]
    d["tov_d"] = (d["opp_tov"] - d["tov"]) / d["gp"]
    d["win_pct"] = d["w"] / d["gp"]
    d["n_teams"] = d.groupby("season")["team_id"].transform("size")
    d = d[d["n_teams"] >= 20]                                   # 資料完整的球季，名次才公平
    if d.empty:
        return pd.DataFrame(), None
    d["rk"] = d.groupby("season")["fga_d"].rank(ascending=False, method="min")
    d["rk_tov"] = d.groupby("season")["tov_d"].rank(ascending=False, method="min")
    r = d["fga_d"].corr(d["win_pct"])
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d.merge(c, on=["season", "team_id"]).sort_values("season").reset_index(drop=True)
    return out, (None if pd.isna(r) else float(r))

def _longest_run(win):
    """一串 1（贏）和 0（輸）裡，最長連續幾個 1＝最長連勝"""
    best = cur = 0
    for w in win:
        cur = cur + 1 if w else 0
        best = max(best, cur)
    return best


def win_streaks(tg):
    """連勝（12/12）：每隊本季例行賽的最長連勝、目前連勝或連敗（正數＝連勝、負數＝連敗）、已打場數。只看已打完的比賽。"""
    if tg is None or tg.empty:
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).sort_values(["abbreviation", "game_date", "game_id"])
    rows = []
    for abbr, x in d.groupby("abbreviation"):
        win = (x["wl"] == "W").astype(int).tolist()
        if not win:
            continue
        run = 1
        while run < len(win) and win[-1 - run] == win[-1]:
            run += 1
        rows.append({"abbreviation": abbr, "g": len(win), "w": sum(win), "max_win": _longest_run(win),
                     "cur": run if win[-1] else -run})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["win_pct"] = out["w"] / out["g"]
    out["rk_max"] = out["max_win"].rank(ascending=False, method="min")
    return out


def champ_win_streaks(tgh, champs, n=None):
    """歷屆冠軍奪冠那一季例行賽：前 n 場裡的最長連勝、整季最長連勝。
    n＝本季每隊都打到的場數，讓冠軍和本季球隊站在同一條起跑線上比；前 n 場不完整的球季不算。"""
    if tgh is None or tgh.empty or champs is None or champs.empty:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].dropna(subset=["wl"]).copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"])
    rows = []
    for (season, abbr), x in d.sort_values(["game_date", "game_id"]).groupby(["season", "abbreviation"]):
        win = (x["wl"] == "W").astype(int).tolist()
        if len(win) < 40 or (n and len(win) < n):         # 資料不完整的球季不算
            continue
        rows.append({"season": season, "abbreviation": abbr, "g": len(win),
                     "max_first_n": _longest_run(win[:n]) if n else np.nan, "max_full": _longest_run(win)})
    return pd.DataFrame(rows).sort_values("season").reset_index(drop=True) if rows else pd.DataFrame()

def free_throws(tg):
    """罰球線（12/13）：每隊本季例行賽每 100 次投籃出手換到幾次罰球（罰球率）、罰球命中率，和對手比每場罰球多得幾分。
    同一個 game_id 的另一隊＝對手；罰球率同時換成「30 隊裡第幾」。只看已打完的比賽。"""
    if tg is None or tg.empty or not {"game_id", "fta", "ftm", "fga"}.issubset(tg.columns):
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = _num(d.dropna(subset=["wl"]), ["fta", "ftm", "fga", "pf"])
    if d.empty:
        return pd.DataFrame()
    opp = d[["game_id", "abbreviation", "fta", "ftm"]].rename(
        columns={"abbreviation": "opp", "fta": "o_fta", "ftm": "o_ftm"})
    m = d.merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]]                      # 同一場的另一隊才是對手
    m["win"] = (m["wl"] == "W").astype(int)
    g = m.groupby("abbreviation").agg(g=("game_id", "size"), w=("win", "sum"), fta=("fta", "sum"), ftm=("ftm", "sum"),
                                      fga=("fga", "sum"), o_fta=("o_fta", "sum"), o_ftm=("o_ftm", "sum")).reset_index()
    pos = lambda s: s.where(s > 0)
    g["ft_rate"] = g["fta"] / pos(g["fga"]) * 100            # 每 100 次投籃出手換到幾次罰球
    g["ft_pct"] = g["ftm"] / pos(g["fta"])
    g["fta_g"] = g["fta"] / pos(g["g"])
    g["o_fta_g"] = g["o_fta"] / pos(g["g"])
    g["ft_edge"] = (g["ftm"] - g["o_ftm"]) / pos(g["g"])      # 每場罰球比對手多得幾分
    g["win_pct"] = g["w"] / pos(g["g"])
    g["rk_rate"] = g["ft_rate"].rank(ascending=False, method="min")
    g["rk_edge"] = g["ft_edge"].rank(ascending=False, method="min")
    return g


def champ_free_throws(league, champs):
    """歷屆冠軍奪冠那一季例行賽的罰球率（每 100 次投籃出手罰幾球）與同一季的聯盟名次；另外回傳歷年全聯盟「罰球率 × 勝率」相關係數的中位數。"""
    if league is None or league.empty or champs is None or champs.empty:
        return pd.DataFrame(), float("nan")
    if not {"fta", "fga", "season_type"}.issubset(league.columns):
        return pd.DataFrame(), float("nan")
    L = league[league["season_type"] == "Regular Season"].copy()
    for c in ["fta", "fga", "ftm", "gp", "w"]:
        L[c] = pd.to_numeric(L.get(c), errors="coerce")
    L = L[(L["fga"] > 0) & L["fta"].notna()]
    if L.empty:
        return pd.DataFrame(), float("nan")
    L["ft_rate"] = L["fta"] / L["fga"] * 100
    L["ft_pct"] = L["ftm"] / L["fta"].where(L["fta"] > 0)
    L["win_pct"] = L["w"] / L["gp"].where(L["gp"] > 0)
    L["rk_rate"] = L.groupby("season")["ft_rate"].rank(ascending=False, method="min")
    rs = [x["ft_rate"].corr(x["win_pct"]) for _, x in L.groupby("season") if len(x) >= 10]
    r_med = float(np.nanmedian(rs)) if rs else float("nan")
    c = champs[["season", "team_id"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    L["team_id"] = pd.to_numeric(L["team_id"], errors="coerce")
    out = L.merge(c, on=["season", "team_id"])
    cols = ["season", "abbreviation", "ft_rate", "ft_pct", "rk_rate", "win_pct"]
    return out[[x for x in cols if x in out]].sort_values("season").reset_index(drop=True), r_med

# ===== 12/14 新增：高效得分手（複製下面全部，貼在你的 season_stats.py 最後面）=====


def league_ts(pg):
    """本季全聯盟的真實命中率（例行賽所有球員加總）：得分 ÷［2 ×（出手 ＋ 0.44 × 罰球出手）］"""
    if pg is None or pg.empty:
        return None
    d = _num(pg, ["pts", "fga", "fta", "min"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d[d["min"] > 0]
    tsa = 2 * (d["fga"].sum() + 0.44 * d["fta"].sum())
    return float(d["pts"].sum() / tsa) if tsa > 0 else None


def efficient_scorers(pg, p, min_pts=18, min_gp=8):
    """高效得分手（12/14）：場均 min_pts 分以上的夠格主力，真實命中率比本季聯盟平均高幾個百分點；
    is_top＝他是不是這一隊的頭號得分手（替這隊得分最多，和第三主角同一個定義）。只看例行賽。"""
    lg = league_ts(pg)
    if lg is None or p is None or p.empty:
        return pd.DataFrame()
    q = p[p["qualified"] & (p["pts_g"] >= min_pts) & (p["gp"] >= min_gp)].copy()
    if q.empty:
        return pd.DataFrame()
    q["lg_ts"] = lg
    q["rel"] = q["ts"] - lg                                           # 比聯盟平均高幾（0.041＝4.1 個百分點）
    q["fta_g"] = q["fta"] / q["gp"]
    q["fga_g"] = q["fga"] / q["gp"]
    b3 = big_three(pg)                                                # n1＝每隊替這隊得分最多的人
    tops = set(zip(b3["abbreviation"], b3["n1"])) if len(b3) else set()
    q["is_top"] = [(a, n) in tops for a, n in zip(q["abbreviation"], q["player_name"])]
    q["rk_rel"] = q["rel"].rank(ascending=False, method="min")
    keep = ["player_id", "player_name", "abbreviation", "gp", "pts_g", "fga_g", "fta_g", "ts", "lg_ts", "rel",
            "rk_rel", "is_top"]
    return q[keep].sort_values("rel", ascending=False).reset_index(drop=True)


def champ_top_scorer_ts(player_seasons, league, champs, min_gp=20):
    """歷屆冠軍頭號得分手（例行賽替這隊得分最多、出賽 min_gp 場以上）的真實命中率，比同一季聯盟平均高幾個百分點。
    player_seasons＝player_season_stats；league＝league_team_seasons（算同季聯盟平均）。一位冠軍一列"""
    if any(x is None or x.empty for x in (player_seasons, league, champs)):
        return pd.DataFrame()
    p = _num(player_seasons, ["gp", "pts", "fga", "fta"])
    p = p[(p["season_type"] == "Regular Season") & (p["gp"] >= min_gp)]
    p = p.merge(champs[["season", "team_id"]], on=["season", "team_id"])
    if p.empty:
        return pd.DataFrame()
    top = p.sort_values("pts", ascending=False).drop_duplicates(["season", "team_id"]).copy()
    lg = _num(league, ["pts", "fga", "fta"])
    lg = lg[lg["season_type"] == "Regular Season"].groupby("season")[["pts", "fga", "fta"]].sum()
    lg_ts = lg["pts"] / (2 * (lg["fga"] + 0.44 * lg["fta"]))
    top["ts"] = top["pts"] / (2 * (top["fga"] + 0.44 * top["fta"])).where(lambda s: s > 0)
    top["lg_ts"] = top["season"].map(lg_ts)
    top["rel"] = top["ts"] - top["lg_ts"]
    top["ppg"] = top["pts"] / top["gp"]
    top = top.dropna(subset=["rel"])
    cols = ["season", "abbreviation", "player_name", "gp", "ppg", "ts", "lg_ts", "rel"]
    return top[[c for c in cols if c in top]].sort_values("rel", ascending=False).reset_index(drop=True)

# ===== 12/15 新增：籃板（複製下面全部，貼在你的 season_stats.py 最後面）=====


def rebound_table(t):
    """籃板（12/15）：本季每隊的進攻籃板率、防守籃板率，比聯盟平均多幾個百分點、30 隊第幾。t＝team_table 的結果。"""
    need = {"abbreviation", "g", "oreb", "dreb", "o_oreb", "o_dreb"}
    if t is None or t.empty or not need <= set(t.columns):
        return pd.DataFrame()
    d = t.copy()
    # 進攻籃板率：自己投不進的球，搶回來幾成（＝給自己第二次機會）
    d["oreb_pct"] = d["oreb"] / (d["oreb"] + d["o_dreb"]).where(lambda s: s > 0)
    # 防守籃板率：對手投不進的球，被我們搶下幾成（＝不給對手第二次機會）
    d["dreb_pct"] = d["dreb"] / (d["dreb"] + d["o_oreb"]).where(lambda s: s > 0)
    lg_o = d["oreb"].sum() / (d["oreb"].sum() + d["o_dreb"].sum())   # 全聯盟加總
    lg_d = d["dreb"].sum() / (d["dreb"].sum() + d["o_oreb"].sum())
    d["lg_oreb"], d["lg_dreb"] = lg_o, lg_d
    d["oreb_rel"] = (d["oreb_pct"] - lg_o) * 100                         # 比聯盟平均多幾個百分點
    d["dreb_rel"] = (d["dreb_pct"] - lg_d) * 100
    d["rk_oreb"] = d["oreb_pct"].rank(ascending=False, method="min")    # 1＝搶最多
    d["rk_dreb"] = d["dreb_pct"].rank(ascending=False, method="min")
    d["second"] = (d["oreb"] - d["o_oreb"]) / d["g"]                     # 每場比對手多搶幾個進攻籃板
    keep = ["abbreviation", "g", "oreb_pct", "dreb_pct", "lg_oreb", "lg_dreb", "oreb_rel", "dreb_rel",
            "rk_oreb", "rk_dreb", "second"] + [c for c in ["win_pct", "champ_idx"] if c in d]
    return d[keep].reset_index(drop=True)


def _lg_reb(league):
    """league_team_seasons 例行賽的進攻、防守籃板率，加上同一季 30 隊裡第幾名（1＝最好）"""
    if league is None or league.empty or not {"oreb_pct", "dreb_pct"} <= set(league.columns):
        return pd.DataFrame()
    lg = league[league["season_type"] == "Regular Season"].copy()
    for c in ["oreb_pct", "dreb_pct", "w", "gp", "team_id"]:
        if c in lg:
            lg[c] = pd.to_numeric(lg[c], errors="coerce")
    lg = lg.dropna(subset=["oreb_pct", "dreb_pct"])
    lg["rk_oreb"] = lg.groupby("season")["oreb_pct"].rank(ascending=False, method="min")
    lg["rk_dreb"] = lg.groupby("season")["dreb_pct"].rank(ascending=False, method="min")
    lg["win_pct"] = lg["w"] / lg["gp"].where(lg["gp"] > 0)
    return lg


def champ_rebound_ranks(league, champs):
    """歷屆冠軍奪冠那季（例行賽）的進攻籃板率、防守籃板率，在同一季 30 隊裡排第幾。一位冠軍一列。"""
    lg = _lg_reb(league)
    if lg.empty or champs is None or champs.empty:
        return pd.DataFrame()
    c = champs[["season", "team_id"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = lg.merge(c, on=["season", "team_id"])
    cols = ["season", "abbreviation", "rk_oreb", "rk_dreb", "win_pct"]
    return out[[x for x in cols if x in out]].sort_values("season").reset_index(drop=True)


def rebound_win_split(league, side="dreb", k=5):
    """驗證用：歷年 30 隊裡，這一種籃板率同季前 k 名和後 k 名的球隊，平均勝率各多少。回傳 (前 k 名, 後 k 名, 幾季)。"""
    lg = _lg_reb(league)
    if lg.empty:
        return float("nan"), float("nan"), 0
    n = lg.groupby("season")[f"rk_{side}"].transform("max")
    top = lg[lg[f"rk_{side}"] <= k]["win_pct"].mean()
    bot = lg[lg[f"rk_{side}"] > n - k]["win_pct"].mean()
    return float(top), float(bot), int(lg["season"].nunique())

# ===== 12/16 新增：輸在哪裡（四因子）（複製下面全部，貼在你的 season_stats.py 最後面）=====

# 四因子：（名稱, 欄位, 數字越大越好?）
FOUR_FACTORS = [
    ("投籃", "efg", True),      # 有效命中率：三分球多算半顆
    ("失誤", "tovr", False),    # 失誤率：每一個回合有幾成是失誤丟掉的（越低越好）
    ("進攻籃板", "orbr", True),  # 進攻籃板率：自己投不進的球，搶回來幾成
    ("罰球", "ftr", True),      # 罰球得分率：每出手一次，換到幾顆罰球進球
]


def four_factor_games(tg):
    """四因子（12/16）：每一場、每一隊和對手比四件事（投籃、失誤、進攻籃板、罰球），看這一項有沒有贏過對手。
    回傳一隊一場一列；beat_投籃 等欄位：1＝這一項贏過對手、0＝輸給對手、0.5＝打平。只看例行賽、已打完的比賽。"""
    if tg is None or tg.empty:
        return pd.DataFrame()
    d = _num(tg, NUM)
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d.dropna(subset=["wl"])
    d = d[d["fga"] > 0]
    if d.empty:
        return pd.DataFrame()
    d = d.copy()
    poss = d["fga"] - d["oreb"] + d["tov"] + 0.44 * d["fta"]            # 回合數（和 team_table 同一個估算公式）
    d["efg"] = (d["fgm"] + 0.5 * d["fg3m"]) / d["fga"]
    d["tovr"] = d["tov"] / poss.where(poss > 0)
    d["ftr"] = d["ftm"] / d["fga"]
    # 同一個 game_id 的另一隊＝對手
    keep = ["game_id", "team_id", "abbreviation", "oreb", "dreb", "efg", "tovr", "ftr"]
    o = d[keep].rename(columns={c: f"o_{c}" for c in keep if c != "game_id"})
    m = d.merge(o, on="game_id")
    m = m[m["team_id"] != m["o_team_id"]].copy()
    m["orbr"] = m["oreb"] / (m["oreb"] + m["o_dreb"]).where(lambda s: s > 0)
    m["o_orbr"] = m["o_oreb"] / (m["o_oreb"] + m["dreb"]).where(lambda s: s > 0)
    for name, col, up in FOUR_FACTORS:
        diff = (m[col] - m[f"o_{col}"]) * (1 if up else -1)               # 正數＝這一項比對手好
        m[f"beat_{name}"] = np.where(diff > 1e-9, 1.0, np.where(diff < -1e-9, 0.0, 0.5))
    m["win"] = (m["wl"] == "W").astype(int)
    return m.reset_index(drop=True)


def loss_factors(m):
    """每隊一列：輸球的比賽裡，四件事各輸給對手幾場；「投籃贏了還是輸球」幾場、那幾場最常輸在哪一項。
    m＝four_factor_games 的結果。"""
    if m is None or m.empty:
        return pd.DataFrame()
    names = [n for n, _, _ in FOUR_FACTORS]
    L = m[m["win"] == 0].copy()
    for n in names:
        L[f"lost_{n}"] = (L[f"beat_{n}"] == 0).astype(int)                # 1＝這一項輸給對手
    out = m.groupby("abbreviation").agg(g=("win", "size"), w=("win", "sum"))
    out = out.join(L.groupby("abbreviation").agg(n_l=("win", "size"), **{f"lost_{n}": (f"lost_{n}", "sum") for n in names}))
    out = out.fillna(0)
    out["shoot_share"] = out["lost_投籃"] / out["n_l"].where(out["n_l"] > 0)  # 輸球時，投籃也輸的比例
    # 投籃沒輸、還是輸球的比賽：輸在哪一項最多
    S = L[L["beat_投籃"] > 0]
    out["n_odd"] = S.groupby("abbreviation").size().reindex(out.index).fillna(0)
    rest = [n for n in names if n != "投籃"]
    if len(S):
        cnt = S.groupby("abbreviation")[[f"lost_{n}" for n in rest]].sum()
        out["odd_main"] = cnt.idxmax(axis=1).str.replace("lost_", "", regex=False).reindex(out.index)
        out["odd_main_n"] = cnt.max(axis=1).reindex(out.index)
    else:
        out["odd_main"], out["odd_main_n"] = None, 0
    return out.reset_index()


def winner_factor_share(m):
    """全聯盟：贏的那一隊，四件事各有幾成也贏過對手（打平算一半）。回傳 Series：名稱 → 比例"""
    if m is None or m.empty:
        return pd.Series(dtype=float)
    W = m[m["win"] == 1]
    return pd.Series({n: W[f"beat_{n}"].mean() for n, _, _ in FOUR_FACTORS})


def champ_loss_drop(wl, champs):
    """歷屆冠軍（例行賽）輸球時，四件事各掉多少：（贏球場平均 − 輸球場平均）÷ 一場正常起伏（標準差），取冠軍的中位數。
    和冠軍故事「贏球與輸球」同一個算法。wl＝team_wl_splits_mv。回傳 (Series：名稱 → 幾倍正常起伏（正數＝輸球時比較差）, 冠軍人數)"""
    if wl is None or wl.empty or champs is None or champs.empty:
        return pd.Series(dtype=float), 0
    cols = {"投籃": ("ts", True), "失誤": ("tov", False), "進攻籃板": ("oreb", True), "罰球": ("fta_rate", True)}
    d = wl[wl["season_type"] == "Regular Season"].copy()
    for c, _ in cols.values():
        for x in (c, f"sd_{c}"):
            d[x] = pd.to_numeric(d[x], errors="coerce")
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c_ = champs[["season", "team_id"]].copy()
    c_["team_id"] = pd.to_numeric(c_["team_id"], errors="coerce")
    d = d.merge(c_, on=["season", "team_id"])
    w = d[d["wl"] == "W"].set_index(["season", "team_id"])
    l_ = d[d["wl"] == "L"].set_index(["season", "team_id"])
    out = {}
    for n, (c, up) in cols.items():
        z = (w[c] - l_[c]) / w[f"sd_{c}"].where(w[f"sd_{c}"] > 0) * (1 if up else -1)
        out[n] = z.dropna().median()
    return pd.Series(out).dropna(), int(len(w.index.intersection(l_.index)))

# ===== 三節打完：落後還贏得回來嗎（本季故事 2026-12-17）=====
def _periods(s):
    """把「28,30,25,27」這種每節得分的文字換成數字串列；讀不懂就回傳空串列。"""
    try:
        return [int(float(x)) for x in str(s).split(",") if x.strip() != ""]
    except ValueError:
        return []


def third_quarter_turns(flow):
    """三節打完（12/17）：每隊本季例行賽三節打完落後幾場、最後逆轉贏了幾場；三節打完領先幾場、最後被逆轉輸了幾場。
    flow＝pbp_game_flow（一場一列，home_periods／away_periods＝每節得分）。回傳 (每隊一列的表, 每場兩列的明細)。"""
    if flow is None or flow.empty or "home_periods" not in flow:
        return pd.DataFrame(), pd.DataFrame()
    f = flow.copy()
    if "season_type" in f:
        f = f[f["season_type"] == "Regular Season"]
    if "score_check" in f:                       # 逐回合比分和官方對不上的比賽不算
        f = f[f["score_check"].map(lambda v: str(v).strip().lower() not in ("false", "f", "0"))]
    rows = []
    for _, r in f.iterrows():
        hp, ap = _periods(r.get("home_periods")), _periods(r.get("away_periods"))
        if len(hp) < 4 or len(ap) < 4:           # 四節還沒齊（資料不完整）就不算
            continue
        h3, a3 = sum(hp[:3]), sum(ap[:3])        # 三節打完的比分
        hf, af = sum(hp), sum(ap)                # 最後比分（含延長賽）
        if hf == af:
            continue
        for team, opp, lead, win, home in [(r["home_abbr"], r["away_abbr"], h3 - a3, hf > af, True),
                                           (r["away_abbr"], r["home_abbr"], a3 - h3, af > hf, False)]:
            rows.append({"game_id": r.get("game_id"), "game_date": r.get("game_date"), "abbreviation": team,
                         "opp": opp, "lead3": lead, "win": int(win), "home": home})
    G = pd.DataFrame(rows)
    if G.empty:
        return pd.DataFrame(), G
    G["behind"] = G["lead3"] < 0
    G["ahead"] = G["lead3"] > 0
    G["comeback"] = G["behind"] & (G["win"] == 1)     # 三節落後、最後贏了
    G["blown"] = G["ahead"] & (G["win"] == 0)         # 三節領先、最後輸了
    out = G.groupby("abbreviation").agg(
        n=("win", "size"), n_behind=("behind", "sum"), cw=("comeback", "sum"),
        n_ahead=("ahead", "sum"), blown=("blown", "sum")).reset_index()
    out["comeback_pct"] = out["cw"] / out["n_behind"].where(out["n_behind"] > 0)
    out["hold_pct"] = (out["n_ahead"] - out["blown"]) / out["n_ahead"].where(out["n_ahead"] > 0)
    big = G[G["comeback"]].groupby("abbreviation")["lead3"].min().mul(-1)    # 逆轉過最多落後幾分
    out["big_cb"] = out["abbreviation"].map(big)
    return out, G


def comeback_by_deficit(G):
    """全聯盟：三節打完落後 1～5 分、6～10 分、超過 10 分，最後逆轉的比例（每一場只看落後的那一隊）。"""
    if G is None or G.empty:
        return pd.DataFrame()
    b = G[G["behind"]].copy()
    b["grp"] = pd.cut(-b["lead3"], [0, 5, 10, 999], labels=["落後 1～5 分", "落後 6～10 分", "落後超過 10 分"])
    return b.groupby("grp", observed=False)["win"].agg(["size", "mean"]).reset_index()


def champ_series_behind(tgh, champs):
    """歷屆冠軍季後賽的每一個系列賽（12/17）：中途有沒有落後過（例如 0 比 1、1 比 2）。
    tgh＝team_games 加上 games 的日期與球季（和 champ_home_road 同一份）。回傳一個系列賽一列。"""
    if tgh is None or tgh.empty or champs is None or champs.empty or "matchup" not in tgh:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Playoffs"].copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"]).dropna(subset=["game_date"])
    if d.empty:
        return pd.DataFrame()
    d = d.sort_values(["season", "game_date"])
    d["opp"] = d["matchup"].astype(str).str.split().str[-1]
    d["win"] = (d["wl"] == "W").astype(int)
    d["lose"] = 1 - d["win"]
    d["rnd"] = (d["opp"] != d.groupby("season")["opp"].shift()).groupby(d["season"]).cumsum()   # 對手換了＝下一輪
    k = ["season", "rnd"]
    d["behind"] = d.groupby(k)["lose"].cumsum() > d.groupby(k)["win"].cumsum()   # 這一場打完，系列賽是落後的
    s = (d.groupby(["season", "abbreviation", "rnd", "opp"])
         .agg(w=("win", "sum"), l=("lose", "sum"), behind=("behind", "any")).reset_index())
    return s[s["w"] == 4].reset_index(drop=True)


# ===== 第四節淨勝分：誰靠收尾贏球（本季故事 2026-12-18）=====
def quarter_margins(flow):
    """第四節淨勝分（12/18）：每隊本季例行賽每一節平均贏或輸對手幾分，以及第四節和前三節的差。
    flow＝pbp_game_flow（一場一列，home_periods／away_periods＝每節得分）。回傳 (每隊一列的表, 每場兩列的明細)；延長賽不算。"""
    if flow is None or flow.empty or "home_periods" not in flow:
        return pd.DataFrame(), pd.DataFrame()
    f = flow.copy()
    if "season_type" in f:
        f = f[f["season_type"] == "Regular Season"]
    if "score_check" in f:                       # 逐回合比分和官方對不上的比賽不算
        f = f[f["score_check"].map(lambda v: str(v).strip().lower() not in ("false", "f", "0"))]
    rows = []
    for _, r in f.iterrows():
        hp, ap = _periods(r.get("home_periods")), _periods(r.get("away_periods"))
        if len(hp) < 4 or len(ap) < 4:           # 四節還沒齊就不算
            continue
        for team, opp, mine, theirs in [(r["home_abbr"], r["away_abbr"], hp, ap), (r["away_abbr"], r["home_abbr"], ap, hp)]:
            row = {"game_id": r.get("game_id"), "game_date": r.get("game_date"), "abbreviation": team, "opp": opp}
            for i in range(4):
                row[f"q{i + 1}"] = mine[i] - theirs[i]          # 這一節我贏（正）或輸（負）幾分
                row[f"tot{i + 1}"] = mine[i] + theirs[i]        # 這一節兩隊合計得幾分
            rows.append(row)
    G = pd.DataFrame(rows)
    if G.empty:
        return pd.DataFrame(), G
    G["first3"] = G[["q1", "q2", "q3"]].sum(axis=1)
    out = G.groupby("abbreviation").agg(
        n=("q4", "size"), q1=("q1", "mean"), q2=("q2", "mean"), q3=("q3", "mean"), q4=("q4", "mean"),
        first3=("first3", "mean")).reset_index()
    out["first3_per_q"] = out["first3"] / 3                      # 前三節「每一節」平均淨勝分，才能和第四節一對一比
    out["q4_edge"] = out["q4"] - out["first3_per_q"]             # 正數＝第四節比前面更會贏
    return out, G


# ===== 大領先守得住嗎（本季故事 2026-12-19）=====
def lead_holds(flow, big=15):
    """大領先守得住嗎（12/19）：每隊本季例行賽裡「這場曾經領先 big 分以上」的比賽，最後贏了幾場、只贏 5 分以內幾場、輸了幾場。
    flow＝pbp_game_flow（home_max_lead／away_max_lead＝這場最多領先幾分）。回傳 (每隊一列的表, 每場一列的明細)。"""
    need = ("home_max_lead", "away_max_lead", "home_pts", "away_pts", "home_abbr", "away_abbr")
    if flow is None or flow.empty or any(c not in flow for c in need):
        return pd.DataFrame(), pd.DataFrame()
    f = flow.copy()
    if "season_type" in f:
        f = f[f["season_type"] == "Regular Season"]
    if "score_check" in f:                       # 逐回合比分和官方對不上的比賽不算
        f = f[f["score_check"].map(lambda v: str(v).strip().lower() not in ("false", "f", "0"))]
    rows = []
    for _, r in f.iterrows():
        hp, ap = pd.to_numeric(r["home_pts"], errors="coerce"), pd.to_numeric(r["away_pts"], errors="coerce")
        hl, al = pd.to_numeric(r["home_max_lead"], errors="coerce"), pd.to_numeric(r["away_max_lead"], errors="coerce")
        if pd.isna(hp) or pd.isna(ap) or pd.isna(hl) or pd.isna(al) or hp == ap:
            continue
        for team, opp, lead, margin in [(r["home_abbr"], r["away_abbr"], hl, hp - ap), (r["away_abbr"], r["home_abbr"], al, ap - hp)]:
            rows.append({"game_id": r.get("game_id"), "game_date": r.get("game_date"), "abbreviation": team, "opp": opp,
                         "max_lead": int(lead), "margin": int(margin), "win": int(margin > 0)})
    G = pd.DataFrame(rows)
    if G.empty:
        return pd.DataFrame(), G
    G["big"] = G["max_lead"] >= big
    G["close_win"] = (G["win"] == 1) & (G["margin"] <= 5)        # 贏了，但只贏 5 分以內＝差點被追上
    G["blown"] = (G["big"]) & (G["win"] == 0)                    # 曾經領先很多卻輸球
    B = G[G["big"]]
    out = G.groupby("abbreviation").agg(n=("win", "size")).reset_index()
    agg = B.groupby("abbreviation").agg(n_big=("win", "size"), won=("win", "sum"), close=("close_win", "sum"),
                                        lost=("blown", "sum")).reset_index()
    out = out.merge(agg, on="abbreviation", how="left")
    for c in ("n_big", "won", "close", "lost"):
        out[c] = out[c].fillna(0).astype(int)
    out["hold_pct"] = out["won"] / out["n_big"].where(out["n_big"] > 0)      # 沒有大領先過的隊分母是 0，先留空白
    bl = G[G["blown"]].groupby("abbreviation")["max_lead"].max()
    out["worst_blown"] = out["abbreviation"].map(bl)                         # 輸球那場最多領先幾分
    return out, G


def prediction_hits(preds, tg):
    """預測準不準（12/20）：每場比賽賽前預測看好的一方，最後有沒有贏？回傳 (每隊一列, 每場一列)。
    preds＝recap_predictions（p_home＝主隊勝率）；tg＝recap_team_games（用來確認比賽已打完、誰贏）。
    p_home 剛好 0.5 的比賽沒有「看好的一方」，不算；資料不夠時回傳兩張空表格。"""
    if preds is None or preds.empty or tg is None or tg.empty:
        return pd.DataFrame(), pd.DataFrame()
    if any(c not in preds for c in ("game_id", "home_abbr", "away_abbr", "p_home")):
        return pd.DataFrame(), pd.DataFrame()
    p = preds.dropna(subset=["home_abbr", "away_abbr"]).copy()
    p["p_home"] = pd.to_numeric(p["p_home"], errors="coerce")
    p = p.dropna(subset=["p_home"]).drop_duplicates("game_id")
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"])[["game_id", "abbreviation", "wl"]]
    home_win = d.merge(p[["game_id", "home_abbr"]], left_on=["game_id", "abbreviation"], right_on=["game_id", "home_abbr"])
    home_win = home_win.assign(home_won=home_win["wl"] == "W")[["game_id", "home_won"]]
    g = p.merge(home_win, on="game_id", how="inner")           # 只留已經打完的比賽
    g = g[g["p_home"] != 0.5]
    if g.empty:
        return pd.DataFrame(), pd.DataFrame()
    g["fav"] = g["home_abbr"].where(g["p_home"] > 0.5, g["away_abbr"])      # 賽前看好的一隊
    g["dog"] = g["away_abbr"].where(g["p_home"] > 0.5, g["home_abbr"])
    g["fav_p"] = g["p_home"].where(g["p_home"] > 0.5, 1 - g["p_home"])      # 看好的一隊的勝率（0.5～1）
    g["hit"] = (g["p_home"] > 0.5) == g["home_won"]
    G = g[["game_id", "game_date", "home_abbr", "away_abbr", "fav", "dog", "fav_p", "hit"]].reset_index(drop=True)
    # 一場拆成兩列（兩隊各算一次），再算每隊相關的比賽猜中幾場
    two = pd.concat([G.assign(abbreviation=G["home_abbr"]), G.assign(abbreviation=G["away_abbr"])])
    two["is_fav"] = two["abbreviation"] == two["fav"]
    two["upset_win"] = (~two["is_fav"]) & (~two["hit"])          # 不被看好卻贏了
    two["upset_loss"] = two["is_fav"] & (~two["hit"])            # 被看好卻輸了
    Q = two.groupby("abbreviation").agg(n=("hit", "size"), right=("hit", "sum"), upset_win=("upset_win", "sum"),
                                        upset_loss=("upset_loss", "sum")).reset_index()
    Q["hit_pct"] = Q["right"] / Q["n"]
    return Q.sort_values(["hit_pct", "n"], ascending=False).reset_index(drop=True), G


# ===== 第一節起跑：第一節就領先，最後贏幾成（本季故事 2026-12-21）=====
def fast_starts(flow, big=10):
    """第一節起跑（12/21）：每隊本季例行賽第一節打完領先幾場、領先的那些場最後贏幾場。
    flow＝pbp_game_flow（一場一列，home_periods／away_periods＝每節得分）。回傳 (每隊一列的表, 每場兩列的明細)。"""
    if flow is None or flow.empty or "home_periods" not in flow or "away_periods" not in flow:
        return pd.DataFrame(), pd.DataFrame()
    f = flow.copy()
    if "season_type" in f:
        f = f[f["season_type"] == "Regular Season"]
    if "score_check" in f:                       # 逐回合比分和官方對不上的比賽不算
        f = f[f["score_check"].map(lambda v: str(v).strip().lower() not in ("false", "f", "0"))]
    rows = []
    for _, r in f.iterrows():
        hp, ap = _periods(r.get("home_periods")), _periods(r.get("away_periods"))
        if len(hp) < 4 or len(ap) < 4 or sum(hp) == sum(ap):     # 四節沒齊、或分不出輸贏就不算
            continue
        for team, opp, mine, theirs in [(r["home_abbr"], r["away_abbr"], hp, ap), (r["away_abbr"], r["home_abbr"], ap, hp)]:
            rows.append({"game_id": r.get("game_id"), "game_date": r.get("game_date"), "abbreviation": team,
                         "opp": opp, "lead1": mine[0] - theirs[0], "win": int(sum(mine) > sum(theirs))})
    G = pd.DataFrame(rows)
    if G.empty:
        return pd.DataFrame(), G
    G["ahead"] = G["lead1"] > 0                  # 第一節打完領先（平手不算領先）
    G["behind"] = G["lead1"] < 0
    G["big"] = G["lead1"] >= big                 # 第一節就領先很多
    G["ahead_win"] = (G["ahead"] & (G["win"] == 1)).astype(int)
    G["behind_win"] = (G["behind"] & (G["win"] == 1)).astype(int)
    out = G.groupby("abbreviation").agg(
        n=("win", "size"), n_ahead=("ahead", "sum"), ahead_w=("ahead_win", "sum"),
        n_behind=("behind", "sum"), behind_w=("behind_win", "sum"), q1=("lead1", "mean")).reset_index()
    out["ahead_pct"] = out["n_ahead"] / out["n"]                                   # 幾成的比賽第一節領先
    out["hold_pct"] = out["ahead_w"] / out["n_ahead"].where(out["n_ahead"] > 0)    # 領先之後贏幾成
    return out, G


# ===== 第四節的功勞（本季故事 2026-12-22）=====
def q4_sources(flow):
    """第四節的功勞（12/22）：把每隊「第四節平均淨勝分」拆成兩半——第四節得分比全聯盟平均多幾分（進攻），
    和第四節失分比全聯盟平均少幾分（守備）；兩半加起來剛好等於第四節淨勝分。
    flow＝pbp_game_flow（一場一列，home_periods／away_periods＝每節得分）。回傳 (每隊一列的表, 每場兩列的明細, 全聯盟第四節每隊平均得分)；延長賽不算。"""
    empty = pd.DataFrame()
    if flow is None or flow.empty or "home_periods" not in flow or "away_periods" not in flow:
        return empty, empty, None
    f = flow.copy()
    if "season_type" in f:
        f = f[f["season_type"] == "Regular Season"]
    if "score_check" in f:                       # 逐回合比分和官方對不上的比賽不算
        f = f[f["score_check"].map(lambda v: str(v).strip().lower() not in ("false", "f", "0"))]
    rows = []
    for _, r in f.iterrows():
        hp, ap = _periods(r.get("home_periods")), _periods(r.get("away_periods"))
        if len(hp) < 4 or len(ap) < 4:           # 四節還沒齊就不算
            continue
        for team, opp, mine, theirs in [(r["home_abbr"], r["away_abbr"], hp, ap), (r["away_abbr"], r["home_abbr"], ap, hp)]:
            rows.append({"game_id": r.get("game_id"), "game_date": r.get("game_date"), "abbreviation": team, "opp": opp,
                         "q4_for": mine[3], "q4_against": theirs[3]})
    G = pd.DataFrame(rows)
    if G.empty:
        return empty, G, None
    lg = float(G["q4_for"].mean())               # 每場每隊第四節平均得分；一場拆兩列，所以得分和失分的全聯盟平均一樣
    G["q4"] = G["q4_for"] - G["q4_against"]
    out = G.groupby("abbreviation").agg(
        n=("q4", "size"), q4_for=("q4_for", "mean"), q4_against=("q4_against", "mean"), q4=("q4", "mean")).reset_index()
    out["off_edge"] = out["q4_for"] - lg         # 正數＝第四節得分比平均多
    out["def_edge"] = lg - out["q4_against"]     # 正數＝第四節失分比平均少
    return out, G, lg


# ===== 12/23 新增：客場之旅（複製下面全部，貼在你的 season_stats.py 最後面）=====
def _road_trip_rows(d, keys):
    """客場之旅（12/23）的底層：把每隊的客場比賽分成「一趟一趟」，標出這是這一趟的第幾場、這一趟共幾場。
    d＝已經排好日期、有 home（True/False）和 win（1/0）兩欄；keys＝用哪幾欄分隊（本季是縮寫，歷屆冠軍是球季＋縮寫）。
    做法：同一隊依日期往下數，每打一場主場，「趟數」就加 1；客場比賽連在一起（中間沒有主場）就是同一趟。"""
    d = d.copy()
    d["trip"] = d.groupby(keys)["home"].cumsum()
    r = d[~d["home"]].copy()
    r["trip_game"] = r.groupby(keys + ["trip"]).cumcount() + 1
    r["trip_len"] = r.groupby(keys + ["trip"])["trip_game"].transform("max")
    return r


def road_trips(tg):
    """客場之旅（12/23）：連續在外面打，打到第幾場會累？
    回傳 (by_n, teams)：by_n＝全聯盟「這一趟的第 1、2、3、4 場以後」各贏幾場；teams＝每隊前兩場、第 3 場以後、最長一趟的戰績。
    只看已打完的例行賽；延期補賽照實際比賽日期排。"""
    if tg is None or tg.empty or "is_home" not in tg or "wl" not in tg or "abbreviation" not in tg:
        return pd.DataFrame(), pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy()
    if d.empty:
        return pd.DataFrame(), pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    d = d.sort_values(["abbreviation"] + [c for c in ("game_date", "game_id") if c in d])
    r = _road_trip_rows(d, ["abbreviation"])
    if r.empty:
        return pd.DataFrame(), pd.DataFrame()
    r["bin"] = r["trip_game"].clip(upper=4)
    by_n = r.groupby("bin")["win"].agg(w="sum", g="size").reset_index()
    by_n["pct"] = by_n["w"] / by_n["g"]
    rows = []
    for abbr, x in r.groupby("abbreviation"):
        early, late = x[x["trip_game"] <= 2], x[x["trip_game"] >= 3]
        trips = x.groupby("trip").agg(n=("trip_game", "max"), w=("win", "sum"))
        best = trips.sort_values(["n", "w"]).iloc[-1]                # 最長的一趟（一樣長就取贏得多的）
        rows.append({"abbreviation": abbr, "road_g": len(x), "road_w": int(x["win"].sum()),
                     "early_g": len(early), "early_w": int(early["win"].sum()),
                     "late_g": len(late), "late_w": int(late["win"].sum()),
                     "trips": len(trips), "longest": int(best["n"]), "long_w": int(best["w"])})
    teams = pd.DataFrame(rows)
    teams["early_pct"] = teams["early_w"] / teams["early_g"].where(teams["early_g"] > 0)
    teams["late_pct"] = teams["late_w"] / teams["late_g"].where(teams["late_g"] > 0)
    return by_n, teams


def champ_road_trips(tgh, champs):
    """歷屆冠軍奪冠那一季例行賽：客場連戰「前兩場」和「第 3 場以後」各贏幾成。
    tgh＝team_games 加上 games 的日期與球季；整季場數不到 40 的球季（資料不完整）不算。"""
    if tgh is None or tgh.empty or champs is None or champs.empty or "is_home" not in tgh:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].dropna(subset=["wl"]).copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"])
    if d.empty:
        return pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    d = d.sort_values(["season", "abbreviation", "game_date", "game_id"])
    full = d.groupby(["season", "abbreviation"])["win"].size()
    r = _road_trip_rows(d, ["season", "abbreviation"])
    rows = []
    for (season, abbr), x in r.groupby(["season", "abbreviation"]):
        if full.get((season, abbr), 0) < 40:
            continue
        e, l = x[x["trip_game"] <= 2], x[x["trip_game"] >= 3]
        rows.append({"season": season, "abbreviation": abbr, "early_g": len(e), "early_w": int(e["win"].sum()),
                     "late_g": len(l), "late_w": int(l["win"].sum())})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["early_pct"] = out["early_w"] / out["early_g"].where(out["early_g"] > 0)
    out["late_pct"] = out["late_w"] / out["late_g"].where(out["late_g"] > 0)
    return out.sort_values("season").reset_index(drop=True)


# ===== 12/24 新增：主場連戰 =====
def _home_stand_rows(d, keys):
    """主場連戰（12/24）的底層：把每隊的主場比賽分成「一段一段」，標出這是這一段的第幾場、這一段共幾場。
    d＝已經排好日期、有 home（True/False）和 win（1/0）兩欄；keys＝用哪幾欄分隊（本季是縮寫，歷屆冠軍是球季＋縮寫）。
    做法和客場之旅相反：同一隊依日期往下數，每打一場客場，「段數」就加 1；主場比賽連在一起（中間沒有客場）就是同一段。"""
    d = d.copy()
    d["stand"] = (~d["home"]).astype(int).groupby([d[k] for k in keys]).cumsum()
    r = d[d["home"]].copy()
    r["stand_game"] = r.groupby(keys + ["stand"]).cumcount() + 1
    r["stand_len"] = r.groupby(keys + ["stand"])["stand_game"].transform("max")
    return r


def home_stands(tg):
    """主場連戰（12/24）：連續在家打，打到第幾場主場優勢會變小？
    回傳 (by_n, teams)：by_n＝全聯盟「這一段的第 1、2、3、4 場以後」主隊各贏幾場；teams＝每隊前兩場、第 3 場以後、最長一段的戰績。
    只看已打完的例行賽；延期補賽照實際比賽日期排。"""
    if tg is None or tg.empty or "is_home" not in tg or "wl" not in tg or "abbreviation" not in tg:
        return pd.DataFrame(), pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy()
    if d.empty:
        return pd.DataFrame(), pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    d = d.sort_values(["abbreviation"] + [c for c in ("game_date", "game_id") if c in d])
    r = _home_stand_rows(d, ["abbreviation"])
    if r.empty:
        return pd.DataFrame(), pd.DataFrame()
    r["bin"] = r["stand_game"].clip(upper=4)
    by_n = r.groupby("bin")["win"].agg(w="sum", g="size").reset_index()
    by_n["pct"] = by_n["w"] / by_n["g"]
    rows = []
    for abbr, x in r.groupby("abbreviation"):
        early, late = x[x["stand_game"] <= 2], x[x["stand_game"] >= 3]
        stands = x.groupby("stand").agg(n=("stand_game", "max"), w=("win", "sum"))
        best = stands.sort_values(["n", "w"]).iloc[-1]                # 最長的一段（一樣長就取贏得多的）
        rows.append({"abbreviation": abbr, "home_g": len(x), "home_w": int(x["win"].sum()),
                     "early_g": len(early), "early_w": int(early["win"].sum()),
                     "late_g": len(late), "late_w": int(late["win"].sum()),
                     "stands": len(stands), "longest": int(best["n"]), "long_w": int(best["w"])})
    teams = pd.DataFrame(rows)
    teams["early_pct"] = teams["early_w"] / teams["early_g"].where(teams["early_g"] > 0)
    teams["late_pct"] = teams["late_w"] / teams["late_g"].where(teams["late_g"] > 0)
    return by_n, teams


def champ_home_stands(tgh, champs):
    """歷屆冠軍奪冠那一季例行賽：主場連戰「前兩場」和「第 3 場以後」各贏幾成。
    tgh＝team_games 加上 games 的日期與球季；整季場數不到 40 的球季（資料不完整）不算。"""
    if tgh is None or tgh.empty or champs is None or champs.empty or "is_home" not in tgh:
        return pd.DataFrame()
    d = tgh[tgh["season_type"] == "Regular Season"].dropna(subset=["wl"]).copy()
    d["team_id"] = pd.to_numeric(d["team_id"], errors="coerce")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c, on=["season", "team_id"])
    if d.empty:
        return pd.DataFrame()
    d["home"] = _home_flag(d["is_home"])
    d["win"] = (d["wl"] == "W").astype(int)
    d = d.sort_values(["season", "abbreviation", "game_date", "game_id"])
    full = d.groupby(["season", "abbreviation"])["win"].size()
    r = _home_stand_rows(d, ["season", "abbreviation"])
    rows = []
    for (season, abbr), x in r.groupby(["season", "abbreviation"]):
        if full.get((season, abbr), 0) < 40:
            continue
        e, l = x[x["stand_game"] <= 2], x[x["stand_game"] >= 3]
        rows.append({"season": season, "abbreviation": abbr, "early_g": len(e), "early_w": int(e["win"].sum()),
                     "late_g": len(l), "late_w": int(l["win"].sum())})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["early_pct"] = out["early_w"] / out["early_g"].where(out["early_g"] > 0)
    out["late_pct"] = out["late_w"] / out["late_g"].where(out["late_g"] > 0)
    return out.sort_values("season").reset_index(drop=True)


def score_split(tg):
    """高比分 vs 低比分（12/25）：把本季每場比賽依「兩隊合計得分」切成高比分、低比分兩半，看每隊在哪一半比較會贏。
    回傳 (info, teams)：info＝{"cut": 合計得分的中位數, "games": 比賽場數}；teams＝每隊兩種比賽的戰績、場均合計得分。
    只看已打完的例行賽；合計剛好等於中位數的比賽不分到任何一邊。"""
    need = {"abbreviation", "game_id", "wl", "pts", "opp_pts"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return {}, pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl", "pts", "opp_pts"]).copy()
    for c in ["pts", "opp_pts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["pts", "opp_pts"])
    if d.empty:
        return {}, pd.DataFrame()
    d["total"] = d["pts"] + d["opp_pts"]
    cut = float(d.drop_duplicates("game_id")["total"].median())      # 一場比賽有兩列（兩隊），先去重再取中位數
    info = {"cut": cut, "games": int(d["game_id"].nunique())}
    d["win"] = (d["wl"] == "W").astype(int)
    avg = d.groupby("abbreviation")["total"].agg(g="size", avg_total="mean")
    x = d[d["total"] != cut].copy()
    x["high"] = x["total"] > cut
    rows = []
    for abbr, a in avg.iterrows():
        t = x[x["abbreviation"] == abbr]
        h, l = t[t["high"]], t[~t["high"]]
        rows.append({"abbreviation": abbr, "g": int(a["g"]), "avg_total": float(a["avg_total"]),
                     "high_g": len(h), "high_w": int(h["win"].sum()), "low_g": len(l), "low_w": int(l["win"].sum())})
    teams = pd.DataFrame(rows)
    teams["high_pct"] = teams["high_w"] / teams["high_g"].where(teams["high_g"] > 0)
    teams["low_pct"] = teams["low_w"] / teams["low_g"].where(teams["low_g"] > 0)
    teams["gap"] = teams["high_pct"] - teams["low_pct"]              # 正＝高比分的比賽比較會贏
    teams["rk_total"] = teams["avg_total"].rank(ascending=False, method="min")   # 1＝比賽最常打成高比分
    return info, teams


# ===== 12/26 新增：三分球對決（奪冠列車第 30 節）=====

def three_duel(tg):
    """三分球對決（12/26）：每場比賽比「誰投進的三分球比較多」，看每隊贏了三分球對決時勝率多少、輸了對決時勝率多少。
    同一個 game_id 的另一隊＝對手；只看已打完的例行賽；三分球投進數一樣多的比賽不分邊。
    回傳 (info, teams)：info＝全聯盟「贏對決／輸對決」的場數與勝率；teams＝每隊一列。"""
    need = {"game_id", "abbreviation", "wl", "fg3m"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return {}, pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl", "fg3m"])[["game_id", "abbreviation", "wl", "fg3m"]].copy()
    d["fg3m"] = pd.to_numeric(d["fg3m"], errors="coerce")
    d = d.dropna(subset=["fg3m"])
    opp = d[["game_id", "abbreviation", "fg3m"]].rename(columns={"abbreviation": "opp", "fg3m": "o_fg3m"})
    m = d.merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]].copy()               # 丟掉「自己配自己」，剩下的就是對手
    if m.empty:
        return {}, pd.DataFrame()
    m["win"] = (m["wl"] == "W").astype(int)
    m["diff"] = m["fg3m"] - m["o_fg3m"]                        # 正數＝這場自己投進比對手多
    won, lost = m[m["diff"] > 0], m[m["diff"] < 0]
    info = {"games": int(m["game_id"].nunique()), "won_g": len(won), "won_w": int(won["win"].sum()),
            "lost_g": len(lost), "lost_w": int(lost["win"].sum()), "tie_g": int((m["diff"] == 0).sum())}
    rows = []
    for abbr, t in m.groupby("abbreviation"):
        a, b = t[t["diff"] > 0], t[t["diff"] < 0]
        rows.append({"abbreviation": abbr, "g": len(t), "w": int(t["win"].sum()), "avg_diff": float(t["diff"].mean()),
                     "won_g": len(a), "won_w": int(a["win"].sum()), "lost_g": len(b), "lost_w": int(b["win"].sum())})
    teams = pd.DataFrame(rows)
    teams["won_pct"] = teams["won_w"] / teams["won_g"].where(teams["won_g"] > 0)
    teams["lost_pct"] = teams["lost_w"] / teams["lost_g"].where(teams["lost_g"] > 0)
    teams["rk_diff"] = teams["avg_diff"].rank(ascending=False, method="min")   # 1＝每場三分投進比對手多最多
    return info, teams


def champ_three_margin(league, champs):
    """歷屆冠軍奪冠那一季（例行賽）：每場三分球投進數比對手多幾顆，在同一季 30 隊裡排第幾（1＝最多）。一位冠軍一列。"""
    need = ["season", "season_type", "team_id", "fg3m", "opp_fg3m", "gp"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[d["gp"] > 0]
    d["margin"] = (d["fg3m"] - d["opp_fg3m"]) / d["gp"]
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk"] = by["margin"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out[["season", "abbreviation", "margin", "rk", "n_teams"]].sort_values("season").reset_index(drop=True)


# ===== 12/27 新增：失誤對決（奪冠列車第 31 節）=====

def turnover_duel(tg):
    """失誤對決（12/27）：每場比賽比「誰的失誤比對手少」，看每隊贏了對決（失誤比對手少）時勝率多少、輸了對決時勝率多少。
    同一個 game_id 的另一隊＝對手；只看已打完的例行賽；失誤數一樣多的比賽不分邊。
    回傳 (info, teams)：info＝全聯盟「贏對決／輸對決」的場數與勝率；teams＝每隊一列（avg_diff＝平均少失誤幾次，正數＝比對手少）。"""
    need = {"game_id", "abbreviation", "wl", "tov"}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return {}, pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl", "tov"])[["game_id", "abbreviation", "wl", "tov"]].copy()
    d["tov"] = pd.to_numeric(d["tov"], errors="coerce")
    d = d.dropna(subset=["tov"])
    opp = d[["game_id", "abbreviation", "tov"]].rename(columns={"abbreviation": "opp", "tov": "o_tov"})
    m = d.merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]].copy()               # 丟掉「自己配自己」，剩下的就是對手
    if m.empty:
        return {}, pd.DataFrame()
    m["win"] = (m["wl"] == "W").astype(int)
    m["diff"] = m["o_tov"] - m["tov"]                          # 正數＝這場自己的失誤比對手少
    won, lost = m[m["diff"] > 0], m[m["diff"] < 0]
    info = {"games": int(m["game_id"].nunique()), "won_g": len(won), "won_w": int(won["win"].sum()),
            "lost_g": len(lost), "lost_w": int(lost["win"].sum()), "tie_g": int((m["diff"] == 0).sum())}
    rows = []
    for abbr, t in m.groupby("abbreviation"):
        a, b = t[t["diff"] > 0], t[t["diff"] < 0]
        rows.append({"abbreviation": abbr, "g": len(t), "w": int(t["win"].sum()), "avg_diff": float(t["diff"].mean()),
                     "won_g": len(a), "won_w": int(a["win"].sum()), "lost_g": len(b), "lost_w": int(b["win"].sum())})
    teams = pd.DataFrame(rows)
    teams["won_pct"] = teams["won_w"] / teams["won_g"].where(teams["won_g"] > 0)
    teams["lost_pct"] = teams["lost_w"] / teams["lost_g"].where(teams["lost_g"] > 0)
    teams["rk_diff"] = teams["avg_diff"].rank(ascending=False, method="min")   # 1＝每場失誤比對手少最多
    return info, teams


def champ_tov_margin(league, champs):
    """歷屆冠軍奪冠那一季（例行賽）：每場失誤比對手少幾次，在同一季 30 隊裡排第幾（1＝少最多）。一位冠軍一列。"""
    need = ["season", "season_type", "team_id", "tov", "opp_tov", "gp"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[d["gp"] > 0]
    d["margin"] = (d["opp_tov"] - d["tov"]) / d["gp"]          # 正數＝自己的失誤比對手少
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk"] = by["margin"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out[["season", "abbreviation", "margin", "rk", "n_teams"]].sort_values("season").reset_index(drop=True)


# ===== 12/28 新增：助攻對決（奪冠列車第 32 節）=====

def _stat_duel(tg, col):
    """（內部用）通用對決：每場比 col 欄誰比較多，數字大的算贏對決；同一個 game_id 的另一隊＝對手；一樣多的比賽不分邊。
    回傳 (info, teams)，格式和 three_duel 一樣；diff 正數＝這場自己的 col 比對手多。"""
    need = {"game_id", "abbreviation", "wl", col}
    if tg is None or tg.empty or not need.issubset(tg.columns):
        return {}, pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl", col])[["game_id", "abbreviation", "wl", col]].copy()
    d[col] = pd.to_numeric(d[col], errors="coerce")
    d = d.dropna(subset=[col])
    opp = d[["game_id", "abbreviation", col]].rename(columns={"abbreviation": "opp", col: "o_val"})
    m = d.merge(opp, on="game_id")
    m = m[m["abbreviation"] != m["opp"]].copy()               # 丟掉「自己配自己」，剩下的就是對手
    if m.empty:
        return {}, pd.DataFrame()
    m["win"] = (m["wl"] == "W").astype(int)
    m["diff"] = m[col] - m["o_val"]
    won, lost = m[m["diff"] > 0], m[m["diff"] < 0]
    info = {"games": int(m["game_id"].nunique()), "won_g": len(won), "won_w": int(won["win"].sum()),
            "lost_g": len(lost), "lost_w": int(lost["win"].sum()), "tie_g": int((m["diff"] == 0).sum())}
    rows = []
    for abbr, t in m.groupby("abbreviation"):
        a, b = t[t["diff"] > 0], t[t["diff"] < 0]
        rows.append({"abbreviation": abbr, "g": len(t), "w": int(t["win"].sum()), "avg_diff": float(t["diff"].mean()),
                     "won_g": len(a), "won_w": int(a["win"].sum()), "lost_g": len(b), "lost_w": int(b["win"].sum())})
    teams = pd.DataFrame(rows)
    teams["won_pct"] = teams["won_w"] / teams["won_g"].where(teams["won_g"] > 0)
    teams["lost_pct"] = teams["lost_w"] / teams["lost_g"].where(teams["lost_g"] > 0)
    teams["rk_diff"] = teams["avg_diff"].rank(ascending=False, method="min")
    return info, teams


def assist_duel(tg):
    """助攻對決（12/28）：每場比賽比「誰的助攻比較多」，看每隊助攻比對手多時勝率多少、比對手少時勝率多少（avg_diff 正數＝每場多幾次助攻）。"""
    return _stat_duel(tg, "ast")


def champ_ast_rank(league, champs):
    """歷屆冠軍奪冠那一季（例行賽）：每場助攻數在同一季 30 隊裡排第幾（1＝最多）。歷年沒有對手助攻，所以只比自己的每場助攻。一位冠軍一列。"""
    need = ["season", "season_type", "team_id", "ast", "gp"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[d["gp"] > 0]
    d["margin"] = d["ast"] / d["gp"]                           # 每場助攻
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk"] = by["margin"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out[["season", "abbreviation", "margin", "rk", "n_teams"]].sort_values("season").reset_index(drop=True)


# ===== 12/29 新增：抄截對決（奪冠列車第 33 節）=====

def steal_duel(tg):
    """抄截對決（12/29）：每場比賽比「誰的抄截比較多」，看每隊抄截比對手多時勝率多少、比對手少時勝率多少（avg_diff 正數＝每場多幾次抄截）。"""
    return _stat_duel(tg, "stl")


def champ_stl_rank(league, champs):
    """歷屆冠軍奪冠那一季（例行賽）：每場抄截數在同一季 30 隊裡排第幾（1＝最多）。歷年沒有對手抄截，所以只比自己的每場抄截。一位冠軍一列。"""
    need = ["season", "season_type", "team_id", "stl", "gp"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[d["gp"] > 0]
    d["margin"] = d["stl"] / d["gp"]                           # 每場抄截
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk"] = by["margin"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out[["season", "abbreviation", "margin", "rk", "n_teams"]].sort_values("season").reset_index(drop=True)


# ===== 12/30 新增：阻攻對決（奪冠列車第 34 節）=====

def block_duel(tg):
    """阻攻對決（12/30）：每場比賽比「誰的阻攻比較多」，看每隊阻攻比對手多時勝率多少、比對手少時勝率多少（avg_diff 正數＝每場多幾次阻攻）。"""
    return _stat_duel(tg, "blk")


def champ_blk_rank(league, champs):
    """歷屆冠軍奪冠那一季（例行賽）：每場阻攻數在同一季 30 隊裡排第幾（1＝最多）。歷年沒有對手阻攻，所以只比自己的每場阻攻。一位冠軍一列。"""
    need = ["season", "season_type", "team_id", "blk", "gp"]
    if league is None or league.empty or champs is None or champs.empty or not set(need) <= set(league.columns):
        return pd.DataFrame()
    d = league[league["season_type"] == "Regular Season"][need].copy()
    for c in need[2:]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna()
    d = d[d["gp"] > 0]
    d["margin"] = d["blk"] / d["gp"]                           # 每場阻攻
    by = d.groupby("season")
    d["n_teams"] = by["team_id"].transform("size")
    d["rk"] = by["margin"].rank(ascending=False, method="min")
    c = champs[["season", "team_id", "abbreviation"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    out = d[d["n_teams"] >= 20].merge(c, on=["season", "team_id"])
    return out[["season", "abbreviation", "margin", "rk", "n_teams"]].sort_values("season").reset_index(drop=True)


# ===== 12/31 新增：車頭之爭（奪冠列車第 35 節）=====

def head_to_head(t, a, b, champ_avg=None):
    """兩隊對照（12/31）：把兩支球隊的六角輪廓逐項攤開，每項列出各自的聯盟百分等級 pa、pb、聯盟名次 ka、kb、差距 diff（a 減 b，正數＝a 比較強）和歷屆冠軍平均 champ；找不到球隊或兩隊相同就回傳空表。"""
    if t is None or t.empty or "abbreviation" not in t or a == b:
        return pd.DataFrame()
    idx = t.drop_duplicates("abbreviation").set_index("abbreviation")
    if a not in idx.index or b not in idx.index:
        return pd.DataFrame()
    ra, rb = idx.loc[a], idx.loc[b]
    rows = []
    for name, col, _ in TEAM_AXES:
        pa, pb = pd.to_numeric(ra.get(f"p_{col}"), errors="coerce"), pd.to_numeric(rb.get(f"p_{col}"), errors="coerce")
        if pd.isna(pa) or pd.isna(pb):
            continue
        ch = np.nan
        if champ_avg is not None and f"p_{col}" in champ_avg:
            ch = pd.to_numeric(champ_avg[f"p_{col}"], errors="coerce")
        rows.append({"axis": name, "col": col, "pa": float(pa), "pb": float(pb),
                     "ka": ra.get(f"rk_{col}"), "kb": rb.get(f"rk_{col}"),
                     "diff": float(pa - pb), "champ": ch})
    return pd.DataFrame(rows)


# ===== 2027-01-01 新增：起伏（奪冠列車第 36 節）=====

def margin_swings(tg, min_games=5):
    """起伏（1/01）：每隊本季例行賽「每場淨勝分」的平均和起伏（標準差，越小＝每場結果越接近、越穩）。
    打不到 min_games 場的球隊不算；rk_sd＝起伏第幾小（1＝最穩），rk_avg＝平均淨勝分第幾高（1＝最強）。"""
    if tg is None or tg.empty or not {"pts", "opp_pts", "abbreviation"} <= set(tg.columns):
        return pd.DataFrame()
    d = tg[tg["season_type"] == "Regular Season"] if "season_type" in tg else tg
    d = d.dropna(subset=["wl"]).copy() if "wl" in d else d.copy()
    d["pts"] = pd.to_numeric(d["pts"], errors="coerce")
    d["opp_pts"] = pd.to_numeric(d["opp_pts"], errors="coerce")
    d = d.dropna(subset=["pts", "opp_pts"])
    if d.empty:
        return pd.DataFrame()
    d["margin"] = d["pts"] - d["opp_pts"]
    out = d.groupby("abbreviation")["margin"].agg(g="size", avg="mean", sd="std", best="max", worst="min").reset_index()
    out = out[(out["g"] >= min_games) & out["sd"].notna()].copy()
    if out.empty:
        return out
    out["rk_sd"] = out["sd"].rank(method="min")                       # 1＝起伏最小（最穩）
    out["rk_avg"] = out["avg"].rank(ascending=False, method="min")    # 1＝平均淨勝分最高
    return out.sort_values("sd").reset_index(drop=True)


def champ_margin_swings(mv, champs):
    """歷屆冠軍奪冠那季（例行賽）每場淨勝分的起伏；另外算「其他強隊」（勝率六成以上、沒奪冠）和全聯盟的中位數當對照。
    mv＝team_volatility_mv（docs/sql/2027-01-01_球隊起伏.sql 建立）。回傳 (每位冠軍一列的表, 三組中位數 dict)；讀不到時回傳空表和空 dict。"""
    need = {"team_id", "season", "season_type", "games", "w", "avg_margin", "sd_margin"}
    if mv is None or mv.empty or champs is None or champs.empty or not need <= set(mv.columns):
        return pd.DataFrame(), {}
    d = mv[mv["season_type"] == "Regular Season"].copy()
    for c in ["team_id", "games", "w", "avg_margin", "sd_margin"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[(d["games"] >= 40)].dropna(subset=["sd_margin"])            # 本季還沒打完、或資料不完整的不算
    if d.empty:
        return pd.DataFrame(), {}
    c = champs[["season", "team_id"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    d = d.merge(c.assign(champ=True), on=["season", "team_id"], how="left")
    d["champ"] = d["champ"].fillna(False).astype(bool)
    d["pct"] = d["w"] / d["games"]
    d["grp"] = np.where(d["champ"], "冠軍", np.where(d["pct"] >= 0.6, "其他強隊", "其他球隊"))
    med = {k: float(v) for k, v in d.groupby("grp")["sd_margin"].median().items()}
    med["全聯盟"] = float(d["sd_margin"].median())
    ch = d[d["champ"]].sort_values("season").reset_index(drop=True)
    return ch, med


def scoring_spread(pg, min_games=5):
    """得分靠幾個人（1/02）：每隊本季例行賽，頭號得分手和前 3 人各佔全隊得分幾成，以及「有效得分人數」
    （1 ÷ 每個人得分佔比的平方和；像「幾個人平分得分」，越大＝越分散）。和冠軍故事「陣容深度」同一種算法。
    球隊打不到 min_games 場的不算；rk_eff＝分散程度第幾名（1＝最分散）。"""
    if pg is None or pg.empty or not {"abbreviation", "player_id", "pts", "game_id"} <= set(pg.columns):
        return pd.DataFrame()
    d = _num(pg, ["pts"])
    d = d[d["season_type"] == "Regular Season"] if "season_type" in d else d
    d = d.dropna(subset=["pts", "abbreviation"])
    if d.empty:
        return pd.DataFrame()
    team_g = d.groupby("abbreviation")["game_id"].nunique().rename("g")
    pp = d.groupby(["abbreviation", "player_id"]).agg(player_name=("player_name", "last"), pts=("pts", "sum")).reset_index()
    pp["team_pts"] = pp.groupby("abbreviation")["pts"].transform("sum")
    pp = pp[pp["team_pts"] > 0].copy()
    if pp.empty:
        return pd.DataFrame()
    pp["share"] = pp["pts"] / pp["team_pts"]
    pp["rk"] = pp.groupby("abbreviation")["pts"].rank(ascending=False, method="first")
    eff = pp.groupby("abbreviation")["share"].apply(lambda s: 1 / (s ** 2).sum()).rename("eff_n")
    top3 = pp[pp["rk"] <= 3].groupby("abbreviation")["share"].sum().rename("top3")
    star = pp[pp["rk"] == 1].set_index("abbreviation")[["player_name", "share"]].rename(columns={"share": "s1", "player_name": "star"})
    out = pd.concat([team_g, eff, top3, star], axis=1, join="inner").reset_index()
    out = out[out["g"] >= min_games].copy()
    if out.empty:
        return out
    out["rk_eff"] = out["eff_n"].rank(ascending=False, method="min")     # 1＝得分最分散
    return out.sort_values("eff_n", ascending=False).reset_index(drop=True)


def champ_scoring_spread(players, champs):
    """歷屆冠軍奪冠那季（例行賽）的得分分散程度（有效得分人數、前 3 人佔比），另外算「其他球隊」的中位數當對照。
    players＝player_raw（player_game_stats 加總後，一人一隊一季一種比賽一列）；champs＝冠軍表。
    回傳 (冠軍逐季表, 中位數 dict)；沒資料回傳空表和空 dict。"""
    need = {"season", "season_type", "team_id", "pts", "abbreviation"}
    if players is None or players.empty or champs is None or champs.empty or not need <= set(players.columns):
        return pd.DataFrame(), {}
    d = _num(players, ["pts", "team_id"])
    d = d[(d["season_type"] == "Regular Season") & d["pts"].notna() & d["team_id"].notna()].copy()
    keys = ["season", "team_id"]
    d["team_pts"] = d.groupby(keys)["pts"].transform("sum")
    d = d[d["team_pts"] > 0].copy()
    if d.empty:
        return pd.DataFrame(), {}
    d["share"] = d["pts"] / d["team_pts"]
    d["rk"] = d.groupby(keys)["pts"].rank(ascending=False, method="first")
    g = d.groupby(keys).agg(eff_n=("share", lambda s: 1 / (s ** 2).sum()), abbreviation=("abbreviation", "first")).reset_index()
    g = g.merge(d[d["rk"] <= 3].groupby(keys)["share"].sum().rename("top3").reset_index(), on=keys, how="left")
    c = champs[["season", "team_id"]].copy()
    c["team_id"] = pd.to_numeric(c["team_id"], errors="coerce")
    g = g.merge(c.assign(champ=True), on=keys, how="left")
    g["champ"] = g["champ"].fillna(False).astype(bool)
    g = g[g["season"].isin(set(c["season"]))]                      # 只比有冠軍的球季（本季還沒有冠軍）
    if not g["champ"].any():
        return pd.DataFrame(), {}
    med = {}
    for name, sub in (("冠軍", g[g["champ"]]), ("其他球隊", g[~g["champ"]])):
        if len(sub):
            med[name + "_eff"] = float(sub["eff_n"].median())
            med[name + "_top3"] = float(sub["top3"].median())
    ch = g[g["champ"]].sort_values("season").reset_index(drop=True)
    return ch, med
