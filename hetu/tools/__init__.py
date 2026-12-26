"""工具箱：文献计量分析 + 知识图谱。日常文献管理工具，纯脚本、零 token。
不做水文/水质/统计建模等专业分析——那是专业模型软件的事。"""
import collections, html, re

STOP = set("the a an of and in on for to with by from as at is are was were be been "
           "study research analysis based using use used effect effects river water".split())

def bibliometrics(papers):
    years = collections.Counter(p["year"] for p in papers if p.get("year"))
    _PREPRINT = ("research square", "zenodo", "arxiv", "biorxiv", "medrxiv", "ssrn", "preprints.org", "chemrxiv", "eartharxiv")
    journals = collections.Counter(p["journal"] for p in papers if p.get("journal") and not any(x in p["journal"].lower() for x in _PREPRINT))
    words = collections.Counter()
    authors = collections.Counter()
    for p in papers:
        for w in re.findall(r"[a-z][a-z\-]{3,}", (p.get("title") or "").lower()):
            if w not in STOP:
                words[w] += 1
        for a in (p.get("authors") or "").split(","):
            if a.strip():
                authors[a.strip()] += 1
    return {"total": len(papers),
            "years": sorted(years.items()),
            "journals": journals.most_common(12),
            "keywords": words.most_common(20),
            "authors": authors.most_common(12)}

def _bars(items, title, color="#0f766e"):
    if not items:
        return f"<p class='mut'>{title}：暂无数据</p>"
    mx = max(v for _, v in items)
    rows = "".join(
        f"<div style='display:flex;align-items:center;gap:8px;margin:3px 0'>"
        f"<span style='width:220px;text-align:right;font-size:13px'>{html.escape(str(k))}</span>"
        f"<span style='background:{color};height:16px;border-radius:3px;width:{max(4, v/mx*380):.0f}px'></span>"
        f"<b>{v}</b></div>" for k, v in items)
    return f"<h3>{title}</h3>{rows}"

def bibliometrics_html(papers):
    b = bibliometrics(papers)
    if not b["total"]:
        return "<p>本地库暂无文献，先到雷达页采集。</p>"
    return (f"<p>基于本地库 <b>{b['total']}</b> 篇文献。</p>"
            + _bars(b["years"], "年代分布")
            + _bars(b["journals"], "期刊分布 Top 12", "#0e7490")
            + _bars(b["keywords"], "标题关键词 Top 20", "#b45309")
            + _bars(b["authors"], "作者出现频次 Top 12", "#7c3aed"))

# 知识图谱：流域/河段 → 压力因子 → 生态响应 → 研究方法，脚本按词表标注生成
GRAPH_LEXICON = {
    "流域/河段": ["yangtze", "heishui", "qingjiang", "jinsha", "长江", "黑水河", "清江", "金沙江", "流域"],
    "压力因子": ["dam", "reservoir", "pollution", "microplastic", "climate", "eutrophication",
                "拆坝", "水库", "污染", "新污染物", "气候变化", "富营养化"],
    "生态响应": ["fish", "algal bloom", "biodiversity", "sturgeon", "habitat",
                "鱼类", "水华", "生物多样性", "中华鲟", "生境"],
    "研究方法": ["machine learning", "physics-informed", "model", "remote sensing", "monitoring",
                "机器学习", "物理引导", "模型", "遥感", "监测"],
}

def knowledge_graph(papers):
    """共现图谱：连线只连同一篇文献内共同出现的相邻列概念，线宽=共现次数。"""
    counts = {cat: collections.Counter() for cat in GRAPH_LEXICON}
    cooc = collections.Counter()
    cats = list(GRAPH_LEXICON)
    for p in papers:
        text = ((p.get("title") or "") + " " + (p.get("abstract") or "")).lower()
        present = []
        for cat in cats:
            hits = [t for t in GRAPH_LEXICON[cat] if t.lower() in text]
            for t in hits:
                counts[cat][t] += 1
            present.append(hits)
        for ci in range(3):
            for a in present[ci]:
                for b in present[ci + 1]:
                    cooc[((cats[ci], a), (cats[ci + 1], b))] += 1
    col_w, row_h, top = 240, 34, 46
    max_rows = max((len(counts[c]) for c in cats), default=1) or 1
    w, h = col_w * 4, top + max_rows * row_h + 16
    colors = ["#0f766e", "#b45309", "#be185d", "#4338ca"]
    svg = [f'<svg viewBox="0 0 {w} {h}" style="width:100%;background:#fff;border:1px solid #d8e4de;border-radius:10px">']
    positions = {}
    for ci, cat in enumerate(cats):
        x = ci * col_w + col_w // 2
        svg.append(f'<text x="{x}" y="26" text-anchor="middle" font-size="15" font-weight="700" fill="{colors[ci]}">{cat}</text>')
        for ri, (term, n) in enumerate(counts[cat].most_common()):
            y = top + ri * row_h + 16
            positions[(cat, term)] = (x, y)
            svg.append(f'<circle cx="{x}" cy="{y}" r="{min(16, 6 + n)}" fill="{colors[ci]}" opacity="0.75"/>'
                       f'<text x="{x}" y="{y + 30}" text-anchor="middle" font-size="12">{html.escape(term)} ({n})</text>')
    for (a, b), n in cooc.items():
        if a in positions and b in positions:
            x, y = positions[a]; x2, y2 = positions[b]
            svg.append(f'<line x1="{x+14}" y1="{y}" x2="{x2-14}" y2="{y2}" stroke="#94a3b8" '
                       f'stroke-width="{min(5, n)}" opacity="0.55"><title>共现 {n} 篇</title></line>')
    svg.append("</svg>")
    return "".join(svg), {c: dict(counts[c]) for c in cats}

def bibtex(papers):
    out = []
    for i, p in enumerate(papers):
        key = (p.get("doi") or f"paper{i}").replace("/", "_").replace(".", "_")
        out.append(f"@article{{{key},\n  title={{{p.get('title','')}}},\n"
                   f"  author={{{p.get('authors','')}}},\n  journal={{{p.get('journal','')}}},\n"
                   f"  year={{{p.get('year') or ''}}},\n  doi={{{p.get('doi','')}}}\n}}")
    return "\n\n".join(out)

def gbt7714(papers):
    return "\n".join(f"[{i+1}] {p.get('authors','')}. {p.get('title','')}[J]. "
                     f"{p.get('journal','')}, {p.get('year') or ''}. DOI:{p.get('doi','')}"
                     for i, p in enumerate(papers))
