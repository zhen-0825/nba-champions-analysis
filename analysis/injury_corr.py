"""
專二 步驟 2：決定初步分析變數，畫相關係數矩陣（傷病）

問題：比賽負荷、恢復、碰撞，和「接下來 7 天內出現新的受傷」有沒有關係？

做法（全部只讀資料庫，不會改任何資料）：
  1. 讀 injury_reports（NBA 官方傷病報告），把每一筆原因拆成「部位」「傷的種類」，
     再分成四個區域（下肢／上肢／軀幹／頭頸）和三級嚴重度（輕／中／重）。
  2. 同一位球員、同一個部位，隔 14 天以上又出現才算「新的一次受傷」。
  3. 嚴重度兩種算法並列：
       - 依傷的種類（報告上寫的字，例如 Tear、Fracture＝重度；Soreness、Contusion＝輕度）
       - 依缺席天數（IOC 2020 共識的 time-loss：1～7 天輕、8～28 天中、超過 28 天重）
     最後採用：有缺席天數就用天數，否則用傷的種類。
  4. 一位球員打一場比賽＝一列，算出這場之前的負荷、恢復、碰撞等 X，
     Y＝打完這場之後 7 天內，有沒有「新的」受傷（只算缺席至少 1 天的 time-loss 受傷）。
  5. 算相關係數矩陣，存成互動網頁（熱力圖）和 CSV。

用法（在 C:\\basketball_research，提示字元不用複製）：
  python analysis/injury_corr.py

輸出在 data/analysis/（data/ 在 .gitignore 裡，不會被上傳）：
  injury_episodes.csv     每一次受傷一列（部位、區域、種類、嚴重度、缺席天數）
  injury_player_games.csv 每位球員每一場一列（X 和 Y），步驟 3 建模型會直接用
  injury_corr.csv         相關係數矩陣
  injury_corr.html        熱力圖（用瀏覽器打開）
  injury_summary.txt      重點摘要（貼給 Claude 或業師看）
"""

import os
import re
import unicodedata
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("data/analysis")
NEW_GAP_DAYS = 14          # 同部位隔 14 天以上再出現＝新的一次受傷
HORIZON = 7                # Y：打完這場之後幾天內受傷
TIME_LOSS_STATUS = ("Out", "Doubtful")   # 這兩種狀態通常代表不會上場

# ---------- 部位 → 區域 ----------
REGION_WORDS = {
    "下肢": ["ankle", "knee", "hamstring", "quad", "calf", "achilles", "foot", "toe", "heel", "plantar",
             "groin", "hip", "adductor", "thigh", "shin", "tibia", "fibula", "patell", "meniscus", "acl",
             "mcl", "leg", "lower leg", "metatarsal", "navicular", "glute"],
    "上肢": ["shoulder", "elbow", "wrist", "hand", "finger", "thumb", "forearm", "arm", "bicep", "tricep",
             "clavicle", "mallet"],
    "軀幹": ["back", "lumbar", "rib", "abdom", "oblique", "chest", "pelvi", "core", "sciatica", "spine",
             "costochondral", "sacr", "coccyx", "torso"],
    "頭頸": ["head", "face", "concussion", "neck", "eye", "jaw", "nose", "facial", "orbital", "ear", "mouth",
             "tooth", "dental", "concussion protocol"],
}
NOT_INJURY = ["illness", "rest", "personal", "conditioning", "load management", "n/a"]   # 部位或種類出現這些字＝不是受傷

# ---------- 傷的種類 → 嚴重度（依報告上的字推估）----------
SEVERE_WORDS = ["tear", "torn", "rupture", "fracture", "surgery", "acl", "dislocat", "reconstruct", "repair",
                "stress reaction", "stress fracture"]
MILD_WORDS = ["soreness", "sore", "contusion", "bruise", "tightness", "spasm", "irritation", "laceration",
              "cramp", "inflammation", "swelling", "blister", "mask", "illness"]
MODERATE_WORDS = ["sprain", "strain", "tendinitis", "tendinopathy", "tendon", "impingement", "bursitis",
                  "subluxation", "hyperextension", "bone bruise", "mallet", "avulsion"]


