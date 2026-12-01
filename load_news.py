"""
新聞與傷病：每天抓一次，寫進 Supabase（2026-11-29）

  news_items      ESPN NBA 新聞 RSS＋YouTube 頻道的影片標題（標題、摘要、連結），自動標出提到哪些球隊、球員
  injury_reports  NBA 官方傷病報告（PDF，每 15 分鐘一份），存最新一份裡每位球員的狀態

平常由 daily_update.py 自動執行；也可以手動：
  python load_news.py            正式更新
  python load_news.py --dry-run  試跑：只抓資料、印出前幾筆，不寫進資料庫

需要先在 Supabase 的 SQL Editor 執行過 schema_news.sql；傷病報告需要 pypdf（pip install pypdf）
著作權：新聞只存標題、RSS 裡官方提供的摘要和連結，網站上點連結去看原文。
"""

import argparse
import hashlib
import io
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import pandas as pd

RSS_FEEDS = [("ESPN", "https://www.espn.com/espn/rss/nba/news")]
# YouTube 頻道（照頻道名稱搜尋）；需要 .env 裡的 YOUTUBE_API_KEY，沒有就略過
YT_CHANNELS = ["NBA畫上星號", "Sky's NBA talk", "StepBackJumper34", "Paul 籃球", "@terry23"]
YT_API = "https://www.googleapis.com/youtube/v3/"
INJURY_URL = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{t}.pdf"
UA = {"User-Agent": "Mozilla/5.0 (nba-champions-analysis personal project)"}

# 球隊：縮寫 →（官方全名, 新聞裡常見的叫法）
TEAMS = {
    "ATL": ("Atlanta Hawks", ["Hawks"]), "BOS": ("Boston Celtics", ["Celtics"]),
    "BKN": ("Brooklyn Nets", ["Nets"]), "CHA": ("Charlotte Hornets", ["Hornets"]),
    "CHI": ("Chicago Bulls", ["Bulls"]), "CLE": ("Cleveland Cavaliers", ["Cavaliers", "Cavs"]),
    "DAL": ("Dallas Mavericks", ["Mavericks", "Mavs"]), "DEN": ("Denver Nuggets", ["Nuggets"]),
    "DET": ("Detroit Pistons", ["Pistons"]), "GSW": ("Golden State Warriors", ["Warriors"]),
    "HOU": ("Houston Rockets", ["Rockets"]), "IND": ("Indiana Pacers", ["Pacers"]),
    "LAC": ("LA Clippers", ["Clippers"]), "LAL": ("Los Angeles Lakers", ["Lakers"]),
    "MEM": ("Memphis Grizzlies", ["Grizzlies"]), "MIA": ("Miami Heat", ["Heat"]),
    "MIL": ("Milwaukee Bucks", ["Bucks"]), "MIN": ("Minnesota Timberwolves", ["Timberwolves", "Wolves"]),
    "NOP": ("New Orleans Pelicans", ["Pelicans"]), "NYK": ("New York Knicks", ["Knicks"]),
    "OKC": ("Oklahoma City Thunder", ["Thunder"]), "ORL": ("Orlando Magic", ["Magic"]),
    "PHI": ("Philadelphia 76ers", ["76ers", "Sixers"]), "PHX": ("Phoenix Suns", ["Suns"]),
    "POR": ("Portland Trail Blazers", ["Trail Blazers", "Blazers"]), "SAC": ("Sacramento Kings", ["Kings"]),
    "SAS": ("San Antonio Spurs", ["Spurs"]), "TOR": ("Toronto Raptors", ["Raptors"]),
    "UTA": ("Utah Jazz", ["Jazz"]), "WAS": ("Washington Wizards", ["Wizards"]),
}
FULL_TO_ABBR = {full: ab for ab, (full, _) in TEAMS.items()}
FULL_TO_ABBR["Los Angeles Clippers"] = "LAC"
STATUSES = ["Out", "Doubtful", "Questionable", "Probable", "Available"]


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------------
# 1. 新聞（RSS）
# ---------------------------------------------------------------------
def tag_teams(text):
    from factcheck import ZH_TEAM
    out = [ab for k, ab in ZH_TEAM.items() if k in text]
    for ab, (full, nicks) in TEAMS.items():
        if full in text or any(re.search(rf"\b{re.escape(n)}\b", text) for n in nicks):
            out.append(ab)
    return out


def plain(s):
    """去掉重音符號：Dončić → Doncic（新聞常不打重音）"""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c))


def tag_players(text, names):
    """names：本季球員全名清單；只標出全名出現在文字裡的人（避免同姓認錯）；存資料庫裡的寫法"""
    t = plain(text)
    from factcheck import find_players
    found = [n for n in names if len(n) > 5 and plain(n) in t]
    return list(dict.fromkeys(found + [n for _, n in find_players(text, names)]))


