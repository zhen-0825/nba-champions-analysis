"""
規格書產生器：讀 app.py，整理「每一頁、每一個區塊是怎麼用程式碼做出來的」（2026-11-30）

  python docs/spec_map.py                 印出 Markdown（給規格書「頁面怎麼做出來的」分頁）
  python docs/spec_map.py > spec.md       存成檔案

做法（不用執行網站、不用連資料庫，只讀程式碼文字）：
  1. 用 ast 找出 app.py、season_stats.py、stories.py、factcheck.py 每個函式的行數和說明（docstring 第一句）
  2. 找出每一頁的 `if PAGE == "…":` 區段，和頁面裡每一個 section("標題", …) 區塊
  3. 每個區塊裡呼叫了哪些函式 → 分成「讀哪些資料」「畫面元件（圖、表、選單）」「計算」三欄，
     函式的白話說明直接取自它的 docstring，所以程式改了、說明就跟著改
每日排程：程式碼有改動時跑一次，把輸出整段換進規格書。
"""

import ast
import os
import re
import sys
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = {"ss": "season_stats.py", "sto": "stories.py", "fc": "factcheck.py"}

# Streamlit／Plotly 的元件 → 白話
UI = OrderedDict([
    (r"\bpx\.bar\(|go\.Bar\(", "長條圖"), (r"\bpx\.line\(", "折線圖"), (r"\bpx\.scatter\(", "散佈圖"),
    (r"go\.Scatter\(", "點／線圖"), (r"\bpx\.imshow\(|go\.Heatmap\(", "熱力圖"), (r"go\.Scatterpolar\(", "雷達圖"),
    (r"\bpx\.histogram\(|go\.Histogram\(", "分布圖"), (r"\bpx\.box\(|go\.Box\(", "盒狀圖"),
    (r"go\.Pie\(|px\.pie\(", "圓餅圖"), (r"st\.plotly_chart\(", "（顯示 Plotly 圖）"),
    (r"st\.dataframe\(|st\.data_editor\(", "表格"), (r"st\.metric\(|\bkpi\(", "數字卡"),
    (r"st\.selectbox\(", "下拉選單"), (r"\bseg\(|st\.pills\(|st\.segmented_control\(", "切換按鈕"),
    (r"st\.radio\(", "單選"), (r"st\.slider\(|st\.select_slider\(", "滑桿"), (r"st\.multiselect\(", "多選"),
    (r"\bfold\(|st\.expander\(", "可展開區"), (r"st\.tabs\(", "分頁"), (r"st\.download_button\(", "下載按鈕"),
    (r"\binsight\(", "發現（結論句）"), (r"\bhypothesis\(", "假設與結果卡"), (r"st\.columns\(", "分欄排版"),
    (r"\bradar\(", "雷達圖"), (r"\bhbar\(", "橫向長條圖"), (r"\bdumbbell\(", "啞鈴圖（平常 vs 現在）"),
    (r"\bindex_dots\(", "冠軍指數點圖"), (r"\bnice_table\(", "表格"), (r"\bto_story\(", "連到冠軍故事的按鈕"),
    (r"\bstory_block\(", "分析短文（stories.py）"), (r"\bnews_panel\(", "新聞與傷病"),
])
# 這些是全站共用的畫面小工具：放在「畫面元件」欄，不放「計算」欄
UI_HELPERS = {"insight", "hypothesis", "nice_table", "to_story", "style", "seg", "fold", "kpi", "radar", "hbar",
              "dumbbell", "index_dots", "story_block", "news_panel", "how_read", "section", "chart"}
SKIP = {"section", "st", "pd", "np", "px", "go", "len", "int", "float", "str", "list", "dict", "set", "range", "max",
        "min", "sum", "abs", "round", "sorted", "zip", "enumerate", "isinstance", "any", "all", "print", "zh",
        "fmt", "pct", "team_label", "rounded", "_plain"}


