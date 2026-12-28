"""河图科研工作台本地服务：python3 -m hetu.server → http://127.0.0.1:8765
仅标准库。脚本优先，模型可选。定位日常工作与文献管理。"""
import csv, datetime, html, io, json, os, re, sqlite3, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import core, model, wiki, guanlan, update, related
from . import status as task_status
from .collectors import collect_direction, collect_top_journals, crossref_search, fill_abstracts_openalex, openalex_search
from .tools import knowledge_graph, bibtex, gbt7714
from . import nsfc as nsfc_mod

def app_version():
    try:
        return open(os.path.join(core.ROOT, "VERSION"), encoding="utf-8").read().strip() or "未知"
    except OSError:
        return "未知"

def update_block():
    remote = update.remote_version()
    latest = f"v{html.escape(remote)}" if remote else "未知"
    return (f"<h3 id='update'>🔄 检查更新</h3>"
            f"<p>当前版本 <b>v{html.escape(app_version())}</b>　GitHub 最新版本 <b>{latest}</b>　"
            "<a href='https://github.com/ethology-github/hetuworkbench' target='_blank' rel='noopener'>更新说明</a></p>"
            "<form method='post' action='/upgrade'>"
            "<button class='keep'>⬆ 一键更新到最新版</button></form>")

CSS = """body{font-family:'PingFang SC','Microsoft YaHei',sans-serif;background:#f7f2e7;color:#2b2118;margin:0;line-height:1.7}
.layout{display:flex;min-height:100vh}
aside{position:sticky;top:0;height:100vh;overflow-y:auto;align-self:flex-start;width:210px;flex:0 0 210px;background:linear-gradient(180deg,#2c3e50,#6b4c9a);color:#fff;padding:20px 14px;box-sizing:border-box;display:flex;flex-direction:column}
aside .brandblock{margin:2px 0 16px;padding-bottom:12px;border-bottom:1px solid rgba(255,255,255,.18)}
aside .brand{font-size:26px;font-weight:700;letter-spacing:6px;line-height:1.25}
aside .brand-sub{font-size:12px;letter-spacing:3px;color:rgba(255,255,255,.88);margin-top:3px;line-height:1.4}
aside .brand-en{font-size:10px;letter-spacing:1.2px;color:rgba(255,255,255,.62);margin-top:2px;line-height:1.4}
aside a{display:block;color:#e9e2f5;text-decoration:none;padding:9px 12px;border-radius:8px;margin:3px 0}
aside a.on{background:rgba(255,255,255,.2);color:#fff;font-weight:700}
aside a.update-badge{background:#b03a2e;color:#fff;font-weight:700;text-align:center}
aside a.version-line{font-size:12px;line-height:1.6;color:rgba(255,255,255,.75);padding:6px 12px}
aside .verse{writing-mode:vertical-rl;margin-top:auto;align-self:center;color:rgba(255,255,255,.88);font-size:13px;letter-spacing:6px;padding-top:24px}
main{flex:1;max-width:980px;margin:0 auto;padding:24px 22px;box-sizing:border-box;width:100%}
h2,h3,.brand{font-family:'Songti SC','STSong','SimSun',serif}h2{color:#3d2c4e}h2 .seal{display:inline-block;background:#b03a2e;color:#fff;border-radius:4px;
padding:0 7px;margin-right:10px;font-size:16px;vertical-align:2px}
.card{background:#fffdf7;border:1px solid #e3d9c6;border-radius:8px;padding:16px 20px;margin:14px 0}
.tag{background:#efe6d8;color:#6b4c2a;border-radius:999px;padding:0 9px;font-size:12px;margin-right:6px}
.tag.top{background:#7a5a00;color:#fff;font-weight:700}
.mut{color:#6f6250;font-size:14px}button{background:#4a3a6b;color:#fff;border:0;border-radius:8px;padding:9px 20px;font-size:15px;cursor:pointer}
button:hover{background:linear-gradient(135deg,#b03a2e,#8e2f25)}
button.secondary{background:#efe6d8;color:#4a3a6b}
button.onfav{background:#c9a227;color:#fff}
input,textarea,select{width:100%;padding:9px;border:1px solid #d8cbb2;border-radius:8px;font-size:15px;margin:6px 0;box-sizing:border-box;background:#fffdf7}
pre{white-space:pre-wrap;background:#fbf7ec;border:1px solid #e3d9c6;border-radius:8px;padding:12px;font-size:13px}
.tabs a{margin-right:14px;color:#4a3a6b}.tabs a.on{font-weight:700;color:#b03a2e}
.toprow{display:flex;gap:10px;overflow-x:auto;padding:6px 0}
.topcard{flex:0 0 190px;background:#fffdf7;border:1px solid #d9c9a3;border-top:3px solid #7a5a00;border-radius:8px;padding:12px;text-decoration:none;color:#2b2118}
.topcard.grey{border-top-color:#cbb}.topcard.grey b{color:#5a4a38}.topcard.grey .mut{color:#5a4a38}
sup.cite{color:#b03a2e;font-weight:700}
main{animation:fadein .45s ease}
@keyframes fadein{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.card{box-shadow:0 1px 3px rgba(80,60,30,.08),0 8px 24px -12px rgba(80,60,30,.18);transition:transform .18s ease,box-shadow .18s ease}
.card:hover{transform:translateY(-2px);box-shadow:0 2px 6px rgba(80,60,30,.1),0 16px 32px -12px rgba(80,60,30,.28)}
.card.flash{animation:flashbg 1.6s ease-out}
@keyframes flashbg{0%{box-shadow:0 0 0 3px #c9a227;background:#fdf3d7}100%{box-shadow:0 1px 3px rgba(80,60,30,.08),0 8px 24px -12px rgba(80,60,30,.18)}}
aside{background:linear-gradient(180deg,#22344a 0%,#2c3e50 45%,#6b4c9a 100%)}
aside a{transition:background .15s ease,transform .15s ease}
aside a:hover{background:rgba(255,255,255,.12);transform:translateX(3px)}
h2{font-size:24px;letter-spacing:1px;border-bottom:2px solid #d9c9a3;padding-bottom:8px}
h3{color:#4a3a6b;letter-spacing:1px}
button{transition:transform .12s ease,box-shadow .12s ease;box-shadow:0 4px 14px -6px rgba(74,58,107,.6)}
button:hover{transform:translateY(-1px)}
button:active{transform:translateY(0)}
.topcard{transition:transform .18s ease,box-shadow .18s ease;box-shadow:0 6px 18px -10px rgba(120,90,20,.45)}
.topcard:hover{transform:translateY(-3px) scale(1.02)}
.tag{letter-spacing:.5px}
::selection{background:#e8dcc0}
#menuBtn{display:none}
.btnlink{display:inline-block;background:#efe6d8;color:#4a3a6b;border-radius:8px;padding:9px 20px;text-decoration:none;font-size:15px}
mark{background:#ffe9a8;color:inherit;border-radius:3px;padding:0 2px}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}.card:hover,.topcard:hover,button:hover,aside a:hover{transform:none}}
@media(max-width:720px){.layout{display:block}aside{position:static;height:auto;width:100%}aside nav{display:none}aside.open nav{display:block}
aside .verse{display:none}
#menuBtn{display:block;background:rgba(255,255,255,.2);margin-bottom:10px}}"""

# F6-2 增量交互：收藏/感兴趣/不感兴趣/问答改 fetch 异步，原位更新 DOM；
# 无 JS 或请求失败时回退原有整页表单路径（上方两个 script 保留不动）。
FETCH_JS = """(function(){if(!window.fetch)return;
var J={'/fav':1,'/feedback':1,'/dismiss':1};
function keepEntry(f){try{var cd=f.closest('.card');
sessionStorage.setItem('hetu.keep',JSON.stringify({url:location.pathname+location.search,
card:cd?cd.id:'',y:Math.round(window.scrollY),gone:f.getAttribute('action')==='/dismiss'}));}catch(x){}}
document.addEventListener('submit',function(e){var f=e.target;
if(!f||f.tagName!=='FORM')return;
var act=f.getAttribute('action');if(!J[act]&&act!=='/qa'&&act!=='/translate')return;
try{sessionStorage.removeItem('hetu.keep')}catch(x){}
e.preventDefault();e.stopPropagation();
var btn=e.submitter||f.querySelector('button');
if(J[act]){
if(!btn||btn.disabled)return;var old=btn.textContent;btn.disabled=true;
fetch(act,{method:'POST',body:new URLSearchParams(new FormData(f)),headers:{'X-Hetu-Fetch':'1'}})
.then(function(r){if(!r.ok)throw 0;return r.json()})
.then(function(d){
if(act==='/dismiss'){var cd=f.closest('.card');if(cd){cd.style.transition='opacity .45s';cd.style.opacity='0';
setTimeout(function(){cd.remove()},460)}return}
if(act==='/fav'){btn.textContent=d.fav?'★ 已收藏':'☆ 收藏';btn.classList.toggle('onfav',!!d.fav)}
if(act==='/feedback'){btn.textContent=d.feedback===1?'👍 已感兴趣':'👍 感兴趣'}
btn.disabled=false})
.catch(function(){btn.textContent=old;btn.disabled=false;keepEntry(f);f.submit()})
}else if(act==='/qa'){
var box=document.getElementById('qa-results');if(!box)return;
if(btn&&btn.disabled)return;
if(btn){btn.disabled=true;btn.textContent='正在检索……'}
box.innerHTML='<p class="mut">正在检索本地知识库与文献……</p>';
fetch('/qa',{method:'POST',body:new URLSearchParams(new FormData(f)),headers:{'X-Hetu-Fetch':'1'}})
.then(function(r){if(!r.ok)throw 0;return r.json()})
.then(function(d){box.innerHTML=d.html||'';if(btn){btn.disabled=false;btn.textContent='提问'}})
.catch(function(){if(btn){btn.disabled=false;btn.textContent='提问'}keepEntry(f);f.submit()})
}else if(act==='/translate'){  // F6-3 单篇翻译：译文片段插入摘要下方，按钮移除
if(!btn||btn.disabled)return;var ob=btn.textContent;btn.disabled=true;btn.textContent='翻译中……';
fetch(act,{method:'POST',body:new URLSearchParams(new FormData(f)),headers:{'X-Hetu-Fetch':'1'}})
.then(function(r){if(!r.ok)throw 0;return r.json()})
.then(function(d){
if(d.ok){var mut=btn.closest('.mut');if(mut)mut.insertAdjacentHTML('afterend',d.html);
var fm=btn.closest('form');if(fm)fm.remove();}
else{btn.textContent=d.note||'翻译失败';setTimeout(function(){btn.textContent=ob;btn.disabled=false;},3000);}})
.catch(function(){btn.textContent=ob;btn.disabled=false;f.submit()})
}},true);
document.addEventListener('click',function(e){  // F6-1 「显示更多」：fetch 增量追加不整页刷新
var b=e.target&&e.target.closest?e.target.closest('#moreBtn'):null;
if(!b||b.disabled)return;
e.preventDefault();b.disabled=true;var old=b.textContent;b.textContent='正在加载……';
fetch(b.getAttribute('href')||'/?offset=30',{headers:{'X-Hetu-Fetch':'1'}})
.then(function(r){if(!r.ok)throw 0;return r.json()})
.then(function(d){
var wrap=document.getElementById('more-wrap');if(wrap)wrap.remove();
var box=document.getElementById('papers');
if(box)box.insertAdjacentHTML('beforeend',d.html||'');})
.catch(function(){b.disabled=false;b.textContent=old;});
},true)})();"""

