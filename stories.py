"""
故事產生器：把資料庫的數字寫成「有問題、有答案」的分析短文（2026-11-29）

參考 YouTuber（Sky's NBA talk、NBA畫上星號）的寫法：
  ① 開場先丟數字 → ② 提出問題 → ③ 用數據回答「為什麼」→ ④ 轉折／關鍵 → ⑤ 拿人來比 → ⑥ 留一個隱憂

這裡只用 pandas，不用 Streamlit；app.py 把表格丟進來，回傳一個 dict：
  {"kicker": 小標, "title": 標題（數字＋問題）, "dek": 一句導言,
   "sections": [{"h": 段落標題, "p": [句子, …]}, …], "compare": 前後對比表（可有可無）}
每一句都由資料算出來；資料不夠的段落就不寫，不會硬湊。
限制：我們沒有比賽影片和球員追蹤數據，所以只寫數字看得出來的事，不寫「拒絕掩護」這類戰術動作。
"""

import numpy as np
import pandas as pd

NUM = ["pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "reb", "ast", "stl", "blk",
       "tov", "pf", "plus_minus", "min"]


def _num(df, cols=NUM):
    d = df.copy()
    for c in cols:
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
    return d


def _pct(a, b):
    return a / b if b else np.nan


def _p(v, d=0):
    """百分比文字：0.456 → 46%（d＝小數位）"""
    return "—" if v is None or pd.isna(v) else f"{v * 100:.{d}f}%"


def _sign(v, d=1):
    return f"{v:+.{d}f}"


def _period(p):
    p = pd.to_numeric(p, errors="coerce")
    p = 0 if pd.isna(p) else int(p)
    return f"第 {p} 節" if p <= 4 else ("延長賽" if p == 5 else f"第 {p - 4} 次延長")