def _norm_name(s):
    """名字比對用：去掉重音、標點、Jr./Sr./II/III，全部小寫"""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[.'’\-]", " ", s.lower())
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", " ", s)
    return " ".join(s.split())


def parse_reason(reason):
    """「Injury/Illness - Left Ankle; Sprain」→ (部位 'left ankle', 種類 'sprain')；不是受傷回傳 None"""
    r = str(reason or "").strip()
    low = r.lower()
    if not low.startswith("injury/illness"):        # G League、Not With Team、Rest 這類原因不是 Injury/Illness 開頭
        return None
    body = low.split(" - ", 1)[1] if " - " in low else ""
    part, _, kind = body.partition(";")
    part, kind = part.strip(), kind.strip(" .;-")
    if part in ("", "-") or any(w in part for w in NOT_INJURY) or any(w in kind for w in ("illness", "rest")):
        return None
    return part, kind


def region_of(part):
    for reg, words in REGION_WORDS.items():
        if any(w in part for w in words):
            return reg
    return "其他"


def severity_by_kind(text):
    t = text.lower()
    if any(w in t for w in SEVERE_WORDS):
        return "重度"
    if any(w in t for w in MODERATE_WORDS):
        return "中度"
    if any(w in t for w in MILD_WORDS):
        return "輕度"
    return "不明"


def severity_by_days(d):
    if pd.isna(d) or d < 1:
        return None
    return "輕度" if d <= 7 else "中度" if d <= 28 else "重度"


# ---------- 讀資料庫 ----------
def client():
    from dotenv import load_dotenv
    from supabase import create_client
    load_dotenv()
    url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        raise SystemExit("找不到 SUPABASE_URL 或 SUPABASE_PUBLISHABLE_KEY，請檢查 .env 檔")
    return create_client(url, key)


def fetch(c, table, order, filters=(), page=1000):
    """一頁一頁讀完一張表（資料庫一次最多給 1000 筆）"""
    rows, start = [], 0
    while True:
        q = c.table(table).select("*")
        for op, col, val in filters:
            q = getattr(q, op)(col, val)
        for o in order:
            q = q.order(o)
        part = q.range(start, start + page - 1).execute().data
        rows += part
        if len(part) < page:
            return pd.DataFrame(rows)
        start += page


def load_game_logs(c, seasons):
    """球員逐場：本季在 recap_player_games；以前的球季在 player_game_stats＋games＋teams＋players"""
    logs = []
    rec = fetch(c, "recap_player_games", ["game_date", "game_id", "player_id"])
    if len(rec):
        logs.append(rec)
    have = set(rec["season"]) if len(rec) else set()
    for s in sorted(set(seasons) - have):
        g = fetch(c, "games", ["game_id"], [("eq", "season", s)])
        if g.empty:
            continue
        print(f"  讀取 {s} 的球員逐場（{len(g)} 場）…")
        parts = []
        ids = list(g["game_id"])
        for i in range(0, len(ids), 150):
            parts.append(fetch(c, "player_game_stats", ["game_id", "player_id"], [("in_", "game_id", ids[i:i + 150])]))
        p = pd.concat(parts, ignore_index=True)
        tm = fetch(c, "teams", ["team_id"])[["team_id", "abbreviation"]]
        pl = fetch(c, "players", ["player_id"])[["player_id", "player_name"]]
        p = p.merge(g[["game_id", "game_date", "season", "season_type"]], on="game_id").merge(tm, on="team_id", how="left")
        p = p.merge(pl, on="player_id", how="left")
        logs.append(p)
    if not logs:
        raise SystemExit("讀不到任何球員逐場資料")
    d = pd.concat(logs, ignore_index=True)
    d["game_date"] = pd.to_datetime(d["game_date"])
    return d


def load_home_flags(c, d):
    """每場每隊是不是主場：本季在 recap_team_games，以前在 team_games"""
    flags = []
    rt = fetch(c, "recap_team_games", ["game_id", "team_id"])
    if len(rt):
        flags.append(rt[["game_id", "team_id", "is_home"]])
    old_ids = sorted(set(d["game_id"]) - (set(rt["game_id"]) if len(rt) else set()))
    for i in range(0, len(old_ids), 150):
        flags.append(fetch(c, "team_games", ["game_id", "team_id"], [("in_", "game_id", old_ids[i:i + 150])])
                     [["game_id", "team_id", "is_home"]])
    f = pd.concat(flags, ignore_index=True) if flags else pd.DataFrame(columns=["game_id", "team_id", "is_home"])
    f["is_home"] = f["is_home"].map(lambda v: str(v).strip().lower() in ("true", "t", "1"))
    return f


# ---------- 1～3：受傷事件 ----------
def build_episodes(inj, logs):
    inj = inj.copy()
    inj["game_date"] = pd.to_datetime(inj["game_date"])
    parsed = inj["reason"].map(parse_reason)
    inj = inj[parsed.notna()].copy()
    inj["part"] = parsed.dropna().map(lambda x: x[0])
    inj["kind"] = parsed.dropna().map(lambda x: x[1])
    inj["key"] = inj["player_name"].map(_norm_name)
    inj = inj.sort_values(["key", "part", "game_date"])
    # 同一位球員同一個部位，隔 14 天以上才算新的一次
    gap = inj.groupby(["key", "part"])["game_date"].diff().dt.days
    inj["new"] = gap.isna() | (gap > NEW_GAP_DAYS)
    inj["ep"] = inj.groupby(["key", "part"])["new"].cumsum()
    played = logs[pd.to_numeric(logs["min"], errors="coerce") > 0][["key", "game_date"]].drop_duplicates()
    played_by = {k: np.sort(v.values) for k, v in played.groupby("key")["game_date"]}
    last_day = logs["game_date"].max()
    rows = []
    for (key, part, ep), x in inj.groupby(["key", "part", "ep"]):
        onset = x["game_date"].min()
        out = x[x["status"].isin(TIME_LOSS_STATUS)]
        kinds = "；".join(sorted(set(k for k in x["kind"] if k)))
        days = np.nan
        censored = False
        if len(out):
            first_out = out["game_date"].min()
            ds = played_by.get(key, np.array([], dtype="datetime64[ns]"))
            back = ds[ds > np.datetime64(first_out)]
            if len(back):
                days = int((pd.Timestamp(back[0]) - onset).days)
            else:
                days = int((last_day - onset).days)
                censored = True                       # 到資料最後一天都還沒回來
        sev_k = severity_by_kind(kinds or part)
        sev_d = severity_by_days(days)
        rows.append({"player_name": x["player_name"].iloc[0], "key": key, "team_abbr": x["team_abbr"].iloc[0],
                     "part": part, "region": region_of(part), "kind": kinds, "onset": onset,
                     "time_loss": len(out) > 0, "days_lost": days, "censored": censored,
                     "sev_kind": sev_k, "sev_days": sev_d, "severity": sev_d or sev_k})
    return pd.DataFrame(rows)


# ---------- 4：一位球員一場一列 ----------
def build_player_games(logs, home, ep):
    d = logs.copy()
    for col in ["min", "pts", "fga", "fg3a", "fta", "pf", "reb", "oreb", "dreb", "tov"]:
        d[col] = pd.to_numeric(d.get(col), errors="coerce").fillna(0)
    d = d[(d["season_type"] == "Regular Season") & (d["min"] > 0)].copy()
    d = d.merge(home, on=["game_id", "team_id"], how="left")
    d = d.sort_values(["key", "game_date", "game_id"]).reset_index(drop=True)
    out = []
    for key, x in d.groupby("key", sort=False):
        x = x.set_index("game_date").sort_index()
        m = x["min"]
        x["min_7d"] = m.rolling("7D").sum()                          # 近 7 天（含這場）上場分鐘
        x["games_7d"] = m.rolling("7D").count()
        x["min_28d"] = m.rolling("28D").sum()
        span = (x.index - x.index.min()).days
        x["acwr"] = np.where(span >= 27, x["min_7d"] / (x["min_28d"] / 4).where(x["min_28d"] > 0), np.nan)
        x["rest_days"] = pd.Series(x.index, index=x.index).diff().dt.days - 1
        x["b2b"] = (x["rest_days"] == 0).astype(float)
        road = (~x["is_home"].fillna(True)).astype(int)
        x["road_streak"] = road.groupby((road == 0).cumsum()).cumsum()
        x["mpg_season"] = m.groupby(x["season"].values).transform(lambda s: s.expanding().mean()).values
        x["fg3a_rate"] = (x["fg3a"] / x["fga"].where(x["fga"] > 0)).fillna(0)
        out.append(x.reset_index())
    G = pd.concat(out, ignore_index=True)
    # Y 與「之前受過傷」
    E = ep[ep["time_loss"]].copy()
    G["prior_injury"] = 0.0
    for col in ["y_any", "y_lower", "y_lower_mod", "y_ankle", "y_upper"]:
        G[col] = 0.0
    by_key = {k: v for k, v in E.groupby("key")}
    for key, idx in G.groupby("key").groups.items():
        e = by_key.get(key)
        if e is None:
            continue
        dates = G.loc[idx, "game_date"].values
        on = e["onset"].values
        G.loc[idx, "prior_injury"] = [float((on < dt).any()) for dt in dates]
        for col, mask in [("y_any", np.ones(len(e), bool)), ("y_lower", (e["region"] == "下肢").values),
                          ("y_lower_mod", ((e["region"] == "下肢") & e["severity"].isin(["中度", "重度"])).values),
                          ("y_ankle", e["part"].str.contains("ankle").values),
                          ("y_upper", (e["region"] == "上肢").values)]:
            o = on[mask]
            G.loc[idx, col] = [float(((o > dt) & (o <= dt + np.timedelta64(HORIZON, "D"))).any()) for dt in dates]
    # 最後 7 天還看不到未來，不能當 Y
    G = G[G["game_date"] <= G["game_date"].max() - timedelta(days=HORIZON)]
    return G


X_COLS = {
    "min": "這場上場分鐘", "min_7d": "近 7 天分鐘", "games_7d": "近 7 天場數", "acwr": "急性：慢性負荷比",
    "rest_days": "休息天數", "b2b": "背靠背", "road_streak": "連續客場", "fta": "罰球出手（碰撞）",
    "pf": "犯規（碰撞）", "reb": "籃板", "fga": "投籃出手", "fg3a_rate": "三分出手佔比",
    "mpg_season": "本季場均分鐘（主力程度）", "prior_injury": "之前受過傷",
}
Y_COLS = {"y_lower": "Y：7 天內下肢受傷", "y_lower_mod": "Y：7 天內下肢中重度", "y_ankle": "Y：7 天內腳踝受傷",
          "y_any": "Y：7 天內任何受傷"}


def summarize(ep, G, corr):
    lines = ["# 專二 步驟 2：傷病的初步變數與相關係數矩陣", ""]
    tl = ep[ep["time_loss"]]
    lines.append(f"傷病報告期間：{ep['onset'].min():%Y-%m-%d}～{ep['onset'].max():%Y-%m-%d}；"
                 f"受傷事件 {len(ep)} 次，其中缺席至少 1 天（time-loss）{len(tl)} 次。")
    lines.append("")
    lines.append("## 區域 × 嚴重度（time-loss 受傷）")
    lines.append(pd.crosstab(tl["region"], tl["severity"], margins=True, margins_name="合計").to_string())
    lines.append("")
    lines.append("## 兩種嚴重度算法對不對得上（列＝依傷的種類、欄＝依缺席天數）")
    both = tl.dropna(subset=["sev_days"])
    lines.append(pd.crosstab(both["sev_kind"], both["sev_days"], margins=True, margins_name="合計").to_string())
    agree = (both["sev_kind"] == both["sev_days"]).mean() if len(both) else float("nan")
    lines.append(f"一致的比例：{agree:.0%}（種類寫「不明」的不算一致）")
    lines.append("")
    lines.append(f"## 樣本：{len(G):,} 列（一位球員一場一列），{G['key'].nunique()} 位球員")
    for c, name in Y_COLS.items():
        lines.append(f"{name}：{int(G[c].sum())} 列是 1（{G[c].mean():.2%}）")
    lines.append("")
    lines.append("## 每個 X 和 Y（7 天內下肢受傷）的相關係數 r，由大到小")
    r = corr["y_lower"].drop(list(Y_COLS)).sort_values(key=abs, ascending=False)
    for c, v in r.items():
        lines.append(f"  {X_COLS[c]:<16} " + (f"r = {v:+.3f}" if pd.notna(v) else "算不出來（這一欄每一列都一樣）"))
    lines.append("")
    lines.append("## X 彼此太像的組合（|r| ≥ 0.7，放進模型時二選一）")
    xs = list(X_COLS)
    pairs = [(X_COLS[a], X_COLS[b], corr.loc[a, b]) for i, a in enumerate(xs) for b in xs[i + 1:]
             if abs(corr.loc[a, b]) >= 0.7]
    lines += [f"  {a} × {b}：r = {v:+.2f}" for a, b, v in pairs] or ["  沒有"]
    lines.append("")
    lines.append("讀法：受傷很少發生（每 100 列只有幾列是 1），所以 r 本來就會很小（常常 0.01～0.05）。"
                 "這一步看的是方向（正、負）和誰比較大，下一步用勝算比和模型再檢驗。")
    return "\n".join(lines)


def heatmap(corr, path):
    import plotly.graph_objects as go
    labels = [X_COLS.get(c, Y_COLS.get(c, c)) for c in corr.columns]
    z = corr.values
    fig = go.Figure(go.Heatmap(z=z, x=labels, y=labels, zmin=-1, zmax=1, colorscale="RdBu_r",
                               text=[[f"{v:+.2f}" for v in row] for row in z], texttemplate="%{text}",
                               textfont=dict(size=10), hovertemplate="%{y} × %{x}<br>r = %{z:.3f}<extra></extra>"))
    fig.update_layout(title="傷病：初步變數的相關係數矩陣（紅＝正相關、藍＝負相關）", height=820, width=980,
                      font=dict(family="Microsoft JhengHei, Noto Sans TC, sans-serif"),
                      yaxis=dict(autorange="reversed"), margin=dict(l=180, b=180))
    fig.write_html(path, include_plotlyjs="cdn")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    c = client()
    print("讀取傷病報告…")
    inj = fetch(c, "injury_reports", ["game_date", "team_abbr", "player_name"])
    if inj.empty:
        raise SystemExit("injury_reports 是空的")
    inj["game_date"] = pd.to_datetime(inj["game_date"])
    lo, hi = inj["game_date"].min(), inj["game_date"].max()
    seasons = {f"{y}-{str(y + 1)[2:]}" for y in range(lo.year - 1, hi.year + 1)}
    print("讀取球員逐場…")
    logs = load_game_logs(c, seasons)
    logs = logs[(logs["game_date"] >= lo - timedelta(days=28)) & (logs["game_date"] <= hi)]
    logs["key"] = logs["player_name"].map(_norm_name)
    home = load_home_flags(c, logs)
    print("整理受傷事件…")
    ep = build_episodes(inj, logs)
    ep.to_csv(OUT / "injury_episodes.csv", index=False, encoding="utf-8-sig")
    print("整理每位球員每一場…")
    G = build_player_games(logs, home, ep)
    G = G[G["game_date"] >= lo]
    cols = list(X_COLS) + list(Y_COLS)
    G[["game_date", "season", "player_name", "abbreviation", "game_id"] + cols].to_csv(
        OUT / "injury_player_games.csv", index=False, encoding="utf-8-sig")
    corr = G[cols].astype(float).corr()
    corr.rename(index={**X_COLS, **Y_COLS}, columns={**X_COLS, **Y_COLS}).to_csv(OUT / "injury_corr.csv", encoding="utf-8-sig")
    heatmap(corr, OUT / "injury_corr.html")
    text = summarize(ep, G, corr)
    (OUT / "injury_summary.txt").write_text(text, encoding="utf-8")
    print("\n" + text)
    print(f"\n完成。檔案在 {OUT.resolve()}：用瀏覽器打開 injury_corr.html 看熱力圖。")


if __name__ == "__main__":
    main()
