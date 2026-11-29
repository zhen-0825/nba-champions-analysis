"""
數據查核（2026-11-29）：拿新聞、YouTube 影片標題裡的「數字說法」，用資料庫的逐場數據核對；
也回頭檢查網站自己一週前的判斷（誰在爆發、誰近況變好）現在還成不成立。

只用 pandas，不用 Streamlit。
  extract_claims(text)                 從一句標題／摘要挑出可以核對的說法
  check_claims(news, pg, tg, names)    逐則核對，回傳表格（說法、實際、結果）
  hot_review(pg, tg, days)             一週前「爆發中」的球員，這一週還在爆發嗎
  trend_review(tg, days)               一週前「近況變好」的球隊，這一週還贏嗎
能核對的只有數字（得分、籃板、助攻、三分、連勝連敗）；觀點、戰術評論不核對。
"""

import re
import unicodedata

import numpy as np
import pandas as pd

import season_stats as ss

ZH_TEAM = {"勇士": "GSW", "金塊": "DEN", "塞爾提克": "BOS", "塞軍": "BOS", "雷霆": "OKC", "尼克": "NYK",
           "公鹿": "MIL", "湖人": "LAL", "暴龍": "TOR", "馬刺": "SAS", "獨行俠": "DAL", "小牛": "DAL",
           "熱火": "MIA", "騎士": "CLE", "老鷹": "ATL", "籃網": "BKN", "黃蜂": "CHA", "公牛": "CHI",
           "活塞": "DET", "火箭": "HOU", "溜馬": "IND", "快艇": "LAC", "灰熊": "MEM", "灰狼": "MIN",
           "鵜鶘": "NOP", "魔術": "ORL", "七六人": "PHI", "76人": "PHI", "太陽": "PHX", "拓荒者": "POR",
           "國王": "SAC", "爵士": "UTA", "巫師": "WAS"}
EN_TEAM = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE",
           "Cavs": "CLE", "Mavericks": "DAL", "Mavs": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GSW",
           "Rockets": "HOU", "Pacers": "IND", "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA",
           "Bucks": "MIL", "Timberwolves": "MIN", "Wolves": "MIN", "Pelicans": "NOP", "Knicks": "NYK",
           "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Sixers": "PHI", "Suns": "PHX", "Blazers": "POR",
           "Kings": "SAC", "Spurs": "SAS", "Raptors": "TOR", "Jazz": "UTA", "Wizards": "WAS"}
# 中文影片標題常用的綽號 → 球員全名（只放常見的；其他靠英文姓名比對）
NICK = {"Luka": "Luka Dončić", "Wemby": "Victor Wembanyama", "KD": "Kevin Durant", "SGA": "Shai Gilgeous-Alexander",
        "AE": "Anthony Edwards", "AD": "Anthony Davis", "LeBron": "LeBron James", "Giannis": "Giannis Antetokounmpo",
        "字母哥": "Giannis Antetokounmpo", "Jokic": "Nikola Jokić", "Jokić": "Nikola Jokić", "約基奇": "Nikola Jokić",
        "Curry": "Stephen Curry", "Harden": "James Harden", "Tatum": "Jayson Tatum", "PG": "Paul George",
        "Lillard": "Damian Lillard", "Dame": "Damian Lillard", "Embiid": "Joel Embiid", "Maxey": "Tyrese Maxey",
        "Booker": "Devin Booker", "Sengun": "Alperen Şengün", "Şengün": "Alperen Şengün", "Bam": "Bam Adebayo",
        "Flagg": "Cooper Flagg", "Kyrie": "Kyrie Irving", "Brunson": "Jalen Brunson", "Cade": "Cade Cunningham",
        "Morant": "Ja Morant", "LaMelo": "LaMelo Ball", "McDaniels": "Jaden McDaniels", "Yaxel": "Yaxel Lendeborg",
        "Boozer": "Cameron Boozer", "AJD": "AJ Dybantsa", "Mitchell": "Donovan Mitchell", "Mobley": "Evan Mobley",
        "Murray": "Jamal Murray", "KAT": "Karl-Anthony Towns", "Towns": "Karl-Anthony Towns", "Avdija": "Deni Avdija"}
ZH_NUM = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
STAT_ZH = {"分": "pts", "籃板": "reb", "板": "reb", "助攻": "ast", "抄截": "stl", "阻攻": "blk", "火鍋": "blk",
           "記三分": "fg3m", "顆三分": "fg3m"}
STAT_EN = {"points": "pts", "pts": "pts", "rebounds": "reb", "boards": "reb", "assists": "ast", "steals": "stl",
           "blocks": "blk", "3-pointers": "fg3m", "threes": "fg3m", "3s": "fg3m"}
STAT_NAME = {"pts": "分", "reb": "籃板", "ast": "助攻", "stl": "抄截", "blk": "阻攻", "fg3m": "三分"}


def plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c)).lower()


def zh_int(s):
    """七 → 7、十一 → 11、12 → 12"""
    if s.isdigit():
        return int(s)
    if s.startswith("十"):
        return 10 + ZH_NUM.get(s[1:], 0) if len(s) > 1 else 10
    if "十" in s:
        a, b = s.split("十", 1)
        return ZH_NUM.get(a, 0) * 10 + (ZH_NUM.get(b, 0) if b else 0)
    return ZH_NUM.get(s, 0)


def find_players(text, names):
    """文字裡提到的球員（全名、綽號、只寫姓但全聯盟只有一位這個姓）"""
    t = plain(text)
    out = []
    for n in names:
        if plain(n) in t:
            out.append((t.find(plain(n)), n))
    for k, full in NICK.items():
        for m in re.finditer(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", text):
            if full in names or not names:
                out.append((m.start(), full))
    last = {}
    for n in names:
        ln = plain(n.split()[-1])
        if len(ln) >= 5:
            last.setdefault(ln, []).append(n)
    for ln, ns in last.items():
        if len(ns) == 1:
            m = re.search(rf"(?<![a-z]){re.escape(ln)}(?![a-z])", t)
            if m:
                out.append((m.start(), ns[0]))
    seen, res = set(), []
    for pos, n in sorted(out):
        if n not in seen:
            seen.add(n)
            res.append((pos, n))
    return res


def extract_claims(text, names=()):
    """回傳 [{"kind": "player", "player", "stat", "value"} 或 {"kind": "streak", "team", "wl", "n"}]"""
    claims = []
    players = find_players(text, names)
    # 球員數據：中文「42分13助攻」、英文「42 points」
    stat_hits = []
    for m in re.finditer(r"(\d{1,2})\s*(記三分|顆三分|籃板|助攻|抄截|阻攻|火鍋|分|板)", text):
        stat_hits.append((m.start(), STAT_ZH[m.group(2)], int(m.group(1))))
    for m in re.finditer(r"(\d{1,2})[\s-]*(points|pts|rebounds|boards|assists|steals|blocks|3-pointers|threes|3s)\b",
                         text, re.I):
        stat_hits.append((m.start(), STAT_EN[m.group(2).lower()], int(m.group(1))))
    for pos, stat, v in stat_hits:
        if stat == "pts" and v < 15 or v == 0:
            continue
        before = [p for p in players if p[0] <= pos]           # 數字前面最近提到的球員（而且離數字不遠）
        if before and pos - before[-1][0] <= 30:
            claims.append({"kind": "player", "player": before[-1][1], "stat": stat, "value": v})
    # 連勝連敗：「七連敗」「8 連勝」「5-game winning streak」
    teams = [(text.find(k), ab) for k, ab in ZH_TEAM.items() if k in text]
    teams += [(m.start(), ab) for k, ab in EN_TEAM.items() for m in re.finditer(rf"\b{re.escape(k)}\b", text)]
    teams.sort()
    for m in re.finditer(r"([0-9一二兩三四五六七八九十]{1,3})\s*連(勝|敗)", text):
        n, wl = zh_int(m.group(1)), ("W" if m.group(2) == "勝" else "L")
        before = [t for t in teams if t[0] <= m.start()] or teams[:1]
        if n >= 3 and before:
            claims.append({"kind": "streak", "team": before[-1][1], "wl": wl, "n": n})
    for m in re.finditer(r"(\d{1,2})-game (winning|losing) streak", text, re.I):
        n, wl = int(m.group(1)), ("W" if m.group(2).lower() == "winning" else "L")
        before = [t for t in teams if t[0] <= m.start()] or teams[:1]
        if n >= 3 and before:
            claims.append({"kind": "streak", "team": before[-1][1], "wl": wl, "n": n})
    # 同一則裡重複的說法只留一次
    uniq, seen = [], set()
    for c in claims:
        k = tuple(sorted(c.items()))
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


def _streak_on(tg, abbr, day):
    d = tg[(tg["abbreviation"] == abbr) & (tg["game_date"] <= day)].sort_values("game_date")
    wl = list(d["wl"])
    if not wl:
        return None, 0
    n = 0
    for x in reversed(wl):
        if x != wl[-1]:
            break
        n += 1
    return wl[-1], n


def check_claims(news, pg, tg, names, zh=lambda a: a, days_back=3):
    """news：news_items（published_at、title、summary、source、link）；pg/tg：本季逐場。
    球員說法：找發布前 days_back 天內他打的比賽，有一場的數字對得上＝正確；
    連勝連敗：看發布當天為止的戰績。回傳表格：日期、來源、說法、實際、結果（✓ 正確／✗ 不符／？ 查不到）"""
    rows = []
    if news is None or news.empty:
        return pd.DataFrame()
    d = ss._num(pg, ["pts", "reb", "ast", "stl", "blk", "fg3m", "min"])
    d = d[d["min"] > 0]
    d["pk"] = d["player_name"].map(plain)
    for _, r in news.iterrows():
        when = pd.Timestamp(r["published_at"]).tz_convert("America/New_York").tz_localize(None).normalize() \
            if pd.Timestamp(r["published_at"]).tzinfo else pd.Timestamp(r["published_at"]).normalize()
        text = f"{r.get('title', '')}。{r.get('summary', '') or ''}"
        for c in extract_claims(text, names):
            if c["kind"] == "player":
                g = d[(d["pk"] == plain(c["player"])) & (d["game_date"] <= when) &
                      (d["game_date"] >= when - pd.Timedelta(days=days_back))].sort_values("game_date")
                said = f"{c['player']} {c['value']} {STAT_NAME[c['stat']]}"
                if g.empty:
                    actual, res = "這幾天的逐場數據裡找不到他", "？"
                else:
                    hit = g[g[c["stat"]] == c["value"]]
                    gg = hit.iloc[-1] if len(hit) else g.iloc[-1]
                    actual = f"{gg['game_date']:%m/%d} {int(gg[c['stat']])} {STAT_NAME[c['stat']]}（{gg.get('matchup', '')}）"
                    res = "✓" if len(hit) else "✗"
            else:
                wl, n = _streak_on(tg, c["team"], when)
                said = f"{zh(c['team'])} {c['n']} 連{'勝' if c['wl'] == 'W' else '敗'}"
                if wl is None:
                    actual, res = "查不到戰績", "？"
                else:
                    actual = f"到 {when:%m/%d} 是 {n} 連{'勝' if wl == 'W' else '敗'}"
                    res = "✓" if (wl == c["wl"] and n >= c["n"]) else "✗"
            rows.append({"日期": f"{when:%m/%d}", "來源": r.get("source", ""), "標題": r.get("title", ""),
                         "說法": said, "資料庫": actual, "結果": res, "_link": r.get("link", "")})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------
# C. 回顧網站自己一週前的判斷
# ---------------------------------------------------------------------
def hot_review(pg, tg, days=7, n=5):
    """一週前的「爆發中」前 n 名（最近 5 場比本季平均多最多分），這一週平均幾分、還在爆發嗎"""
    if pg is None or pg.empty:
        return pd.DataFrame(), None
    d = ss._num(pg, ss.NUM)
    cut = d["game_date"].max() - pd.Timedelta(days=days)
    before = pg[pg["game_date"] <= cut]
    tg_b = tg[tg["game_date"] <= cut] if tg is not None else None
    P0 = ss.player_table(before, tg_b)
    hot0 = ss.hot_players(P0, n)
    if hot0.empty:
        return pd.DataFrame(), cut
    after = d[(d["game_date"] > cut) & (d["min"] > 0)]
    rows = []
    for r in hot0.itertuples():
        a = after[after["player_id"] == r.player_id]
        if a.empty:
            verdict, now = "這週沒上場", np.nan
        else:
            now = a["pts"].mean()
            verdict = "還在爆發" if now >= r.pts_avg + 3 else ("回到平常" if now >= r.pts_avg - 2 else "比平常還低")
        rows.append({"player_name": r.player_name, "abbreviation": r.abbreviation, "pts_avg": r.pts_avg,
                     "pts_l5": r.pts_l5, "pts_week": now, "g_week": len(a), "verdict": verdict})
    return pd.DataFrame(rows), cut


def trend_review(tg, days=7, n=5):
    """一週前「近況變好」前 n 隊（最近 10 場淨勝分比整季多最多），這一週戰績如何"""
    if tg is None or tg.empty:
        return pd.DataFrame(), None
    cut = tg["game_date"].max() - pd.Timedelta(days=days)
    T0 = ss.team_table(tg[tg["game_date"] <= cut])
    if T0.empty:
        return pd.DataFrame(), cut
    top = T0.dropna(subset=["trend"]).sort_values("trend", ascending=False).head(n)
    d = ss._num(tg[tg["game_date"] > cut], ["pts", "opp_pts"])
    rows = []
    for r in top.itertuples():
        a = d[d["abbreviation"] == r.abbreviation]
        w = int((a["wl"] == "W").sum())
        m = (a["pts"] - a["opp_pts"]).mean() if len(a) else np.nan
        verdict = "這週沒比賽" if a.empty else ("延續" if m >= r.margin + 2 else ("持平" if m >= r.margin - 2 else "降溫"))
        rows.append({"abbreviation": r.abbreviation, "margin": r.margin, "margin_l10": r.margin_l10,
                     "week": f"{w}-{len(a) - w}", "margin_week": m, "verdict": verdict})
    return pd.DataFrame(rows), cut