def _clock(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def _bool(v):
    return str(v).strip().lower() in ("true", "t", "1")


def _record(tg, abbr, day):
    d = tg[(tg["abbreviation"] == abbr) & (tg["game_date"] <= day)]
    if "season_type" in d:
        d = d[d["season_type"] == "Regular Season"]
    return int((d["wl"] == "W").sum()), int((d["wl"] == "L").sum())


def _streak(tg, abbr, day):
    """到這一天為止的連勝（正數）或連敗（負數）"""
    d = tg[(tg["abbreviation"] == abbr) & (tg["game_date"] <= day)].sort_values("game_date")
    if "season_type" in d:
        d = d[d["season_type"] == "Regular Season"]
    wl = list(d["wl"])
    if not wl:
        return 0
    last, n = wl[-1], 0
    for x in reversed(wl):
        if x != last:
            break
        n += 1
    return n if last == "W" else -n


def _ev_margin(ev, w_abbr, home_abbr):
    """逐回合：每一球進之後，贏球一方領先幾分（負數＝落後）"""
    e = ev.sort_values(["elapsed_sec", "action_number"]).copy()
    for c in ["score_home", "score_away", "points", "elapsed_sec", "clock_sec", "period"]:
        if c in e:
            e[c] = pd.to_numeric(e[c], errors="coerce").fillna(0)
    diff = e["score_home"] - e["score_away"]
    e["m"] = diff if w_abbr == home_abbr else -diff
    return e.reset_index(drop=True)


# =====================================================================
# A. 單場比賽故事（每日戰報）
# =====================================================================
EDGES = [  # （欄位, 名稱, 門檻, 寫法）：贏球方比輸球方多出門檻以上才寫
    ("fg3m", "三分球", 4, "count"),
    ("fg_pct", "投籃命中率", 0.06, "pct"),
    ("reb", "籃板", 8, "count"),
    ("oreb", "進攻籃板", 5, "count"),
    ("opp_tov", "逼對手失誤", 5, "count"),
    ("fta", "罰球出手", 8, "count"),
    ("ast", "助攻", 6, "count"),
]


def _box(r):
    r = r.copy()
    r["fg_pct"] = _pct(r["fgm"], r["fga"])
    r["fg3_pct"] = _pct(r["fg3m"], r["fg3a"])
    return r


def _season_shooting(tg, abbr, day, gid):
    """這場之前，這一隊本季的三分命中率與場均失誤"""
    d = _num(tg[(tg["abbreviation"] == abbr) & (tg["game_date"] <= day) & (tg["game_id"] != gid)])
    if d.empty:
        return np.nan, np.nan
    return _pct(d["fg3m"].sum(), d["fg3a"].sum()), d["tov"].mean()


def game_story(gid, tg, flow_row=None, ev=None, pl=None, sa=None, pred=None, zh=lambda a: a):
    """一場比賽的分析短文。tg＝本季全部 recap_team_games；flow_row＝pbp_game_flow 這一場；
    ev＝pbp_events 這一場；pl＝recap_player_games 這一場；sa＝recap_player_season；pred＝recap_predictions 這一場"""
    rows = _num(tg[tg["game_id"] == gid])
    if len(rows) < 2 or not (rows["wl"] == "W").any():
        return None
    W = _box(rows[rows["wl"] == "W"].iloc[0])
    L = _box(rows[rows["wl"] != "W"].iloc[0])
    w, l_ = W["abbreviation"], L["abbreviation"]
    day = W["game_date"]
    W["opp_tov"], L["opp_tov"] = L["tov"], W["tov"]
    home = w if _bool(W.get("is_home")) else l_
    margin = int(W["pts"] - L["pts"])
    ev = ev if ev is not None else pd.DataFrame()
    pl = _num(pl) if pl is not None and not pl.empty else pd.DataFrame()
    fr = None
    if flow_row is not None:
        fr = flow_row.copy()
        for c in ["home_pts", "away_pts", "lead_changes", "times_tied", "home_max_lead", "away_max_lead",
                  "comeback_pts", "best_run_pts", "best_run_period"]:
            if c in fr:
                v = pd.to_numeric(fr[c], errors="coerce")
                fr[c] = 0 if pd.isna(v) else v
    secs = []

    # ---- ① 結果 ----
    rw, rl = _record(tg, w, day), _record(tg, l_, day)
    p1 = [f"{zh(w)} 以 <b>{int(W['pts'])}–{int(L['pts'])}</b> 擊敗 {zh(l_)}，戰績來到 {rw[0]}-{rw[1]}；"
          f"{zh(l_)} 是 {rl[0]}-{rl[1]}。"]
    p_w = None
    if pred is not None and pd.notna(pred.get("p_home")):
        ph = float(pred["p_home"])
        p_w = ph if w == pred.get("home_abbr") else 1 - ph
        tag = "是一場爆冷" if p_w < 0.4 else ("照劇本走" if p_w >= 0.6 else "賽前就是五五波")
        p1.append(f"賽前模型給 {zh(w)} 的勝率是 <b>{p_w:.0%}</b>，{tag}。")
    sw, sl = _streak(tg, w, day), _streak(tg, l_, day)
    if sw >= 3:
        p1.append(f"{zh(w)} 拿下 <b>{sw} 連勝</b>。")
    if sl <= -3:
        p1.append(f"{zh(l_)} 吞下 <b>{-sl} 連敗</b>。")
    secs.append({"h": "結果", "p": p1})

    # ---- ② 勝負關鍵：數據差在哪 ----
    edges = []
    for col, name, th, kind in EDGES:
        dv = W[col] - L[col]
        if pd.notna(dv) and dv >= th:
            edges.append((dv / th, col, name, kind))
    edges.sort(reverse=True)
    p2 = []
    for _, col, name, kind in edges[:3]:
        if col == "fg3m":
            p2.append(f"三分球進 <b>{int(W['fg3m'])}</b> 顆（{int(W['fg3m'])}/{int(W['fg3a'])}），"
                      f"比對手多 {int(W['fg3m'] - L['fg3m'])} 顆（{int(L['fg3m'])}/{int(L['fg3a'])}）。")
        elif kind == "pct":
            p2.append(f"投籃命中率 <b>{_p(W['fg_pct'])}</b> 對 {_p(L['fg_pct'])}，差了 {(W['fg_pct'] - L['fg_pct']) * 100:.0f} 個百分點。")
        elif col == "opp_tov":
            p2.append(f"逼出對手 <b>{int(L['tov'])}</b> 次失誤，自己只有 {int(W['tov'])} 次。")
        else:
            p2.append(f"{name} <b>{int(W[col])}</b> 對 {int(L[col])}，多了 {int(W[col] - L[col])}。")
    # 輸球方也有優勢的地方（讓故事不是一面倒）
    back = []
    for col, name, th, kind in EDGES:
        dv = L[col] - W[col]
        if pd.notna(dv) and dv >= th:
            back.append((dv / th, col, name, kind))
    if back:
        _, col, name, kind = max(back)
        val = (f"{_p(L[col])} 對 {_p(W[col])}" if kind == "pct" else
               f"{int(L['tov'] if col == 'opp_tov' else L[col])} 對 {int(W['tov'] if col == 'opp_tov' else W[col])}")
        p2.append(f"{zh(l_)} 不是沒有優勢：{name} {val}，但沒能轉成勝利。")
    if not p2:
        p2.append("兩隊的投籃、籃板、失誤都很接近，勝負差在少數幾個回合。")
    # 決定性的一節
    hp = str(fr.get("home_periods") or "") if fr is not None else ""
    ap = str(fr.get("away_periods") or "") if fr is not None else ""
    if hp and ap and "," in hp:
        hs = [int(x or 0) for x in hp.split(",")]
        as_ = [int(x or 0) for x in ap.split(",")]
        ws, ls = (hs, as_) if w == home else (as_, hs)
        qd = [a - b for a, b in zip(ws, ls)]
        k = int(np.argmax(qd))
        if qd[k] >= 6:
            line = f"決定性的一節是<b>{_period(k + 1)}</b>：{ws[k]}–{ls[k]}（{zh(w)} 多 {qd[k]} 分）"
            if not ev.empty:
                q = ev[(pd.to_numeric(ev["period"], errors="coerce") == k + 1) & (ev["team_abbr"] == w)]
                if len(q):
                    q3 = int((q["action_type"] == "3PT").sum())
                    tops = q.groupby("player_name")["points"].sum().sort_values(ascending=False)
                    line += (f"，這一節投進 {q3} 顆三分" if q3 >= 3 else "") + \
                        f"，{tops.index[0]} 一個人拿 {int(tops.iloc[0])} 分"
            p2.append(line + "。")
    if fr is not None and fr.get("best_run_team") == w and int(fr.get("best_run_pts") or 0) >= 8:
        p2.append(f"全場最長的一波連續得分是 {zh(w)} 在{_period(fr.get('best_run_period'))}打出的 "
                  f"<b>{int(fr['best_run_pts'])}–0</b>。")
    secs.append({"h": "勝負關鍵：數據差在哪", "p": p2})

    # ---- ③ 追分與轉折 ----
    p3 = []
    if not ev.empty:
        e = _ev_margin(ev, w, home)
        low_i = int(e["m"].idxmin())
        if e.loc[low_i, "m"] <= -8:                       # 贏球方曾經大幅落後＝逆轉
            lo = e.loc[low_i]
            after = e.loc[low_i:]
            pw_ = int(after["m"].iloc[-1] - lo["m"])
            p3.append(f"{zh(w)} 一度落後 <b>{int(-lo['m'])}</b> 分（{_period(lo['period'])}剩 {_clock(lo['clock_sec'])}），"
                      f"從那之後到終場淨贏 {pw_} 分，完成逆轉。")
        hi_i = int(e["m"].idxmax())
        hi = e.loc[hi_i]
        if hi["m"] >= 10 and hi_i < len(e) - 1:
            rest = e.loc[hi_i + 1:]
            close = rest.loc[rest["m"].idxmin()]
            if close["m"] <= hi["m"] - 8:
                p3.append(f"{zh(w)} 最多領先 <b>{int(hi['m'])}</b> 分，{zh(l_)} 之後一路追到只差 "
                          f"<b>{int(max(close['m'], 0))}</b> 分（{_period(close['period'])}剩 {_clock(close['clock_sec'])}）。")
            else:
                p3.append(f"{zh(w)} 最多領先 <b>{int(hi['m'])}</b> 分，{zh(l_)} 始終沒能把差距追到 "
                          f"{int(hi['m'] - 8)} 分以內。")
    elif fr is not None:
        lead_l = int(fr.get("home_max_lead" if l_ == home else "away_max_lead") or 0)
        if lead_l >= 8:
            p3.append(f"{zh(l_)} 一度領先 {lead_l} 分，最後還是被逆轉。")
    if fr is not None and int(fr.get("lead_changes") or 0) >= 8:
        p3.append(f"全場領先互換 <b>{int(fr['lead_changes'])}</b> 次、平手 {int(fr.get('times_tied') or 0)} 次，兩隊一路拉鋸。")
    if p3:
        secs.append({"h": "轉折：差距是怎麼變的", "p": p3})

    # ---- ④ 關鍵時刻 ----
    p4 = []
    if not ev.empty and "is_clutch" in ev:
        c = ev[ev["is_clutch"].map(_bool)].copy()
        if len(c):
            c["points"] = pd.to_numeric(c["points"], errors="coerce").fillna(0)
            tp = c.groupby("team_abbr")["points"].sum()
            p4.append(f"最後 5 分鐘、分差 5 分以內的時候，{zh(w)} 拿 <b>{int(tp.get(w, 0))}</b> 分，"
                      f"{zh(l_)} 拿 {int(tp.get(l_, 0))} 分。")
            pp = c.groupby(["player_name", "team_abbr"])["points"].sum().sort_values(ascending=False)
            (nm, ab), v = pp.index[0], pp.iloc[0]
            if v >= 4:
                p4.append(f"關鍵時刻得分最多的是 {nm}（{zh(ab)}）{int(v)} 分。")
    if not p4 and fr is not None:
        p4.append("最後 5 分鐘分差一直在 5 分以上，勝負在那之前就決定了。" if not _bool(fr.get("clutch_game"))
                  else "這場打到最後 5 分鐘還在 5 分差以內。")
    if p4:
        secs.append({"h": "關鍵時刻", "p": p4})

    # ---- ⑤ 焦點球員：今天 vs 他平常 ----
    p5 = []
    if not pl.empty:
        avg = None
        if sa is not None and not sa.empty:
            avg = _num(sa, ["gp", "pts", "reb", "ast"]).groupby("player_id")[["gp", "pts", "reb", "ast"]].sum()
        for ab in (w, l_):
            t = pl[(pl["abbreviation"] == ab) & (pl["min"] > 0)]
            if t.empty:
                continue
            t = t.assign(gs=t["pts"] + 0.4 * t["fgm"] - 0.7 * t["fga"] - 0.4 * (t["fta"] - t["ftm"]) + 0.7 * t["oreb"]
                         + 0.3 * t["dreb"] + t["stl"] + 0.7 * t["ast"] + 0.7 * t["blk"] - 0.4 * t["pf"] - t["tov"])
            s = t.sort_values("gs").iloc[-1]
            line = (f"{'贏球' if ab == w else '輸球'}方：{s['player_name']}（{zh(ab)}）<b>{int(s['pts'])}</b> 分 "
                    f"{int(s['reb'])} 籃板 {int(s['ast'])} 助攻，投籃 {int(s['fgm'])}/{int(s['fga'])}")
            if avg is not None and s["player_id"] in avg.index:
                a = avg.loc[s["player_id"]]
                gp = a["gp"]
                if gp > 1:      # 扣掉這一場，才是「平常」
                    base = (a["pts"] - s["pts"]) / (gp - 1)
                    d_ = s["pts"] - base
                    if abs(d_) >= 3:
                        line += f"，比他本季平常{'多' if d_ > 0 else '少'} <b>{abs(d_):.1f}</b> 分"
            p5.append(line + "。")
    if p5:
        secs.append({"h": "焦點球員", "p": p5})

    # ---- ⑥ 接下來看什麼 ----
    p6 = []
    w3, wto = _season_shooting(tg, w, day, gid)
    l3, lto = _season_shooting(tg, l_, day, gid)
    if W["fg3a"] >= 20 and pd.notna(w3) and W["fg3_pct"] - w3 >= 0.08:
        p6.append(f"{zh(w)} 今天三分命中率 {_p(W['fg3_pct'])}，本季平常只有 {_p(w3)}："
                  "手感特別好的一晚，下一場能不能維持是重點。")
    if L["fg3a"] >= 20 and pd.notna(l3) and l3 - L["fg3_pct"] >= 0.08:
        p6.append(f"{zh(l_)} 今天三分只有 {_p(L['fg3_pct'])}，比平常的 {_p(l3)} 低很多：是手感問題，還是被防住了？")
    if pd.notna(lto) and L["tov"] - lto >= 5:
        p6.append(f"{zh(l_)} 今天失誤 {int(L['tov'])} 次，比本季平常多 {L['tov'] - lto:.0f} 次。")
    if not p6 and sw >= 3:
        p6.append(f"{zh(w)} 的 {sw} 連勝能延續到哪裡？")
    if not p6 and p_w is not None and p_w < 0.4:
        p6.append(f"這場爆冷是偶然，還是 {zh(w)} 真的比模型想的強？接下來幾場會給答案。")
    if p6:
        secs.append({"h": "接下來看什麼", "p": p6})

    # ---- 標題：數字＋問題 ----
    comeback = int(fr.get("comeback_pts") or 0) if fr is not None else 0
    if comeback >= 10:
        hook, q = f"落後 {comeback} 分逆轉", "他們是怎麼追回來的？"
    elif p_w is not None and p_w < 0.35:
        hook, q = f"賽前勝率只有 {p_w:.0%}", "爆冷是怎麼發生的？"
    elif fr is not None and _bool(fr.get("clutch_game")):
        hook, q = "打到最後 5 分鐘", "勝負差在哪幾球？"
    elif margin >= 20:
        hook, q = f"大勝 {margin} 分", "差距是從哪裡拉開的？"
    elif edges:
        hook, q = f"{edges[0][2]}差很多", "這場的勝負關鍵在哪？"
    else:
        hook, q = f"贏 {margin} 分", "這場的勝負關鍵在哪？"
    return {"kicker": f"{pd.Timestamp(day):%m/%d} 比賽故事",
            "title": f"{zh(w)} {int(W['pts'])}–{int(L['pts'])} {zh(l_)}：{hook}，{q}",
            "dek": "依序回答：結果 → 數據差在哪 → 差距怎麼變 → 關鍵時刻 → 誰打得特別好 → 接下來看什麼。",
            "sections": secs}


# =====================================================================
# B. 球員專題（焦點人物）
# =====================================================================
def _split(d):
    """一段比賽的場均與命中率"""
    n = len(d)
    if n == 0:
        return None
    s = d[NUM].sum()
    out = {"g": n, **{f"{c}_g": s[c] / n for c in NUM}}
    out["fg"] = _pct(s["fgm"], s["fga"])
    out["fg3"] = _pct(s["fg3m"], s["fg3a"])
    out["ft"] = _pct(s["ftm"], s["fta"])
    tsa = 2 * (s["fga"] + 0.44 * s["fta"])
    out["ts"] = _pct(s["pts"], tsa)
    out["tpar"] = _pct(s["fg3a"], s["fga"])
    out["ftr"] = _pct(s["fta"], s["fga"])
    out["pts36"] = _pct(s["pts"], s["min"]) * 36 if s["min"] else np.nan
    out["w"] = int((d["wl"] == "W").sum()) if "wl" in d else 0
    return out


# （鍵, 名稱, 有意義的變化量, 格式, 越大越好?）
P_COMPARE = [
    ("pts_g", "得分", 3, "{:.1f}", True), ("min_g", "上場時間（分鐘）", 3, "{:.1f}", True),
    ("fga_g", "出手", 2, "{:.1f}", True), ("fg3a_g", "三分出手", 1.5, "{:.1f}", True),
    ("fta_g", "罰球出手", 1.5, "{:.1f}", True), ("fg", "投籃命中率", 0.05, "pct", True),
    ("fg3", "三分命中率", 0.06, "pct", True), ("ft", "罰球命中率", 0.08, "pct", True),
    ("ts", "真實命中率", 0.04, "pct", True), ("reb_g", "籃板", 1.5, "{:.1f}", True),
    ("ast_g", "助攻", 1.5, "{:.1f}", True), ("tov_g", "失誤", 1, "{:.1f}", False),
]


def _fmt(v, f):
    return "—" if v is None or pd.isna(v) else (_p(v) if f == "pct" else f.format(v))


def _template(player_row, hist, champs, k=3):
    """數據模板：本季每 36 分鐘的產量與效率，最像哪幾位「歷史球員 × 球季」（資料庫裡有的球隊）"""
    if hist is None or hist.empty:
        return []
    h = _num(hist, ["gp", "min", "pts", "reb", "ast", "stl", "blk", "fg3m", "tov", "fga", "fta"])
    if "season_type" in h:
        h = h[h["season_type"] == "Regular Season"]
    h = h[(h["gp"] >= 40) & (h["min"] / h["gp"].where(h["gp"] > 0) >= 20)].copy()
    if len(h) < 30:
        return []

    def vec(df, per_min):
        m = per_min.where(per_min > 0)
        tsa = 2 * (df["fga"] + 0.44 * df["fta"])
        return pd.DataFrame({"pts": df["pts"] / m * 36, "reb": df["reb"] / m * 36, "ast": df["ast"] / m * 36,
                             "stocks": (df["stl"] + df["blk"]) / m * 36, "fg3m": df["fg3m"] / m * 36,
                             "tov": df["tov"] / m * 36, "ts": df["pts"] / tsa.where(tsa > 0)})
    hv = vec(h, h["min"])
    mu, sd = hv.mean(), hv.std().replace(0, 1)
    pr = pd.DataFrame([player_row])
    pr = _num(pr, ["min", "pts", "reb", "ast", "stl", "blk", "fg3m", "tov", "fga", "fta"])
    pv = vec(pr, pr["min"]).iloc[0]
    if pv.isna().any():
        return []
    dist = (((hv - mu) / sd - (pv - mu) / sd) ** 2).sum(axis=1) ** 0.5
    h = h.assign(dist=dist).sort_values("dist").head(k)
    ch = set(zip(champs["season"], champs["team_id"])) if champs is not None and not champs.empty else set()
    return [(r["season"], r["player_name"], r.get("abbreviation", ""), (r["season"], r["team_id"]) in ch)
            for _, r in h.iterrows()]


def player_feature(pid, pg, P, hist=None, champs=None, zh=lambda a: a, n_recent=6):
    """一位球員的專題。pg＝本季 recap_player_games（全聯盟）；P＝season_stats.player_table；hist＝player_season_stats"""
    d = _num(pg[pg["player_id"] == pid])
    if "season_type" in d:
        d = d[d["season_type"] == "Regular Season"]
    d = d[d["min"] > 0].sort_values("game_date")
    if len(d) < n_recent + 4:
        return None
    name = d["player_name"].iloc[-1]
    ab = d["abbreviation"].iloc[-1]
    rec, bef, all_ = _split(d.tail(n_recent)), _split(d.iloc[:-n_recent]), _split(d)
    secs = []

    # ---- ① 開場數據 ----
    p1 = [f"本季 {all_['g']} 場，平均 <b>{all_['pts_g']:.1f}</b> 分 {all_['reb_g']:.1f} 籃板 {all_['ast_g']:.1f} 助攻，"
          f"投籃三圍 {_p(all_['fg'], 1)} / {_p(all_['fg3'], 1)} / {_p(all_['ft'], 1)}。",
          f"最近 {n_recent} 場：<b>{rec['pts_g']:.1f}</b> 分 {rec['reb_g']:.1f} 籃板 {rec['ast_g']:.1f} 助攻，"
          f"三圍 <b>{_p(rec['fg'], 1)} / {_p(rec['fg3'], 1)} / {_p(rec['ft'], 1)}</b>；"
          f"這 {n_recent} 場{zh(ab)} {rec['w']} 勝 {n_recent - rec['w']} 敗。"]
    secs.append({"h": "開場數據", "p": p1})

    # ---- ② 前後對比：變最多的三項 ----
    rows, ch = [], []
    for key, lab, th, f, hb in P_COMPARE:
        a, b = bef.get(key), rec.get(key)
        if a is None or b is None or pd.isna(a) or pd.isna(b):
            continue
        if key == "fg3" and rec["fg3a_g"] < 1.5:
            continue
        if key == "ft" and rec["fta_g"] < 1.5:
            continue
        rows.append({"項目": lab, f"前 {bef['g']} 場": _fmt(a, f), f"最近 {n_recent} 場": _fmt(b, f),
                     "變化": (f"{(b - a) * 100:+.1f} 個百分點" if f == "pct" else _sign(b - a))})
        ch.append((abs(b - a) / th, key, lab, a, b, f, hb))
    ch.sort(reverse=True)
    big = [c for c in ch if c[0] >= 1][:3]
    p2 = []
    for _, key, lab, a, b, f, hb in big:
        better = (b > a) == hb
        p2.append(f"{lab} {_fmt(a, f)} → <b>{_fmt(b, f)}</b>（{'進步' if better else '退步'}）。")
    if not p2:
        p2.append(f"最近 {n_recent} 場和之前差不多，沒有哪一項變化超過正常起伏，是一位很穩定的球員。")
    secs.append({"h": f"前後對比：前 {bef['g']} 場 vs 最近 {n_recent} 場", "p": p2})

    # ---- ③ 他做了什麼不一樣：得分是怎麼來的 ----
    p3 = []
    dm = rec["min_g"] - bef["min_g"]
    dp36 = rec["pts36"] - bef["pts36"]
    dpts = rec["pts_g"] - bef["pts_g"]
    if abs(dpts) >= 3:
        if abs(dm) >= 3 and abs(dp36) < 3:
            p3.append(f"得分{'變多' if dpts > 0 else '變少'}主要是因為上場時間{'多' if dm > 0 else '少'}了 {abs(dm):.1f} 分鐘；"
                      f"換算每 36 分鐘其實差不多（{bef['pts36']:.1f} → {rec['pts36']:.1f}）。")
        else:
            p3.append(f"不只是上場時間：換算每 36 分鐘得分 {bef['pts36']:.1f} → <b>{rec['pts36']:.1f}</b>，"
                      f"他在場上的得分能力本身{'變強' if dp36 > 0 else '變弱'}了。")
    if pd.notna(rec["tpar"]) and pd.notna(bef["tpar"]) and abs(rec["tpar"] - bef["tpar"]) >= 0.08:
        p3.append(f"出手結構變了：三分球占全部出手 {_p(bef['tpar'])} → <b>{_p(rec['tpar'])}</b>，"
                  f"{'更往外線投' if rec['tpar'] > bef['tpar'] else '更常往禁區、中距離進攻'}。")
    if pd.notna(rec["ftr"]) and pd.notna(bef["ftr"]) and rec["fga_g"] >= 5 and abs(rec["ftr"] - bef["ftr"]) >= 0.1:
        p3.append(f"每 10 次出手換到的罰球 {bef['ftr'] * 10:.1f} → <b>{rec['ftr'] * 10:.1f}</b> 次："
                  f"{'更常切入、造成犯規' if rec['ftr'] > bef['ftr'] else '比較少攻到籃下、造犯規'}。")
    if pd.notna(rec["ts"]) and pd.notna(bef["ts"]) and abs(rec["ts"] - bef["ts"]) >= 0.04:
        p3.append(f"效率也跟著{'變好' if rec['ts'] > bef['ts'] else '變差'}：真實命中率（把三分和罰球都算進去的命中率）"
                  f"{_p(bef['ts'])} → <b>{_p(rec['ts'])}</b>。")
    if p3:
        secs.append({"h": "他做了什麼不一樣：得分是怎麼來的", "p": p3})

    # ---- ④ 環境：主要隊友在不在 ----
    p4 = []
    mates = P[(P["abbreviation"] == ab) & (P["player_id"] != pid) & (P["mpg"] >= 25)] if not P.empty else pd.DataFrame()
    best = None
    my_games = set(d["game_id"])
    for m in mates.itertuples():
        mg = pg[(pg["player_id"] == m.player_id) & (pd.to_numeric(pg["min"], errors="coerce") > 0)]
        with_ = d[d["game_id"].isin(set(mg["game_id"]))]
        without = d[~d["game_id"].isin(set(mg["game_id"]))]
        if len(without) >= 3 and len(with_) >= 5:
            diff = without["pts"].mean() - with_["pts"].mean()
            if best is None or abs(diff) > abs(best[0]):
                best = (diff, m.player_name, len(without), with_["pts"].mean(), without["pts"].mean(),
                        (without["wl"] == "W").mean(), (with_["wl"] == "W").mean())
    if best and abs(best[0]) >= 3:
        diff, mn, n_off, a_on, a_off, w_off, w_on = best
        p4.append(f"{mn} 缺陣的 {n_off} 場，他平均 <b>{a_off:.1f}</b> 分；兩人同時上場時是 {a_on:.1f} 分。"
                  + (f"少了{mn}，球權明顯移到他身上。" if diff > 0 else f"{mn}不在時，他反而比較難得分。"))
        p4.append(f"球隊勝率：{mn}在 {w_on:.0%}、不在 {w_off:.0%}。")
    if p4:
        secs.append({"h": "環境：主要隊友在不在", "p": p4})

    # ---- ⑤ 數據模板 ----
    p5 = []
    tmpl = _template(pd.Series({c: d[c].sum() for c in ["min", "pts", "reb", "ast", "stl", "blk", "fg3m", "tov",
                                                        "fga", "fta"]}), hist, champs)
    if tmpl:
        p5.append("把每 36 分鐘的得分、籃板、助攻、抄截＋阻攻、三分、失誤和真實命中率放在一起比，他本季最像："
                  + "、".join(f"{s} {n}（{zh(a)}{'，冠軍季' if c else ''}）" for s, n, a, c in tmpl) + "。")
        p5.append("只比數據輪廓，不代表打法一樣；比較對象只有資料庫裡有逐場資料的球隊。")
    if p5:
        secs.append({"h": "數據模板：他像誰", "p": p5})

    # ---- ⑥ 隱憂 ----
    p6 = [f"最近 {n_recent} 場是小樣本：一兩場的手感就能讓平均差好幾分。"]
    if pd.notna(rec["fg3"]) and pd.notna(bef["fg3"]) and rec["fg3"] - bef["fg3"] >= 0.08 and rec["fg3a_g"] < 5:
        p6.append(f"三分命中率跳到 {_p(rec['fg3'])}，但每場只投 {rec['fg3a_g']:.1f} 顆，很容易回落。")
    if rec["tov_g"] - bef["tov_g"] >= 1:
        p6.append(f"失誤也多了：每場 {bef['tov_g']:.1f} → {rec['tov_g']:.1f} 次，球權變多的代價。")
    if rec["min_g"] - bef["min_g"] >= 4:
        p6.append(f"上場時間增加 {rec['min_g'] - bef['min_g']:.1f} 分鐘，體能負擔要留意。")
    secs.append({"h": "隱憂：接下來看什麼", "p": p6})

    # ---- 標題 ----
    if big:
        _, key, lab, a, b, f, hb = big[0]
        q = "他變了什麼？" if (b > a) == hb else "發生了什麼事？"
    else:
        q = "穩定的秘密是什麼？"
    return {"kicker": f"球員專題｜{zh(ab)}",
            "title": f"{name} 近 {n_recent} 場 {rec['pts_g']:.1f} 分、三圍 {_p(rec['fg'])}/{_p(rec['fg3'])}/{_p(rec['ft'])}：{q}",
            "dek": "依序回答：數字 → 前後差在哪 → 得分方式 → 隊友影響 → 像誰 → 隱憂。",
            "sections": secs, "compare": pd.DataFrame(rows)}


# =====================================================================
# C. 球隊專題（奪冠列車）
# =====================================================================
def _team_games(tg, abbr):
    d = _num(tg)
    if "season_type" in d:
        d = d[d["season_type"] == "Regular Season"]
    keep = ["game_id", "team_id", "abbreviation", "fga", "fta", "oreb", "dreb", "tov", "pts", "fg3m", "fg3a"]
    opp = d[keep].rename(columns={c: f"o_{c}" for c in keep if c != "game_id"})
    m = d.merge(opp, on="game_id")
    m = m[m["team_id"] != m["o_team_id"]]
    return m[m["abbreviation"] == abbr].sort_values("game_date").reset_index(drop=True)


def _team_split(m):
    s = m.sum(numeric_only=True)
    n = len(m)
    poss = s["fga"] - s["oreb"] + s["tov"] + 0.44 * s["fta"]
    o_poss = s["o_fga"] - s["o_oreb"] + s["o_tov"] + 0.44 * s["o_fta"]
    return {"g": n, "w": int((m["wl"] == "W").sum()),
            "margin": (s["pts"] - s["o_pts"]) / n,
            "off": s["pts"] / poss * 100 if poss else np.nan,
            "def": s["o_pts"] / o_poss * 100 if o_poss else np.nan,
            "fg3": _pct(s["fg3m"], s["fg3a"]), "fg3a": s["fg3a"] / n,
            "o_fg3": _pct(s["o_fg3m"], s["o_fg3a"]),
            "reb": (_pct(s["oreb"], s["oreb"] + s["o_dreb"]) + _pct(s["dreb"], s["dreb"] + s["o_oreb"])) / 2,
            "tov": s["tov"] / poss if poss else np.nan,
            "ast": _pct(s["ast"], s["fgm"]),
            "pace": (poss + o_poss) / 2 / n}


T_COMPARE = [  # （鍵, 名稱, 有意義的變化量, 格式, 越大越好?）
    ("margin", "每場淨勝分", 3, "{:+.1f}", True), ("off", "進攻效率（每 100 回合得分）", 3, "{:.1f}", True),
    ("def", "防守效率（每 100 回合失分）", 3, "{:.1f}", False), ("fg3", "三分命中率", 0.03, "pct", True),
    ("fg3a", "每場三分出手", 3, "{:.1f}", True), ("o_fg3", "對手三分命中率", 0.03, "pct", False),
    ("reb", "籃板率", 0.02, "pct", True), ("tov", "失誤率（每回合）", 0.015, "pct", False),
    ("ast", "助攻率（進球裡有幾成是助攻）", 0.05, "pct", True), ("pace", "節奏（每場回合數）", 2, "{:.1f}", True),
]


def team_feature(abbr, tg, pg, T, champs_p, champ_avg, axes, most_like, zh=lambda a: a, n_recent=10):
    """一支球隊的專題。tg/pg＝本季逐場；T＝season_stats.team_table（含 champ_idx）；axes＝season_stats.TEAM_AXES"""
    m = _team_games(tg, abbr)
    if len(m) < n_recent + 5:
        return None
    rec, bef = _team_split(m.tail(n_recent)), _team_split(m.iloc[:-n_recent])
    row = T.set_index("abbreviation").loc[abbr]
    secs = []
    T_ = T.sort_values("champ_idx", ascending=False).reset_index(drop=True)
    rank_idx = int(T_.index[T_["abbreviation"] == abbr][0]) + 1

    # ---- ① 開場 ----
    p1 = [f"{zh(abbr)} 本季 <b>{int(row['win'])}-{int(row['l'])}</b>，淨效率（每 100 回合淨勝分）聯盟第 "
          f"{int(row['rk_net_rating'])}，冠軍指數 {row['champ_idx']:.0f}（30 隊第 {rank_idx}）。",
          f"最近 {n_recent} 場 <b>{rec['w']}-{n_recent - rec['w']}</b>，每場淨勝 {rec['margin']:+.1f} 分；"
          f"之前 {bef['g']} 場是 {bef['w']}-{bef['g'] - bef['w']}、{bef['margin']:+.1f} 分。"]
    secs.append({"h": "開場數據", "p": p1})

    # ---- ② 前後對比 ----
    rows, ch = [], []
    for key, lab, th, f, hb in T_COMPARE:
        a, b = bef[key], rec[key]
        if pd.isna(a) or pd.isna(b):
            continue
        rows.append({"項目": lab, f"前 {bef['g']} 場": _fmt(a, f), f"最近 {n_recent} 場": _fmt(b, f),
                     "變化": (f"{(b - a) * 100:+.1f} 個百分點" if f == "pct" else _sign(b - a))})
        if key != "margin":
            ch.append((abs(b - a) / th, key, lab, a, b, f, hb))
    ch.sort(reverse=True)
    big = [c for c in ch if c[0] >= 1][:3]
    p2 = [f"{lab} {_fmt(a, f)} → <b>{_fmt(b, f)}</b>（{'變好' if (b > a) == hb else '變差'}）。"
          for _, key, lab, a, b, f, hb in big]
    if big:
        od, dd = rec["off"] - bef["off"], bef["def"] - rec["def"]
        if abs(od) >= 2 or abs(dd) >= 2:
            p2.append("淨勝分的變化主要來自" + ("進攻" if abs(od) >= abs(dd) else "防守") +
                      f"：進攻 {od:+.1f}、防守 {dd:+.1f}（每 100 回合，正數＝變好）。")
    elif abs(rec["margin"] - bef["margin"]) >= 3:
        p2.append(f"每場淨勝分變了 {rec['margin'] - bef['margin']:+.1f} 分，但拆開來看，進攻、防守、三分、籃板、失誤都只是小幅變化："
                  "可能是賽程遇到的對手強弱不同，或是接戰的運氣。")
    else:
        p2.append(f"最近 {n_recent} 場和之前差不多，攻守都沒有超過正常起伏的變化。")
    secs.append({"h": f"前後對比：前 {bef['g']} 場 vs 最近 {n_recent} 場", "p": p2})

    # ---- ③ 誰在帶動 ----
    p3 = []
    if pg is not None and not pg.empty:
        d = _num(pg[pg["abbreviation"] == abbr])
        if "season_type" in d:
            d = d[d["season_type"] == "Regular Season"]
        recent_ids = set(m.tail(n_recent)["game_id"])
        d_on = d[d["min"] > 0]
        r_ = d_on[d_on["game_id"].isin(recent_ids)].groupby(["player_id", "player_name"])[["pts", "plus_minus"]].agg(["mean", "size"])
        b_ = d_on[~d_on["game_id"].isin(recent_ids)].groupby(["player_id", "player_name"])["pts"].agg(["mean", "size"])
        if len(r_) and len(b_):
            j = pd.DataFrame({"pts_r": r_[("pts", "mean")], "n_r": r_[("pts", "size")],
                              "pm_r": r_[("plus_minus", "mean")]}).join(b_.rename(columns={"mean": "pts_b", "size": "n_b"}), how="inner")
            j = j[(j["n_r"] >= 5) & (j["n_b"] >= 5)]
            if len(j):
                j["up"] = j["pts_r"] - j["pts_b"]
                u = j.sort_values("up").iloc[-1]
                if u["up"] >= 3:
                    p3.append(f"得分進步最多的是 {u.name[1]}：{u['pts_b']:.1f} → <b>{u['pts_r']:.1f}</b> 分。")
                dn = j.sort_values("up").iloc[0]
                if dn["up"] <= -3:
                    p3.append(f"得分退步最多的是 {dn.name[1]}：{dn['pts_b']:.1f} → {dn['pts_r']:.1f} 分。")
                pm = j.sort_values("pm_r").iloc[-1]
                p3.append(f"最近 {n_recent} 場他在場上時球隊淨勝最多的是 {pm.name[1]}（平均 {pm['pm_r']:+.1f}）。")
        # 最近缺陣的主力
        reg = d_on.groupby(["player_id", "player_name"]).agg(n=("game_id", "size"), mn=("min", "mean"))
        reg = reg[reg["mn"] >= 25]
        for (pid_, nm), r in reg.iterrows():
            miss = n_recent - int(d_on[(d_on["player_id"] == pid_) & d_on["game_id"].isin(recent_ids)].shape[0])
            if miss >= 3:
                p3.append(f"{nm}（場均 {r['mn']:.0f} 分鐘）最近 {n_recent} 場缺陣 {miss} 場。")
    if p3:
        secs.append({"h": "誰在帶動", "p": p3})

    # ---- ④ 跟冠軍比 ----
    p4 = []
    like = most_like(row, champs_p) if champs_p is not None and not champs_p.empty else None
    if like:
        p4.append(f"六角輪廓（進攻、防守、三分、籃板、助攻、失誤）最像 <b>{like[0]} {zh(like[1])}</b>。")
    if champ_avg is not None and not champ_avg.empty:
        gaps = [(champ_avg[f"p_{c}"] - row[f"p_{c}"], n_, c) for n_, c, _ in axes]
        gaps.sort(reverse=True)
        g0 = gaps[0]
        if g0[0] > 5:
            p4.append(f"離冠軍平均差最多的是<b>{g0[1]}</b>（聯盟第 {int(row[f'rk_{g0[2]}'])}），"
                      "這是要成為冠軍隊最需要補的地方。")
        else:
            p4.append("六項都不輸歷屆冠軍的平均，沒有明顯弱點。")
    if p4:
        secs.append({"h": "跟歷屆冠軍比", "p": p4})

    # ---- ⑤ 隱憂 ----
    p5 = []
    winning = set(T[T["win_pct"] > 0.5]["abbreviation"])
    vs = m[m["o_abbreviation"].isin(winning - {abbr})]
    if len(vs) >= 3:
        p5.append(f"對戰績五成以上的球隊 {int((vs['wl'] == 'W').sum())}-{int((vs['wl'] != 'W').sum())}"
                  f"（整季勝率 {row['win_pct']:.0%}）。")
    close = m[(m["pts"] - m["o_pts"]).abs() <= 5]
    if len(close) >= 3:
        p5.append(f"5 分以內的接戰 {int((close['wl'] == 'W').sum())}-{int((close['wl'] != 'W').sum())}："
                  "接戰的勝負比較靠運氣，戰績可能被高估或低估。")
    m2 = m.copy()
    m2["rest"] = (m2["game_date"] - m2["game_date"].shift(1)).dt.days - 1
    b2b = m2[m2["rest"] == 0]
    if len(b2b) >= 2:
        p5.append(f"背靠背（連續兩天比賽）的第二天 {int((b2b['wl'] == 'W').sum())}-{int((b2b['wl'] != 'W').sum())}。")
    if p5:
        secs.append({"h": "隱憂：接下來看什麼", "p": p5})

    up = rec["margin"] - bef["margin"]
    q = "他們變強了嗎？" if up >= 4 else ("哪裡出了問題？" if up <= -4 else "這支球隊的真實水準在哪？")
    return {"kicker": f"球隊專題｜{zh(abbr)}",
            "title": f"{zh(abbr)} 最近 {n_recent} 場 {rec['w']}-{n_recent - rec['w']}、每場淨勝 {rec['margin']:+.1f} 分：{q}",
            "dek": "依序回答：數字 → 前後差在哪 → 誰在帶動 → 跟冠軍比 → 隱憂。",
            "sections": secs, "compare": pd.DataFrame(rows)}


# =====================================================================
# 球隊故事（2026-12-01）：每一支球隊都是主角——這一季、過去、下一步
# 「這一季」用上面的 team_feature；這裡是「過去」和「下一步」。
# 只寫資料算得出來的事：不寫交易傳聞、不寫奪冠機率。
# =====================================================================
ROUND_NAME = {0: "首輪", 1: "第二輪", 2: "分區決賽", 3: "總冠軍賽", 4: "奪冠"}


def _po_text(r):
    """季後賽結果的白話：沒進／首輪出局／打到分區決賽／奪冠"""
    if not r["made_po"]:
        return "沒進季後賽"
    if r["rounds"] >= 4:
        return "奪冠"
    return "首輪出局" if r["rounds"] == 0 else f"打到{ROUND_NAME[r['rounds']]}"


def _po_phrase(r):
    """接在句子裡用：沒進季後賽／季後賽首輪出局／季後賽打到分區決賽／奪冠"""
    t = _po_text(r)
    return t if t in ("沒進季後賽", "奪冠") else "季後賽" + t


def _eras(h):
    """依「隊上得分王」切出時代：同一個人連續當 2 季以上得分王，就算一個時代"""
    if "top_name" not in h:
        return []
    out, start = [], 0
    names = list(h["top_name"].fillna(""))
    for i in range(1, len(names) + 1):
        if i == len(names) or names[i] != names[start]:
            if names[start] and i - start >= 2:
                out.append((start, i - 1))
            start = i
    return out


def team_past(abbr, hist, row=None, zh=lambda a: a):
    """球隊故事・過去：這支球隊過去每一季（hist＝season_stats.team_history）走過什麼；
    row＝本季這隊的六角百分等級，用來找「隊史最像今年的一季」"""
    if hist is None or hist.empty:
        return None
    h = hist.reset_index(drop=True)
    n = len(h)
    secs = []
    # ① 一句話
    po_n, titles = int(h["made_po"].sum()), list(h.loc[h["champion"], "season"])
    best = h.loc[h["net_rating"].idxmax()]
    worst = h.loc[h["net_rating"].idxmin()]
    p1 = [f"資料庫裡的 {n} 季（{h['season'].iloc[0]}～{h['season'].iloc[-1]}），{zh(abbr)} 進了 <b>{po_n} 次季後賽</b>"
          + (f"，拿下 <b>{len(titles)} 座總冠軍</b>（{'、'.join(titles)}）。" if titles else "，還沒拿過總冠軍。"),
          f"最強的一季是 {best['season']}：{int(best['w'])}-{int(best['l'])}，淨效率 {best['net_rating']:+.1f}"
          f"（聯盟第 {int(best['rk_net_rating'])}），{_po_phrase(best)}。",
          f"最低潮是 {worst['season']}：{int(worst['w'])}-{int(worst['l'])}，淨效率 {worst['net_rating']:+.1f}。"]
    secs.append({"h": "這支球隊的 " + str(n) + " 季", "p": p1})
    # ② 時代
    eras = _eras(h)
    if eras:
        p2 = []
        for a, b in eras[-4:]:
            seg = h.iloc[a:b + 1]
            far = seg.loc[seg["rounds"].idxmax()] if seg["made_po"].any() else None
            p2.append(f"{seg['season'].iloc[0]}～{seg['season'].iloc[-1]}：<b>{seg['top_name'].iloc[0]}</b> 的時代"
                      f"（{len(seg)} 季當隊上得分王，季後賽 {int(seg['made_po'].sum())} 次"
                      + (f"，最好成績{_po_text(far)}（{far['season']}）" if far is not None else "")
                      + "）。")
        secs.append({"h": "每個時代的主角", "p": p2})
    # ③ 最近幾季
    p3 = []
    last = h.iloc[-1]
    k = 0
    for v in reversed(list(h["made_po"])):
        if v != last["made_po"]:
            break
        k += 1
    p3.append(f"上一季 {last['season']}：{int(last['w'])}-{int(last['l'])}，{_po_phrase(last)}。"
              + (f"已經連續 {k} 季進季後賽。" if last["made_po"] and k >= 2 else
                 (f"已經連續 {k} 季沒進季後賽。" if not last["made_po"] and k >= 2 else "")))
    won = h[h["rounds"] >= 1]
    if len(won):
        lw = won.iloc[-1]
        p3.append(f"最近一次在季後賽贏下系列賽是 {lw['season']}（{_po_text(lw)}）。")
    secs.append({"h": "最近幾季", "p": p3})
    # ④ 隊史最像今年的一季
    if row is not None:
        pc = [c for c in h.columns if c.startswith("p_") and c != "p_net_rating" and c in row.index]
        if pc:
            d = ((h[pc] - row[pc].astype(float)) ** 2).sum(axis=1) ** 0.5
            j = d.idxmin()
            sim = h.loc[j]
            secs.append({"h": "隊史最像今年的一季", "p": [
                f"今年的六角輪廓（進攻、防守、三分、籃板、助攻、失誤）最像隊史的 <b>{sim['season']}</b>："
                f"那一季 {int(sim['w'])}-{int(sim['l'])}，{_po_phrase(sim)}。",
                "這只是「打法長得像」，不是預測：陣容、對手和傷病都不一樣。"]})
    return {"kicker": f"球隊故事・過去｜{zh(abbr)}",
            "title": f"{zh(abbr)} 的 {n} 季：{po_n} 次季後賽、{len(titles)} 座冠軍",
            "dek": "依序回答：整體走過什麼 → 每個時代的主角 → 最近幾季 → 隊史哪一季最像今年。",
            "sections": secs, "compare": None}


def _prev_season(s):
    y = int(str(s)[:4]) - 1
    return f"{y}-{str(y + 1)[2:]}"


def team_next(abbr, row, champ_avg, lgp, champs, axes, zh=lambda a: a):
    """球隊故事・下一步：跟歷屆冠軍的標準比，最該補什麼、該守住什麼；歷屆冠軍有沒有人從同樣的弱點補起來。
    row＝本季這隊（含 p_、rk_）；lgp＝season_stats.league_profiles（每隊每季的百分等級）"""
    if row is None or champ_avg is None or champ_avg.empty:
        return None
    gaps = sorted([(float(champ_avg[f"p_{c}"] - row[f"p_{c}"]), name, c) for name, c, _ in axes], reverse=True)
    secs = []
    need = [g for g in gaps if g[0] > 5][:2]
    keep = [g for g in gaps if g[0] <= 0][-2:]
    p1 = []
    if need:
        p1.append("最該補：" + "；".join(
            f"<b>{nm}</b>（聯盟第 {int(row[f'rk_{c}'])}，百分等級 {row[f'p_{c}']:.0f}，歷屆冠軍平均 {champ_avg[f'p_{c}']:.0f}）"
            for _, nm, c in need) + "。")
    else:
        p1.append("六項都不輸歷屆冠軍的平均太多，沒有明顯短板。")
    if keep:
        p1.append("要守住的強項：" + "、".join(f"<b>{nm}</b>（聯盟第 {int(row[f'rk_{c}'])}）" for _, nm, c in reversed(keep)) + "。")
    secs.append({"h": "跟冠軍標準比：缺什麼、有什麼", "p": p1})
    # 歷屆冠軍怎麼補
    if need and lgp is not None and not lgp.empty and champs is not None and not champs.empty:
        _, nm, c = need[0]
        thr = float(champ_avg[f"p_{c}"]) - 15
        rows_ = []
        for s_, tid, ab in zip(champs["season"], champs["team_id"], champs.get("abbreviation", champs["team_id"])):
            pre = lgp[(lgp["season"] == _prev_season(s_)) & (lgp["team_id"] == tid)]
            now = lgp[(lgp["season"] == s_) & (lgp["team_id"] == tid)]
            if len(pre) and len(now) and pre[f"p_{c}"].iloc[0] < thr:
                rows_.append((s_, ab, int(pre[f"rk_{c}"].iloc[0]), int(now[f"rk_{c}"].iloc[0])))
        up = [r_ for r_ in rows_ if r_[3] < r_[2]]
        if rows_:
            p2 = [f"歷屆冠軍裡，有 {len(rows_)} 位在奪冠前一季，{nm}也低於冠軍水準。"]
            if up:
                p2.append(f"其中 {len(up)} 位在奪冠那季把名次往前推：" + "；".join(
                    f"{s_} {zh(ab)}（{nm}聯盟第 {a} → 第 {b}）" for s_, ab, a, b in up[-3:]) + "。")
            if len(up) < len(rows_):
                p2.append(f"另外 {len(rows_) - len(up)} 位奪冠那季{nm}沒有變好，是靠其他強項拿下冠軍：短板不一定要補滿。")
            p2.append("想看冠軍奪冠前一季到奪冠那季的變化，可以對照冠軍故事「奪冠前一季」。")
            secs.append({"h": f"歷屆冠軍怎麼面對{nm}這個短板", "p": p2})
        else:
            secs.append({"h": f"歷屆冠軍怎麼面對{nm}這個短板", "p": [
                f"歷屆冠軍在奪冠前一季，{nm}幾乎都已經在冠軍水準附近：這個短板在冠軍裡沒有前例，要補的幅度很大。"]})
    # 接下來看什麼（可以每週回來對照的數字）
    p3 = []
    for _, nm, c in need:
        tgt = int(round(1 + (100 - float(champ_avg[f"p_{c}"])) / 100 * 29))     # 百分等級換回 30 隊的名次
        p3.append(f"{nm}：現在聯盟第 {int(row[f'rk_{c}'])}；歷屆冠軍平均大約是聯盟第 {tgt} 名，追到這附近才算補上。")
    if lgp is not None and not lgp.empty and champs is not None and not champs.empty:
        cr = lgp.merge(champs[["season", "team_id"]], on=["season", "team_id"])["rk_net_rating"].dropna()
        if len(cr):
            top5 = float((cr <= 5).mean())
            rk = int(row["rk_net_rating"])
            p3.append(f"淨效率：現在聯盟第 {rk}；歷屆冠軍有 {top5:.0%} 在例行賽淨效率前 5 名"
                      + ("，這一項已經在冠軍水準。" if rk <= 5 else "，要往前追。"))
    secs.append({"h": "接下來看什麼", "p": p3})
    return {"kicker": f"球隊故事・下一步｜{zh(abbr)}",
            "title": f"{zh(abbr)} 要變成冠軍隊，最缺的是" + ("、".join(nm for _, nm, _ in need) if need else "穩定度") + "？",
            "dek": "只用數據回答：跟歷屆冠軍的標準差多少 → 冠軍有沒有補過同樣的弱點 → 接下來看哪幾個數字。",
            "sections": secs, "compare": None}


def big_three_lines(B3, CB, zh=lambda a: a, n_top=10):
    """第三主角（11/30）的發現框文字：誰最靠前三號、誰最分散、第三號誰扛最多，再和歷屆冠軍比。
    B3＝season_stats.big_three 的結果（依列車順序）；CB＝season_stats.champ_big_three 的結果。回傳 (lines, check)"""
    if B3 is None or B3.empty:
        return [], None
    hi = B3.sort_values("top3", ascending=False).iloc[0]
    lo = B3.sort_values("top3").iloc[0]
    t3 = B3.sort_values("s3", ascending=False).iloc[0]
    lines = [f"最靠前三號的是{zh(hi['abbreviation'])}：{hi['n1']}、{hi['n2']}、{hi['n3']} 合計佔全隊得分 {_p(hi['top3'])}；"
             f"最分散的是{zh(lo['abbreviation'])}（{_p(lo['top3'])}）",
             f"第三號扛最多的是{zh(t3['abbreviation'])}的 {t3['n3']}：一個人佔全隊 {_p(t3['s3'])}"]
    if CB is None or CB.empty:
        return lines, "歷屆冠軍的對照需要 player_season_stats，目前讀不到。"
    med, s3m = float(CB["top3"].median()), float(CB["s3"].median())
    D = B3.head(n_top)
    ok = D[D["top3"] >= med]
    lines.append(f"列車前 {len(D)} 隊裡，有 {len(ok)} 隊的前三號合計比歷屆冠軍中位數（{_p(med)}）還高"
                 + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
    mx, mn = CB.iloc[0], CB.iloc[-1]
    check = (f"歷屆 {len(CB)} 位冠軍的前三號得分手，例行賽合計佔全隊 {_p(med)}（中位數；最高 {mx['season']} {zh(mx['abbreviation'])} "
             f"{_p(mx['top3'])}、最低 {mn['season']} {zh(mn['abbreviation'])} {_p(mn['top3'])}），第三號中位數佔 {_p(s3m)}。"
             "高於或低於冠軍中位數都不代表會不會奪冠——冠軍裡兩種都有，要看冠軍故事「陣容深度」的全聯盟比較。")
    return lines, check