def parse_rss(xml_bytes, source, names=()):
    """RSS → 表格（id, source, published_at, title, summary, link, teams, players）"""
    root = ET.fromstring(xml_bytes)
    rows = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        desc = re.sub(r"<[^>]+>", "", it.findtext("description") or "").strip()
        if not title or not link:
            continue
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc).isoformat()
        except Exception:
            pub = datetime.now(timezone.utc).isoformat()
        text = f"{title} {desc}"
        rows.append({"id": hashlib.md5(link.encode()).hexdigest(), "source": source, "published_at": pub,
                     "title": title, "summary": desc[:400], "link": link,
                     "teams": ",".join(tag_teams(text)), "players": "|".join(tag_players(text, names))})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------
# 1b. YouTube 影片標題與說明（YouTube Data API v3，免費額度一天 10,000 單位；這裡一天約用 200）
# ---------------------------------------------------------------------
def youtube_items(key, names=(), per_channel=50, pages=1):
    import json
    import urllib.parse

    def api(path, **q):
        q["key"] = key
        return json.loads(fetch(YT_API + path + "?" + urllib.parse.urlencode(q)))

    rows = []
    for ch in YT_CHANNELS:
        try:
            if ch.startswith("@"):                         # @帳號：直接查，一定準，只用 1 點額度
                found = api("channels", part="snippet", forHandle=ch).get("items", [])
                if not found:
                    print(f"  YouTube 找不到頻道：{ch}")
                    continue
                cid = found[0]["id"]
                title_ch = found[0]["snippet"]["title"]
            else:                                          # 頻道名稱：用搜尋找第一個（可能找錯）
                found = api("search", part="snippet", q=ch, type="channel", maxResults=1).get("items", [])
                if not found:
                    print(f"  YouTube 找不到頻道：{ch}")
                    continue
                cid = found[0]["snippet"]["channelId"]
                title_ch = found[0]["snippet"]["channelTitle"]                        
            uploads = "UU" + cid[2:]                       # 每個頻道的「所有上傳影片」清單
            items, token = [], None
            for _ in range(max(1, pages)):                 # 一頁最多 50 支；要補舊影片就多抓幾頁
                q = {"part": "snippet", "playlistId": uploads, "maxResults": per_channel}
                if token:
                    q["pageToken"] = token
                res = api("playlistItems", **q)
                items += res.get("items", [])
                token = res.get("nextPageToken")
                if not token:
                    break
            for it in items:
                sn = it["snippet"]
                vid = sn.get("resourceId", {}).get("videoId")
                if not vid:
                    continue
                link = f"https://www.youtube.com/watch?v={vid}"
                desc = (sn.get("description") or "").split("\n")[0][:300]     # 只取說明第一行
                text = f"{sn.get('title', '')} {desc}"
                rows.append({"id": hashlib.md5(link.encode()).hexdigest(), "source": f"YouTube｜{title_ch}",
                             "published_at": sn.get("publishedAt"), "title": sn.get("title", ""), "summary": desc,
                             "link": link, "teams": ",".join(tag_teams(text)), "players": "|".join(tag_players(text, names))})
            print(f"  YouTube {title_ch}：{len(items)} 支影片")
        except Exception as e:
            print(f"  YouTube {ch} 失敗：{type(e).__name__} {e}")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------
# 2. 官方傷病報告（PDF）
# ---------------------------------------------------------------------
def et_now():
    """美東時間（11 月～3 月是 UTC−5，其他月份 UTC−4；能用 zoneinfo 就用）"""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)
    except Exception:
        now = datetime.now(timezone.utc)
        off = 5 if now.month in (11, 12, 1, 2, 3) else 4
        return (now - timedelta(hours=off)).replace(tzinfo=None)


def report_urls(now, back_hours=30):
    """從現在往回，每 15 分鐘一份；官方檔名有兩種寫法（05_00PM 和舊的 05PM）"""
    t = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    for _ in range(back_hours * 4):
        hh = t.strftime("%I")
        ap = t.strftime("%p")
        d = t.strftime("%Y-%m-%d")
        yield t, INJURY_URL.format(d=d, t=f"{hh}_{t:%M}{ap}")
        if t.minute == 0:
            yield t, INJURY_URL.format(d=d, t=f"{hh}{ap}")
        t -= timedelta(minutes=15)


