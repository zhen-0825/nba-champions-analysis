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


def go_ahead_lines(by, summ, champ_top=None, zh=lambda a: a):
    """最後一擊（12/03）的發現框文字：誰投進最多超前球、幾成交給頭號得分手，再和歷屆冠軍頭號得分手的得分佔比對照。
    by、summ＝season_stats.go_ahead_shots 的結果；champ_top＝歷屆冠軍頭號得分佔比的中位數（沒有就不寫）。回傳 (lines, check)"""
    if by is None or by.empty or not summ.get("shots"):
        return [], None
    b = by.iloc[0]
    tied = by[by["n"] == b["n"]]
    who = "、".join(f"{r['player_name']}（{zh(r['team_abbr'])}）" for _, r in tied.head(3).iterrows())
    lines = [f"本季投進最多「最後一擊」的是 {who}：各 {int(b['n'])} 球",
             f"{summ['games']} 場關鍵時刻比賽裡，有 {summ['shots']} 場是在最後 5 分鐘才決定誰超前到底；"
             f"這些超前球有 {_p(summ['three_share'])} 是三分、{_p(summ['ft_share'])} 是罰球"]
    check = None
    if summ.get("top_share") is not None:
        lines.append(f"其中 {_p(summ['top_share'])} 是各隊頭號得分手投進的（紫色長條），其他都是隊友")
        if champ_top is not None:
            check = (f"歷屆冠軍的頭號得分手，例行賽平均得全隊 {_p(champ_top)} 的分（中位數，冠軍故事「陣容深度」）。"
                     f"本季最後一擊交給頭號的比例是 {_p(summ['top_share'])}："
                     + ("比他們平常的得分佔比高，最後關頭更集中在頭號身上。" if summ["top_share"] > champ_top
                        else "沒有比平常的得分佔比高，最後關頭也常常是隊友出手。")
                     + "歷史比賽沒有逐回合紀錄，所以沒辦法算歷屆冠軍自己的最後一擊。")
    return lines, check

# ===== 12/04 新增：開季步調（複製下面全部，貼在你的 stories.py 最後面）=====