NAV = [("/", "📡 文献雷达"), ("/search", "🔍 文献检索"), ("/qa", "📚 知识库问答"), ("/wiki", "🧠 文献wiki"),
       ("/nsfc", "🏛 国自然"), ("/audio", "🌊 观澜知新"), ("/settings", "⚙️ 设置")]

VERSES = {
 "/": [("日知其所亡，月无忘其所能", "《论语·子张》"), ("上善若水，水善利万物而不争", "《道德经·八章》"),
       ("且夫水之积也不厚，则其负大舟也无力", "《庄子·逍遥游》")],
 "/search": [("众里寻他千百度", "辛弃疾《青玉案·元夕》"), ("蓦然回首，那人却在灯火阑珊处", "辛弃疾《青玉案·元夕》")],
 "/qa": [("知之为知之，不知为不知，是知也", "《论语·为政》"), ("学而不思则罔，思而不学则殆", "《论语·为政》"),
         ("博学而笃志，切问而近思", "《论语·子张》")],
 "/wiki": [("图难于其易，为大于其细", "《道德经·六十三章》"), ("合抱之木，生于毫末；九层之台，起于累土", "《道德经·六十四章》"),
            ("其作始也简，其将毕也必巨", "《庄子·人间世》")],
 "/nsfc": [("君子务本，本立而道生", "《论语·学而》"), ("工欲善其事，必先利其器", "《论语·卫灵公》"),
           ("譬如为山，未成一篑", "《论语·子罕》")],
 "/audio": [("大音希声，大象无形", "《道德经·四十一章》"), ("兴于诗，立于礼，成于乐", "《论语·泰伯》")],
 "/settings": [("工欲善其事，必先利其器", "《论语·卫灵公》"), ("名者，实之宾也", "《庄子·逍遥游》")],
}
# 24节气静态表：(月,日,节气,物候) 近似日期，本地计算不联网
SOLAR = [(1,5,"小寒","雁北乡"),(1,20,"大寒","水泽腹坚"),(2,4,"立春","东风解冻"),(2,19,"雨水","獭祭鱼"),
 (3,5,"惊蛰","桃始华"),(3,20,"春分","玄鸟至"),(4,4,"清明","桐始华"),(4,20,"谷雨","萍始生"),
 (5,5,"立夏","蝼蝈鸣"),(5,21,"小满","苦菜秀"),(6,5,"芒种","螳螂生"),(6,21,"夏至","鹿角解"),
 (7,7,"小暑","温风至"),(7,22,"大暑","腐草为萤"),(8,7,"立秋","凉风至"),(8,23,"处暑","鹰乃祭鸟"),
 (9,7,"白露","鸿雁来"),(9,23,"秋分","雷始收声"),(10,8,"寒露","鸿雁来宾"),(10,23,"霜降","豺乃祭兽"),
 (11,7,"立冬","水始冰"),(11,22,"小雪","虹藏不见"),(12,7,"大雪","鹖鴠不鸣"),(12,21,"冬至","蚯蚓结")]
def solar_note(today=None):
    today = today or datetime.date.today()
    cur = SOLAR[-1]
    for m, d, name, phen in SOLAR:
        if (today.month, today.day) >= (m, d):
            cur = (m, d, name, phen)
    return f"{cur[2]} · {cur[3]}"

def page(title, body, cur="/"):
    nav = "".join(f"<a href='{u}' class='{'on' if u == cur else ''}'>{n}</a>" for u, n in NAV)
    _new = update.available_version()
    if _new:
        nav += f"<a href='/settings#update' class='update-badge'>⬆ 有新版 v{html.escape(_new)}</a>"
    vs = VERSES.get(cur, VERSES["/"])
    verse, src = vs[datetime.date.today().toordinal() % len(vs)]
    return (f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)} · 河图科研工作台</title><style>{CSS}</style></head><body>"
            f"<div class='layout'><aside id='side'><div class='brandblock'><div class='brand'>科研工作台</div>"
            f"<div class='brand-sub'>河图洛书 · Hetu Research Workbench</div>"
            f"</div>"
            f"<button id='menuBtn' onclick=\"document.getElementById('side').classList.toggle('open')\">☰ 菜单</button>"
            f"<nav>{nav}</nav>"
            f"<div class='verse'>{html.escape(verse)}<span style='font-size:11px;letter-spacing:2px'>·{html.escape(src)}</span></div></aside><main>{body}</main></div>"
            "<script>document.querySelectorAll('form').forEach(function(f){"
            "f.addEventListener('submit',function(e){if(e.defaultPrevented)return;"
            "var b=e.submitter||f.querySelector('button');"
            "if(b&&!b.classList.contains('keep')){b.disabled=true;b.textContent='惊鸿一瞥，正在检索……';}});});</script>"
            "<script>(function(){var A={'/fav':1,'/feedback':1,'/dismiss':1};"
            "document.addEventListener('submit',function(e){var f=e.target;"
            "if(!f||!A[f.getAttribute('action')])return;"
            "var c=f.closest('.card');"
            "try{sessionStorage.setItem('hetu.keep',JSON.stringify({url:location.pathname+location.search,"
            "card:c?c.id:'',y:Math.round(window.scrollY),gone:f.getAttribute('action')==='/dismiss'}));}catch(x){}},true);"
            "try{var k=JSON.parse(sessionStorage.getItem('hetu.keep')||'null');"
            "if(k&&k.url===location.pathname+location.search){sessionStorage.removeItem('hetu.keep');"
            "var el=k.card?document.getElementById(k.card):null;"
            "if(el&&!k.gone){el.scrollIntoView({block:'center'});el.classList.add('flash');"
            "setTimeout(function(){el.classList.remove('flash');},1700);}"
            "else if(k.y){window.scrollTo(0,k.y);}}}catch(x){}})();</script>"
            "<script>" + FETCH_JS + "</script></body></html>")

def zh_block(zh):
    """中文摘要展示块（卡片内与单篇翻译接口共用）。"""
    return (f"<div style='font-size:15px;margin-top:6px'><span class='tag'>中文摘要</span>"
            f"{html.escape(zh)}</div>")

def related_block(c, p, data):
    """F6-8b wiki 收藏卡片「相关文献」折叠区：references/cited_by 两组，默认折叠。
    数据只读 paper_links 现成行，不现拉；空态给「尚未抓取」+ 触发抓取表单（POST /related-fetch）。"""
    pid = p.get("id")
    if not pid:
        return ""
    titles = {"references": "参考文献", "cited_by": "被引文献"}
    inner = ""
    for kind in related.KINDS:
        g = data.get(kind) or {"items": [], "fetched_at": ""}
        rows = g["items"]
        fetched = html.escape(g.get("fetched_at") or "")
        head = f"<b>{titles[kind]}</b>" + (f"<span class='mut'> via openalex · {fetched}</span>" if fetched else "")
        if not rows:
            body = ("<p class='mut'>尚未抓取。</p>"
                    "<form method='post' action='/related-fetch' style='display:inline'>"
                    f"<input type='hidden' name='id' value='{pid}'>"
                    f"<input type='hidden' name='kind' value='{kind}'>"
                    "<button class='secondary' style='padding:2px 10px;font-size:13px'>立即抓取</button></form>")
        else:
            lis = ""
            for r in rows:
                lis += _related_item(c, pid, r)
            body = f"<ol style='margin:6px 0 0;padding-left:20px'>{lis}</ol>"
        inner += (f"<details style='margin:6px 0'><summary style='cursor:pointer'>{head}</summary>"
                  f"<div style='padding:4px 0 4px 4px'>{body}</div></details>")
    return (f"<details style='margin-top:10px'><summary style='cursor:pointer;color:#4a3a6b'>"
            f"🔗 相关文献（OpenAlex 引用网络）</summary>{inner}</details>")

def _related_item(c, pid, r):
    doi = (r.get("other_doi") or "").strip()
    link = (f" <a href='https://doi.org/{html.escape(doi)}' target='_blank' rel='noopener'>DOI</a>"
            if doi else "")
    jr = html.escape((r.get("other_journal") or "").strip())
    yr = html.escape(str(r.get("other_year") or ""))
    meta = " · ".join(x for x in (jr, yr) if x)
    meta = f"<span class='mut'>{meta}</span>" if meta else ""
    # 防重复展示：已入库（DOI/标题幂等键命中）的条目不再给「加入雷达」按钮
    key = (doi.lower().replace("https://doi.org/", "")
           or ("title:" + re.sub(r"\W+", "", (r.get("other_title") or "").lower())[:80]
               if (r.get("other_title") or "").strip() else ""))
    in_lib = bool(c.execute("SELECT 1 FROM papers WHERE doi=?", (key,)).fetchone())
    btn = "" if in_lib else (
        "<form method='post' action='/related-add' style='display:inline'>"
        f"<input type='hidden' name='id' value='{pid}'>"
        f"<input type='hidden' name='link' value='{r.get('id')}'>"
        "<button class='secondary keep' style='padding:0 8px;font-size:12px;margin-left:6px'>＋加入雷达</button>"
        "</form>")
    return (f"<li>{html.escape(r.get('other_title') or '（无标题）')} {meta}{link}"
            f"{btn}</li>")

def _hl_mark(text, terms):
    """F6-4 命中高亮：对已 html.escape 的文本按检索词插 <mark>。
    顺序保证安全：先转义再标记；terms 须为已转义形态。
    单遍 alternation、长词优先，避免嵌套标记；大小写不敏感。"""
    if not terms or not text:
        return text
    ts = sorted({t for t in terms if t}, key=len, reverse=True)
    if not ts:
        return text
    try:
        pat = re.compile("|".join(re.escape(t) for t in ts), re.I)
    except re.error:
        return text
    return pat.sub(lambda m: f"<mark>{m.group(0)}</mark>", text)

_key_cache = {"mtime": None, "has": False}
def _has_model_key():
    """是否已配置模型 key（按文件 mtime 缓存，避免逐卡片读盘）。"""
    p = os.path.join(core.ROOT, "config", "local.json")
    try:
        mt = os.stat(p).st_mtime
        if _key_cache["mtime"] != mt:
            _key_cache["mtime"] = mt
            _key_cache["has"] = bool(core.load_local().get("model_key"))
    except OSError:
        return False
    return _key_cache["has"]