def first_line(doc):
    if not doc:
        return ""
    s = doc.strip().splitlines()[0].strip()
    return re.split(r"(?<=[。；])", s)[0][:70]


def defs(path):
    """檔案裡每個頂層函式：名稱 → (行數, 說明, 讀哪些資料表)"""
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    out = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            seg = ast.get_source_segment(src, n) or ""
            tables = re.findall(r"""(?:_rf|fetch_all|fetch_all_filtered|read_stats|load_view|\.table)\(\s*["']([a-z_0-9]+)["']""", seg)
            out[n.name] = (n.lineno, first_line(ast.get_docstring(n)), list(dict.fromkeys(tables)))
    return out


def page_blocks(tree):
    """[(頁名, 開始行, 結束行)]：頂層的 if PAGE == "X": 區段（用 ast 找，字串裡的文字不會干擾）"""
    out = []
    for n in tree.body:
        if isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name) \
                and n.test.left.id == "PAGE" and len(n.test.comparators) == 1:
            c = n.test.comparators[0]
            name = c.value if isinstance(c, ast.Constant) else getattr(c, "id", "?")
            out.append((name, n.lineno, n.body[-1].end_lineno))
    return out


def resolve_names(lines):
    consts = {}
    for ln in lines:
        m = re.match(r'^(HOME|ODF_PAGE|SR_PAGE)\s*=\s*"([^"]+)"', ln)
        if m:
            consts[m.group(1)] = m.group(2)
    return consts


def sections_in(lines, a, b):
    """頁面裡的 section(...) 區塊：[(標題, 開始行)]。
    程式常常先算資料、再呼叫 section()，所以區塊的開始往前找到最近的分段註解（# ===== 或 # -----）"""
    out = []
    for i in range(a, b + 1):
        t = lines[i - 1]
        m = re.search(r'\bsection\(\s*f?"([^"]+)"', t)
        if m and "def section" not in t:
            title = re.sub(r"\{[^}]*\}", "…", m.group(1))
            start = i
            lo = max(a + 1, out[-1][1] + 1 if out else a + 1, i - 60)
            for j in range(i - 1, lo - 1, -1):
                if re.match(r"^\s*# ?(=|-){3,}", lines[j - 1]):
                    start = j
                    break
            out.append((title, start))
    return out


def calls(text):
    return re.findall(r"(?<![\w.])(?:(ss|sto|fc)\.)?([A-Za-z_]\w*)\(", text)


def describe(text, app_defs, mod_defs):
    data, ui, calc = [], [], []
    for pat, lab in UI.items():
        if re.search(pat, text) and lab not in ui:
            ui.append(lab)
    seen = set()
    for mod, fn in calls(text):
        key = (mod, fn)
        if key in seen or fn in SKIP:
            continue
        seen.add(key)
        if mod:
            d = mod_defs[mod].get(fn)
            if d:
                calc.append(f"`{mod}.{fn}`：{d[1]}" if d[1] else f"`{mod}.{fn}`")
            continue
        d = app_defs.get(fn)
        if not d:
            continue
        line, doc, tables = d
        if tables or fn.startswith(("load_", "cur_", "season_data", "read_", "fetch_")):
            data.append(f"`{fn}`" + (f"（{'、'.join(tables)}）" if tables else "") + (f"：{doc}" if doc else ""))
        elif fn in UI_HELPERS:
            continue
        elif doc:
            calc.append(f"`{fn}`（{line} 行）" + (f"：{doc}" if doc else ""))
    return data, ui, calc


def cell(items, n=6):
    items = [i.replace("|", "／") for i in items]
    return "<br>".join(items[:n]) + (f"<br>…等 {len(items) - n} 項" if len(items) > n else "") if items else "—"