def pace_lines(F, n, CF, order=None, zh=lambda a: a, n_top=10):
    """開季步調（12/04）的發現框文字：前 n 場誰贏最多、列車前 10 隊誰追上冠軍的開季步調、冠軍開季慢的例子。
    F＝season_stats.first_n_record；CF＝season_stats.champ_first_n；order＝依冠軍指數排好的球隊代號。回傳 (lines, check)"""
    if F is None or F.empty or not n:
        return [], None
    best = F.sort_values(["w_n", "w_all"], ascending=False).iloc[0]
    tie = F[F["w_n"] == best["w_n"]]
    who = "、".join(zh(a) for a in tie["abbreviation"])
    lines = [f"前 {n} 場贏最多的是{who}：{int(best['w_n'])}-{n - int(best['w_n'])}"]
    if CF is None or CF.empty:
        return lines, "歷屆冠軍的對照需要 team_games、games、champions 三張表，目前讀不到。"
    med = float(CF["w_n"].median())
    D = F.set_index("abbreviation").reindex(order[:n_top]).dropna(subset=["w_n"]).reset_index() if order else F
    ok = D[D["w_n"] >= med]
    lines.append(f"列車前 {len(D)} 隊裡，有 {len(ok)} 隊的前 {n} 場追上歷屆冠軍的中位數（{med:g} 勝）"
                 + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
    slow = CF.sort_values(["w_n", "season"]).iloc[0]
    lines.append(f"開季最慢的冠軍是 {slow['season']} {zh(slow['abbreviation'])}：前 {n} 場 {int(slow['w_n'])}-{n - int(slow['w_n'])}，"
                 f"整季勝率還是有 {_p(slow['pct_all'])}——開季慢，不代表沒機會。")
    up = int((CF["pct_all"] > CF["pct_n"]).sum())
    check = (f"歷屆 {len(CF)} 位冠軍奪冠那季，前 {n} 場勝場中位數 {med:g} 勝（勝率 {_p(med / n)}）；"
             f"其中 {up} 位整季勝率比前 {n} 場還高，也就是開季之後越打越好。"
             "冠軍故事「月份趨勢」看的是冠軍整季每個月怎麼變；這裡只看最前面這一段。"
             f"前 {n} 場只佔整季 82 場的 {n / 82:.0%}，一兩場的差別都還很大。")
    return lines, check

# ===== 12/05 新增：打強隊（複製下面全部，貼在你的 stories.py 最後面）=====
def strong_lines(VS, CV, order, zh=lambda a: a, n_top=10):
    """打強隊（12/05）的發現框文字：誰對強隊贏最多、列車前 10 隊誰達到歷屆冠軍對強隊的勝率、冠軍裡最低的例子。
    VS＝season_stats.vs_strong；CV＝season_stats.champ_vs_strong；order＝依列車順序的球隊縮寫。回傳 (lines, check)"""
    if VS is None or VS.empty:
        return [], None
    ok_g = VS[VS["s_g"] >= 5]
    best = (ok_g if len(ok_g) else VS).sort_values(["s_pct", "s_g"], ascending=False).iloc[0]
    lines = [f"對強隊打得最好的是{zh(best['abbreviation'])}：對勝率五成以上的球隊 {int(best['s_w'])}-{int(best['s_g'] - best['s_w'])}"
             f"（{_p(best['s_pct'])}）"]
    D = VS.set_index("abbreviation").reindex([a for a in order if a in set(VS["abbreviation"])][:n_top]).reset_index()
    gap = (D["k_pct"] - D["s_pct"]).dropna()
    if len(gap):
        ks, ss_ = D["k_pct"].mean(), D["s_pct"].mean()
        lines.append(f"列車前 {len(D)} 隊對弱隊平均贏 {_p(ks)}，對強隊 {_p(ss_)}"
                     + (f"，少了 {(ks - ss_) * 100:.0f} 個百分點。" if ks > ss_ else "，對強隊反而不比較差。"))
    if CV is None or CV.empty:
        return lines, "歷屆冠軍的對照需要 team_games、games、league_team_seasons、champions 四張表，目前讀不到。"
    med = float(CV["s_pct"].median())
    ok = D[D["s_pct"] >= med]
    lines.append(f"列車前 {len(D)} 隊裡，有 {len(ok)} 隊對強隊的勝率達到歷屆冠軍的中位數（{_p(med)}）"
                 + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
    lo = CV.sort_values("s_pct").iloc[0]
    check = (f"歷屆 {len(CV)} 位冠軍奪冠那季，對整季勝率五成以上的球隊勝率中位數 {_p(med)}"
             f"（最低：{lo['season']} {zh(lo['abbreviation'])} {int(lo['s_w'])}-{int(lo['s_g'] - lo['s_w'])}、{_p(lo['s_pct'])}）。"
             "冠軍故事「籤運與傷兵」看的是季後賽對手強不強；這裡看例行賽遇到強隊時贏不贏。"
             "本季的強弱用對手到今天為止的勝率，開季一兩場就可能讓一隊從強變弱，只能當早期訊號。")
    return lines, check

# ===== 12/06 本季故事：淨勝分換算的勝場 =====
def pythag_lines(P, top10, CP=None, NX=None, zh=lambda a: a):
    """淨勝分換算（12/06）的發現框文字：誰比得分差多贏最多、列車前 10 隊誰的戰績有一部分是險勝撐起來的，
    再和歷屆冠軍的場均淨勝分比；回傳 (發現的幾句, 對照框的一句)。"""
    lines, chk = [], "歷屆冠軍的對照需要 league_team_seasons（pts、opp_pts）和 champions，目前讀不到。"
    if P is None or P.empty:
        return lines, chk
    b = P.sort_values("luck", ascending=False).iloc[0]
    lines.append(f"比得分差多贏最多的是{zh(b['abbreviation'])}：實際 {int(b['w'])} 勝，用得分、失分換算只值 "
                 f"{b['exp_w']:.1f} 勝，多贏 {b['luck']:.1f} 場；5 分以內的比賽 {b['close_w']}-{b['close_g'] - b['close_w']}。")
    T = P[P["abbreviation"].isin(top10)]
    up = T[T["luck"] >= 2].sort_values("luck", ascending=False)
    if len(up):
        lines.append(f"列車前 10 隊裡，{len(up)} 隊比換算多贏 2 場以上："
                     + "、".join(f"{zh(a)}（+{v:.1f}）" for a, v in zip(up["abbreviation"], up["luck"]))
                     + "——戰績有一部分是險勝撐起來的，得分差沒有戰績那麼好看。")
    else:
        lines.append("列車前 10 隊的戰績都和得分差對得上（沒有一隊多贏 2 場以上）。")
    if CP is not None and len(CP):
        med_m, med_l = CP["margin"].median(), CP["luck82"].median()
        ok = T[T["margin"] >= med_m]
        lines.append(f"歷屆冠軍奪冠那季場均淨勝分的中位數是 {med_m:+.1f} 分；列車前 10 隊有 {len(ok)} 隊達到"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        lo = CP.loc[CP["luck82"].idxmin()]
        how = ("冠軍的戰績和得分差對得上，靠的是平常就贏很多分，不是險勝" if abs(med_l) < 1.5 else
               "冠軍的戰績比得分差還好，險勝也贏得比較多" if med_l > 0 else "冠軍的戰績比得分差還差一點")
        chk = (f"歷屆 {len(CP)} 位冠軍：實際勝場和換算勝場的差，中位數是每 82 場 {med_l:+.1f} 場——{how}"
               + (f"（最「吃虧」的：{lo['season']} {zh(lo['abbreviation'])}，比換算少贏 {abs(lo['luck82']):.1f} 場還是奪冠）"
                  if lo["luck82"] < 0 else "") + "。")
    if NX is not None and {"多贏", "少贏"}.issubset(NX.index):
        chk += (f" 驗證：歷年比換算多贏 3 場以上的 {int(NX.loc['多贏', 'n'])} 個隊季，下一季勝率平均 "
                f"{NX.loc['多贏', 'chg']:+.0f} 個百分點；少贏 3 場以上的 {int(NX.loc['少贏', 'n'])} 個隊季平均 "
                f"{NX.loc['少贏', 'chg']:+.0f} 個百分點。")
    return lines, chk

# ===== 12/07 新增：大勝與大敗（複製下面全部，貼在你的 stories.py 最後面）=====
def blowout_lines(B, top, CB, med, zh=lambda a: a):
    """大勝與大敗（12/07）的發現文字。B＝ss.blowouts 的結果、top＝列車前 10 隊的縮寫、
    CB／med＝ss.champ_blowouts 的結果（讀不到歷史時是空的）。回傳 (發現的幾句話, 對照框的一句話)。"""
    lines, chk = [], "歷屆冠軍的對照需要先在 Supabase 執行 docs/sql/2026-12-07_大勝與大敗.sql（建立 team_margin_mv）。"
    if B is None or B.empty:
        return ["本季還沒有已打完的例行賽。"], chk
    T = B[B["abbreviation"].isin(top)]
    best = B.iloc[0]                       # B 已經依被打爆率由少到多排
    lines.append(f"本季最少被打爆的是{zh(best['abbreviation'])}：{int(best['g'])} 場只有 {int(best['big_l'])} 場輸 15 分以上"
                 f"（輸球平均只輸 {best['loss_avg']:.1f} 分）。" if pd.notna(best["loss_avg"]) else
                 f"本季最少被打爆的是{zh(best['abbreviation'])}：{int(best['g'])} 場還沒輸過球。")
    worst = T.sort_values("big_l_rate", ascending=False).iloc[0] if len(T) else None
    if worst is not None and worst["big_l"] > 0:
        lines.append(f"列車前 10 隊裡最常被打爆的是{zh(worst['abbreviation'])}：{int(worst['l'])} 場輸球有 {int(worst['big_l'])} 場輸 15 分以上"
                     f"（30 隊第 {int(worst['rk_big_l'])} 少）。")
    if med.get("冠軍") is not None:
        cm = med["冠軍"]
        ok = T[T["big_l_rate"] <= cm]
        lines.append(f"歷屆冠軍奪冠那季，平均每 100 場只有 {cm * 100:.0f} 場被打爆；列車前 10 隊有 {len(ok)} 隊做得到"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        rows = [f"其他強隊 {med['其他強隊'] * 100:.0f} 場" if "其他強隊" in med else "",
                f"全聯盟 {med['全聯盟'] * 100:.0f} 場" if "全聯盟" in med else ""]
        worst_c = CB.loc[CB["big_l_rate"].idxmax()] if len(CB) else None
        chk = (f"歷屆 {len(CB)} 位冠軍：每 100 場被打爆 {cm * 100:.0f} 場（中位數）；"
               + "、".join(r for r in rows if r) + "。"
               + (f"最常被打爆、最後還是奪冠的是 {worst_c['season']} {zh(worst_c['abbreviation'])}"
                  f"（{int(worst_c['games'])} 場被打爆 {int(worst_c['big_l'])} 場）。" if worst_c is not None else "")
               + "冠軍故事「贏球與輸球」：冠軍輸球時哪一項掉最多；這裡看的是輸得多慘。本季每隊只打二十幾場，一兩場就差很多。")
    return lines, chk

# ===== 12/08 新增：主力負荷（複製下面全部，貼在你的 stories.py 最後面）=====


def star_minutes_lines(SM, CM, zh=lambda a: a, n_top=10):
    """主力負荷（12/08）的發現框文字：誰的頭號打最多、最少分鐘，列車前段有幾隊比歷屆冠軍的頭號打更多。
    SM＝season_stats.star_minutes 的結果（依列車順序）；CM＝season_stats.champ_star_minutes 的結果。回傳 (lines, check)"""
    if SM is None or SM.empty:
        return [], None
    hi = SM.sort_values("mpg", ascending=False).iloc[0]
    lo = SM.sort_values("mpg").iloc[0]
    lines = [f"頭號得分手打最多的是{zh(hi['abbreviation'])}的 {hi['player_name']}：每場 {hi['mpg']:.1f} 分鐘"
             f"（30 隊第 1），打滿 40 分鐘以上 {int(hi['g40'])} 場；最少的是{zh(lo['abbreviation'])}的 "
             f"{lo['player_name']}（{lo['mpg']:.1f} 分鐘）"]
    g40 = SM.sort_values(["g40", "mpg"], ascending=False).iloc[0]
    if g40["g40"] > 0 and g40["player_name"] != hi["player_name"]:
        lines.append(f"打滿 40 分鐘以上最多場的是{zh(g40['abbreviation'])}的 {g40['player_name']}（{int(g40['g40'])} 場）。")
    if CM is None or CM.empty:
        return lines, "歷屆冠軍的對照需要 player_season_stats，目前讀不到。"
    med = float(CM["mpg"].median())
    D = SM.head(n_top)
    over = D[D["mpg"] >= med]
    lines.append(f"列車前 {len(D)} 隊裡，有 {len(over)} 隊的頭號得分手比歷屆冠軍的頭號（中位數 {med:.1f} 分鐘）打得更多"
                 + (f"：{'、'.join(zh(a) for a in over['abbreviation'])}。" if len(over) else "。"))
    mx, mn = CM.iloc[0], CM.iloc[-1]
    check = (f"歷屆 {len(CM)} 位冠軍的頭號得分手，奪冠那季例行賽每場打 {med:.1f} 分鐘（中位數；最多 {mx['season']} "
             f"{zh(mx['abbreviation'])} {mx['player_name']} {mx['mpg']:.1f} 分鐘、最少 {mn['season']} {zh(mn['abbreviation'])} "
             f"{mn['player_name']} {mn['mpg']:.1f} 分鐘）。冠軍故事「例行賽與季後賽」：進了季後賽，球星的上場時間會再往上加，"
             "所以例行賽就打很多分鐘的球隊，到季後賽能加的空間比較小。打得多不代表會輸，這裡只呈現負荷。")
    return lines, check

def three_point_lines(TP, CT, top10, zh=lambda a: a):
    """三分球（12/09）的發現框：本季誰投最準、誰投最多；列車前 10 隊有幾隊的命中率排名達到歷屆冠軍中位數；回傳（幾句發現, 對照框, 冠軍水準的命中率）。"""
    lines, chk, cut = [], "歷屆冠軍的對照需要 league_team_seasons 與 champions 兩張表，目前讀不到。", None
    if TP is None or TP.empty:
        return lines, chk, cut
    best = TP.sort_values("pct", ascending=False).iloc[0]
    most = TP.sort_values("rate", ascending=False).iloc[0]
    lines.append(f"本季三分投最準的是{zh(best['abbreviation'])}：命中率 {best['pct']:.1%}"
                 f"（三分出手佔全部出手 {best['rate']:.0%}，30 隊第 {int(best['rk_rate'])} 多）。")
    lines.append(f"三分投最多的是{zh(most['abbreviation'])}：全部出手有 {most['rate']:.0%} 是三分，"
                 f"命中率 {most['pct']:.1%}（30 隊第 {int(most['rk_pct'])}）。")
    n = min(10, len(TP))
    if n >= 5:
        hi_rate = TP.nsmallest(n, "rk_rate")["win_pct"].mean()
        hi_pct = TP.nsmallest(n, "rk_pct")["win_pct"].mean()
        lines.append(f"三分出手佔比前 {n} 隊平均勝率 {hi_rate:.0%}；三分命中率前 {n} 隊平均勝率 {hi_pct:.0%}。")
    if CT is not None and len(CT):
        med_pct, med_rate = float(CT["rk_pct"].median()), float(CT["rk_rate"].median())
        k = max(1, min(len(TP), int(round(med_pct))))
        cut = float(TP.sort_values("pct", ascending=False)["pct"].iloc[k - 1])   # 本季第 k 名的命中率＝冠軍水準
        ok = TP[TP["abbreviation"].isin(top10) & (TP["pct"] >= cut)]
        lines.append(f"列車前 10 隊裡，有 {len(ok)} 隊的三分命中率排進本季前 {k} 名（歷屆冠軍的中位數）"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        low = CT.sort_values("rk_pct", ascending=False).iloc[0]
        chk = (f"歷屆 {len(CT)} 位冠軍奪冠那季（例行賽，和同一季的球隊比）：三分命中率排名中位數第 {med_pct:.0f}、"
               f"三分出手佔比排名中位數第 {med_rate:.0f}"
               + ("——冠軍比較一致的是「投得準」，不一定「投得多」。" if med_pct < med_rate else "。")
               + f"命中率排名最後面的冠軍：{low['season']} {zh(low['abbreviation'])}（第 {int(low['rk_pct'])}）。"
               "冠軍故事「冠軍密碼」Q2：三分球時代。本季每隊只打二十幾場，命中率一兩場手感就會差 1 個百分點。")
    return lines, chk, cut

# ===== 12/10 新增：三分防守的文字（複製這一段，貼在 stories.py 最後面）=====


def three_defense_lines(D, stab, CD, top10, zh=lambda a: a):
    """三分防守（12/10）的發現框文字。D、stab＝season_stats.three_defense 的結果；
    CD＝season_stats.champ_three_defense 的結果；top10＝列車前 10 隊縮寫。回傳 (幾句發現, 對照框, 冠軍水準)"""
    if D is None or D.empty:
        return [], None, None
    a, b = D.iloc[0], D.sort_values("rate").iloc[0]
    lines = [f"三分防守數字最好的是{zh(a['abbreviation'])}：對手三分只投進 {a['pct']:.1%}（全聯盟最低）",
             f"最不讓對手投三分的是{zh(b['abbreviation'])}：對手每 100 次出手只有 {b['rate'] * 100:.0f} 次是三分"
             f"（對手三分命中率第 {int(b['rk_pct'])} 低）。"]
    if stab and pd.notna(stab["r_pct"]) and pd.notna(stab["r_rate"]):
        gap = stab["r_rate"] - stab["r_pct"]
        tail = ("「少讓對手投」前後半段比較一致，比較像球隊自己能控制的；「對手投不進」比較常變，多少帶點運氣。" if gap >= 0.15 else
                "「對手投不進」前後半段反而比較一致，本季的好防守不全是運氣。" if gap <= -0.15 else
                "兩個差不多，現在還分不出哪一個比較靠本事。")
        lines.append(f"把每隊的比賽切成前後兩半比一比（r 越接近 1＝前後越像）：少讓對手投 r ＝ {stab['r_rate']:+.2f}、"
                     f"對手投不進 r ＝ {stab['r_pct']:+.2f}。{tail}")
    if CD is None or CD.empty:
        return lines, "歷屆冠軍的對照需要 league_team_seasons 的對手三分資料，目前讀不到。", None
    mp, mr = float(CD["rk_pct"].median()), float(CD["rk_rate"].median())
    s = D["pct"].sort_values().reset_index(drop=True)
    cut = float(s.iloc[min(max(int(round(mp)), 1), len(s)) - 1])      # 冠軍中位數的名次 → 本季那一名的數字
    ok = D[D["abbreviation"].isin(top10) & (D["pct"] <= cut)]
    lines.append(f"列車前 {len(D[D['abbreviation'].isin(top10)])} 隊裡，有 {len(ok)} 隊達到冠軍水準（對手三分 {cut:.1%} 以下）"
                 + (f"：{'、'.join(zh(x) for x in ok['abbreviation'])}。" if len(ok) else "。"))
    word = ("「對手投不進」排得比較前面" if mp < mr else "「少讓對手投」排得比較前面" if mr < mp else "兩項排名一樣")
    worst = CD.loc[CD["rk_pct"].idxmax()]
    check = (f"歷屆 {len(CD)} 位冠軍，對手三分命中率排名中位數第 {mp:.0f} 低、對手三分出手佔比第 {mr:.0f} 少："
             f"{word}。也有例外：{worst['season']} {zh(worst['abbreviation'])} 讓對手三分命中率排到第 {int(worst['rk_pct'])} 低，還是奪冠。"
             "冠軍故事「防守端」第 4 節有每一季的比較。")
    return lines, check, cut

def shot_edge_lines(E, CE, r_now=None, r_hist=None, top10=(), zh=lambda a: a):
    """出手機會（12/11）的發現框文字：誰每場多出手最多、靠失誤還是靠籃板，列車前 10 隊幾隊達到冠軍水準。
    E＝season_stats.shot_edge 的表；CE＝season_stats.champ_shot_edge 的冠軍表。回傳 (lines, check, cut)
    cut＝冠軍水準：歷屆冠軍名次中位數，換成本季那一名的「每場多出手幾次」（讀不到歷史就是 None）"""
    if E is None or E.empty:
        return [], None, None
    S = E.sort_values("fga_d", ascending=False)
    hi, lo = S.iloc[0], S.iloc[-1]
    if max(hi["tov_d"], hi["oreb_d"]) < 0.3:
        src = "失誤和進攻籃板都和對手差不多，多出來的出手來自別的地方（例如比較少上罰球線：被犯規的那一次不算投籃出手）"
    else:
        src = "主要靠" + ("少失誤" if hi["tov_d"] >= hi["oreb_d"] else "搶進攻籃板")
    lines = [f"每場比對手多出手最多的是{zh(hi['abbreviation'])}：{hi['fga_d']:+.1f} 次"
             f"（失誤差 {hi['tov_d']:+.1f}、進攻籃板差 {hi['oreb_d']:+.1f}，{src}）；"
             f"最少的是{zh(lo['abbreviation'])}（{lo['fga_d']:+.1f} 次）"]
    if r_now is not None:
        word = "有一點關係" if abs(r_now) >= 0.3 else "幾乎沒有關係"
        lines.append(f"本季 30 隊「每場多出手幾次」和勝率的相關係數 r ＝ {r_now:+.2f}（{word}）")
    if CE is None or CE.empty:
        return lines, "歷屆冠軍的對照需要 league_team_seasons（fga、opp_fga、tov、opp_tov）和 champions，目前讀不到。", None
    med_rk = float(CE["rk"].median())
    k = int(max(1, min(len(S), round(med_rk))))
    cut = float(S["fga_d"].iloc[k - 1])
    D = E[E["abbreviation"].isin(list(top10))]
    ok = D[D["fga_d"] >= cut]
    lines.append(f"列車前 {len(D)} 隊裡，有 {len(ok)} 隊達到冠軍水準（每場多出手 {cut:+.1f} 次以上）"
                 + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
    pos = float((CE["fga_d"] > 0).mean())
    worst = CE.sort_values("rk", ascending=False).iloc[0]
    check = (f"歷屆 {len(CE)} 位冠軍奪冠那季，「每場比對手多出手幾次」在同一季排名的中位數是第 {med_rk:.0f} 名，"
             f"{pos:.0%} 的冠軍出手比對手多；排最後面的是 {worst['season']} {zh(worst['abbreviation'])}"
             f"（第 {int(worst['rk'])} 名、每場 {worst['fga_d']:+.1f} 次）——出手少一樣可以靠投得準奪冠。"
             + (f"歷年全聯盟「出手差 × 勝率」r ＝ {r_hist:+.2f}。" if r_hist is not None else "")
             + "冠軍故事「贏球與輸球」：冠軍輸球時掉最多的是命中率，失誤和進攻籃板這類「努力型」數據掉得少。")
    return lines, check, cut

# ===== 12/14 新增：高效得分手（複製下面全部，貼在你的 stories.py 最後面）=====


def efficient_lines(E, CH, top_ids=(), zh=lambda a: a):
    """高效得分手（12/14）的發現框文字：誰最有效率、列車前段的頭號得分手有幾位達到歷屆冠軍頭號的水準。
    E＝season_stats.efficient_scorers；CH＝season_stats.champ_top_scorer_ts；top_ids＝列車前 10 隊的縮寫。回傳 (lines, check)"""
    if E is None or E.empty:
        return [], None
    e0 = E.iloc[0]
    lg = float(e0["lg_ts"])
    lines = [f"場均 18 分以上的 {len(E)} 位主力裡，最有效率的是{zh(e0['abbreviation'])}的 {e0['player_name']}："
             f"真實命中率 {_p(e0['ts'], 1)}，比聯盟平均（{_p(lg, 1)}）高 {e0['rel'] * 100:.1f} 個百分點，場均 {e0['pts_g']:.1f} 分"]
    lo = E.iloc[-1]
    if lo["rel"] < 0:
        lines.append(f"效率最低的是{zh(lo['abbreviation'])}的 {lo['player_name']}（比聯盟平均低 {-lo['rel'] * 100:.1f} 個百分點）："
                     "得分多，但要投比較多球才拿得到")
    if CH is None or CH.empty:
        return lines, "歷屆冠軍的對照需要 player_season_stats 和 league_team_seasons，目前讀不到。"
    med = float(CH["rel"].median())
    hl = lambda v: f"高 {v * 100:.1f}" if v >= 0 else f"低 {-v * 100:.1f}"     # 正數寫「高」、負數寫「低」
    T = E[E["is_top"] & E["abbreviation"].isin(list(top_ids))]
    ok = T[T["rel"] >= med]
    lines.append(f"列車前 10 隊的頭號得分手裡，有 {len(T)} 位場均 18 分以上；其中 {len(ok)} 位的效率達到歷屆冠軍頭號得分手的中位數"
                 f"（比聯盟平均{hl(med)} 個百分點）" + (f"：{'、'.join(ok['player_name'])}。" if len(ok) else "。"))
    hi, lw = CH.iloc[0], CH.iloc[-1]
    below = int((CH["rel"] < 0).sum())
    check = (f"歷屆 {len(CH)} 位冠軍的頭號得分手，例行賽真實命中率比同季聯盟平均{hl(med)} 個百分點（中位數）；"
             f"最高 {hi['season']} {hi['player_name']}（{hi['rel'] * 100:+.1f}）、最低 {lw['season']} {lw['player_name']}"
             f"（{lw['rel'] * 100:+.1f}）。{len(CH)} 位裡有 {below} 位比聯盟平均低——"
             + ("大多數冠軍的頭號得分手都比聯盟平均準，但不是每一位都是。" if below * 2 < len(CH)
                else "冠軍的頭號得分手不一定比聯盟平均準。")
             + "歷史是整季 82 場，本季才二十幾場。")
    return lines, check

# ===== 12/15 新增：籃板的故事文字（複製下面全部，貼在你的 stories.py 最後面）=====


def rebound_lines(R, R10, CR, side, hist=None, zh=lambda a: a):
    """籃板（12/15）的發現框文字：回傳 (句子串列, 對照假設)。side＝"dreb"（防守籃板）或 "oreb"（進攻籃板）。
    R＝rebound_table（30 隊）、R10＝列車前 10 隊、CR＝champ_rebound_ranks、hist＝rebound_win_split 的結果"""
    name = "防守籃板" if side == "dreb" else "進攻籃板"
    what = "對手投不進的球，被他們搶下" if side == "dreb" else "自己投不進的球，搶回來"
    best = R.sort_values(f"{side}_pct", ascending=False).iloc[0]
    lines = [f"{name}最好的是{zh(best['abbreviation'])}：{what} {best[f'{side}_pct']:.1%}"
             f"（比聯盟平均多 {best[f'{side}_rel']:.1f} 個百分點，30 隊第 1）"]
    chk = "歷屆冠軍的對照需要 league_team_seasons（oreb_pct、dreb_pct）和 champions，目前讀不到。"
    if CR is not None and len(CR):
        med = float(CR[f"rk_{side}"].median())
        ok = R10[R10[f"rk_{side}"] <= med]
        lines.append(f"列車前 10 隊裡，有 {len(ok)} 隊的{name}排進歷屆冠軍的中位數（30 隊第 {med:g} 名）以內"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        late = CR[CR[f"rk_{side}"] >= 16]
        worst = CR.sort_values(f"rk_{side}").iloc[-1]
        chk = (f"歷屆 {len(CR)} 位冠軍奪冠那季，{name}排名中位數第 {med:g} 名；"
               f"{len(late)} 位排在第 16 名以後（最後面的是 {worst['season']} {zh(worst['abbreviation'])}，第 {worst[f'rk_{side}']:.0f}）。")
        chk += ("所以這一項不是每位冠軍都有的共同條件。" if len(late) >= len(CR) / 4 else "大部分冠軍這一項都在聯盟前半段。")
    if hist is not None and hist[2]:
        top, bot, ns = hist
        lines.append(f"歷年 {ns} 季、每季 30 隊一起看：{name}同季前 5 名的球隊平均勝率 {top:.0%}，後 5 名 {bot:.0%}。")
    lines.append("讀法：長條往右＝比聯盟平均搶得多；紫色＝排名追上歷屆冠軍的中位數。"
                 "防守籃板率和進攻籃板率是同一顆球的兩面：我們的防守籃板，就是對手沒搶到的進攻籃板。")
    return lines, chk

def comeback_lines(Q, G, CS, zh=lambda a: a, train=None, n_games=None):
    """三節打完（12/17）的發現框文字：全聯盟三節領先的一方贏幾成、落後幾分還追得回來；列車前 10 隊誰最會逆轉、誰最守不住；
    再和歷屆冠軍季後賽「系列賽中途落後過」比。Q、G＝season_stats.third_quarter_turns 的兩個結果；
    CS＝season_stats.champ_series_behind 的結果；train＝列車前 10 隊的縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty:
        return [], None
    lines = []
    a = G[G["ahead"]]
    if len(a):
        lines.append(f"全聯盟三節打完領先的一方，最後贏了 {a['win'].mean():.0%}（{len(a)} 場）。")
    b = G[G["behind"]].copy()
    if len(b):
        b["d"] = -b["lead3"]
        parts = []
        for lo, hi, name in [(1, 5, "1～5 分"), (6, 10, "6～10 分"), (11, 999, "11 分以上")]:
            x = b[(b["d"] >= lo) & (b["d"] <= hi)]
            if len(x):
                parts.append(f"落後 {name}還有 {x['win'].mean():.0%} 追回來")
        if parts:
            lines.append("三節打完" + "、".join(parts) + "。")
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    cb = D[D["n_behind"] >= 3].sort_values(["comeback_pct", "cw"], ascending=False)
    hd = D[D["n_ahead"] >= 3].sort_values(["hold_pct", "n_ahead"], ascending=[True, False])
    if len(cb):
        r = cb.iloc[0]
        lines.append(f"列車前 10 隊最會逆轉的是{zh(r['abbreviation'])}：三節落後 {int(r['n_behind'])} 場，"
                     f"追回 {int(r['cw'])} 場（{r['comeback_pct']:.0%}）。")
    if len(hd) and hd.iloc[0]["blown"] > 0:
        r = hd.iloc[0]
        lines.append(f"最守不住的是{zh(r['abbreviation'])}：三節領先 {int(r['n_ahead'])} 場，"
                     f"被逆轉 {int(r['blown'])} 場。")
    big = G[G["comeback"]].sort_values("lead3")
    if len(big):
        r = big.iloc[0]
        day = pd.to_datetime(r["game_date"], errors="coerce")
        lines.append(f"本季第四節最大的逆轉：{zh(r['abbreviation'])}三節打完落後 {int(-r['lead3'])} 分，"
                     f"最後贏了{zh(r['opp'])}" + (f"（{day:%m/%d}）。" if pd.notna(day) else "。"))
    cover = G["game_id"].nunique()
    check = (f"目前有 {cover} 場比賽有逐回合紀錄" + (f"（本季例行賽已打 {n_games} 場）" if n_games else "") + "；"
             "沒有紀錄的比賽不算，在電腦上打 python load_pbp.py --all 可以補齊。")
    if CS is not None and len(CS):
        k, n = int(CS["behind"].sum()), len(CS)
        check = (f"歷屆 {CS['season'].nunique()} 位冠軍在季後賽贏下的 {n} 個系列賽裡，有 {k} 個（{k / n:.0%}）中途落後過、"
                 "最後還是晉級——冠軍不是從不落後，而是落後也追得回來（冠軍故事「季後賽輪次」）。"
                 "歷年沒有逐回合紀錄，所以這裡比的是系列賽、不是單場的第四節。" + check)
    return lines, check


def quarter_lines(Q, G, zh=lambda a: a, train=None, n_games=None):
    """第四節淨勝分（12/18）的發現框文字：全聯盟哪一節得分最多；列車前 10 隊第四節和前三節比；誰最會收尾、誰最容易在第四節掉棒；
    本季第四節單節贏最多的一場。Q、G＝season_stats.quarter_margins 的兩個結果；train＝列車前 10 隊縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty:
        return [], None
    lines = []
    tot = [G[f"tot{i}"].mean() for i in (1, 2, 3, 4)]
    hi = max(range(4), key=lambda i: tot[i])
    lines.append("全聯盟一節兩隊合計平均得分：" + "、".join(f"第 {i + 1} 節 {v:.1f}" for i, v in enumerate(tot))
                 + f"——得分最多的是第 {hi + 1} 節。")
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    if len(D):
        up = D[D["q4_edge"] > 0]
        lines.append(f"列車前 10 隊平均每場靠第四節淨勝 {D['q4'].mean():+.1f} 分（前三節合計 {D['first3'].mean():+.1f}）；"
                     f"有 {len(up)} 隊第四節比前三節每一節更會贏" + (f"：{'、'.join(zh(a) for a in up['abbreviation'])}。" if len(up) else "。"))
    E = Q[Q["n"] >= 8]
    if len(E) >= 2:
        best, worst = E.sort_values("q4").iloc[-1], E.sort_values("q4").iloc[0]
        lines.append(f"全聯盟最會收尾的是{zh(best['abbreviation'])}：第四節平均贏對手 {best['q4']:+.1f} 分；"
                     f"最容易在第四節掉棒的是{zh(worst['abbreviation'])}（{worst['q4']:+.1f} 分）。")
    big = G.sort_values("q4").iloc[-1]
    day = pd.to_datetime(big["game_date"], errors="coerce")
    lines.append(f"本季第四節單節贏最多的一場：{zh(big['abbreviation'])}對{zh(big['opp'])}，這一節贏了 {int(big['q4'])} 分"
                 + (f"（{day:%m/%d}）。" if pd.notna(day) else "。"))
    lines.append("讀法：長條往右＝第四節平均贏對手；紫色＝第四節比前三節每一節更會贏（收尾型），灰色＝前面贏得比較多。")
    cover = G["game_id"].nunique()
    check = (f"冠軍故事「冠軍密碼」：冠軍最一致的特徵是淨效率高，也就是整場平常就贏很多分，不是只靠最後一節。"
             f"歷年沒有逐節得分，所以這裡只能看本季；目前有 {cover} 場比賽有逐回合紀錄"
             + (f"（本季例行賽已打 {n_games} 場）" if n_games else "")
             + "，沒有紀錄的比賽不算，在電腦上打 python load_pbp.py --all 可以補齊。")
    return lines, check


def lead_lines(Q, G, zh=lambda a: a, train=None, n_games=None, big=15):
    """大領先守得住嗎（12/19）的發現框文字：全聯盟領先 big 分以上最後贏幾成、幾成只贏 5 分以內；誰最守得住、誰最容易被追；
    本季最大的一場大領先輸球。Q、G＝season_stats.lead_holds 的兩個結果；train＝列車前 10 隊縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty:
        return [], None
    B = G[G["big"]]
    if B.empty:
        return [f"本季還沒有任何一場比賽出現 {big} 分以上的領先。"], None
    lines = []
    w, c, lost = int(B["win"].sum()), int(B["close_win"].sum()), int(B["blown"].sum())
    lines.append(f"全聯盟曾經領先 {big} 分以上的 {len(B)} 隊次比賽，最後贏了 {w / len(B):.0%}；"
                 f"其中 {c} 場（{c / len(B):.0%}）只贏 5 分以內，{lost} 場（{lost / len(B):.0%}）反而輸球。")
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    D = D[D["n_big"] >= 3]
    if len(D):
        lines.append(f"列車前 10 隊（領先 {big} 分以上至少 3 場的 {len(D)} 隊）合計 {int(D['n_big'].sum())} 場，"
                     f"守住 {int(D['won'].sum())} 場（{D['won'].sum() / D['n_big'].sum():.0%}），輸掉 {int(D['lost'].sum())} 場。")
    E = Q[Q["n_big"] >= 5].sort_values(["hold_pct", "n_big"])
    if len(E) >= 2:
        worst, best = E.iloc[0], E.iloc[-1]
        lines.append(f"領先 {big} 分以上至少 5 場的球隊裡，最守得住的是{zh(best['abbreviation'])}（{int(best['won'])}/{int(best['n_big'])}），"
                     f"最容易被追上的是{zh(worst['abbreviation'])}（{int(worst['won'])}/{int(worst['n_big'])}）。")
    L = B[B["win"] == 0]
    if len(L):
        top = L.sort_values("max_lead").iloc[-1]
        day = pd.to_datetime(top["game_date"], errors="coerce")
        lines.append(f"本季領先最多卻輸球的一場：{zh(top['abbreviation'])}對{zh(top['opp'])}，最多領先 {int(top['max_lead'])} 分，最後輸 {abs(int(top['margin']))} 分"
                     + (f"（{day:%m/%d}）。" if pd.notna(day) else "。"))
    lines.append(f"讀法：長條往右＝領先 {big} 分以上的比賽最後贏的比例；紫色＝比全聯盟平均高，灰色＝比平均低，灰色虛線＝全聯盟平均。")
    cover = G["game_id"].nunique()
    check = (f"冠軍故事「季末輪休」：領先很多卻被追近，有時是主力提早下場、對手打替補（垃圾時間），不一定是守不住；"
             f"歷年沒有每場的最大領先，所以這裡只能看本季。目前有 {cover} 場比賽有逐回合紀錄"
             + (f"（本季例行賽已打 {n_games} 場）" if n_games else "")
             + "，沒有紀錄的比賽不算，在電腦上打 python load_pbp.py --all 可以補齊。")
    return lines, check


def pred_lines(Q, G, zh=lambda a: a, train=None, n_games=None):
    """預測準不準（12/20）的發現框文字：全聯盟猜中幾成、把握越高是不是越準、哪些球隊最好猜、最大的冷門。
    Q、G＝season_stats.prediction_hits 的兩個結果；train＝列車前 10 隊縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty:
        return [], None
    lines = [f"本季已打完、有賽前預測的 {len(G)} 場比賽，預測看好的一方贏了 {G['hit'].mean():.0%}（猜中 {int(G['hit'].sum())} 場）。"]
    hi, lo = G[G["fav_p"] >= 0.7], G[G["fav_p"] < 0.6]
    if len(hi) >= 5 and len(lo) >= 5:
        lines.append(f"把握很高（看好的一方勝率 70% 以上）的 {len(hi)} 場猜中 {hi['hit'].mean():.0%}；"
                     f"五五波（60% 以下）的 {len(lo)} 場只猜中 {lo['hit'].mean():.0%}。")
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    D = D[D["n"] >= 5]
    if len(D):
        lines.append(f"列車前 10 隊（至少 5 場的 {len(D)} 隊）的比賽合計猜中 {D['right'].sum() / D['n'].sum():.0%}"
                     f"（全聯盟 {G['hit'].mean():.0%}）。")
    E = Q[Q["n"] >= 8].sort_values(["hit_pct", "n"])
    if len(E) >= 2:
        worst, best = E.iloc[0], E.iloc[-1]
        lines.append(f"至少 8 場的球隊裡，比賽最好猜的是{zh(best['abbreviation'])}（{int(best['right'])}/{int(best['n'])}），"
                     f"最難猜的是{zh(worst['abbreviation'])}（{int(worst['right'])}/{int(worst['n'])}）。")
    L = G[~G["hit"]]
    if len(L):
        top = L.sort_values("fav_p").iloc[-1]
        day = pd.to_datetime(top["game_date"], errors="coerce")
        lines.append(f"本季最大的冷門：賽前看好{zh(top['fav'])}（勝率 {top['fav_p']:.0%}），結果{zh(top['dog'])}贏了"
                     + (f"（{day:%m/%d}）。" if pd.notna(day) else "。"))
    lines.append("讀法：長條往右＝這隊的比賽，賽前預測看好的一方最後贏的比例；紫色＝比全聯盟平均好猜，灰色＝比平均難猜，灰色虛線＝全聯盟平均。")
    check = ("冠軍故事「冠軍密碼」：冠軍最一致的特徵是淨效率（實力）。實力差距大的比賽通常比較好猜，所以列車前面的球隊可能比較準；"
             "但每隊只有十幾二十場，一兩個冷門就差很多，只能當早期參考。預測包含比賽前存下的與事後回推的（回推的預測沒有真正「事前」的優勢）"
             + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, check



def start_lines(Q, G, zh=lambda a: a, train=None, n_games=None, big=10):
    """第一節起跑（12/21）的發現框文字：全聯盟第一節領先最後贏幾成、領先 big 分以上又贏幾成、誰最常先跑、誰慢熱還能贏。
    Q、G＝season_stats.fast_starts 的兩個結果；train＝列車前 10 隊縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty:
        return [], None
    A = G[G["ahead"]]
    if A.empty:
        return ["目前有紀錄的比賽裡，還沒有任何一隊第一節打完領先。"], None
    lines = [f"全聯盟第一節打完領先的球隊，最後贏了 {A['win'].mean():.0%}（{len(A)} 場裡贏 {int(A['win'].sum())} 場）。"]
    B = G[G["big"]]
    if len(B):
        lines.append(f"第一節就領先 {big} 分以上的 {len(B)} 場，最後贏了 {B['win'].mean():.0%}。")
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    D = D[D["n"] >= 5]
    if len(D) >= 2:
        fast = D.sort_values(["ahead_pct", "n_ahead"]).iloc[-1]
        lines.append(f"列車前 10 隊裡最常先跑的是{zh(fast['abbreviation'])}："
                     f"{int(fast['n'])} 場有 {int(fast['n_ahead'])} 場第一節領先，其中贏 {int(fast['ahead_w'])} 場。")
        slow = D.sort_values(["behind_w", "n_behind"]).iloc[-1]
        if slow["behind_w"] > 0:
            lines.append(f"慢熱也能贏最多的是{zh(slow['abbreviation'])}：第一節落後 {int(slow['n_behind'])} 場，追回贏了 {int(slow['behind_w'])} 場。")
    lines.append("讀法：長條越長＝越常在第一節打完時領先；紫色＝比全聯盟平均常領先，灰色＝比平均少，灰色虛線＝全聯盟平均。"
                 "長條旁寫「領先幾場、其中贏幾場」。")
    cover = G["game_id"].nunique()
    check = ("冠軍故事「冠軍密碼」：冠軍最一致的是淨效率，也就是整場都贏，不是只靠開頭；歷年資料沒有逐節得分，所以這裡只能看本季。"
             f"目前有 {cover} 場比賽有逐回合紀錄"
             + (f"（本季例行賽已打 {n_games} 場）" if n_games else "")
             + "，沒有紀錄的比賽不算，在電腦上打 python load_pbp.py --all 可以補齊。")
    return lines, check


# ===== 12/22 新增：第四節的功勞（複製下面全部，貼在你的 stories.py 最後面）=====
def q4_source_lines(Q, G, lg, zh=lambda a: a, train=None, n_games=None):
    """第四節的功勞（12/22）的發現框文字：列車前 10 隊第四節贏球，主要是多得分還是少失分；全聯盟第四節守得最好、攻得最好的是誰。
    Q、G、lg＝season_stats.q4_sources 的三個結果；train＝列車前 10 隊縮寫。回傳 (lines, check)。"""
    if Q is None or Q.empty or G is None or G.empty or lg is None:
        return [], None
    sg = lambda v: f"{round(float(v), 1) + 0.0:+.1f}"      # 避免出現「-0.0」
    lines = []
    D = Q[Q["abbreviation"].isin(train)] if train is not None else Q
    D = D[D["n"] >= 5]
    if len(D) >= 2:
        pos = D[D["q4"] > 0]
        by_def = pos[pos["def_edge"] > pos["off_edge"]]
        lines.append(f"列車前 10 隊裡有 {len(pos)} 隊第四節平均贏對手；其中 {len(by_def)} 隊主要靠守備（對手少得分），"
                     f"{len(pos) - len(by_def)} 隊主要靠進攻（自己多得分）。")
        best = D.sort_values("q4").iloc[-1]
        lines.append(f"列車前 10 隊第四節贏最多的是{zh(best['abbreviation'])}：平均贏 {sg(best['q4'])} 分，"
                     f"其中進攻 {sg(best['off_edge'])}（自己得 {best['q4_for']:.1f} 分）、守備 {sg(best['def_edge'])}（對手只得 {best['q4_against']:.1f} 分）。")
    E = Q[Q["n"] >= 8]
    if len(E) >= 2:
        d, o = E.sort_values("def_edge").iloc[-1], E.sort_values("off_edge").iloc[-1]
        lines.append(f"全聯盟第四節守得最好的是{zh(d['abbreviation'])}：對手第四節平均只得 {d['q4_against']:.1f} 分，比全聯盟平均（{lg:.1f}）少 {d['def_edge']:.1f}；"
                     f"攻得最好的是{zh(o['abbreviation'])}：第四節平均得 {o['q4_for']:.1f} 分，多 {o['off_edge']:.1f}。")
    lines.append("讀法：每條長條＝這一隊第四節平均贏（右）或輸（左）對手幾分，分成兩段：紫色＝自己第四節得分比全聯盟平均多（進攻），"
                 "灰色＝對手第四節得分比全聯盟平均少（守備）；兩段加起來就是第四節淨勝分。")
    cover = G["game_id"].nunique()
    check = ("冠軍故事「防守端」：看歷屆冠軍的防守強在哪一項；這裡只把第四節拆成「得分」和「失分」兩半，歷年資料沒有逐節得分，所以只能看本季，不能直接說冠軍是靠哪一半。"
             "第四節的分數也受比分影響（領先的隊會放慢、落後的隊會犯規追分），所以只當參考。"
             f"目前有 {cover} 場比賽有逐回合紀錄"
             + (f"（本季例行賽已打 {n_games} 場）" if n_games else "")
             + "，沒有紀錄的比賽不算，在電腦上打 python load_pbp.py --all 可以補齊。")
    return lines, check


# ===== 12/23 新增：客場之旅（複製下面全部，貼在你的 stories.py 最後面）=====
def road_trip_lines(by_n, teams, CH, zh=lambda a: a, train=None, n_games=None):
    """客場之旅（12/23）的發現框文字：全聯盟客場連戰第 3 場以後比前兩場更難贏嗎、列車前 10 隊誰撐得住、本季最長的一趟。
    by_n、teams＝season_stats.road_trips 的兩個結果；CH＝champ_road_trips（可以是空表）。回傳 (lines, check)。"""
    if by_n is None or by_n.empty or teams is None or teams.empty:
        return [], None
    pct = lambda v: "—" if pd.isna(v) else f"{v * 100:.0f}%"      # 沒有資料時寫「—」，不要出現 nan%
    e_g, e_w = int(by_n[by_n["bin"] <= 2]["g"].sum()), int(by_n[by_n["bin"] <= 2]["w"].sum())
    l_g, l_w = int(by_n[by_n["bin"] >= 3]["g"].sum()), int(by_n[by_n["bin"] >= 3]["w"].sum())
    lines = []
    if e_g and l_g:
        diff = (l_w / l_g - e_w / e_g) * 100
        if l_g < 40:
            tail = "第 3 場以後的場數還不多，差距先別當真。"
        elif diff <= -3:
            tail = f"客隊越打越吃力（少 {abs(diff):.0f} 個百分點）。"
        elif diff >= 3:
            tail = f"沒有越打越累，反而多 {diff:.0f} 個百分點。"
        else:
            tail = "差不多，看不出越打越累。"
        lines.append(f"全聯盟客場連戰的前兩場，客隊贏 {pct(e_w / e_g)}（{e_g} 場）；第 3 場以後贏 {pct(l_w / l_g)}（{l_g} 場）。{tail}")
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["late_g"] >= 2]
    if len(D) >= 2:
        hi = D.sort_values(["late_pct", "late_g"]).iloc[-1]
        lo = D.sort_values(["late_pct", "late_g"], ascending=[True, False]).iloc[0]
        lines.append(f"列車前 10 隊裡，客場連戰第 3 場以後撐得最好的是{zh(hi['abbreviation'])}（{int(hi['late_w'])} 勝 {int(hi['late_g'] - hi['late_w'])} 敗）；"
                     f"最吃力的是{zh(lo['abbreviation'])}（{int(lo['late_w'])} 勝 {int(lo['late_g'] - lo['late_w'])} 敗）。")
    lg = teams.sort_values(["longest", "long_w"]).iloc[-1]
    lines.append(f"本季最長的一趟客場之旅是{zh(lg['abbreviation'])}的連續 {int(lg['longest'])} 場客場，戰績 "
                 f"{int(lg['long_w'])} 勝 {int(lg['longest'] - lg['long_w'])} 敗。")
    lines.append("讀法：灰點＝客場連戰前兩場的勝率，紫點＝第 3 場以後的勝率（空心點＝場數少於 5，只能參考）；"
                 "紫點在灰點左邊，代表這隊連續在外面打到後面比較吃力。")
    check = "冠軍故事「主場與客場」：歷屆冠軍的客場勝率；這裡把客場比賽再依「連續打到第幾場」拆開，歷屆冠軍的對照需要 team_games、games、champions 三張表，目前讀不到。"
    if CH is not None and len(CH) and CH["late_g"].sum() > 0 and CH["early_g"].sum() > 0:
        eg, lgm = CH["early_g"].sum(), CH["late_g"].sum()
        ep = CH["early_w"].sum() / eg if eg else float("nan")
        lp = CH["late_w"].sum() / lgm if lgm else float("nan")
        check = (f"冠軍故事「主場與客場」：看歷屆冠軍的客場勝率。這裡把 {len(CH)} 位冠軍奪冠季的客場比賽合起來，"
                 f"客場連戰前兩場贏 {pct(ep)}、第 3 場以後贏 {pct(lp)}（每季平均 {lgm / len(CH):.0f} 場）；"
                 f"本季全聯盟是 {pct(e_w / e_g) if e_g else '—'}、{pct(l_w / l_g) if l_g else '—'}，但冠軍本來就比較強，不能直接拿來比，"
                 "要看的是「冠軍有沒有因為連續客場而掉下來」。"
                 "這裡沒有扣掉對手強弱、背靠背，也沒有算時區和飛行距離（資料庫沒有）"
                 + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, check


# ===== 12/24 新增：主場連戰 =====
def home_stand_lines(by_n, teams, CH, zh=lambda a: a, train=None, n_games=None):
    """主場連戰（12/24）的發現框文字：全聯盟主場連戰第 3 場以後比前兩場更好贏還是更難贏、列車前 10 隊誰在家越打越穩、本季最長的一段。
    by_n、teams＝season_stats.home_stands 的兩個結果；CH＝champ_home_stands（可以是空表）。回傳 (lines, check)。"""
    if by_n is None or by_n.empty or teams is None or teams.empty:
        return [], None
    pct = lambda v: "—" if pd.isna(v) else f"{v * 100:.0f}%"      # 沒有資料時寫「—」，不要出現 nan%
    e_g, e_w = int(by_n[by_n["bin"] <= 2]["g"].sum()), int(by_n[by_n["bin"] <= 2]["w"].sum())
    l_g, l_w = int(by_n[by_n["bin"] >= 3]["g"].sum()), int(by_n[by_n["bin"] >= 3]["w"].sum())
    lines = []
    if e_g and l_g:
        diff = (l_w / l_g - e_w / e_g) * 100
        if l_g < 40:
            tail = "第 3 場以後的場數還不多，差距先別當真。"
        elif diff <= -3:
            tail = f"主場優勢越打越小（少 {abs(diff):.0f} 個百分點）。"
        elif diff >= 3:
            tail = f"在家越打越順，多 {diff:.0f} 個百分點。"
        else:
            tail = "差不多，看不出主場優勢變小。"
        lines.append(f"全聯盟主場連戰的前兩場，主隊贏 {pct(e_w / e_g)}（{e_g} 場）；第 3 場以後贏 {pct(l_w / l_g)}（{l_g} 場）。{tail}")
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["late_g"] >= 2]
    if len(D) >= 2:
        hi = D.sort_values(["late_pct", "late_g"]).iloc[-1]
        lo = D.sort_values(["late_pct", "late_g"], ascending=[True, False]).iloc[0]
        lines.append(f"列車前 10 隊裡，主場連戰第 3 場以後最穩的是{zh(hi['abbreviation'])}（{int(hi['late_w'])} 勝 {int(hi['late_g'] - hi['late_w'])} 敗）；"
                     f"最不穩的是{zh(lo['abbreviation'])}（{int(lo['late_w'])} 勝 {int(lo['late_g'] - lo['late_w'])} 敗）。")
    lg = teams.sort_values(["longest", "long_w"]).iloc[-1]
    lines.append(f"本季最長的一段主場連戰是{zh(lg['abbreviation'])}的連續 {int(lg['longest'])} 場主場，戰績 "
                 f"{int(lg['long_w'])} 勝 {int(lg['longest'] - lg['long_w'])} 敗。")
    lines.append("讀法：灰點＝主場連戰前兩場的勝率，紫點＝第 3 場以後的勝率（空心點＝場數少於 5，只能參考）；"
                 "紫點在灰點右邊，代表這隊連續在家打到後面反而更穩。")
    check = "冠軍故事「主場與客場」：歷屆冠軍的主場勝率；這裡把主場比賽再依「連續打到第幾場」拆開，歷屆冠軍的對照需要 team_games、games、champions 三張表，目前讀不到。"
    if CH is not None and len(CH) and CH["late_g"].sum() > 0 and CH["early_g"].sum() > 0:
        eg, lgm = CH["early_g"].sum(), CH["late_g"].sum()
        ep = CH["early_w"].sum() / eg if eg else float("nan")
        lp = CH["late_w"].sum() / lgm if lgm else float("nan")
        check = (f"冠軍故事「主場與客場」：看歷屆冠軍的主場勝率。這裡把 {len(CH)} 位冠軍奪冠季的主場比賽合起來，"
                 f"主場連戰前兩場贏 {pct(ep)}、第 3 場以後贏 {pct(lp)}（每季平均 {lgm / len(CH):.0f} 場）；"
                 f"本季全聯盟是 {pct(e_w / e_g) if e_g else '—'}、{pct(l_w / l_g) if l_g else '—'}，但冠軍本來就比較強，不能直接拿來比，"
                 "要看的是「冠軍在家連續打，有沒有越打越不好贏」。"
                 "這裡沒有扣掉對手強弱、背靠背，連續在家打的段數很少，隊與隊的差別只能當參考"
                 + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, check


def score_split_lines(info, teams, zh=lambda a: a, train=None, n_games=None):
    """高比分 vs 低比分（12/25）的發現框文字：高低比分怎麼切、列車前 10 隊誰在高比分比較會贏、誰在低比分比較會贏、比賽最常打成高比分的是誰。
    info、teams＝season_stats.score_split 的兩個結果。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda v: "—" if pd.isna(v) else f"{v * 100:.0f}%"
    cut = info["cut"]
    lines = [f"本季例行賽已打完 {info['games']} 場，兩隊合計得分的中位數是 {cut:.0f} 分："
             f"合計比 {cut:.0f} 分多的算「高比分」，比 {cut:.0f} 分少的算「低比分」（剛好 {cut:.0f} 分的不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[(D["high_g"] >= 3) & (D["low_g"] >= 3)]
    if len(D) >= 2:
        hi = D.sort_values(["gap", "high_g"]).iloc[-1]
        lo = D.sort_values(["gap", "low_g"], ascending=[True, False]).iloc[0]
        lines.append(f"列車前 10 隊裡，高比分的比賽比低比分的更會贏的是{zh(hi['abbreviation'])}"
                     f"（高比分 {pct(hi['high_pct'])}、低比分 {pct(hi['low_pct'])}）；"
                     f"低比分的比賽比高比分的更會贏的是{zh(lo['abbreviation'])}"
                     f"（低比分 {pct(lo['low_pct'])}、高比分 {pct(lo['high_pct'])}）。")
    top = teams.sort_values("avg_total").iloc[-1]
    low = teams.sort_values("avg_total").iloc[0]
    lines.append(f"比賽最常打成高比分的是{zh(top['abbreviation'])}（場均合計 {top['avg_total']:.0f} 分）；"
                 f"最常打成低比分的是{zh(low['abbreviation'])}（場均合計 {low['avg_total']:.0f} 分）。")
    lines.append("讀法：灰點＝低比分比賽的勝率，紫點＝高比分比賽的勝率（空心點＝其中一邊少於 5 場，只能參考）；"
                 "紫點在灰點右邊，代表這隊在對轟的比賽比較會贏，在左邊代表在膠著的比賽比較會贏。")
    check = ("冠軍故事「節奏與勝率」：那一頁問「打得快的隊比較會贏嗎」，看的是整季的節奏（每 48 分鐘回合數）。"
             "歷年資料只有整季合計得分、沒有每一場的比分，所以不能直接比冠軍在高比分、低比分比賽的勝率。"
             "這裡的「合計得分」同時受節奏快慢、命中率高低影響，不等於節奏；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
             + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, check


# ===== 12/26 新增：三分球對決（奪冠列車第 30 節）=====

def three_duel_lines(info, teams, champ, zh=lambda a: a, train=None, n_games=None):
    """三分球對決（12/26）的發現框文字：全聯盟贏三分對決時勝率多少、列車前 10 隊誰輸了三分對決還最會贏、誰最常贏三分對決、歷屆冠軍的三分差排第幾。
    info、teams＝season_stats.three_duel；champ＝season_stats.champ_three_margin。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda w, g: "—" if not g else f"{w / g * 100:.0f}%"
    lines = [f"本季例行賽已打完 {info['games']} 場，三分球投進數比對手多的那一隊，勝率是 <b>{pct(info['won_w'], info['won_g'])}</b>"
             f"（{info['won_w']} 勝 {info['won_g'] - info['won_w']} 敗）；比對手少的那一隊只有 <b>{pct(info['lost_w'], info['lost_g'])}</b>"
             f"（投進數一樣的 {info['tie_g'] // 2} 場不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["lost_g"] >= 3]
    if len(D) >= 1:
        b = D.sort_values(["lost_pct", "lost_g"]).iloc[-1]
        lines.append(f"列車前 10 隊裡，三分球輸給對手時最會贏的是{zh(b['abbreviation'])}"
                     f"（輸三分對決 {int(b['lost_g'])} 場贏 {int(b['lost_w'])} 場）；代表這隊不是只靠三分球贏球。")
    top = teams.sort_values("avg_diff").iloc[-1]
    lines.append(f"每場三分球投進數比對手多最多的是{zh(top['abbreviation'])}（平均多 {top['avg_diff']:+.1f} 顆），"
                 f"最少的是{zh(teams.sort_values('avg_diff').iloc[0]['abbreviation'])}"
                 f"（平均 {teams['avg_diff'].min():+.1f} 顆）。")
    lines.append("讀法：灰點＝輸了三分球對決（投進數比對手少）時的勝率，紫點＝贏了對決時的勝率；"
                 "兩點離得越遠，代表這隊越靠三分球決定勝負（空心點＝其中一邊少於 5 場，只能參考）。")
    chk = ("冠軍故事「冠軍密碼」：")
    if champ is not None and len(champ):
        n5 = int((champ["rk"] <= 5).sum())
        chk += (f"{len(champ)} 位歷屆冠軍奪冠那季，每場三分球投進數比對手多的數字在同一季排名中位數是第 {champ['rk'].median():.0f} 名，"
                f"其中 {n5} 位排進前 5。")
    else:
        chk += "歷年資料暫時讀不到（league_team_seasons 的 fg3m、opp_fg3m），先只看本季。"
    chk += ("但歷年只有整季合計、沒有每一場，所以不能直接比冠軍「贏三分對決」的場次勝率。"
            "三分球多投進也可能是領先後對手追分、出手量大的結果，這裡只描述，不能說三分球造成勝利；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


# ===== 12/27 新增：失誤對決（奪冠列車第 31 節）=====

def turnover_duel_lines(info, teams, champ, zh=lambda a: a, train=None, n_games=None):
    """失誤對決（12/27）的發現框文字：全聯盟失誤比對手少時勝率多少、列車前 10 隊誰失誤比對手多還最會贏、誰最會守住球、歷屆冠軍的失誤差排第幾。
    info、teams＝season_stats.turnover_duel；champ＝season_stats.champ_tov_margin。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda w, g: "—" if not g else f"{w / g * 100:.0f}%"
    lines = [f"本季例行賽已打完 {info['games']} 場，失誤比對手少的那一隊，勝率是 <b>{pct(info['won_w'], info['won_g'])}</b>"
             f"（{info['won_w']} 勝 {info['won_g'] - info['won_w']} 敗）；失誤比對手多的那一隊只有 <b>{pct(info['lost_w'], info['lost_g'])}</b>"
             f"（失誤一樣多的 {info['tie_g'] // 2} 場不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["lost_g"] >= 3]
    if len(D) >= 1:
        b = D.sort_values(["lost_pct", "lost_g"]).iloc[-1]
        lines.append(f"列車前 10 隊裡，失誤比對手多時最會贏的是{zh(b['abbreviation'])}"
                     f"（失誤輸對手 {int(b['lost_g'])} 場贏 {int(b['lost_w'])} 場）；代表這隊不是只靠少失誤贏球。")
    top = teams.sort_values("avg_diff").iloc[-1]
    lines.append(f"每場失誤比對手少最多的是{zh(top['abbreviation'])}（平均少 {top['avg_diff']:+.1f} 次），"
                 f"最少的是{zh(teams.sort_values('avg_diff').iloc[0]['abbreviation'])}"
                 f"（平均 {teams['avg_diff'].min():+.1f} 次）。")
    lines.append("讀法：灰點＝失誤比對手多（輸了對決）時的勝率，紫點＝失誤比對手少（贏了對決）時的勝率；"
                 "兩點離得越遠，代表這隊越吃失誤的虧（空心點＝其中一邊少於 5 場，只能參考）。")
    chk = ("冠軍故事「冠軍密碼」：")
    if champ is not None and len(champ):
        n5 = int((champ["rk"] <= 5).sum())
        chk += (f"{len(champ)} 位歷屆冠軍奪冠那季，每場失誤比對手少的數字在同一季排名中位數是第 {champ['rk'].median():.0f} 名，"
                f"其中 {n5} 位排進前 5。")
    else:
        chk += "歷年資料暫時讀不到（league_team_seasons 的 tov、opp_tov），先只看本季。"
    chk += ("但歷年只有整季合計、沒有每一場，所以不能直接比冠軍「贏失誤對決」的場次勝率。"
            "失誤少也可能是節奏慢、出手少的結果，這裡只描述，不能說少失誤造成勝利；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


# ===== 12/28 新增：助攻對決（奪冠列車第 32 節）=====

def assist_duel_lines(info, teams, champ, zh=lambda a: a, train=None, n_games=None):
    """助攻對決（12/28）的發現框文字：全聯盟助攻比對手多時勝率多少、列車前 10 隊誰助攻比對手少還最會贏、誰最會傳球、歷屆冠軍的每場助攻排第幾。
    info、teams＝season_stats.assist_duel；champ＝season_stats.champ_ast_rank。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda w, g: "—" if not g else f"{w / g * 100:.0f}%"
    lines = [f"本季例行賽已打完 {info['games']} 場，助攻比對手多的那一隊，勝率是 <b>{pct(info['won_w'], info['won_g'])}</b>"
             f"（{info['won_w']} 勝 {info['won_g'] - info['won_w']} 敗）；助攻比對手少的那一隊只有 <b>{pct(info['lost_w'], info['lost_g'])}</b>"
             f"（助攻一樣多的 {info['tie_g'] // 2} 場不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["lost_g"] >= 3]
    if len(D) >= 1:
        b = D.sort_values(["lost_pct", "lost_g"]).iloc[-1]
        lines.append(f"列車前 10 隊裡，助攻比對手少時最會贏的是{zh(b['abbreviation'])}"
                     f"（助攻輸對手 {int(b['lost_g'])} 場贏 {int(b['lost_w'])} 場）；代表這隊不是只靠傳球贏球。")
    srt = teams.sort_values("avg_diff")
    lines.append(f"每場助攻比對手多最多的是{zh(srt.iloc[-1]['abbreviation'])}（平均多 {srt.iloc[-1]['avg_diff']:+.1f} 次），"
                 f"最少的是{zh(srt.iloc[0]['abbreviation'])}（平均 {srt.iloc[0]['avg_diff']:+.1f} 次）。")
    lines.append("讀法：灰點＝助攻比對手少（輸了對決）時的勝率，紫點＝助攻比對手多（贏了對決）時的勝率；"
                 "兩點離得越遠，代表這隊越靠傳球贏球（空心點＝其中一邊少於 5 場，只能參考）。")
    chk = "冠軍故事「冠軍密碼」："
    if champ is not None and len(champ):
        n5 = int((champ["rk"] <= 5).sum())
        chk += (f"{len(champ)} 位歷屆冠軍奪冠那季，每場助攻在同一季排名中位數是第 {champ['rk'].median():.0f} 名，"
                f"其中 {n5} 位排進前 5。")
    else:
        chk += "歷年資料暫時讀不到（league_team_seasons 的 ast），先只看本季。"
    chk += ("但歷年沒有對手的助攻，只能比自己的每場助攻，不能直接比冠軍「贏助攻對決」的場次勝率。"
            "助攻多也可能只是投進得多（進球才有助攻），這裡只描述，不能說傳球造成勝利；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


# ===== 12/29 新增：抄截對決（奪冠列車第 33 節）=====

def steal_duel_lines(info, teams, champ, zh=lambda a: a, train=None, n_games=None):
    """抄截對決（12/29）的發現框文字：全聯盟抄截比對手多時勝率多少、列車前 10 隊誰抄截比對手少還最會贏、誰最會抄截、歷屆冠軍的每場抄截排第幾。
    info、teams＝season_stats.steal_duel；champ＝season_stats.champ_stl_rank。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda w, g: "—" if not g else f"{w / g * 100:.0f}%"
    lines = [f"本季例行賽已打完 {info['games']} 場，抄截比對手多的那一隊，勝率是 <b>{pct(info['won_w'], info['won_g'])}</b>"
             f"（{info['won_w']} 勝 {info['won_g'] - info['won_w']} 敗）；抄截比對手少的那一隊只有 <b>{pct(info['lost_w'], info['lost_g'])}</b>"
             f"（抄截一樣多的 {info['tie_g'] // 2} 場不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["lost_g"] >= 3]
    if len(D) >= 1:
        b = D.sort_values(["lost_pct", "lost_g"]).iloc[-1]
        lines.append(f"列車前 10 隊裡，抄截比對手少時最會贏的是{zh(b['abbreviation'])}"
                     f"（抄截輸對手 {int(b['lost_g'])} 場贏 {int(b['lost_w'])} 場）；代表這隊不是只靠抄截贏球。")
    srt = teams.sort_values("avg_diff")
    lines.append(f"每場抄截比對手多最多的是{zh(srt.iloc[-1]['abbreviation'])}（平均多 {srt.iloc[-1]['avg_diff']:+.1f} 次），"
                 f"最少的是{zh(srt.iloc[0]['abbreviation'])}（平均 {srt.iloc[0]['avg_diff']:+.1f} 次）。")
    lines.append("讀法：灰點＝抄截比對手少（輸了對決）時的勝率，紫點＝抄截比對手多（贏了對決）時的勝率；"
                 "兩點離得越遠，代表這隊越靠抄截贏球（空心點＝其中一邊少於 5 場，只能參考）。")
    chk = "冠軍故事「防守端」："
    if champ is not None and len(champ):
        n5 = int((champ["rk"] <= 5).sum())
        chk += (f"{len(champ)} 位歷屆冠軍奪冠那季，每場抄截在同一季排名中位數是第 {champ['rk'].median():.0f} 名，"
                f"其中 {n5} 位排進前 5。")
    else:
        chk += "歷年資料暫時讀不到（league_team_seasons 的 stl），先只看本季。"
    chk += ("但歷年沒有對手的抄截，只能比自己的每場抄截，不能直接比冠軍「贏抄截對決」的場次勝率。"
            "抄截多也可能只是對手失誤本來就多、或比賽回合數多，這裡只描述，不能說抄截造成勝利；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


# ===== 12/30 新增：阻攻對決（奪冠列車第 34 節）=====

def block_duel_lines(info, teams, champ, zh=lambda a: a, train=None, n_games=None):
    """阻攻對決（12/30）的發現框文字：全聯盟阻攻比對手多時勝率多少、列車前 10 隊誰阻攻比對手少還最會贏、誰最會阻攻、歷屆冠軍的每場阻攻排第幾。
    info、teams＝season_stats.block_duel；champ＝season_stats.champ_blk_rank。回傳 (lines, check)。"""
    if not info or teams is None or teams.empty:
        return [], None
    pct = lambda w, g: "—" if not g else f"{w / g * 100:.0f}%"
    lines = [f"本季例行賽已打完 {info['games']} 場，阻攻比對手多的那一隊，勝率是 <b>{pct(info['won_w'], info['won_g'])}</b>"
             f"（{info['won_w']} 勝 {info['won_g'] - info['won_w']} 敗）；阻攻比對手少的那一隊只有 <b>{pct(info['lost_w'], info['lost_g'])}</b>"
             f"（阻攻一樣多的 {info['tie_g'] // 2} 場不算）。"]
    D = teams[teams["abbreviation"].isin(train)] if train is not None else teams
    D = D[D["lost_g"] >= 3]
    if len(D) >= 1:
        b = D.sort_values(["lost_pct", "lost_g"]).iloc[-1]
        lines.append(f"列車前 10 隊裡，阻攻比對手少時最會贏的是{zh(b['abbreviation'])}"
                     f"（阻攻輸對手 {int(b['lost_g'])} 場贏 {int(b['lost_w'])} 場）；代表這隊不是只靠阻攻贏球。")
    srt = teams.sort_values("avg_diff")
    lines.append(f"每場阻攻比對手多最多的是{zh(srt.iloc[-1]['abbreviation'])}（平均多 {srt.iloc[-1]['avg_diff']:+.1f} 次），"
                 f"最少的是{zh(srt.iloc[0]['abbreviation'])}（平均 {srt.iloc[0]['avg_diff']:+.1f} 次）。")
    lines.append("讀法：灰點＝阻攻比對手少（輸了對決）時的勝率，紫點＝阻攻比對手多（贏了對決）時的勝率；"
                 "兩點離得越遠，代表這隊越靠阻攻贏球（空心點＝其中一邊少於 5 場，只能參考）。")
    chk = "冠軍故事「防守端」："
    if champ is not None and len(champ):
        n5 = int((champ["rk"] <= 5).sum())
        chk += (f"{len(champ)} 位歷屆冠軍奪冠那季，每場阻攻在同一季排名中位數是第 {champ['rk'].median():.0f} 名，"
                f"其中 {n5} 位排進前 5。")
    else:
        chk += "歷年資料暫時讀不到（league_team_seasons 的 blk），先只看本季。"
    chk += ("但歷年沒有對手的阻攻，只能比自己的每場阻攻，不能直接比冠軍「贏阻攻對決」的場次勝率。"
            "阻攻多也可能只是對手投籃出手本來就多、或比賽回合數多，這裡只描述，不能說阻攻造成勝利；每隊每一邊只有十幾場，隊與隊的差別只能當參考"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


def head_to_head_lines(h, a, b, zh=lambda x: x, net=None, champ_rk=None, n_games=None):
    """車頭之爭（12/31）的發現框文字：兩隊六角輪廓誰贏幾項、領先最多與落後最多的是哪一項、各自離歷屆冠軍平均明顯落後幾項、淨效率各排第幾、歷屆冠軍淨效率排名中位數。
    h＝season_stats.head_to_head；net＝{隊伍縮寫: (淨效率, 聯盟名次)}；champ_rk＝歷屆冠軍淨效率排名的 Series。回傳 (lines, check)。"""
    if h is None or h.empty:
        return [], None
    na, nb = zh(a), zh(b)
    win_a, win_b = int((h["diff"] > 0).sum()), int((h["diff"] < 0).sum())
    lead, trail = h.sort_values("diff").iloc[-1], h.sort_values("diff").iloc[0]
    rk = lambda v: "—" if pd.isna(v) else f"第 {int(v)} 名"
    if win_a == win_b:
        first = f"{na}和{nb}的六角輪廓各贏 {win_a} 項，勢均力敵。"
    else:
        w, wn, ln = (na, win_a, win_b) if win_a > win_b else (nb, win_b, win_a)
        first = f"六項裡{w}贏 {wn} 項、輸 {ln} 項，輪廓比較強。"
    lines = [first]
    if lead["diff"] > 0:
        lines.append(f"{na}領先最多的是<b>{lead['axis']}</b>（聯盟{rk(lead['ka'])} vs {nb}{rk(lead['kb'])}，"
                     f"百分等級差 {lead['diff']:+.0f}）。")
    if trail["diff"] < 0:
        lines.append(f"{nb}領先最多的是<b>{trail['axis']}</b>（聯盟{rk(trail['kb'])} vs {na}{rk(trail['ka'])}，"
                     f"百分等級差 {-trail['diff']:+.0f}）。")
    if h["champ"].notna().any():
        def lack(col):
            m = h[h["champ"].notna() & (h[col] < h["champ"] - 10)]
            return "、".join(m["axis"]) if len(m) else "沒有"
        lines.append(f"和歷屆冠軍平均比（落後 10 個百分等級以上算明顯落後）：{na}落後的是{lack('pa')}；{nb}落後的是{lack('pb')}。")
    if net and a in net and b in net:
        lines.append(f"淨效率：{na} {net[a][0]:+.1f}（聯盟{rk(net[a][1])}）、{nb} {net[b][0]:+.1f}（聯盟{rk(net[b][1])}）。")
    lines.append("讀法：外圈＝這一項聯盟最好、中間圈＝聯盟中間；紫色是左邊選的隊，深灰是右邊選的隊，灰色虛線是歷屆冠軍平均。"
                 "下面的長條＝兩隊百分等級的差，往右＝紫色隊比較強、往左＝深灰隊比較強。")
    chk = "冠軍故事「冠軍密碼」："
    if champ_rk is not None and len(champ_rk):
        chk += f"歷屆冠軍奪冠那季，淨效率在聯盟的排名中位數是第 {champ_rk.median():.0f} 名（{len(champ_rk)} 位冠軍），；「冠軍密碼」Q1 就是在檢查它是不是冠軍最一致的特徵。"
    else:
        chk += "歷年資料暫時讀不到，先只看本季。"
    chk += ("這裡比的是例行賽的六項輪廓（百分等級＝贏過聯盟幾 % 的球隊），不是預測兩隊誰會贏；"
            "百分等級的差距不等於實際數字的差距，只能看大小方向"
            + (f"；本季例行賽已打 {n_games} 場。" if n_games else "。"))
    return lines, chk


# ===== 2027-01-01 新增：起伏（奪冠列車第 36 節）=====

def margin_swing_lines(M, top, CV, med, zh=lambda a: a, n_games=None):
    """起伏（1/01）的發現框文字：全聯盟誰最穩、誰最大起大落，列車前 10 隊裡誰「又強又穩」，
    以及有幾隊比歷屆冠軍的中位數更穩。M＝ss.margin_swings；top＝列車前 10 隊縮寫；CV／med＝ss.champ_margin_swings 的結果（沒建 SQL 時是空的）。
    回傳 (lines, check)。"""
    if M is None or M.empty:
        return ["本季還沒有夠多的已打完例行賽。"], None
    steady, wild = M.iloc[0], M.iloc[-1]
    lines = [f"本季每場結果最穩的是{zh(steady['abbreviation'])}：每場淨勝分的起伏只有 {steady['sd']:.1f} 分（平均 {steady['avg']:+.1f}）；"
             f"最大起大落的是{zh(wild['abbreviation'])}，起伏 {wild['sd']:.1f} 分（最大贏 {wild['best']:.0f}、最慘輸 {-wild['worst']:.0f}）。"]
    T = M[M["abbreviation"].isin(top)]
    good = T[(T["avg"] > 0) & (T["rk_sd"] <= max(1, len(M) // 2))]          # 平均有贏球、起伏又在聯盟前一半
    if len(good):
        lines.append(f"列車前 10 隊裡，又強又穩（平均淨勝分是正的、起伏排前一半）的有 {len(good)} 隊："
                     + "、".join(f"{zh(a)}（第 {int(r)} 穩）" for a, r in zip(good["abbreviation"], good["rk_sd"])) + "。")
    elif len(T):
        lines.append("列車前 10 隊裡，目前沒有隊伍同時做到「平均淨勝分是正的」和「起伏排聯盟前一半」。")
    if med.get("冠軍") is not None:
        cm = med["冠軍"]
        ok = T[T["sd"] <= cm]
        lines.append(f"歷屆冠軍奪冠那季，每場淨勝分的起伏中位數是 {cm:.1f} 分；列車前 10 隊有 {len(ok)} 隊比這個更穩"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        rows = [f"{k} {med[k]:.1f} 分" for k in ("其他強隊", "其他球隊", "全聯盟") if k in med]
        chk = (f"歷屆 {len(CV)} 位冠軍奪冠那季，每場淨勝分起伏的中位數 {cm:.1f} 分；" + "、".join(rows) + "。"
               "起伏小不等於比較強：一支每場都小輸的球隊也很穩，所以這裡只是「又強又穩」的參考，不是預測。"
               "冠軍故事「得分穩定度」比的是冠軍頭號球星（個人）每場得分的起伏，不是整支球隊；"
               + f"本季每隊才打二十幾場，一兩場大勝或大敗就會改變排名" + (f"（例行賽已打 {n_games} 場）。" if n_games else "。"))
    else:
        chk = ("歷屆冠軍的對照需要先在 Supabase 執行 docs/sql/2027-01-01_球隊起伏.sql（建立 team_volatility_mv），"
               "執行後重新整理網頁就會出現；冠軍故事「得分穩定度」比的是冠軍頭號球星個人的起伏，不是整支球隊。")
    return lines, chk


def scoring_spread_lines(M, top, CH, med, zh=lambda a: a, n_games=None):
    """得分靠幾個人（1/02）的發現框文字：全聯盟誰最靠一個人、誰最分散，列車前 10 隊有幾隊比歷屆冠軍中位數更分散。
    M＝ss.scoring_spread；top＝列車前 10 隊縮寫；CH／med＝ss.champ_scoring_spread 的結果（沒資料時是空的）。回傳 (lines, check)。"""
    if M is None or M.empty:
        return ["本季還沒有夠多的已打完例行賽。"], None
    spread, solo = M.iloc[0], M.iloc[-1]
    lines = [f"本季得分最分散的是{zh(spread['abbreviation'])}：前 3 人只佔 {spread['top3']:.0%}，有效得分人數 {spread['eff_n']:.1f}；"
             f"最靠少數人的是{zh(solo['abbreviation'])}：{solo['star']} 一人就佔 {solo['s1']:.0%}，前 3 人佔 {solo['top3']:.0%}（有效得分人數 {solo['eff_n']:.1f}）。"]
    T = M[M["abbreviation"].isin(top)]
    cm = med.get("冠軍_eff")
    if cm is not None and len(T):
        ok = T[T["eff_n"] >= cm]
        lines.append(f"歷屆冠軍奪冠那季，有效得分人數的中位數是 {cm:.1f} 人；列車前 10 隊有 {len(ok)} 隊比這個更分散"
                     + (f"：{'、'.join(zh(a) for a in ok['abbreviation'])}。" if len(ok) else "。"))
        others = [f"{k} {med[k + '_eff']:.1f} 人" for k in ("其他球隊",) if (k + "_eff") in med]
        chk = (f"歷屆 {len(CH)} 位冠軍奪冠那季（例行賽）有效得分人數的中位數 {cm:.1f} 人、前 3 人佔 {med.get('冠軍_top3', float('nan')):.0%}；"
               + "、".join(others) + "。和冠軍故事「陣容深度」同一種算法。"
               "分散不代表比較強：冠軍故事「陣容深度」問的就是得分越分散的隊會不會越會贏（它的假設是不一定）；"
               + "本季每隊才打二十幾場，球員受傷或交易就會改變佔比" + (f"（例行賽已打 {n_games} 場）。" if n_games else "。"))
    else:
        chk = ("歷屆冠軍的對照要有球員逐場資料（player_game_stats）；目前讀不到，先只顯示本季。"
               "冠軍故事「陣容深度」有完整的歷屆比較。")
    return lines, chk