def paper_card(p, note="", full=False, hl=None):
    doi = p["doi"] if not str(p.get("doi", "")).startswith("title:") else ""
    link = f"<a href='https://doi.org/{html.escape(doi)}' target='_blank'>DOI 原文</a>" if doi else ""
    top_tag = "<span class='tag top'>TOP</span>" if core.is_top_journal(p.get('journal'), p.get('issn')) else ""
    summary = p.get('summary') or note
    arxiv = ""
    m = re.search(r"arxiv(?:\.org/(?:abs|pdf)/|[:./ ]|/abs/)?\s*([a-z\-]+(?:\.[A-Z]{2})?/\d{7}|\d{4}\.\d{4,5})",
                  (p.get('doi') or '') + " " + (p.get('url') or ''), re.I)
    if m:
        arxiv = f"<a class='btnlink' href='https://arxiv.org/abs/{m.group(1)}' target='_blank'>arXiv 原文</a>"
    pid = p.get('id')
    acts = ""
    if pid:
        fav = "★ 已收藏" if p.get('fav') else "☆ 收藏"
        acts = (f"<div style='margin-top:8px;display:flex;gap:8px;flex-wrap:wrap'>"
                f"<form method='post' action='/fav' style='display:inline'><input type='hidden' name='id' value='{pid}'><button class='secondary keep'>{fav}</button></form>"
                f"<form method='post' action='/feedback' style='display:inline'><input type='hidden' name='id' value='{pid}'><input type='hidden' name='v' value='1'><button class='secondary keep'>{'👍 已感兴趣' if p.get('feedback')==1 else '👍 感兴趣'}</button></form>"
                f"<form method='post' action='/dismiss' style='display:inline'><input type='hidden' name='id' value='{pid}'><button class='secondary keep' title='立即删除这篇文献'>👎 不感兴趣</button></form>"
                f"{arxiv}</div>")
    elif arxiv:
        acts = f"<div style='margin-top:8px'>{arxiv}</div>"
    cid = f" id='p{pid}'" if pid else ""
    ab = (p.get('abstract') or '').strip()
    ab_html = (html.escape(ab) if (full and ab)
               else ((html.escape(ab[:200]) + '…') if ab else '（无摘要）'))
    ab_html = _hl_mark(ab_html, hl)  # F6-4 命中高亮（先转义后标记）
    zh = (p.get('summary_zh') or '').strip()
    zh_html = zh_block(zh) if zh else ""
    # F6-3 单篇翻译入口：有摘要、未译、非中文原文且配置了模型 key 才显示
    ab_btn = ""
    if pid and ab and not zh and not model.is_chinese_text(ab) and _has_model_key():
        ab_btn = (f"<form method='post' action='/translate' style='display:inline'>"
                  f"<input type='hidden' name='id' value='{pid}'>"
                  f"<button class='secondary keep' style='padding:2px 10px;font-size:13px;margin-left:6px'>译这篇摘要</button></form>")
    jr = core.norm_journal(p.get('journal')) and html.unescape(p.get('journal') or '').replace(chr(10), ' ') or '未知期刊'
    return (f"<div class='card'{cid}>{top_tag}<span class='tag'>{_hl_mark(html.escape(jr), hl)}</span>"
            f"<span class='tag'>{html.escape(p.get('date') or '')}</span><b>{_hl_mark(html.escape(p['title']), hl)}</b>"
            f"<div class='mut'>{html.escape(p.get('authors') or '')}</div>"
            + (f"<div style='font-size:16px'>💡 {html.escape(summary)}</div>" if summary else "")
            + f"<div class='mut' data-ab='1'>{ab_html} {link} {ab_btn}</div>"
            + zh_html
            + f"{acts}</div>")

def project_card(p, with_outputs_form=True):
    actions = ""
    if with_outputs_form:
        report = (f"<a class='btnlink' href='{html.escape(p['report_url'])}' target='_blank' title='基金委大数据平台结题报告'>"
                  f"📄 结题报告</a> "
                  if p.get('report_url') else "")
        outputs_label = f"📚 成果论文 · {p['outputs']}" if p.get('outputs') is not None else "📚 成果论文"
        actions = (f"<div style='margin-top:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center'>{report}"
                   f"<form method='post' action='/nsfc-outputs' style='display:inline'>"
                   f"<input type='hidden' name='grant' value='{html.escape(str(p.get('grant_no') or ''))}'>"
                   f"<button>{outputs_label}</button></form>"
                   f"<form method='post' action='/nsfc-delete' style='display:inline' "
                   f"onsubmit=\"return confirm('删除该项目？')\">"
                   f"<input type='hidden' name='grant' value='{html.escape(str(p.get('grant_no') or ''))}'>"
                   f"<button class='secondary' style='color:#b91c1c'>删除</button></form></div>")
    return (f"<div class='card'><span class='tag'>{html.escape(str(p.get('grant_no') or ''))}</span>"
            f"<span class='tag'>{html.escape(str(p.get('type') or ''))}</span>"
            f"<b>{html.escape(p.get('title') or '')}</b>"
            f"<div class='mut'>{html.escape(p.get('pi') or '')} · {html.escape(p.get('org') or '')} · "
            f"{p.get('year') or ''}–{p.get('end_year') or ''} · {p.get('amount') or ''}万</div>"
            + actions + "</div>")

_LI = re.compile(r"^(-|\*|\d+[.、])\s*")
def render_answer(text, rows):
    """轻量 Markdown 渲染：标题/加粗/列表/引用上标，每行先转义防注入。"""
    out, in_list = [], False
    for raw in (text or "").splitlines():
        line = html.escape(raw.strip())
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        line = re.sub(r"\[([^\]]+)\]\((/wiki-page\?p=[^)]+)\)", r"<a href='\2'>\1</a>", line)
        def cite(m):
            n = int(m.group(1))
            title = html.escape(rows[n-1]["title"]) if 1 <= n <= len(rows) else ""
            return f"<sup class='cite' title='{title}'>[{n}]</sup>"
        line = re.sub(r"\[(\d+)\]", cite, line)
        if not line:
            continue
        if line.startswith("#"):
            if in_list: out.append("</ul>"); in_list = False
            out.append(f"<h4>{line.lstrip('# ')}</h4>")
        elif re.match(r"^(-|\*)\s", line) or re.match(r"^\d+[.、]\s", line):
            if not in_list: out.append("<ul>"); in_list = True
            out.append(f"<li>{_LI.sub('', line)}</li>")
        else:
            if in_list: out.append("</ul>"); in_list = False
            out.append(f"<p>{line}</p>")
    if in_list: out.append("</ul>")
    return "".join(out)

def ensure_summaries(c, rows, limit=30):
    """为缺中文要点的文献批量生成并落库缓存；无模型时静默降级。
    F6-5：进度/失败写 data/status.json，不再静默吞掉。"""
    missing = [r for r in rows if not r.get("summary")][:limit]
    if not missing:
        return
    if not _has_model_key():
        task_status.update("summaries", state="error", done=0, total=len(missing),
                           last_error="未配置模型 key，未生成中文要点")
        return
    task_status.update("summaries", state="running", done=0, total=len(missing), last_error="")
    try:
        notes = model.summarize(missing)
    except Exception as e:
        task_status.update("summaries", state="error", last_error=str(e))
        return
    for i, r in enumerate(missing):
        if notes.get(i):
            r["summary"] = notes[i]
            if r.get("doi"):
                c.execute("UPDATE papers SET summary=? WHERE doi=?", (notes[i], r["doi"]))
    c.commit()
    task_status.update("summaries", state="done" if notes else "error", done=len(notes),
                       last_error="" if notes else "模型调用失败或无返回")

_zh_lock = threading.Lock()

def pending_abstract_zh(c):
    """收藏里英文摘要、尚无中文译文的文献（中文原文保持原样，不译）。"""
    rows = [dict(r) for r in c.execute(
        "SELECT * FROM papers WHERE fav=1 AND COALESCE(abstract,'')<>'' AND COALESCE(summary_zh,'')=''")]
    return [r for r in rows if not model.is_chinese_text(r.get("abstract"))]

def _abstract_zh_worker():
    """后台线程：分批把收藏的英文摘要译成中文并落库缓存（短事务，WAL 下不锁页面）。
    F6-5：进度/失败写 data/status.json，异常不再静默吞掉。"""
    try:
        c = core.db()
        rows = pending_abstract_zh(c)
        total = len(rows)
        if not _has_model_key():
            task_status.update("abstract_zh", state="error", done=0, total=0,
                               last_error="未配置模型 key，未生成中文译文")
            return
        task_status.update("abstract_zh", state="running", done=0, total=total, last_error="")
        got = 0
        for i in range(0, total, 3):
            zh = model.translate_abstracts(rows[i:i + 3])
            for pid, text in zh.items():
                c.execute("UPDATE papers SET summary_zh=? WHERE id=?", (text, pid))
            c.commit()
            got += len(zh)
            task_status.update("abstract_zh", done=got)
        task_status.update("abstract_zh",
                           state="done" if (not total or got) else "error",
                           last_error="" if (not total or got) else f"{total - got} 篇未译出（模型未返回有效译文）")
    except Exception as e:
        try:
            task_status.update("abstract_zh", state="error", last_error=str(e))
        except Exception:
            pass
    finally:
        _zh_lock.release()

def ensure_abstract_zh_async(c):
    """wiki 页触发后台补全中文摘要；已有任务在跑则跳过。返回待译篇数。"""
    n = len(pending_abstract_zh(c))
    if n and _zh_lock.acquire(blocking=False):
        threading.Thread(target=_abstract_zh_worker, daemon=True).start()
    return n

_related_lock = threading.Lock()

def _related_worker(runner=None, db_factory=None):
    """后台线程：全量相关文献抓取（collect_related 自带 related 通道进度上报）。
    runner 形如 (c) -> stats，测试可注入替身；异常写 state=error，不锁页面。"""
    try:
        run = runner or (lambda c: related.collect_related(c))
        c = (db_factory or core.db)()
        try:
            run(c)
        finally:
            c.close()
    except Exception as e:
        try:
            task_status.update("related", state="error", last_error=str(e))
        except Exception:
            pass
    finally:
        _related_lock.release()

def start_related_fetch_async(runner=None, db_factory=None):
    """全量相关文献抓取后台化：已在跑则不重复启动。返回是否新启动。"""
    if _related_lock.acquire(blocking=False):
        threading.Thread(target=_related_worker, args=(runner, db_factory), daemon=True,
                         name="related-fetch").start()
        return True
    return False

def wiki_block(c):
    """文献wiki 页上部：wiki 状态/概念页入口/重新生成 + 中部收藏列表。"""
    wiki.maybe_generate(c)
    s = wiki.status(c)
    if s["generated_at"]:
        state = f"{html.escape(s['generated_at'])} 生成 · 概念页 {len(s['pages'])} 个"
        links = " · ".join(
            f"<a href='/wiki-page?p={urllib.parse.quote(p['slug'])}'>{html.escape(p['name'])}（{p['count']}）</a>"
            for p in s["pages"])
        links = f"<p>概念页：<a href='/wiki-page?p=index'>总览</a> · {links}</p>" if links else ""
    else:
        state = f"收藏 {s['fav_count']}/{wiki.THRESHOLD} 篇"
        links = ""
    favs = wiki.favorites(c)
    n_zh = ensure_abstract_zh_async(c)
    if n_zh:
        if core.load_local().get("model_key"):
            zh_note = (f"<p class='mut'>🀄 后台正在为 {n_zh} 篇英文摘要生成中文译文并缓存，"
                       "稍后刷新本页即可看到；英文原文保持不变，译文仅供对照。</p>")
        else:
            zh_note = ("<p class='mut'>🀄 英文摘要的中文译文需模型 key（设置页可免费申请 Agnes key）；"
                       "未配置时仅显示原文。</p>")
    else:
        zh_note = ""
    return ("<h2><span class='seal'>藏</span>文献wiki</h2>"
            f"<div class='card'><b>🧠 wiki 状态</b><div class='mut'>{state}</div>{links}"
            "<form method='post' action='/wiki-regen' style='display:inline'>"
            "<button class='secondary'>手动重新生成</button></form></div>"
            + zh_note +
            "<h3>⭐ 收藏文献</h3>"
            + ("".join(paper_card(r, full=True) + related_block(c, r, related.links_for(c, r["id"]))
                       for r in favs)
               or "<div class='card'>暂无收藏。在雷达或问答结果里点「☆ 收藏」加入。</div>"))

