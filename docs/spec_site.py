"""
規格書網頁產生器：把規格書做成一頁「左側目錄＋右側內容」的網頁（2026-11-30）

  python docs/spec_site.py                      產生 spec.html（放在專案資料夾）
  python docs/spec_site.py --out 某處/index.html --date 2026-11-30

網頁內容從哪裡來：
  1. docs/spec/*.md（手寫）：01 網站在講什麼、02 背後的機器、03 自己動手改、04 進度紀錄、05 名詞小辭典。
     每個「## 標題」變成左側目錄的一項；要改說明文字就改這幾個檔案；每日排程會在 04 的進度表最上面加一列。
  2. docs/spec_map.py（自動）：每一頁、每個區塊在 app.py 第幾行、讀哪些資料、畫面元件、主要計算。
  3. app.py 裡的 PAGES、CHAPTERS、SOURCES、RELATED（自動）：每一頁回答的問題、屬於哪一章、資料來源、相關頁面。
只用 Python 內建功能（不用另外安裝套件），也不用連資料庫。
"""

import argparse
import ast
import html
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import spec_map  # noqa: E402

esc = html.escape
TITLE = "NBA 數據分析｜系統規格說明書"
SITE = "https://nba-champions-zhen.streamlit.app"
REPO = "https://github.com/zhen-0825/nba-champions-analysis"