def collect():
    """整理成資料（給 spec_site.py 做網頁用）：
    {"app_lines", "pages": [{"name", "spans", "sections": [{"title","a","b","data","ui","calc"}]}],
     "modules": [{"mod","path","lines","funcs": [(名稱, 行, 說明)]}]}"""
    app_path = os.path.join(ROOT, "app.py")
    lines = open(app_path, encoding="utf-8").read().splitlines()
    app_defs = defs(app_path)
    mod_defs = {k: defs(os.path.join(ROOT, v)) for k, v in MODULES.items() if os.path.exists(os.path.join(ROOT, v))}
    consts = resolve_names(lines)
    blocks = page_blocks(ast.parse("\n".join(lines)))
    # 同一頁可能有好幾段（首頁頁首、首頁內容）：合併
    grouped = OrderedDict()
    for name, a, b in blocks:
        name = consts.get(name, name)
        grouped.setdefault(name, []).append((a, b))
    pages = []
    for name, spans in grouped.items():
        secs = []
        for a, b in spans:
            ss_ = sections_in(lines, a, b)
            if not ss_:
                secs.append(("（整頁）", a, b))
            else:
                if ss_[0][1] > a + 3:
                    secs.append(("頁首與選單", a, ss_[0][1] - 1))
                for k, (t, i) in enumerate(ss_):
                    j = ss_[k + 1][1] - 1 if k + 1 < len(ss_) else b
                    if secs and secs[-1][0] == t:          # 同一個標題寫了兩次（例如資料不夠時的另一種寫法）→ 合併
                        secs[-1] = (t, secs[-1][1], j)
                    else:
                        secs.append((t, i, j))
        out = []
        for t, i, j in secs:
            data, ui, calc = describe("\n".join(lines[i - 1:j]), app_defs, mod_defs)
            out.append({"title": t, "a": i, "b": j, "data": data, "ui": ui, "calc": calc})
        pages.append({"name": name, "spans": spans, "sections": out})
    modules = []
    for mod, path in MODULES.items():
        if mod not in mod_defs:
            continue
        n_lines = len(open(os.path.join(ROOT, path), encoding="utf-8").read().splitlines())
        funcs = [(fn, line, doc) for fn, (line, doc, _) in sorted(mod_defs[mod].items(), key=lambda x: x[1][0])
                 if not fn.startswith("_") or doc]
        modules.append({"mod": mod, "path": path, "lines": n_lines, "funcs": funcs})
    return {"app_lines": len(lines), "pages": pages, "modules": modules}


def main():
    info = collect()
    pages = info["pages"]
    print(f"# 頁面怎麼做出來的\n")
    print(f"自動產生：讀 `app.py`（{info['app_lines']:,} 行）與 `season_stats.py`、`stories.py`、`factcheck.py`，"
          f"共 {len(pages)} 頁。每一頁列出它的每個區塊（網頁上看到的標題）在第幾行、讀哪些資料、"
          "畫面上有哪些元件、用了哪些計算；函式的說明取自程式裡的 docstring（函式第一行的說明文字）。\n")
    print("讀法：先找到網頁上的標題 → 看「程式位置」→ 在 VS Code 按 `Ctrl` + `G` 輸入行數就會跳到那裡。\n")
    for p in pages:
        rng = "、".join(f"{a}–{b}" for a, b in p["spans"])
        print(f"## {p['name']}\n")
        print(f"程式位置：`app.py` 第 {rng} 行。\n")
        print("| 區塊 | 程式位置 | 讀哪些資料 | 畫面元件 | 主要計算（函式：做什麼） |")
        print("|---|---|---|---|---|")
        for s in p["sections"]:
            print(f"| {s['title'].replace('|', '／')} | {s['a']}–{s['b']} | {cell(s['data'], 4)} | "
                  f"{'、'.join(s['ui']) or '—'} | {cell(s['calc'], 6)} |")
        print()
    for m in info["modules"]:
        print(f"## {m['path']}（{m['lines']} 行，app.py 裡寫成 `{m['mod']}.函式名`）\n")
        print("| 函式 | 行 | 做什麼 |\n|---|---|---|")
        for fn, line, doc in m["funcs"]:
            print(f"| `{fn}` | {line} | {doc or '—'} |")
        print()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