# ---- 顶刊自动采集：打开雷达即有最新一周，打开即有新文 ----
_top_lock = threading.Lock()
_top_state = {"collecting": False, "last_attempt": 0.0, "last_done": 0.0, "added": 0, "errors": []}

def _top_stale(c):
    """顶刊数据为空，或上次采集（top_state 最新日期）超过 1 天 -> 需自动采集。"""
    issns = {(i or "").upper() for _, _, i in core.top_journals() if i}
    n = 0
    if issns:
        marks = ",".join("?" * len(issns))
        n = c.execute(f"SELECT COUNT(*) n FROM papers WHERE COALESCE(hidden,0)=0 "
                      f"AND upper(COALESCE(issn,'')) IN ({marks})", tuple(issns)).fetchone()["n"]
    if not n:
        return True
    try:
        state = json.load(open(os.path.join(core.ROOT, "data", "top_state.json"), encoding="utf-8"))
        last = max(state.values()) if state else ""
    except Exception:
        last = ""
    if not last:
        return True
    return last < time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))

def _run_top_collect():
    task_status.update("top_collect", state="running", done=0, total=0, last_error="")
    try:
        papers, errors = collect_top_journals()  # 最近7天、每刊≤10篇
        task_status.update("top_collect", total=len(papers))
        c = core.db()
        for p in papers:
            core.upsert(c, p)
        c.commit(); c.close()
        _top_state.update(added=len(papers), errors=errors[:3])
        task_status.update("top_collect", state="done", done=len(papers),
                           last_error="；".join(errors[:3]) if errors else "")
    except Exception as e:
        _top_state.update(errors=[str(e)])
        task_status.update("top_collect", state="error", last_error=str(e))
    finally:
        _top_state.update(collecting=False, last_done=time.time())

def maybe_auto_collect_top(c):
    """需要时后台触发一轮顶刊采集（锁防重复）；返回是否正在采集。"""
    if _top_state["collecting"]:
        return True
    # 本进程刚试过且仍为空（如网络不通）：1 小时内不反复触发，避免每次打开都打外呼
    if time.time() - _top_state["last_attempt"] < 3600 and _top_state["last_attempt"]:
        return False
    try:
        stale = _top_stale(c)
    except Exception:
        stale = True
    if not stale:
        return False
    if not _top_lock.acquire(blocking=False):
        return True
    try:
        if _top_state["collecting"]:
            return True
        _top_state.update(collecting=True, last_attempt=time.time())
    finally:
        _top_lock.release()
    threading.Thread(target=_run_top_collect, daemon=True, name="top-auto-collect").start()
    return True


def top_row(c, collecting=False):
    """顶刊雷达：全部顶刊（综合/子刊/领域顶刊）按刊展示入库数与最近标题。
    顶刊全收、不设关键词过滤，供全面学习顶刊选题动向。"""
    groups, seen = {}, set()
    for tier, name, issn in core.top_journals():
        key = (issn or name).upper()
        if key in seen:
            continue
        seen.add(key)
        row = c.execute("SELECT COUNT(*) n FROM papers WHERE COALESCE(hidden,0)=0 AND (lower(journal)=lower(?) OR upper(COALESCE(issn,''))=?)",
                        (name, (issn or "").upper())).fetchone()
        latest = c.execute("SELECT title,date FROM papers WHERE COALESCE(hidden,0)=0 AND (lower(journal)=lower(?) OR upper(COALESCE(issn,''))=? ) ORDER BY date DESC LIMIT 1",
                           (name, (issn or "").upper())).fetchone()
        grey = " grey" if not row["n"] else ""
        sub = (f"{row['n']} 篇 · 最新 {html.escape(latest['date'] or '')}<br>{html.escape((latest['title'] or '')[:60] + ('…' if len(latest['title'] or '') > 60 else ''))}"
               if row["n"] and latest else ("正在采集最新一周…" if collecting else "本周暂无新文"))
        groups.setdefault(tier, []).append(
            f"<a class='topcard{grey}' href='/top?j={urllib.parse.quote(name)}'>"
            f"<b>{html.escape(name)}</b><div class='mut'>{sub}</div></a>")
    h = "<h3>顶刊雷达</h3>"
    for tier, cards in groups.items():
        h += f"<div class='mut'>{html.escape(tier)}</div><div class='toprow'>" + "".join(cards) + "</div>"
    return h

def split_terms(s):
    return [x.strip() for x in re.split(r"[,，、;；\n]+", s or "") if x.strip()]

def init_block(profile=None, recs=None, msg=""):
    """项目初始化区块：专业/关键词 -> 推荐个性化期刊（顶刊共有必选）-> 勾选保存。"""
    profile = profile if profile is not None else core.load_profile()
    saved = {(j.get("name", ""), j.get("issn", "")) for j in profile.get("journals", [])}
    top_names = []
    seen = set()
    for tier, name, issn in core.top_journals():
        if (issn or name).upper() in seen:
            continue
        seen.add((issn or name).upper()); top_names.append(name)
    h = "<h3 id='init'>🧭 项目初始化设置</h3>"
    if msg:
        h += f"<div class='card'>{html.escape(msg)}</div>"
    h += ("<form method='post' action='/profile-recommend'>"
          f"<label>专业 / 研究领域</label><input name='specialty' value='{html.escape(profile.get('specialty',''))}' placeholder='例如：鱼类生态学 / 水文水资源 / 环境化学'>"
          f"<label>关键词（中英文，逗号分隔）</label><input name='keywords' value='{html.escape(', '.join(profile.get('keywords', [])))}' placeholder='例如：sturgeon, fish passage, 中华鲟'>"
          f"<label>国自然关注范围关键词（逗号分隔，申报文献包/项目检索默认带入）</label>"
          f"<input name='nsfc_keywords' value='{html.escape(', '.join(profile.get('nsfc_keywords', [])))}' placeholder='例如：dam removal fish habitat, 黑水河'>"
          "<label><input type='checkbox' name='use_model' value='1' style='width:auto'> 用模型推荐</label><br>"
          "<button class='secondary'>生成推荐期刊</button></form>")
    h += ("<div class='card'><b>顶刊白名单</b><div class='mut'>"
          + "、".join(html.escape(n) for n in top_names) + "</div></div>")
    # 推荐/已保存的勾选区
    rows = {}
    for r in recs or []:
        rows[(r["name"], r.get("issn", ""))] = r
    for name, issn in saved:
        rows.setdefault((name, issn), {"name": name, "issn": issn, "reason": "已保存"})
    if rows:
        checks = "".join(
            f"<label style='display:block'><input type='checkbox' name='journal' style='width:auto' "
            f"value='{html.escape(name + '|' + issn)}' {'checked' if (name, issn) in saved or recs else ''}> "
            f"{html.escape(name)} <span class='mut'>{html.escape(issn)} {html.escape(r.get('reason',''))}</span></label>"
            for (name, issn), r in rows.items())
        h += ("<form method='post' action='/profile-save'>"
              f"<input type='hidden' name='specialty' value='{html.escape(profile.get('specialty',''))}'>"
              f"<input type='hidden' name='keywords' value='{html.escape(', '.join(profile.get('keywords', [])))}'>"
              f"<input type='hidden' name='nsfc_keywords' value='{html.escape(', '.join(profile.get('nsfc_keywords', [])))}'>"
              f"<div class='card'><b>个性化期刊（勾选保存，可增删）</b>{checks}"
              "<label>另加期刊（每行一本：刊名 或 刊名|ISSN）</label>"
              "<textarea name='extra_journals' rows='3' placeholder='例如：Journal of Fish Biology|0022-1112'></textarea>"
              "<button>保存初始化设置</button></div></form>")
    elif saved:
        h += "<p class='mut'>已保存个性化期刊 " + str(len(saved)) + " 本。</p>"
    return h

def model_recommend(specialty, keywords):
    """模型推荐：只在候选核心刊内选，返回 [{name,issn,reason}]；失败返回 None 降级规则。"""
    cands = core.core_journals()
    listing = "\n".join(f"{i+1}. {n}" for i, (n, _) in enumerate(cands))
    out = model.chat(
        f"研究者专业：{specialty}\n关键词：{', '.join(keywords)}\n候选期刊：\n{listing}\n"
        "从候选中选最相关的 10 本，只输出编号，每行一个，不要解释。",
        system="你是科研期刊推荐助手，只从给定候选列表中选择。")
    if not out:
        return None
    picked = []
    for m in re.finditer(r"(\d+)", out):
        i = int(m.group(1)) - 1
        if 0 <= i < len(cands) and cands[i][0] not in [x["name"] for x in picked]:
            picked.append({"name": cands[i][0], "issn": cands[i][1], "reason": "模型推荐"})
    return picked or None