def latest_report():
    """找最新一份傷病報告，回傳 (時間, PDF 內容)；找不到回傳 (None, None)"""
    for t, url in report_urls(et_now()):
        try:
            data = fetch(url, timeout=10)
            if data[:4] == b"%PDF":
                return t, data
        except Exception:
            pass
        time.sleep(0.2)
    return None, None


PLAYER_RE = re.compile(r"([A-Z][A-Za-z'\.\-]+(?:\s(?:Jr\.|Sr\.|II|III|IV|[A-Z][A-Za-z'\.\-]+))*),\s"
                       r"([A-Z][A-Za-z'\.\-]+(?:\s[A-Z][A-Za-z'\.\-]+)*)\s(" + "|".join(STATUSES) + r")\b\s*(.*)")
DATE_RE = re.compile(r"\b(\d{2}/\d{2}/(?:\d{4}|\d{2}))\b")
MATCH_RE = re.compile(r"\b([A-Z]{2,3})@([A-Z]{2,3})\b")


def _team_in_line(line, pair):
    """隊名被換行切斷時（例如 "Portland Trail" / "Blazers"），用隊名的一部分找；只在這場比賽的兩隊裡找"""
    for ab in sorted(pair):
        words = TEAMS[ab][0].split()
        for k in range(len(words), 0, -1):              # 先試長的片段，再試短的
            for i in range(len(words) - k + 1):
                frag = " ".join(words[i:i + k])
                if len(frag) >= 4 and re.search(rf"(?<!\w){re.escape(frag)}(?!\w)", line):
                    return ab, line.split(frag, 1)[1].strip()
    return None, line


def parse_injury_text(text, report_time="", default_day=None):
    """傷病報告的文字 → 表格。報告一列是：日期、時間、對戰、球隊、球員（姓, 名）、狀態、原因；
    日期／對戰／球隊只在每組第一列出現，所以一路記住「目前是哪一組」"""
    rows, day, match, team, pair = [], default_day, "", None, set()
    teams_sorted = sorted(FULL_TO_ABBR, key=len, reverse=True)
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith("Injury Report:") or line.startswith("Page "):
            continue
        m = DATE_RE.search(line)
        if m:
            fmt = "%m/%d/%Y" if len(m.group(1)) == 10 else "%m/%d/%y"
            day = datetime.strptime(m.group(1), fmt).strftime("%Y-%m-%d")
        m = MATCH_RE.search(line)
        if m:
            if m.group(0) != match:        # 換到下一場比賽：先忘掉上一隊，看到新隊名再記
                team = None
            match = m.group(0)
            pair = {m.group(1), m.group(2)}   # 這場比賽的兩隊
        found = next((f for f in teams_sorted if f in line), None)
        if found:
            team = FULL_TO_ABBR[found]
            line = line.split(found, 1)[1].strip()
        elif pair:                         # 完整隊名找不到：可能被換行切斷，用一部分找
            ab, rest = _team_in_line(line, pair)
            if ab:
                team, line = ab, rest
        p = PLAYER_RE.search(line)
        if p and team and day and (not pair or team in pair):   # 球隊一定要是這場比賽的兩隊之一
            last, first, status, reason = p.groups()
            rows.append({"game_date": day, "team_abbr": team, "player_name": f"{first} {last}",
                         "matchup": match, "status": status, "reason": reason.strip(), "report_time": report_time})
        elif rows and not p and not m and line and not DATE_RE.search(line) and "NOT YET SUBMITTED" not in line:
            # 原因太長會換行，接到上一位球員後面
            if len(rows[-1]["reason"]) < 120 and not line.endswith(("(ET)", "Status", "Reason")):
                rows[-1]["reason"] = (rows[-1]["reason"] + " " + line).strip()
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.drop_duplicates(["game_date", "team_abbr", "player_name"], keep="last")
    return df


def pdf_text(data, layout=True):
    from pypdf import PdfReader
    out = []
    for pg in PdfReader(io.BytesIO(data)).pages:
        try:
            out.append(pg.extract_text(extraction_mode="layout") if layout else pg.extract_text())
        except TypeError:          # 舊版 pypdf 沒有 layout 模式
            out.append(pg.extract_text())
    return "\n".join(x or "" for x in out)


def parse_pdf(data, t):
    """兩種讀法都試，取讀到比較多球員的那一種"""
    best = pd.DataFrame()
    for layout in (True, False):
        try:
            df = parse_injury_text(pdf_text(data, layout), f"{t:%Y-%m-%d %I:%M%p} ET", f"{t:%Y-%m-%d}")
        except Exception:
            continue
        if len(df) > len(best):
            best = df
    return best