# ---------------------------------------------------------------- 讀 app.py 的設定
def app_config():
    """從 app.py 讀出 PAGES、CHAPTERS、NAV、SOURCES、RELATED（只讀文字，不執行網站）"""
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    consts, pages, chapters, nav, sources, related = {}, [], {}, [], {}, {}

    def lit(node):
        try:
            return ast.literal_eval(node)
        except Exception:
            return None

    def key_of(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return consts.get(node.id)
        return None

    for n in tree.body:
        if not isinstance(n, ast.Assign) or len(n.targets) != 1:
            continue
        t = n.targets[0]
        if isinstance(t, ast.Name):
            if isinstance(n.value, ast.Constant) and isinstance(n.value.value, str) and t.id.isupper():
                consts[t.id] = n.value.value
            elif t.id == "PAGES" and isinstance(n.value, ast.List) and not pages:
                for e in n.value.elts:
                    if isinstance(e, ast.Tuple) and len(e.elts) >= 4:
                        pages.append(tuple(lit(x) for x in e.elts[:4]))
            elif t.id == "CHAPTERS":
                chapters = lit(n.value) or {}
            elif t.id == "NAV" and isinstance(n.value, ast.List):
                nav = [(lit(e.elts[0]), key_of(e.elts[1])) for e in n.value.elts if isinstance(e, ast.Tuple)]
            elif t.id in ("SOURCES", "RELATED") and isinstance(n.value, ast.Dict):
                d = sources if t.id == "SOURCES" else related
                for k, v in zip(n.value.keys, n.value.values):
                    if key_of(k) and lit(v) is not None:
                        d[key_of(k)] = lit(v)
        elif isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id in ("SOURCES", "RELATED"):
            k, v = key_of(t.slice), lit(n.value)
            if k and v is not None:
                (sources if t.value.id == "SOURCES" else related)[k] = v
    return {"pages": pages, "chapters": chapters, "nav": nav, "sources": sources, "related": related,
            "home": consts.get("HOME", "首頁")}


# ---------------------------------------------------------------- 簡單的 Markdown → HTML
def inline(s):
    s = esc(s, quote=False)
    s = re.sub(r"`([^`]+)`", lambda m: "<code>" + m.group(1) + "</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s.replace("&lt;br&gt;", "<br>")


def md_to_html(md):
    out, lines, i = [], md.replace("\r\n", "\n").split("\n"), 0
    para = []

    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if s.startswith("```"):
            flush()
            lang = s[3:].strip() or "text"
            j = i + 1
            buf = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                buf.append(lines[j])
                j += 1
            out.append(f'<pre><code class="language-{esc(lang)}">' + esc("\n".join(buf)) + "</code></pre>")
            i = j + 1
            continue
        if not s:
            flush()
            i += 1
            continue
        m = re.match(r"^(#{3,5})\s+(.*)", s)
        if m:
            flush()
            lv = len(m.group(1))
            out.append(f"<h{lv}>{inline(m.group(2))}</h{lv}>")
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            flush()
            head = [c.strip() for c in s.strip("|").split("|")]
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                j += 1
            h = "".join(f"<th>{inline(c)}</th>" for c in head)
            b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f'<div class="tbl"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')
            i = j
            continue
        if re.match(r"^(-|\d+\.)\s+", s):
            flush()
            tag = "ol" if s[0].isdigit() else "ul"
            items = []
            j = i
            while j < len(lines) and re.match(r"^(-|\d+\.)\s+", lines[j].strip()):
                items.append(re.sub(r"^(-|\d+\.)\s+", "", lines[j].strip()))
                j += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            i = j
            continue
        if s.startswith(">"):
            flush()
            out.append('<div class="note">' + inline(s.lstrip("> ")) + "</div>")
            i += 1
            continue
        para.append(s)
        i += 1
    flush()
    return "\n".join(out)


def md_sections(path):
    """一個 .md 檔 → [(標題, 內文 HTML, 純文字)]，以「## 標題」切開"""
    text = open(path, encoding="utf-8").read()
    parts = re.split(r"^## +(.+)$", text, flags=re.M)
    out = []
    for k in range(1, len(parts), 2):
        out.append((parts[k].strip(), md_to_html(parts[k + 1]), parts[k + 1]))
    return out


# ---------------------------------------------------------------- 組網頁
CSS = r"""
:root{color-scheme:light;
--bg:#f6f5f9;--surface:#ffffff;--ink:#1c1a24;--muted:#5f5a6e;--line:#dcd8e6;
--accent:#6b3fd4;--accent-soft:#eee8fc;--warn:#9a5412;--warn-soft:#f7ebdd;--annot:#3f5a8a;--annot-soft:#e8edf5;--code-bg:#f0eef5;
--f-body:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,sans-serif;
--f-mono:"JetBrains Mono",ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
--bg:#121117;--surface:#1a1922;--ink:#e6e3ee;--muted:#a19cb0;--line:#2e2b3a;--accent:#b49cff;--accent-soft:#261f3d;
--warn:#e2a564;--warn-soft:#33261a;--annot:#a6b9e6;--annot-soft:#1f2636;--code-bg:#1f1d28;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#121117;--surface:#1a1922;--ink:#e6e3ee;--muted:#a19cb0;--line:#2e2b3a;--accent:#b49cff;
--accent-soft:#261f3d;--warn:#e2a564;--warn-soft:#33261a;--annot:#a6b9e6;--annot-soft:#1f2636;--code-bg:#1f1d28;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--f-body);font-size:16px;line-height:1.75;
padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
a{color:var(--accent)}
a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.shell{display:grid;grid-template-columns:290px minmax(0,1fr);gap:40px;max-width:1280px;margin:0 auto}
.rail{position:sticky;top:0;align-self:start;max-height:100vh;overflow:auto;padding-block:28px 40px}
.rail summary{list-style:none;cursor:pointer;font-weight:700;font-size:13px;letter-spacing:.08em;color:var(--muted);padding:6px 0}
.rail summary::-webkit-details-marker{display:none}
.rail .brand{font-weight:700;font-size:15px;line-height:1.4;margin:0 0 14px}
.rail input{width:100%;font:inherit;font-size:16px;padding:7px 10px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--ink);margin:4px 0 14px}
.rail h3{font-size:12px;letter-spacing:.1em;color:var(--muted);margin:18px 0 6px;font-weight:700}
.rail h4{font-size:12px;color:var(--muted);margin:10px 0 2px 8px;font-weight:500}
.rail ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:1px}
.rail li a{display:grid;grid-template-columns:52px 1fr;gap:8px;padding:5px 8px;border-radius:5px;text-decoration:none;color:var(--ink);font-size:13.5px;line-height:1.45}
.rail li a:hover{background:var(--accent-soft)}
.rail li a.on{background:var(--accent-soft);color:var(--accent)}
.rail .toc-no{font-family:var(--f-mono);font-size:12px;color:var(--muted);padding-top:1px}
.rail li a.on .toc-no{color:var(--accent)}
.rail .overview-link{display:block;padding:5px 8px;font-size:13.5px;text-decoration:none;color:var(--ink);border-radius:5px}
.rail .overview-link:hover{background:var(--accent-soft)}
main{min-width:0;padding-block:28px 80px}
.col{max-width:52rem}
h1{font-size:clamp(26px,4vw,34px);line-height:1.25;margin:0 0 10px;text-wrap:balance}
.lead{color:var(--muted);margin:0 0 24px;font-size:16.5px}
.stats{display:flex;flex-wrap:wrap;gap:8px 22px;margin:0 0 24px;padding:12px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);font-size:14px;color:var(--muted)}
.stats b{color:var(--ink);font-variant-numeric:tabular-nums;font-weight:700;font-size:17px}
section.ov h2{font-size:20px;margin:32px 0 10px}
section.ov ul,section.ov ol{padding-left:1.3em;margin:0}
section.ov li{margin:4px 0}
.tbl{overflow-x:auto;margin:12px 0 8px;border:1px solid var(--line);border-radius:8px;background:var(--surface)}
.tbl table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.55}
.tbl th,.tbl td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}
.tbl tr:last-child td{border-bottom:0}
.tbl th{font-size:12px;letter-spacing:.06em;color:var(--muted);font-weight:700;background:var(--bg);white-space:nowrap}
.tbl td.no{white-space:nowrap;font-weight:500}
.tbl td.ln{white-space:nowrap;font-family:var(--f-mono);font-size:12.5px;color:var(--muted)}
.tbl code{font-family:var(--f-mono);font-size:.84em;background:var(--code-bg);padding:1px 4px;border-radius:4px;overflow-wrap:anywhere}
.tbl.sec td:first-child{min-width:9em;font-weight:500}
.tbl.sec td:nth-child(3),.tbl.sec td:nth-child(5){min-width:14em}
.group-title{font-size:13px;letter-spacing:.12em;color:var(--muted);margin:64px 0 0;padding-top:14px;border-top:2px solid var(--ink);font-weight:700}
article.item{margin-top:52px;scroll-margin-top:16px}
.item-head{border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:8px}
.eyebrow{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:0 0 4px}
.eyebrow .no{font-family:var(--f-mono);font-size:13px;font-weight:600;color:var(--accent)}
.badge{font-size:12px;padding:1px 9px;border-radius:999px;line-height:1.7;background:var(--accent-soft);color:var(--accent)}
.badge.auto{background:var(--annot-soft);color:var(--annot)}
.item-head h2{font-size:24px;line-height:1.35;margin:0 0 6px;text-wrap:balance}
.meta{margin:0;font-size:13px;color:var(--muted);display:flex;flex-wrap:wrap;gap:4px 18px}
.meta b{color:var(--ink);font-weight:500}
.q{margin:16px 0 6px;padding:12px 16px;border-left:3px solid var(--accent);background:var(--surface);border-radius:0 8px 8px 0}
.q .ql{font-size:12px;color:var(--muted);letter-spacing:.06em}
.q .qt{font-size:18px;font-weight:700;line-height:1.45}
.q .qd{color:var(--muted);font-size:14.5px;margin-top:2px}
.prose{max-width:52rem;overflow-wrap:anywhere}
.prose h3{font-size:17px;margin:26px 0 6px}
.prose h4{font-size:15.5px;margin:20px 0 4px}
.prose p{margin:10px 0}
.prose ul,.prose ol{padding-left:1.4em;margin:8px 0}
.prose li{margin:3px 0}
.prose code,.q code{font-family:var(--f-mono);font-size:.86em;background:var(--code-bg);padding:1px 5px;border-radius:4px}
.sub{font-size:15px;font-weight:700;margin:22px 0 4px}
.note{background:var(--annot-soft);padding:12px 14px;border-radius:8px;margin:14px 0;font-size:14.5px}
.rel{margin:8px 0 0;padding-left:1.2em;font-size:14.5px}
pre{position:relative;background:var(--code-bg);border:1px solid var(--line);border-radius:8px;padding:14px 16px;overflow-x:auto;font-family:var(--f-mono);font-size:13px;line-height:1.6;margin:14px 0}
pre code{background:none;padding:0;white-space:pre}
.copy{position:absolute;top:8px;right:8px;font:12px var(--f-body);padding:3px 10px;border-radius:5px;border:1px solid var(--line);background:var(--surface);color:var(--muted);cursor:pointer}
.copy:hover{color:var(--accent);border-color:var(--accent)}
.top{margin:20px 0 0;font-size:13px}
h3.num{font-size:17px;margin:24px 0 8px;padding-bottom:4px;border-bottom:1px dashed var(--line)}
.plain{margin:8px 0;max-width:52rem}
.part-lead{margin:10px 0 0}
ul.steps{list-style:none;margin:6px 0;padding:4px 0 4px 14px;border-left:3px solid var(--accent-soft)}ul.steps li{margin:3px 0}
ul.calc{margin:4px 0;padding-left:1.3em;font-size:14.5px}ul.calc li{margin:3px 0}
ul.calc code,.plain code{font-family:var(--f-mono);font-size:.84em;background:var(--code-bg);padding:1px 4px;border-radius:4px}
dl.src{display:grid;grid-template-columns:5em 1fr;gap:4px 12px;margin:8px 0;padding:12px 14px;background:var(--surface);border:1px solid var(--line);border-radius:8px;font-size:14.5px}
dl.src dt{color:var(--muted);font-weight:700}dl.src dd{margin:0}
details.more{margin:8px 0}details.more summary{cursor:pointer;color:var(--accent);font-size:14.5px;padding:6px 0}
.foot{margin-top:72px;padding-top:14px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
@media (max-width:900px){
.shell{grid-template-columns:minmax(0,1fr);gap:0}
.rail{position:static;max-height:none;padding-block:16px 0;border-bottom:1px solid var(--line)}
.rail summary{font-size:14px;color:var(--ink);padding:10px 0}}
@media (max-width:600px){
.tbl.sec{border:0;background:none}.tbl.sec thead{display:none}
.tbl.sec tr{display:block;margin:0 0 12px;padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface)}
.tbl.sec td{display:block;border:0;padding:3px 0;min-width:0!important}
.tbl.sec td::before{content:attr(data-l);display:block;font-size:12px;color:var(--muted);font-family:var(--f-body)}
.tbl.sec td:first-child::before{display:none}.tbl.sec td:first-child{font-size:15.5px;font-weight:700}}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
"""

JS = r"""
(function(){
  document.querySelectorAll('pre').forEach(function(pre){
    var b=document.createElement('button');b.type='button';b.className='copy';b.textContent='複製';
    b.addEventListener('click',function(){
      var t=pre.querySelector('code')?pre.querySelector('code').innerText:pre.innerText;
      function done(){b.textContent='已複製';setTimeout(function(){b.textContent='複製'},1500)}
      function fallback(){var r=document.createRange();r.selectNodeContents(pre);var s=getSelection();s.removeAllRanges();s.addRange(r);b.textContent='已選取'}
      try{navigator.clipboard.writeText(t).then(done,fallback)}catch(e){fallback()}
    });
    pre.appendChild(b);
  });
  var f=document.getElementById('filter');
  f.addEventListener('input',function(){
    var q=f.value.trim().toLowerCase();
    document.querySelectorAll('.rail li').forEach(function(li){
      var key=li.querySelector('a').getAttribute('href').slice(1);
      var art=document.getElementById(key);
      var hay=(li.textContent+' '+(q.length>1&&art?art.textContent:'')).toLowerCase();
      li.hidden=q&&hay.indexOf(q)<0;
    });
  });
  var box=document.getElementById('railbox');
  if(window.matchMedia('(max-width:900px)').matches) box.open=false;
  document.querySelectorAll('.rail a').forEach(function(a){a.addEventListener('click',function(){
    if(window.matchMedia('(max-width:900px)').matches) box.open=false;})});
  var links={};document.querySelectorAll('.rail li a').forEach(function(a){links[a.getAttribute('href').slice(1)]=a});
  if('IntersectionObserver' in window){
    var io=new IntersectionObserver(function(es){es.forEach(function(e){
      if(e.isIntersecting&&links[e.target.id]){Object.values(links).forEach(function(x){x.classList.remove('on')});links[e.target.id].classList.add('on')}
    })},{rootMargin:'-20% 0px -70% 0px'});
    document.querySelectorAll('article.item').forEach(function(a){io.observe(a)});
  }
})();
"""


def code_cell(items, n=6):
    """spec_map 的清單（Markdown 小字）→ HTML，最多 n 項"""
    if not items:
        return "—"
    shown = [inline(x) for x in items[:n]]
    more = f"<br><span style='color:var(--muted)'>…等 {len(items) - n} 項</span>" if len(items) > n else ""
    return "<br>".join(shown) + more


def hypotheses():
    """app.py 裡每一個 hypothesis("問題", "假設") 的行數與文字（f 字串裡算出來的部分用「…」代替）"""
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    out = []

    def text(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else "…" for v in node.values)
        return ""
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "hypothesis" and len(n.args) >= 2:
            out.append((n.lineno, text(n.args[0]), text(n.args[1])))
    return out


def tables_in(sections):
    """這一頁讀了哪些資料表（從 spec_map 的「讀哪些資料」欄位抓括號裡的表名）"""
    seen = []
    for s_ in sections:
        for d in s_["data"]:
            for t in re.findall(r"（([^）]+)）", d):
                for x in re.split(r"[、,，]\s*", t):
                    x = x.strip("` ")
                    if re.fullmatch(r"[a-z_0-9]+", x) and x not in seen:
                        seen.append(x)
    return seen


PARTS = [  # (編號, 標題, 一句話, 來源)
    ("1", "第一部　網站在講什麼故事", "先看懂整個網站要回答什麼、讀者怎麼走、每一頁為什麼長這樣。", "01"),
    ("2", "第二部　每一頁怎麼做出來的", "照讀者的旅程，一頁一節：這頁回答什麼、讀者看到什麼、資料怎麼算、程式在哪裡。", "pages"),
    ("3", "第三部　背後的機器", "資料從哪裡來、存在哪裡、每個程式檔做什麼、網站怎麼跑起來。", "02"),
    ("4", "第四部　自己動手改", "最常遇到的修改，一步一步照做。", "03"),
    ("5", "第五部　進度紀錄", "現在的狀態、每天做了什麼、等你決定的事。", "04"),
    ("A", "附錄 A　程式模組", "season_stats.py、stories.py、factcheck.py 每個函式做什麼（取自程式裡的說明文字）。", "modules"),
    ("B", "附錄 B　名詞小辭典", "規格書裡出現的專有名詞，各用一句白話解釋。", "05"),
]


def build(today):
    info = spec_map.collect()
    cfg = app_config()
    page_info = {p[1]: p for p in cfg["pages"]}
    chapter_of = {pg: ch for ch, pgs in cfg["chapters"].items() for pg in pgs}
    home = cfg["home"]
    hyps = hypotheses()

    found = {p["name"]: p for p in info["pages"]}
    order = [home, "每日戰報", "奪冠列車", "焦點人物"]
    order += [pg for pgs in cfg["chapters"].values() for pg in pgs]
    order += [p[1] for p in cfg["pages"] if p[0] == "資料與探索"]
    order = [x for x in dict.fromkeys(order) if x in found] + [n for n in found if n not in order]
    pid = {name: f"page-{k + 1:02d}" for k, name in enumerate(order)}

    def group_of(name):
        if name in (home, "每日戰報", "奪冠列車", "焦點人物"):
            return "本季故事"
        if name in chapter_of:
            return "冠軍故事・" + chapter_of[name]
        p = page_info.get(name)
        return p[0] if p else "其他"

    md = {}
    for fn in sorted(os.listdir(os.path.join(HERE, "spec"))):
        if fn.endswith(".md"):
            md[fn[:2]] = md_sections(os.path.join(HERE, "spec", fn))

    rail, body = [], []
    first_id = {}

    def part_head(no, title, lead):
        rail.append(f"<h3>{esc(title)}</h3><ul>")
        body.append(f'<h2 class="group-title">{esc(title)}</h2><p class="lead part-lead">{esc(lead)}</p>')

    def md_part(no, key, prefix):
        for k, (t, h, _) in enumerate(md.get(key, []), 1):
            aid = f"{prefix}-{k}"
            first_id.setdefault(no, aid)
            label = f"{no}.{k}"
            rail.append(f'<li><a href="#{aid}"><span class="toc-no">{label}</span><span class="toc-t">{esc(t)}</span></a></li>')
            body.append(f'<article class="item" id="{aid}"><header class="item-head"><p class="eyebrow">'
                        f'<span class="no">{label}</span></p><h2>{esc(t)}</h2></header>'
                        f'<div class="prose">{h}</div><p class="top"><a href="#overview">回到總覽</a></p></article>')

    for no, title, lead, src in PARTS:
        part_head(no, title, lead)
        if src == "pages":
            last_g = None
            for k, name in enumerate(order, 1):
                p = found[name]
                g = group_of(name)
                if g != last_g:
                    rail.append(f"</ul><h4>{esc(g)}</h4><ul>")
                    last_g = g
                aid = pid[name]
                first_id.setdefault(no, aid)
                rail.append(f'<li><a href="#{aid}"><span class="toc-no">{k:02d}</span><span class="toc-t">{esc(name)}</span></a></li>')
                body.append(page_article(k, name, p, g, page_info.get(name), cfg, hyps, pid, home))
        elif src == "modules":
            for m in info["modules"]:
                aid = f"mod-{m['mod']}"
                first_id.setdefault(no, aid)
                rail.append(f'<li><a href="#{aid}"><span class="toc-no">{m["mod"]}.</span><span class="toc-t">{esc(m["path"])}</span></a></li>')
                rows = "".join(f'<tr><td><code>{esc(fn)}</code></td><td class="ln">{line}</td><td>{esc(doc) or "—"}</td></tr>'
                               for fn, line, doc in m["funcs"])
                body.append(f'<article class="item" id="{aid}"><header class="item-head"><p class="eyebrow"><span class="no">{m["mod"]}.</span>'
                            f'<span class="badge auto">自動產生</span></p><h2>{esc(m["path"])}</h2><p class="meta">'
                            f'<span><b>{m["lines"]}</b> 行</span><span><b>{len(m["funcs"])}</b> 個函式</span>'
                            f'<span>app.py 裡寫成 <b>{m["mod"]}.函式名</b></span></p></header>'
                            f'<div class="tbl"><table><thead><tr><th>函式</th><th>行</th><th>做什麼</th></tr></thead>'
                            f'<tbody>{rows}</tbody></table></div><p class="top"><a href="#overview">回到總覽</a></p></article>')
        else:
            md_part(no, src, {"01": "story", "02": "engine", "03": "howto", "04": "log", "05": "terms"}[src])
        rail.append("</ul>")

    # ---- 總覽
    n_sec = sum(len(p["sections"]) for p in info["pages"])
    n_fn = sum(len(m["funcs"]) for m in info["modules"])
    parts_rows = "".join(f'<tr><td class="no"><a href="#{first_id.get(no, "overview")}">{esc(t)}</a></td><td>{esc(l)}</td></tr>'
                         for no, t, l, _ in PARTS)
    want = [("想知道網站要回答什麼", "story-1"), ("網頁上某一塊是哪幾行程式做的", pid[order[0]]),
            ("某個數字怎麼算出來", pid[order[0]]), ("圖的字被切掉、縮排錯誤要怎麼修", "howto-1"),
            ("最近改了什麼、還有什麼沒上傳", "log-1"), ("看不懂某個名詞", "terms-1")]
    want_rows = "".join(f'<tr><td>{esc(a)}</td><td><a href="#{b}">{esc(b_t)}</a></td></tr>' for (a, b), b_t in zip(
        want, ["第一部", "第二部：找到那一頁的「4. 程式在哪裡」", "第二部：那一頁的「3. 資料從哪裡來、怎麼算」",
               "第四部", "第五部", "附錄 B"]))
    overview = f"""<section class="ov" id="overview">
<h1>{esc(TITLE)}</h1>
<p class="lead">這份規格書說明 <a href="{SITE}">NBA 冠軍數據分析網站</a> 在講什麼故事、每一頁怎麼用程式做出來、資料從哪裡來，以及想改的時候怎麼改。
寫法跟「動作即時回饋系統知識庫」一樣：每一節先講一句話重點，再用白話解釋，最後才是程式細節。</p>
<div class="stats"><span>網站頁面 <b>{len(order)}</b></span><span>區塊 <b>{n_sec}</b></span>
<span>app.py <b>{info['app_lines']:,}</b> 行</span><span>模組函式 <b>{n_fn}</b></span><span>更新 <b>{esc(today)}</b></span></div>
<h2>這份規格書的順序</h2>
<p>跟讀者逛網站的順序一樣：先知道網站要講什麼（第一部），再一頁一頁看怎麼做（第二部），然後看背後的資料怎麼流（第三部）。第四部是動手改的步驟，第五部是進度。</p>
<div class="tbl"><table><tbody>{parts_rows}</tbody></table></div>
<h2>你想做什麼，就看哪裡</h2>
<div class="tbl"><table><thead><tr><th>我想…</th><th>看這裡</th></tr></thead><tbody>{want_rows}</tbody></table></div>
<h2>怎麼保持最新</h2>
<p>第二部和附錄 A 是程式自動讀 <code>app.py</code> 產生的，程式改了，每日排程就會跟著更新；第一、三、四、五部和附錄 B 寫在 <code>docs/spec/</code> 的 .md 檔。自己更新的話，在專案資料夾執行：</p>
<pre><code class="language-text">python docs/spec_site.py</code></pre>
</section>"""

    nav_html = (f'<nav class="rail" aria-label="目錄"><p class="brand">{esc(TITLE)}</p><details id="railbox" open>'
                f'<summary>目錄（點開／收起）</summary><input id="filter" type="search" placeholder="篩選：例如 背靠背、radar、recap" '
                f'aria-label="篩選目錄"><a class="overview-link" href="#overview">總覽：怎麼讀這份規格書</a>' + "".join(rail) + "</details></nav>")
    foot = (f'<p class="foot">自動產生於 {esc(today)}・程式：<a href="{REPO}">{REPO.split("github.com/")[1]}</a>'
            f'・產生器：<code>docs/spec_site.py</code></p>')
    return f"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(TITLE)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700&family=JetBrains+Mono:wght@400;600&display=swap">
<style>{CSS}</style></head>
<body><div class="shell">{nav_html}<main><div class="col">{overview}{"".join(body)}{foot}</div></main></div>
<script>{JS}</script></body></html>
"""


def page_article(k, name, p, group, pi, cfg, hyps, pid, home):
    """第二部的一節：照知識庫的寫法，1. 一句話重點 → 2. 讀者看到什麼 → 3. 資料怎麼算 → 4. 程式在哪裡 → 5. 相關頁面"""
    rng = "、".join(f"{a}–{b}" for a, b in p["spans"])
    n_lines = sum(b - a + 1 for a, b in p["spans"])
    if pi:
        q, d = pi[2], pi[3]
    elif name == home:
        q, d = "這一季有什麼故事？", "每天用數據挑 3 則本季故事，下面是 5 個入口小卡與冠軍故事的重點發現。"
    else:
        q, d = "", ""
    hy = next((h for h in hyps if any(a <= h[0] <= b for a, b in p["spans"])), None)
    h = [f'<article class="item" id="{pid[name]}"><header class="item-head"><p class="eyebrow"><span class="no">頁 {k:02d}</span>'
         f'<span class="badge">{esc(group)}</span></p><h2>{esc(name)}</h2>'
         f'<p class="meta"><span>app.py 第 <b>{rng}</b> 行</span><span><b>{len(p["sections"])}</b> 個區塊</span></p></header>']
    # 1. 一句話重點
    h.append('<h3 class="num">1. 一句話重點</h3>')
    if q:
        h.append(f'<div class="q"><div class="ql">這頁回答</div><div class="qt">{esc(q)}</div>'
                 + (f'<div class="qd"><b>我們的假設：</b>{esc(hy[2])}</div>' if hy and hy[2] else "") + "</div>")
    if d:
        h.append(f'<p class="plain"><b>白話：</b>{esc(d)}</p>')
    # 2. 讀者會看到什麼
    steps = [s_["title"] for s_ in p["sections"] if s_["title"] not in ("頁首與選單", "（整頁）")]
    h.append('<h3 class="num">2. 讀者會看到什麼</h3>')
    if steps:
        h.append('<p class="plain">由上往下，依序是：</p><ul class="steps">' + "".join(f"<li>{esc(t)}</li>" for t in steps) + "</ul>")
    else:
        h.append('<p class="plain">這一頁沒有分區塊，整頁一次呈現。</p>')
    # 3. 資料從哪裡來、怎麼算
    h.append('<h3 class="num">3. 資料從哪裡來、怎麼算</h3>')
    src = cfg["sources"].get(name)
    if src and isinstance(src, (list, tuple)):
        labels = ["資料表", "範圍", "怎麼算"]
        h.append('<dl class="src">' + "".join(f"<dt>{labels[i]}</dt><dd>{esc(str(v))}</dd>" for i, v in enumerate(src[:3])) + "</dl>")
    tbs = tables_in(p["sections"])
    if tbs:
        h.append('<p class="plain"><b>程式實際讀的資料表：</b>' + "、".join(f"<code>{esc(t)}</code>" for t in tbs) + "</p>")
    calcs = []
    for s_ in p["sections"]:
        for c in s_["calc"]:
            if c not in calcs:
                calcs.append(c)
    if calcs:
        h.append('<p class="plain"><b>主要計算：</b></p><ul class="calc">' + "".join(f"<li>{inline(c)}</li>" for c in calcs[:8]) + "</ul>")
    if not (src or tbs or calcs):
        h.append('<p class="plain">這一頁直接畫出讀進來的資料，沒有額外計算。</p>')
    # 4. 程式在哪裡
    rows = "".join(
        f'<tr><td data-l="區塊">{esc(s_["title"])}</td><td class="ln" data-l="行數">{s_["a"]}–{s_["b"]}</td>'
        f'<td data-l="讀哪些資料">{code_cell(s_["data"], 4)}</td>'
        f'<td data-l="畫面元件">{esc("、".join(s_["ui"])) or "—"}</td><td data-l="主要計算">{code_cell(s_["calc"], 6)}</td></tr>'
        for s_ in p["sections"])
    h.append('<h3 class="num">4. 程式在哪裡</h3>'
             f'<p class="plain">整頁在 <code>app.py</code> 第 {rng} 行，共 {n_lines:,} 行。在 VS Code 按 <code>Ctrl</code>＋<code>G</code> 輸入行數就會跳過去。</p>'
             f'<details class="more"><summary>展開每個區塊的程式位置（{len(p["sections"])} 個）</summary>'
             '<div class="tbl sec"><table><thead><tr><th>區塊</th><th>行數</th><th>讀哪些資料</th><th>畫面元件</th>'
             f'<th>主要計算（函式：做什麼）</th></tr></thead><tbody>{rows}</tbody></table></div></details>')
    # 5. 相關頁面
    rel = cfg["related"].get(name)
    if rel:
        li = "".join(f'<li><a href="#{pid[r[0]]}">{esc(r[0])}</a>：{esc(r[1])}</li>' if r[0] in pid
                     else f"<li>{esc(r[0])}：{esc(r[1])}</li>" for r in rel if isinstance(r, (list, tuple)) and len(r) >= 2)
        h.append(f'<h3 class="num">5. 相關頁面</h3><ul class="rel">{li}</ul>')
    h.append('<p class="top"><a href="#overview">回到總覽</a></p></article>')
    return "".join(h)


def check(page):
    ids = re.findall(r'id="([^"]+)"', page)
    dup = {i for i in ids if ids.count(i) > 1}
    broken = {h for h in re.findall(r'href="#([^"]+)"', page) if h not in ids}
    return dup, broken


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "spec.html"))
    ap.add_argument("--date", default=date.today().isoformat())
    a = ap.parse_args()
    page = build(a.date)
    dup, broken = check(page)
    if dup or broken:
        print(f"檢查失敗：重複的 id {sorted(dup)}；斷掉的頁內連結 {sorted(broken)}", file=sys.stderr)
        sys.exit(4)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"已產生 {a.out}（{len(page):,} 字元）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