# F6-1/F6-6 排序公式：基础分 + 感兴趣×5 + 收藏×3，日期新者优先，id 兜底保证分页切片稳定
RADAR_ORDER = " ORDER BY (score + COALESCE(feedback,0)*5 + COALESCE(fav,0)*3) DESC, date DESC, id DESC"

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_html(self, s, code=200):
        b = s.encode(); self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _send_json(self, obj, code=200):  # F6-2 增量交互接口
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)
    def _raw_form(self):
        if not hasattr(self, "_form_cache"):
            n = int(self.headers.get("Content-Length", 0))
            self._form_cache = urllib.parse.parse_qs(self.rfile.read(n).decode())
        return self._form_cache
    def form(self):
        return {k: v[0] for k, v in self._raw_form().items()}
    def form_list(self, name):
        return self._raw_form().get(name, [])
    def do_HEAD(self):
        self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if u.path in ("/tools", "/favorites", "/fav"):
            self.send_response(303)
            self.send_header("Location", "/wiki" + (("?" + u.query) if u.query else ""))
            self.end_headers(); return
        c = core.db()
        if u.path == "/":
            dirs = core.load_directions()
            total = c.execute("SELECT COUNT(*) n FROM papers WHERE COALESCE(hidden,0)=0").fetchone()["n"]
            # F6-1 分页：?offset=N 从第 N 条起切片；fetch 请求只回增量片段，整页则累计渲染到 N+30
            try:
                offset = max(0, int(q.get("offset", ["0"])[0] or 0))
            except ValueError:
                offset = 0
            if self.headers.get("X-Hetu-Fetch") == "1":  # 「显示更多」增量追加：只回第 N..N+30 条
                rows = c.execute("SELECT * FROM papers WHERE COALESCE(hidden,0)=0"
                                 + RADAR_ORDER + " LIMIT 30 OFFSET ?", (offset,)).fetchall()
                dicts = [dict(r) for r in rows]
                ensure_summaries(c, dicts)
                nxt = offset + 30
                more = (f"<div id='more-wrap' style='text-align:center;margin:18px 0'>"
                        f"<a class='btnlink' id='moreBtn' href='/?offset={nxt}' data-offset='{nxt}'>"
                        f"显示更多（还有 {total - nxt} 篇）</a></div>") if nxt < total else ""
                self._send_json({"ok": True, "html": "".join(paper_card(r) for r in dicts) + more,
                                 "next_offset": nxt, "has_more": nxt < total})
                return
            rows = c.execute("SELECT * FROM papers WHERE COALESCE(hidden,0)=0"
                             + RADAR_ORDER + " LIMIT ?", (offset + 30,)).fetchall()
            body = (f"<h2><span class='seal'>雷</span>文献雷达 · {time.strftime('%Y-%m-%d')} · {solar_note()}</h2>"
                    f"<form method='post' action='/collect'><button>🔄 立即采集今日文献</button></form>"
)
            if not core.profile_exists():
                body += ("<div class='card'><b>🧭 先做项目初始化</b> "
                         "<a class='btnlink' href='/settings#init'>去设置</a></div>")
            collecting = maybe_auto_collect_top(c)
            if collecting:
                body += ("<div class='card'><b>⏳ 正在采集最新一周顶刊文献…</b></div>"
                         "<script>setTimeout(function(){location.reload();},15000);</script>")
            body += top_row(c, collecting=collecting)
            dicts = [dict(r) for r in rows]
            ensure_summaries(c, dicts)
            body += f"<div id='papers'>{''.join(paper_card(r) for r in dicts) or '<p>库中暂无文献，点上方按钮采集。</p>'}</div>"
            nxt = offset + 30
            if nxt < total:  # F6-1 「显示更多」：有 JS 时 fetch 追加，无 JS 时整页累计渲染
                body += (f"<div id='more-wrap' style='text-align:center;margin:18px 0'>"
                         f"<a class='btnlink' id='moreBtn' href='/?offset={nxt}' data-offset='{nxt}'>"
                         f"显示更多（还有 {total - nxt} 篇）</a></div>")
            self.send_html(page("文献雷达", body, "/"))
        elif u.path == "/top":
            j = q.get("j", [""])[0]
            issns = {i.upper() for _, n, i in core.top_journals() if core.norm_journal(n) == core.norm_journal(j)}
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM papers WHERE COALESCE(hidden,0)=0 ORDER BY date DESC")
                if core.norm_journal(r["journal"]) == core.norm_journal(j)
                or (r["issn"] or "").upper() in issns][:50]
            ensure_summaries(c, rows)
            body = (f"<h2><span class='seal'>雷</span>{html.escape(j)} · 顶刊文献</h2>"
                    f"<p class='mut'>{len(rows)} 篇</p>"
                    + ("".join(paper_card(r) for r in rows) or "<p>暂无收录，采集后自动更新。</p>")
                    + "<p><a href='/'>← 返回雷达</a></p>")
            self.send_html(page(j, body, "/"))
        elif u.path == "/search":  # F6-4 检索 + 筛选条（年份/期刊/方向进 URL query）+ 命中高亮
            qs = {k: (v[0] if v else "") for k, v in q.items()}
            kw = qs.get("q", "").strip()
            ymin, ymax = qs.get("ymin", "").strip(), qs.get("ymax", "").strip()
            jr, dr = qs.get("journal", "").strip(), qs.get("dir", "").strip()
            conds, args = ["COALESCE(hidden,0)=0"], []
            if ymin.isdigit():
                conds.append("year >= ?"); args.append(int(ymin))
            if ymax.isdigit():
                conds.append("year <= ?"); args.append(int(ymax))
            if jr:
                conds.append("LOWER(COALESCE(journal,''))=LOWER(?)"); args.append(jr)
            if dr:  # directions 为逗号分隔 id 串，按整段精确匹配
                de = dr.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                conds.append("((',' || COALESCE(directions,'') || ',') LIKE ? ESCAPE '\\')")
                args.append("%," + de + ",%")
            where = " AND ".join(conds)
            toks = [t for t in kw.replace("，", " ").split() if len(t) > 1] or ([kw] if kw else [])
            hl = [html.escape(t) for t in toks]  # 先转义，供 _hl_mark 插入 <mark>
            limit = 100
            rows, total_n = [], 0
            if kw:
                fts_where = "papers_fts MATCH ? AND " + where
                fts_arg = '"' + kw.replace('"', '') + '"'
                try:
                    rows = c.execute("SELECT p.* FROM papers_fts f JOIN papers p ON p.id=f.rowid WHERE " + fts_where
                                     + " ORDER BY rank LIMIT ?", (fts_arg,) + tuple(args) + (limit,)).fetchall()
                    total_n = c.execute("SELECT COUNT(*) n FROM papers_fts f JOIN papers p ON p.id=f.rowid WHERE " + fts_where,
                                        (fts_arg,) + tuple(args)).fetchone()["n"]
                except sqlite3.Error:
                    rows = []
                if not rows:  # FTS 未命中则退回 LIKE（与 core.search 一致）
                    cond2 = " OR ".join("(title LIKE ? OR abstract LIKE ?)" for _ in toks)
                    args2 = [x for t in toks for x in (f"%{t}%", f"%{t}%")]
                    rows = c.execute(f"SELECT * FROM papers WHERE {where} AND ({cond2})"
                                     " ORDER BY score DESC, date DESC, id DESC LIMIT ?",
                                     tuple(args) + tuple(args2) + (limit,)).fetchall()
                    total_n = c.execute(f"SELECT COUNT(*) n FROM papers WHERE {where} AND ({cond2})",
                                        tuple(args) + tuple(args2)).fetchone()["n"]
            else:  # 无关键词＝按筛选浏览全库
                rows = c.execute("SELECT * FROM papers WHERE " + where
                                 + RADAR_ORDER + " LIMIT ?",
                                 tuple(args) + (limit,)).fetchall()
                total_n = c.execute("SELECT COUNT(*) n FROM papers WHERE " + where, tuple(args)).fetchone()["n"]
            dicts = [dict(r) for r in rows]
            ensure_summaries(c, dicts)
            # 筛选条选项：期刊取库内 distinct；方向取库内出现过的 id 并映射配置名
            journals = [r[0] for r in c.execute("SELECT DISTINCT journal FROM papers WHERE COALESCE(hidden,0)=0"
                                                " AND journal IS NOT NULL AND journal!='' ORDER BY journal").fetchall()]
            dname = {"top": "顶刊收录", "profile": "档案增补"}
            dname.update({d["id"]: d.get("name") or d["id"] for d in core.load_directions()})
            dirs = sorted({x for r in c.execute("SELECT directions FROM papers WHERE COALESCE(hidden,0)=0"
                                                " AND directions IS NOT NULL AND directions!=''").fetchall()
                           for x in (r["directions"] or "").split(",") if x} | set(dname))
            jopts = "".join(f"<option value='{html.escape(j)}'{' selected' if j == jr else ''}>{html.escape(j)}</option>"
                            for j in journals)
            dopts = "".join(f"<option value='{html.escape(x)}'{' selected' if x == dr else ''}>{html.escape(dname.get(x, x))}</option>"
                            for x in dirs)
            bar = (f"<form method='get' action='/search' class='card' style='display:flex;gap:8px;flex-wrap:wrap;align-items:center'>"
                   f"<input name='q' value='{html.escape(kw)}' placeholder='关键词（FTS 全文检索，中英文均可）' style='flex:1;min-width:220px'>"
                   f"<span class='mut'>年份</span><input type='number' name='ymin' value='{html.escape(ymin)}' placeholder='起' style='width:88px'>"
                   f"<span class='mut'>—</span><input type='number' name='ymax' value='{html.escape(ymax)}' placeholder='止' style='width:88px'>"
                   f"<span class='mut'>期刊</span><select name='journal' style='max-width:240px'><option value=''>全部</option>{jopts}</select>"
                   f"<span class='mut'>方向</span><select name='dir'><option value=''>全部</option>{dopts}</select>"
                   f"<button>检索</button><a class='btnlink' href='/search'>重置</a></form>")
            note = f"共命中 {total_n} 篇" if total_n else "未命中文献"
            if total_n > limit:
                note += f"，仅显示前 {limit} 篇（请收紧筛选条件）"
            body = (f"<h2><span class='seal'>检</span>文献检索</h2>" + bar
                    + f"<p class='mut'>{html.escape(note)}</p>"
                    + ("".join(paper_card(r, hl=hl) for r in dicts) if dicts else "<p>换个关键词或筛选条件试试。</p>")
                    + "<p><a href='/'>← 返回雷达</a></p>")
            self.send_html(page("文献检索", body, "/search"))
        elif u.path == "/qa":
            self.send_html(page("知识库问答",
                "<h2><span class='seal'>问</span>知识库问答</h2>"
                "<form method='post' action='/qa'><input name='q' placeholder='例如：拆坝后鱼类上溯受什么因素影响？'>"
                "<button>提问</button></form>"
                "<div id='qa-results'></div>", "/qa"))
        elif u.path == "/wiki-page":
            name = os.path.basename(q.get("p", ["index"])[0]) or "index"
            path = os.path.join(wiki.WIKI_DIR, name + ".md")
            if os.path.isfile(path):
                text = open(path, encoding="utf-8").read()
                text = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]",
                              lambda m: f"[{m.group(2)}](/wiki-page?p={urllib.parse.quote(m.group(1))})", text)
                text = re.sub(r"\[\[([^\]]+)\]\]",
                              lambda m: f"[{m.group(1)}](/wiki-page?p={urllib.parse.quote(m.group(1))})", text)
                body = ("<p><a href='/wiki'>← 返回文献wiki</a></p><div class='card'>"
                        + render_answer(text, []) + "</div>")
            else:
                body = "<p>该 wiki 页不存在，先到文献wiki页生成。</p><p><a href='/wiki'>← 返回</a></p>"
            self.send_html(page("文献wiki", body, "/wiki"))
        elif u.path == "/wiki":
            rows = [dict(r) for r in c.execute("SELECT * FROM papers WHERE COALESCE(hidden,0)=0" + RADAR_ORDER)]
            favs = [r for r in rows if r.get("fav")]
            svg, _ = knowledge_graph(favs or rows)
            note = ""
            if q.get("msg"):
                note = f"<div class='card'>{html.escape(q.get('msg', [''])[0])}</div>"
            body = (wiki_block(c)
                    + note + "<h3>🕸 知识图谱</h3>"
                    + "<p class='mut'>流域 → 压力因子 → 生态响应 → 研究方法</p>"
                    + f"<div class='card'>{svg}</div>")
            self.send_html(page("文献wiki", body, "/wiki"))
        elif u.path in ("/nsfc", "/nsfc-history"):
            tab = q.get("tab", ["projects"])[0]
            tabs = ("<p class='tabs'>"
                    f"<a href='/nsfc?tab=projects' class='{'on' if tab=='projects' else ''}'>项目与成果</a>"
                    f"<a href='/nsfc?tab=package' class='{'on' if tab=='package' else ''}'>申报文献包</a>"
                    f"<a href='/nsfc?tab=stats' class='{'on' if tab=='stats' else ''}'>学科代码统计</a></p>")
            if tab == "package":
                body = ("<h2><span class='seal'>策</span>国自然 · 申报文献包</h2>" + tabs
                        + ""
                          "<form method='post' action='/nsfc-package'><input name='q' value='"
                          + html.escape(", ".join(core.load_profile().get("nsfc_keywords", [])))
                          + "' placeholder='例如：dam removal fish habitat restoration（留空用初始化的国自然关键词）'>"
                          "<button>生成文献包</button></form>")
            elif tab == "stats":
                st = nsfc_mod.stats()
                years = "、".join(f"{r['year']}年 {r['n']}项" for r in st["by_year"]) or "暂无"
                codes = "、".join(f"{r['code']} {r['name'] or '（未映射）'} {r['n']}项" for r in st["by_code"]) or "暂无"
                links = "".join(f"<div class='card'><a href='{url}' target='_blank'><b>{name}</b></a>"
                                f"<div class='mut'>{desc}</div></div>" for name, url, desc in nsfc_mod.GUIDE_LINKS)
                body = ("<h2><span class='seal'>策</span>国自然 · 学科代码统计</h2>" + tabs + links
                        + f"<div class='card'><b>本地项目库：{st['total']} 项</b><div>按批准年度：{years}</div>"
                          f"<div>按学科代码（新版二级口径，旧代码已映射）：{codes}</div>"
                          "</div>"
                        + "<h3>导入项目清单</h3><p class='mut'>CSV 列序：批准号,项目名称,负责人,依托单位,学科代码,批准年度,金额(万),项目类型,摘要</p>"
                          "<form method='post' action='/nsfc-import'><textarea name='data' rows='6'></textarea><button>导入</button></form>")
            else:
                projects = nsfc_mod.list_projects(q.get("q", [""])[0])
                body = ("<h2><span class='seal'>策</span>国自然 · 项目与成果</h2>" + tabs
                        + "<p class='mut'>关键词或 8 位批准号查询（需 OpenAlex key）</p>"
                          "<form method='post' action='/nsfc-search'><input name='q' value='"
                          + html.escape((core.load_profile().get("nsfc_keywords") or [""])[0])
                          + "' placeholder='例如：黑水河 / 水华 / 51709225（留空用初始化关键词）'>"
                          "<button>查询项目</button></form>"
                        + "<h3>本地项目库</h3>"
                        + ("".join(project_card({**p, "end_year": None, "outputs": None}) for p in projects)
                           or "<p class='mut'>暂无，先查询或到「学科代码统计」页导入。</p>"))
            self.send_html(page("国自然", body, "/nsfc"))
        elif u.path == "/audio":
            feed = {}
            try:
                feed = json.load(open(os.path.join(core.ROOT, "config", "audio_feed.json"), encoding="utf-8"))
            except Exception:
                pass
            online = ""
            for ep in feed.get("episodes", [])[:1]:
                exp = ep.get("expires", "")
                alive = exp > datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                btn = (f"<a class='btn' target='_blank' rel='noopener' href='{html.escape(ep.get('url',''), quote=True)}'>▶ 在新窗口打开收听</a>"
                       if alive else "<span class='btn' style='background:#bbb;pointer-events:none'>▶ 本期链接已过期</span>")
                online = (f"<div class='card'><b>🎧 {html.escape(ep.get('title',''))}</b> "
                          f"<span class='mut'>{html.escape(ep.get('date',''))}</span><br>{btn}"
                          f"<h3>简报文字版</h3><p>{html.escape(ep.get('summary',''))}</p></div>")
            audio_dir = os.path.join(core.ROOT, "data", "audio")
            files = sorted([f for f in os.listdir(audio_dir) if f.endswith(".mp3")], reverse=True) \
                if os.path.isdir(audio_dir) else []
            items = "".join(
                f"<div class='card'><b>🎧 {html.escape(f)}</b><br>"
                f"<audio controls style='width:100%;margin-top:8px' src='/audio-file?f={urllib.parse.quote(f)}'></audio></div>"
                for f in files)
            latest = guanlan.load_latest()
            gen = ("<div class='card'><form method='post' action='/guanlan-generate'>"
                   "<button>🎬 生成本周简报</button></form>"
                   "</div>")
            player = ""
            if latest and latest.get("scenes"):
                text = "".join(
                    f"<p><b>{i+1}. {html.escape(s.get('title',''))}</b> "
                    f"<span class='tag'>{html.escape(guanlan.ANIM_LABEL.get(s.get('anim',''),''))}</span><br>"
                    f"{html.escape(s.get('narration',''))}"
                    + (f"<br><span class='mut'>DOI: {html.escape(s['doi'])}</span>" if s.get("doi") else "")
                    + "</p>" for i, s in enumerate(latest["scenes"]))
                player = (f"<div class='card'><b>🌊 {html.escape(latest.get('topic','本周顶刊动向'))}</b> "
                          f"<span class='mut'>{html.escape(latest.get('generated_at',''))} · "
                          f"{html.escape(latest.get('mode',''))} · {html.escape(latest.get('audio_note',''))} · 候选 {latest.get('candidates',0)} 篇"
                          f"（顶刊 {latest.get('top_count',0)}）</span></div>"
                          + guanlan.player_html(latest)
                          + f"<div class='card'><h3>简报文字版</h3>{text}</div>")
            body = ("<h2><span class='seal'>澜</span>观澜知新 · 本周顶刊动画简报</h2>"
                    "<p class='mut'>观水有术，必观其澜——温故而知新</p>"
                    + gen + player + online + items)
            self.send_html(page("观澜知新 · 本周顶刊动画简报", body, "/audio"))
        elif u.path in ("/audio-file", "/guanlan-audio"):
            name = os.path.basename(q.get("f", [""])[0])
            path = os.path.join(core.ROOT, "data",
                                "audio" if u.path == "/audio-file" else "guanlan/audio", name)
            if name.endswith(".mp3") and os.path.isfile(path):
                data = open(path, "rb").read()
                self.send_response(200)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(data))); self.end_headers()
                self.wfile.write(data)
            else:
                self.send_html(page("未找到", "<h2>音频不存在</h2>"), 404)
        elif u.path == "/settings":
            status_card = ("<h3>📋 后台任务状态</h3><div class='card'><div class='mut'>"
                           + "<br>".join(html.escape(l) for l in task_status.summary_lines())
                           + "</div></div>")
            self.send_html(page("设置",
                "<h2><span class='seal'>图</span>设置</h2><p class='mut'>填 key 后问题与摘要发模型接口，不填不发。</p>"
                "<form method='post' action='/settings'>"
                "<label>模型 API Key（用 Agnes 免费大模型，"
                "<a href='https://agnes-ai.cn' target='_blank' rel='noopener'>点此申请</a>）</label>"
                "<input type='password' name='model_key' placeholder='已保存则留空'>"
                "<label>OpenAlex Key（可选，免费，"
                "<a href='https://openalex.org' target='_blank' rel='noopener'>点此申请</a>）</label>"
                "<input type='password' name='openalex_key' placeholder='已保存则留空'>"
                "<button>保存</button></form>" + init_block() + status_card + update_block()
                + "<h3>免责声明</h3><p class='mut'>本工作台以 MIT 许可证开源，可自由使用、修改与分发；"
                  "按「现状」提供，不附带任何明示或默示担保，使用后果由使用者自行承担。"
                  "文献元数据与摘要版权归原出版方与作者所有；模型生成内容仅供参考，引用前请核对原文与 DOI。"
                  "保留版权声明即可（全文见仓库 LICENSE）。</p>", "/settings"))
        elif u.path == "/health":  # F6-5 机器可读状态：版本 + 后台任务
            self._send_json({"ok": True, "version": app_version(), "tasks": task_status.read()})
        else:
            self.send_html(page("未找到", "<h2>页面不存在</h2>"), 404)

    def do_POST(self):
        _port = self.server.server_address[1]
        _host = (self.headers.get("Host") or "").strip().lower()
        _origin = (self.headers.get("Origin") or "").strip().lower()
        if _host not in (f"127.0.0.1:{_port}", f"localhost:{_port}"):
            self.send_error(403); return
        if _origin and _origin not in (f"http://127.0.0.1:{_port}", f"http://localhost:{_port}"):
            self.send_error(403); return
        _u = urllib.parse.urlparse(self.path)
        if _u.path in ("/fav", "/feedback", "/dismiss"):
            f = self.form(); c = core.db()
            try:
                pid = int(f.get("id") or 0); v = int(f.get("v") or 0)
            except ValueError:
                self.send_error(400); return
            if _u.path == "/dismiss":
                core.delete_paper(c, pid)
            elif _u.path == "/fav":
                c.execute("UPDATE papers SET fav=1-COALESCE(fav,0), "
                          "fav_at=CASE WHEN COALESCE(fav,0)=0 THEN ? ELSE fav_at END WHERE id=?",
                          (time.strftime("%Y-%m-%d %H:%M:%S"), pid))
            else:
                if v not in (-1, 0, 1):
                    self.send_error(400); return
                cur = c.execute("SELECT feedback FROM papers WHERE id=?", (pid,)).fetchone()
                new_v = 0 if cur and (cur["feedback"] or 0) == v and v != 0 else v  # 再点 toggle 回 0
                c.execute("UPDATE papers SET feedback=? WHERE id=?", (new_v, pid))
            c.commit()
            if _u.path == "/fav":
                try:
                    wiki.maybe_generate(c)  # 收藏满20/新增满5自动编译 wiki
                except Exception:
                    pass
            if self.headers.get("X-Hetu-Fetch") == "1":  # F6-2：fetch 请求返回 JSON，前端原位更新
                if _u.path == "/dismiss":
                    self._send_json({"ok": True, "action": "/dismiss", "id": pid, "gone": True})
                else:
                    row = c.execute("SELECT fav, feedback FROM papers WHERE id=?", (pid,)).fetchone()
                    self._send_json({"ok": True, "action": _u.path, "id": pid,
                                     "fav": (row["fav"] or 0) if row else 0,
                                     "feedback": (row["feedback"] or 0) if row else 0})
                return
            self.send_response(303); ref = self.headers.get("Referer", "/")
            self.send_header("Location", ref if ref.startswith("http://127.0.0.1") else "/"); self.end_headers()
            return
        u = urllib.parse.urlparse(self.path); f = self.form(); c = core.db()
        if u.path == "/translate":  # F6-3 单篇摘要翻译：复用批量接口 chunk=1，译文落库缓存
            _tf = self.headers.get("X-Hetu-Fetch") == "1"
            def _tout(obj):
                if _tf:
                    self._send_json(obj)
                else:
                    self.send_html(page("翻译", "<h2>" + html.escape(obj.get("note") or "翻译完成")
                                        + "</h2><p><a href='/'>← 返回雷达</a></p>", "/"))
            try:
                pid = int(f.get("id") or 0)
            except ValueError:
                pid = 0
            row = c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone() if pid else None
            if not row:
                _tout({"ok": False, "note": "文献不存在或已被删除"})
            elif (row["summary_zh"] or "").strip():
                _tout({"ok": True, "html": zh_block(row["summary_zh"].strip()), "cached": True})  # 已有译文不再请求模型
            elif not (row["abstract"] or "").strip():
                _tout({"ok": False, "note": "该文献无摘要，无法翻译"})
            elif model.is_chinese_text(row["abstract"]):
                _tout({"ok": False, "note": "摘要已是中文，无需翻译"})
            elif not core.load_local().get("model_key"):
                _tout({"ok": False, "note": "未配置模型 key，到设置页填写后即可翻译"})
            else:
                res = model.translate_abstracts([dict(row)], chunk=1)
                zh = (res.get(pid) or "").strip()
                if zh:
                    c.execute("UPDATE papers SET summary_zh=? WHERE id=?", (zh, pid)); c.commit()
                    _tout({"ok": True, "html": zh_block(zh), "cached": False})
                else:
                    _tout({"ok": False, "note": "模型未返回译文，请稍后重试或到设置页检查 key"})
        elif u.path == "/related-fetch":  # F6-8c 全量后台化 / 单篇同步快路径
            pid = 0
            try:
                pid = int(f.get("id") or 0)
            except ValueError:
                pass
            if pid:
                stats = related.collect_related(c, pid=pid)
                msg = (f"相关文献抓取完成：成功 {stats['done']} 组，跳过 {stats['skipped']}，失败 {stats['failed']}"
                       + (f"。最近错误：{stats['last_error']}" if stats["last_error"] else "")
                       if stats["total"] else "该文献不可抓取（未收藏或无 DOI）。")
                if not (core.load_local().get("openalex_key")):
                    msg = "未配置 OpenAlex key，到设置页填写后即可抓取。"
            else:
                started = start_related_fetch_async()
                msg = ("相关文献后台抓取已启动，进度见设置页状态卡。"
                       if started else "相关文献后台抓取已在进行中。")
            self.send_response(303); self.send_header("Location", "/wiki?msg=" + urllib.parse.quote(msg)); self.end_headers()
        elif u.path == "/related-add":  # F6-8b 相关文献一键入库雷达候选；DOI 幂等，重复点击不重复入库
            pid = link = 0
            try:
                pid = int(f.get("id") or 0); link = int(f.get("link") or 0)
            except ValueError:
                pass
            new_pid, added = related.add_to_radar(c, pid, link)
            if added:
                c.commit()
                msg = "已加入雷达。"
            else:
                msg = "该文献已在库中（或条目无效），未重复入库。"
            self.send_response(303); self.send_header("Location", "/wiki?msg=" + urllib.parse.quote(msg)); self.end_headers()
        elif u.path == "/check-update":
            update.check_once()  # 手动重试查询远端版本（同步，失败静默）
            self.send_response(303); self.send_header("Location", "/settings#update"); self.end_headers()
        elif u.path == "/upgrade":
            r = update.run_upgrade()
            if r["ok"]:
                body = (f"<h2>✅ {html.escape(r['msg'])}</h2>"
                        f"<p class='mut'>本地数据已备份到 {html.escape(os.path.relpath(r['backup'], core.ROOT))}，"
                        "初始化设置、收藏与文献库已保留。</p>"
                        + ("" if r.get("already") else
                           "<p><b>请关闭当前工作台窗口，重新双击「启动工作台」</b>，新版本即生效。</p>")
                        + "<p><a href='/settings#update'>← 返回设置</a></p>")
            elif r["no_git"]:
                body = (f"<h2>无法一键升级</h2><p>{html.escape(r['msg'])}</p>"
                        "<div class='card'><b>手动更新指引</b><div class='mut'>"
                        "1. 先把 config/local.json、config/profile.json 与整个 data/ 文件夹拷到别处备份；<br>"
                        "2. 到 GitHub 仓库页下载最新版 ZIP，解压到新文件夹；<br>"
                        "3. 把备份的 config/local.json、config/profile.json、data/ 拷回新文件夹对应位置；<br>"
                        "4. 双击新文件夹里的「启动工作台」即可，设置与收藏都在。"
                        "装有 git 时也可在仓库目录运行 git pull --ff-only。</div></div>"
                        "<p><a href='/settings#update'>← 返回设置</a></p>")
            else:
                body = (f"<h2>❌ 升级未完成</h2><p>{html.escape(r['msg'])}</p>"
                        + (f"<p class='mut'>备份在 {html.escape(os.path.relpath(r['backup'], core.ROOT))}。</p>" if r["backup"] else "")
                        + "<div class='card'><b>回退说明</b><div class='mut'>"
                          "本地数据未受影响，工作台可继续使用。常见原因：网络不通，或本地改过代码文件导致冲突。"
                          "如需恢复数据，把备份目录里的文件拷回原位置即可；代码冲突可先运行 git stash 再重试，"
                          "或双击「更新工作台.command/.bat」脚本更新。</div></div>"
                          "<p><a href='/settings#update'>← 返回设置</a></p>")
            self.send_html(page("升级", body, "/settings"))
        elif u.path == "/guanlan-generate":
            data = guanlan.generate(c)
            if data.get("scenes"):
                self.send_response(303); self.send_header("Location", "/audio"); self.end_headers()
            else:
                self.send_html(page("观澜知新",
                    f"<h2>{html.escape(data.get('note','暂无内容'))}</h2>"
                    "<p><a href='/audio'>← 返回观澜知新</a></p>", "/audio"))
        elif u.path == "/wiki-regen":
            s = wiki.generate(c, force=True)
            msg = (f"wiki 已重新生成：收藏 {s['fav_count']} 篇，概念页 {len(s['pages'])} 个（{s['mode']}）。"
                   if s["generated_at"] else "暂无收藏，未生成。")
            self.send_html(page("文献wiki", f"<h2>{html.escape(msg)}</h2><p><a href='/wiki'>← 返回文献wiki</a></p>", "/wiki"))
        elif u.path == "/collect":
            core.purge_expired(c)  # 采集前时效清理：未收藏超10天退出
            from concurrent.futures import ThreadPoolExecutor
            dirs = core.load_directions()
            _prof = core.load_profile()
            if _prof.get("keywords"):
                _en = [k for k in _prof["keywords"] if not re.search(r"[\u4e00-\u9fff]", k)]
                dirs = dirs + [{"id": "profile", "name": "我的方向（初始化）",
                                "queries_en": [" ".join(_en[:4])] if _en else [],
                                "keywords": _prof["keywords"], "window_days": 180}]
            added, failed = 0, []
            def run(d):
                since = time.strftime("%Y-%m-%d", time.localtime(time.time() - d.get("window_days", 180) * 86400))
                return d["name"], collect_direction(d, since, 15)
            with ThreadPoolExecutor(max_workers=3) as ex:
                jobs = [ex.submit(run, d) for d in dirs]
                jobs.append(ex.submit(lambda: ("顶刊雷达", collect_top_journals())))
                for job in jobs:
                    name, (papers, errs) = job.result()
                    if errs:
                        failed.append(f"{name}：{'; '.join(errs[:2])}")
                    if name != "顶刊雷达":  # 顶刊跳过摘要补全，Crossref 自带摘要有则用
                        fill_abstracts_openalex(papers, max_batches=2)  # 方向限 2 批，不串行阻塞
                    for p in papers:
                        core.upsert(c, p); added += 1
                    c.commit()  # 每方向短事务，不长持写锁
            rows = c.execute("SELECT * FROM papers WHERE COALESCE(hidden,0)=0" + RADAR_ORDER + " LIMIT 15").fetchall()
            notes = model.summarize([dict(r) for r in rows])
            body = (f"<h2>采集完成</h2><p>本次入库/更新 {added} 篇"
                    + ("，已生成智能要点。" if notes else "（无智能要点，显示摘要摘录）。") + "</p>"
                    + (f"<div class='card'><b>以下来源失败，可重新采集补跑：</b><br>{html.escape('；'.join(failed))}</div>" if failed else "")
                    + "".join(paper_card(dict(r), notes.get(i, "")) for i, r in enumerate(rows))
                    + "<p><a href='/'>← 返回雷达首页</a></p>")
            self.send_html(page("采集结果", body, "/"))
        elif u.path == "/qa":
            q = f.get("q", "").strip()
            _qa_fetch = self.headers.get("X-Hetu-Fetch") == "1"  # F6-2：fetch 请求只回片段 HTML
            def _qa_out(body):
                if _qa_fetch:
                    self._send_json({"ok": True, "html": body})
                else:
                    self.send_html(page("问答", body, "/qa"))
            # 中文问句转英文关键词：方向配置中英对照 + 模型提取
            terms = []
            for d in core.load_directions():
                kws = d.get("keywords", [])
                if any(k in q for k in kws if re.search(r"[一-鿿]", k)):
                    terms += [k for k in kws if not re.search(r"[一-鿿]", k)]
            terms += re.findall(r"[A-Za-z][A-Za-z\- ]{2,}", q)
            # P2-14 本地概念补全：过程/环境词同义词
            for cn, ens in [("繁殖", ["spawning", "reproduction"]), ("产卵", ["spawning"]),
                            ("水文", ["hydrology", "flow regime"]), ("流量", ["discharge", "flow"]),
                            ("水温", ["water temperature"]), ("上溯", ["upstream migration", "fish passage"]),
                            ("栖息地", ["habitat"]), ("生境", ["habitat"]), ("水华", ["algal bloom"]),
                            ("拆坝", ["dam removal"]), ("过鱼", ["fish passage"])]:
                if cn in q:
                    terms += [e for e in ens if e not in terms]
            if not terms:
                extracted = model.chat(
                    "把下列科研问题转成 3-6 个英文检索关键词，须覆盖：研究对象物种/系统 + 研究的过程或现象 + "
                    f"环境要素/方法，每个概念可给同义词。逗号分隔，只输出关键词：{q}")
                if extracted:
                    terms = [t.strip() for t in extracted.replace("，", ",").split(",") if t.strip()]
            wiki_hits = wiki.search_wiki(terms + [q])  # 问答优先级：wiki → 本地库 → 在线扩大
            rows, counts = core.search_keywords(c, terms, 8) if terms else ([], {})
            rows = [dict(r) for r in rows]
            online_note = ""
            n_online = 0
            vocab = {k.lower() for d in core.load_directions() for k in d.get("keywords", [])}
            meaningful = any(t.lower() in vocab or any(w in t.lower() for w in vocab)
                             or counts.get(t, 0) > 0 for t in terms)
            if not rows and not wiki_hits and not meaningful:
                body = (f"<h2>「{html.escape(q)}」</h2><p>未检索到相关文献，问题中未识别出可检索的科研关键词。</p>"
                        "<p class='mut'>可试的英文关键词：dam removal、fish passage、ecological flow、algal bloom、"
                        "sturgeon spawning；或用中文描述研究对象与现象再问。</p>")
                _qa_out(body); return
            if len(rows) < 3 and not wiki_hits and terms:  # wiki 与本地均不足才在线扩大
                try:
                    online = openalex_search(" ".join(terms[:4]), rows=8)
                    for p in online:
                        p["directions"] = []
                        if p["title"] and all(p["title"] != r["title"] for r in rows):
                            p["score"] = 1
                            p["id"] = core.upsert(c, p)  # 入库回填 id，卡片可收藏/反馈
                            rows.append(p); n_online += 1
                    c.commit()
                    online_note = f"本地命中不足，已在线检索 OpenAlex 补充 {n_online} 篇并入库。"
                except Exception as e:
                    online_note = f"在线补查失败：{e}"
            kw_info = "、".join(f"{t}（{counts.get(t, 0)}）" for t in terms) or "无"
            body = f"<h2>「{html.escape(q)}」</h2><p class='mut'>检索关键词：{html.escape(kw_info)}。{html.escape(online_note)}</p>"
            if wiki_hits:
                body += "<h3>🧠 文献wiki 命中（优先）</h3>" + "".join(
                    f"<div class='card'><b><a href='/wiki-page?p={urllib.parse.quote(name)}'>{html.escape(name)}</a></b>"
                    + "".join(f"<div class='mut'>{html.escape(ln)}</div>" for ln in lines) + "</div>"
                    for name, lines in wiki_hits)
            if not rows:
                body += ("<p>本地库未检索到相关文献。可试的英文关键词：dam removal、fish passage、"
                         "ecological flow、algal bloom；或先到雷达页采集、到设置页填 OpenAlex key 启用在线补查。</p>")
                _qa_out(body); return
            listing = "\n".join(f"[{i+1}] {r['title']}（{r.get('journal')}, {r.get('year')}）{(r.get('abstract') or '')[:600]}"
                                for i, r in enumerate(rows))
            wiki_ctx = "\n".join(ln for _, lines in wiki_hits for ln in lines)
            ans, status = model.chat_status(
                f"问题：{q}\n\n文献wiki摘录（优先依据，结论后保留其 DOI）：\n{wiki_ctx}\n\n文献：\n{listing}\n\n依据以上回答，每条论断后标 [序号] 或 DOI。")
            if ans:
                n_local = len(rows) - n_online
                body += (f"<h3>回答</h3><p class='mut'>依据 {len(rows)} 篇文献（本地 {n_local} 篇 + 在线补充 {len(rows)-n_local} 篇）。</p>"
                         f"<div class='card'>{render_answer(ans, rows)}</div>")
            else:
                body += f"<h3>回答</h3><p class='mut'>{html.escape(status)}，以下为检索到的相关文献片段。</p>"
            body += "<h3>依据文献</h3>" + "".join(
                f"<div><span class='tag'>{i+1}</span></div>" + paper_card(r) for i, r in enumerate(rows))
            _qa_out(body)
        elif u.path == "/nsfc-search":
            q = f.get("q", "").strip() or (core.load_profile().get("nsfc_keywords") or [""])[0]
            if not q:
                self.send_html(page("国自然查询", "<h2>请输入关键词或批准号</h2><p><a href='/nsfc'>← 返回</a></p>", "/nsfc"))
                return
            try:
                total, projects = nsfc_mod.search_openalex(q)
                saved = nsfc_mod.save_search_results(projects)
                exact = [p for p in projects if q in (p["title"] or "")]
                rest = [p for p in projects if p not in exact]
                body = f"<h2>「{html.escape(q)}」国自然项目</h2><p>共 {total} 条记录，去重显示 {len(projects)} 项，入库 {saved} 项。</p>"
                if exact and rest:
                    body += f"<h3>精确匹配（标题含「{html.escape(q)}」，{len(exact)} 项）</h3>"
                    body += "".join(project_card(p) for p in exact)
                    body += (f"<h3>可能相关（{len(rest)} 项）</h3>"
                             "<p class='mut'>以下项目标题不含完整查询词，可能为同名/近名流域（如黑河流域≠黑水河），引用前请核对标题。</p>")
                    body += "".join(project_card(p) for p in rest)
                else:
                    body += "".join(project_card(p) for p in projects) or "<p>未查到项目。</p>"
            except Exception as e:
                hint = ("共享额度耗尽或未填 key：到 openalex.org 用邮箱注册或 ORCID 登录获取免费 key，填入设置页。"
                        if "429" in str(e) or "budget" in str(e).lower() else "请检查网络后重试。")
                body = f"<h2>查询失败</h2><p>{html.escape(str(e))}</p><p class='mut'>{hint}</p>"
            body += "<p><a href='/nsfc'>← 返回国自然</a></p>"
            self.send_html(page("国自然查询", body, "/nsfc"))
        elif u.path == "/nsfc-outputs":
            grant = f.get("grant", "").strip()
            out, errors = nsfc_mod.reverse_lookup(grant)
            body = f"<h2>项目 {html.escape(grant)} 的成果论文</h2><p>共 {len(out)} 篇。</p>"
            body += "".join(
                f"<div class='card'><span class='tag'>{html.escape(r['via'])}</span><b>{html.escape(r['title'])}</b>"
                f"<div class='mut'>{html.escape(r['journal'])} {r['year'] or ''} "
                + (f"<a href='https://doi.org/{html.escape(r['doi'])}' target='_blank'>DOI</a>" if r['doi'] else "")
                + "</div></div>" for r in out) or "<p>未查到成果论文（覆盖率有限，不代表无成果）。</p>"
            if errors:
                body += f"<p class='mut'>通道提示：{html.escape('; '.join(errors))}</p>"
            body += "<p><a href='/nsfc'>← 返回国自然</a></p>"
            self.send_html(page("项目成果", body, "/nsfc"))
        elif u.path == "/nsfc-delete":
            nsfc_mod.delete_project(f.get("grant", ""))
            self.send_html(page("已删除", "<h2>项目已删除</h2><p><a href='/nsfc'>← 返回国自然</a></p>", "/nsfc"))
        elif u.path == "/nsfc-import":
            try:
                n = nsfc_mod.import_projects(f.get("data", ""))
                msg = f"已导入 {n} 项" if n else "内容为空或无有效行，未导入"
            except Exception as e:
                msg = f"导入失败：{e}"
            self.send_html(page("导入", f"<h2>{html.escape(msg)}</h2><p><a href='/nsfc?tab=stats'>← 返回</a></p>", "/nsfc"))
        elif u.path in ("/nsfc-package", "/nsfc"):
            q = f.get("q", "").strip() or ", ".join(core.load_profile().get("nsfc_keywords", []))
            since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 5 * 365 * 86400))
            try:
                papers = crossref_search(q, rows=40, since=since); err = ""
            except Exception as e:
                papers, err = [], str(e)
            fill_abstracts_openalex(papers)
            qterms = [t.lower() for t in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", q)]
            for p in papers:
                p["directions"] = ["nsfc-package"]
                text = ((p.get("title") or "") + " " + (p.get("abstract") or "")).lower()
                hits = sum(1 for t in qterms if t in text)
                if core.is_top_journal(p.get("journal"), p.get("issn")) or \
                        (core.is_core_journal(p.get("journal"), p.get("issn")) and hits >= 2):
                    p["score"] = max(p.get("score") or 0, hits)
                else:
                    p["pending"] = True  # D-1：未过门槛标 pending(hidden) 不进榜
                p["id"] = core.upsert(c, p)
            c.commit()
            listing = "\n".join(f"[{i+1}] {p['title']}（{p['journal']}, {p['year']}）{p['abstract'][:300]}"
                                for i, p in enumerate(papers[:20]))
            brief, status = (model.chat_status(
                f"方向：{q}\n文献：\n{listing}\n\n归纳：1) 研究热点 2) 研究空白 3) 立项依据素材提纲。每条标 [序号]。")
                if papers else (None, ""))
            body = f"<h2>申报文献包 · {html.escape(q)}</h2><p>近 5 年相关文献 {len(papers)} 篇，已入库。</p>"
            if err: body += f"<p class='mut'>采集提示：{html.escape(err)}</p>"
            if brief: body += f"<div class='card'><b>热点 / 空白 / 立项素材</b><br>{html.escape(brief)}</div>"
            elif papers: body += f"<p class='mut'>{html.escape(status)}，以下为文献清单与引用导出。</p>"
            body += "".join(paper_card(p) for p in papers[:15])
            body += (f"<h3>参考文献（GB/T 7714）</h3><pre>{html.escape(gbt7714(papers))}</pre>"
                     f"<h3>BibTeX</h3><pre>{html.escape(bibtex(papers))}</pre>")
            self.send_html(page("申报文献包", body, "/nsfc"))
        elif u.path == "/profile-recommend":
            profile = {"specialty": f.get("specialty", "").strip(),
                       "keywords": split_terms(f.get("keywords", "")),
                       "nsfc_keywords": split_terms(f.get("nsfc_keywords", "")),
                       "journals": core.load_profile().get("journals", [])}
            recs, note = None, "规则匹配推荐（本地计算，未发送任何内容）。"
            if f.get("use_model"):
                recs = model_recommend(profile["specialty"], profile["keywords"])
                note = ("模型推荐（已把专业、关键词与候选期刊名发送给模型接口）。" if recs
                        else "模型推荐失败，已降级为本地规则匹配。")
            if not recs:
                recs = core.recommend_journals(profile["specialty"], profile["keywords"])
            cfg = core.load_local()
            body = ("<h2><span class='seal'>图</span>设置</h2>" + init_block(profile, recs, note)
                    + "<p><a href='/settings'>← 返回设置</a></p>")
            self.send_html(page("设置 · 初始化推荐", body, "/settings"))
        elif u.path == "/profile-save":
            journals = []
            for v in self.form_list("journal"):
                name, _, issn = v.partition("|")
                if name.strip():
                    journals.append({"name": name.strip(), "issn": issn.strip()})
            for line in (f.get("extra_journals", "")).splitlines():
                name, _, issn = line.partition("|")
                if name.strip() and name.strip() not in [j["name"] for j in journals]:
                    journals.append({"name": name.strip(), "issn": issn.strip()})
            core.save_profile({"specialty": f.get("specialty", "").strip(),
                               "keywords": split_terms(f.get("keywords", "")),
                               "nsfc_keywords": split_terms(f.get("nsfc_keywords", "")),
                               "journals": journals,
                               "updated": time.strftime("%Y-%m-%d %H:%M")})
            self.send_html(page("设置", "<h2>初始化设置已保存</h2><p>个性化期刊 "
                                + str(len(journals)) + " 本已并入收录白名单，采集与申报文献包即时生效。</p>"
                                "<p><a href='/'>← 返回首页采集</a> · <a href='/settings'>返回设置</a></p>", "/settings"))
        elif u.path == "/settings":
            path = os.path.join(core.ROOT, "config", "local.json")
            old = core.load_local()
            cfg = {"model_key": f.get("model_key") or old.get("model_key", ""),
                   "model_base": f.get("model_base") or old.get("model_base") or model.DEFAULT_BASE,
                   "model_name": f.get("model_name") or old.get("model_name") or model.DEFAULT_MODEL,
                   "openalex_key": f.get("openalex_key") or old.get("openalex_key", "")}
            json.dump(cfg, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            self.send_html(page("设置", "<h2>已保存</h2><p><a href='/'>← 返回首页</a></p>", "/settings"))
        else:
            self.send_html(page("未找到", "<h2>页面不存在</h2>"), 404)

def main():
    port = int(os.environ.get("HETU_PORT", "8765"))
    _c = core.db(); core.purge_expired(_c)
    maybe_auto_collect_top(_c)  # 启动即后台补采顶刊最新一周，打开雷达即有新文
    update.start_background()  # 启动查一次新版，之后每 6 小时；失败静默
    _c.close()  # 启动初始化+时效清理
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    except OSError:
        print(f"端口 {port} 已被占用：工作台可能已在运行，请打开 http://127.0.0.1:{port} ，或关掉占用程序后重试。")
        return
    print(f"河图科研工作台已启动：http://127.0.0.1:{port} （Ctrl+C 停止）")
    srv.serve_forever()

if __name__ == "__main__":
    main()