def report_on(day):
    """某一天賽前的傷病報告（從晚上 8 點往前找到下午 1 點），回傳 (時間, PDF)"""
    base = datetime.strptime(day, "%Y-%m-%d").replace(hour=20, minute=0)
    seen = set()
    for t, url in report_urls(base, back_hours=7):
        if url in seen:
            continue
        seen.add(url)
        try:
            data = fetch(url, timeout=10)
            if data[:4] == b"%PDF":
                return t, data
        except Exception:
            pass
        time.sleep(0.2)
    return None, None


# ---------------------------------------------------------------------
def season_player_names(client):
    """本季球員全名（標記新聞提到誰用）"""
    if client is None:
        return []
    try:
        s = client.table("recap_team_games").select("season").order("season", desc=True).limit(1).execute().data
        if not s:
            return []
        names, start = set(), 0
        while True:
            part = (client.table("recap_player_season").select("player_name").eq("season", s[0]["season"])
                    .range(start, start + 999).execute().data)
            names |= {r["player_name"] for r in part if r.get("player_name")}
            if len(part) < 1000:
                break
            start += 1000
        return sorted(names)
    except Exception as e:
        print(f"    讀不到球員名單（{type(e).__name__}），新聞先不標球員")
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--backfill-injuries", metavar="YYYY-MM-DD",
                    help="從這一天到昨天，每天抓一份賽前傷病報告（第一次補資料用）")
    ap.add_argument("--youtube-pages", type=int, default=1,
                    help="每個 YouTube 頻道抓幾頁（一頁 50 支）；補舊影片用 10")
    ap.add_argument("--dump-injury", action="store_true", help="把最新一份傷病報告的文字存成 injury_text.txt（除錯用）")
    args = ap.parse_args()
    client = None
    if not args.dry_run:
        from load_to_supabase import connect
        client = connect()
    from load_to_supabase import upsert

    print("== 新聞（RSS）==")
    names = season_player_names(client)
    for source, url in RSS_FEEDS:
        try:
            df = parse_rss(fetch(url), source, names)
            print(f"  {source}：{len(df)} 則")
            if args.dry_run:
                print(df[["published_at", "title", "teams"]].head(5).to_string(index=False))
            elif len(df):
                upsert(client, "news_items", df, "id")
        except Exception as e:
            print(f"  {source} 失敗：{type(e).__name__} {e}")

    print("== YouTube ==")
    import os
    from dotenv import load_dotenv
    load_dotenv()
    yt_key = os.getenv("YOUTUBE_API_KEY")
    if not yt_key:
        print("  .env 裡沒有 YOUTUBE_API_KEY，略過（申請方法見 README）")
    else:
        yt = youtube_items(yt_key, names, pages=args.youtube_pages)
        if args.dry_run:
            print(yt[["published_at", "source", "title"]].head(5).to_string(index=False) if len(yt) else "  沒有影片")
        elif len(yt):
            upsert(client, "news_items", yt, "id")

    print("== 官方傷病報告 ==")
    if args.backfill_injuries:
        d0 = datetime.strptime(args.backfill_injuries, "%Y-%m-%d")
        d1 = et_now() - timedelta(days=1)
        total = 0
        while d0.date() <= d1.date():
            day = f"{d0:%Y-%m-%d}"
            t, data = report_on(day)
            if data is None:
                print(f"  {day}：找不到（可能沒有比賽）")
            else:
                try:
                    df = parse_pdf(data, t)
                    total += len(df)
                    print(f"  {day}：{t:%I:%M%p} ET 的報告，{len(df)} 位球員")
                    if not args.dry_run and len(df):
                        upsert(client, "injury_reports", df, "game_date,team_abbr,player_name")
                except ImportError:
                    print("  需要 pypdf：請執行 pip install pypdf")
                    break
            d0 += timedelta(days=1)
        print(f"  補抓完成，共 {total} 筆")
        return
    try:
        t, data = latest_report()
        if data is None:
            print("  最近 30 小時找不到傷病報告（可能是休賽日），略過")
        else:
            if args.dump_injury:
                with open("injury_text.txt", "w", encoding="utf-8") as f:
                    f.write("=== layout ===\n" + pdf_text(data, True) + "\n=== plain ===\n" + pdf_text(data, False))
                print("  已存成 injury_text.txt")
            df = parse_pdf(data, t)
            print(f"  {t:%m/%d %I:%M%p} ET 的報告：{len(df)} 位球員")
            if args.dry_run:
                print(df.head(8).to_string(index=False))
            elif len(df):
                upsert(client, "injury_reports", df, "game_date,team_abbr,player_name")
    except ImportError:
        print("  需要 pypdf：請執行 pip install pypdf")
    except Exception as e:
        print(f"  傷病報告失敗：{type(e).__name__} {e}")


if __name__ == "__main__":
    main()
