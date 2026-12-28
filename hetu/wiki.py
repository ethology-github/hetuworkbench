"""文献 wiki：收藏满 20 篇自动编译为 markdown vault（LLM Wiki 式）。
结构：data/wiki/index.md 总览 + 概念/主题页（[[双链]]，每条标 DOI）。
有模型 key 用模型编译概念页结论，无 key 规则聚类降级（方向/关键词聚类+文献卡片）。
触发：收藏≥20 且首次达标，或距上次生成新增收藏≥5。"""
import collections, json, os, re, time
from . import core

WIKI_DIR = os.path.join(core.ROOT, "data", "wiki")
STATE = os.path.join(core.ROOT, "data", "wiki_state.json")
THRESHOLD, REGEN_NEW = 20, 5

def _state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}

def favorites(c):
    return [dict(r) for r in c.execute(
        "SELECT * FROM papers WHERE fav=1 ORDER BY COALESCE(fav_at,fetched_at) DESC")]

def status(c):
    favs = favorites(c)
    st = _state()
    new_since = len([p for p in favs if p["id"] not in set(st.get("fav_ids", []))]) if st else len(favs)
    return {"fav_count": len(favs), "generated_at": st.get("generated_at", ""),
            "pages": st.get("pages", []), "new_since": new_since,
            "mode": st.get("mode", ""), "threshold": THRESHOLD}

def should_generate(c):
    s = status(c)
    return s["fav_count"] >= THRESHOLD and (not s["generated_at"] or s["new_since"] >= REGEN_NEW)

def _slug(name):
    return re.sub(r"[^\w\u4e00-\u9fff-]+", "-", name.strip()).strip("-") or "concept"

def _clusters(favs):
    """规则聚类：方向簇 + 标题关键词簇（≥2 篇），上限 12 个概念。"""
    dir_name = {d["id"]: d["name"] for d in core.load_directions()}
    clusters = collections.OrderedDict()
    for p in favs:
        for d in (p.get("directions") or "").split(","):
            if d in dir_name:
                clusters.setdefault(dir_name[d], []).append(p)
    from .tools import bibliometrics
    for kw, _ in bibliometrics(favs)["keywords"][:15]:
        hits = [p for p in favs if kw in (p["title"] or "").lower()]
        if len(hits) >= 2 and kw not in clusters:
            clusters[kw] = hits
    return dict(list(clusters.items())[:12]) or {"收藏文献": favs}

def _paper_line(p):
    doi = p.get("doi") or ""
    doi = "" if doi.startswith("title:") else doi
    note = p.get("summary") or (p.get("abstract") or "")[:160]
    return (f"- **{p['title']}**（{p.get('journal') or ''}, {p.get('year') or ''}）"
            + (f" DOI: {doi}" if doi else "（无 DOI）")
            + (f"\n  - {note}" if note else ""))

def generate(c, force=False):
    """编译 wiki vault。返回 status dict；未达标且非 force 时不生成。
    F6-5：编译过程写 data/status.json（running/done/error），异常不再静默。"""
    favs = favorites(c)
    if not force and not should_generate(c):
        return status(c)
    if not favs:
        return status(c)
    from . import status as task_status
    task_status.update("wiki", state="running", last_error="")
    try:
        r = _generate_run(c, favs)
    except Exception as e:
        task_status.update("wiki", state="error", last_error=str(e))
        raise
    task_status.update("wiki", state="done", last_error="")
    return r

def _generate_run(c, favs):
    from . import model
    clusters = _clusters(favs)
    os.makedirs(WIKI_DIR, exist_ok=True)
    # 清掉旧概念页，避免收藏变化后留孤页
    for f in os.listdir(WIKI_DIR):
        if f.endswith(".md"):
            os.remove(os.path.join(WIKI_DIR, f))
    mode = "规则聚类"
    pages = []
    for name, papers in clusters.items():
        slug = _slug(name)
        related = [n for n, ps in clusters.items()
                   if n != name and {p["id"] for p in ps} & {p["id"] for p in papers}]
        body = [f"# {name}", "", f"[[index]] · 本页 {len(papers)} 篇收藏文献。", ""]
        listing = "\n".join(
            f"[{i+1}] {p['title']}（{p.get('journal')}, {p.get('year')}）"
            f" DOI: {p.get('doi') or '无'} {(p.get('abstract') or '')[:400]}"
            for i, p in enumerate(papers))
        compiled = model.chat(
            f"把下列收藏文献编译成 wiki 概念页「{name}」：归纳共识、方法、争议与空白，"
            f"每条结论后标注对应 DOI（原文照抄），不得编造。\n{listing}",
            system="你是文献 wiki 编译助手。只依据给定文献，每条结论标 DOI。")
        if compiled:
            mode = "模型编译"
            body += ["## 编译结论", "", compiled, ""]
        body += ["## 文献", ""] + [_paper_line(p) for p in papers] + [""]
        if related:
            body += ["## 相关概念", ""] + [f"- [[{_slug(n)}|{n}]]" for n in related] + [""]
        open(os.path.join(WIKI_DIR, slug + ".md"), "w", encoding="utf-8").write("\n".join(body))
        pages.append({"name": name, "slug": slug, "count": len(papers)})
    idx = [f"# 文献 wiki 总览", "",
           f"收藏 {len(favs)} 篇 · 概念页 {len(pages)} 个 · 生成于 {time.strftime('%Y-%m-%d %H:%M')} · {mode}",
           "", "## 概念页", ""]
    idx += [f"- [[{p['slug']}|{p['name']}]]（{p['count']} 篇）" for p in pages]
    idx += ["", "## 全部收藏", ""] + [_paper_line(p) for p in favs] + [""]
    open(os.path.join(WIKI_DIR, "index.md"), "w", encoding="utf-8").write("\n".join(idx))
    json.dump({"generated_at": time.strftime("%Y-%m-%d %H:%M"), "pages": pages,
               "fav_ids": [p["id"] for p in favs], "mode": mode},
              open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return status(c)

def maybe_generate(c):
    if should_generate(c):
        return generate(c)
    return status(c)

def search_wiki(terms, limit=5):
    """问答优先层：在 wiki md 中检索，返回 [(页名, 命中行)]。"""
    terms = [t.lower() for t in terms if t]
    if not terms or not os.path.isdir(WIKI_DIR):
        return []
    hits = []
    for f in sorted(os.listdir(WIKI_DIR)):
        if not f.endswith(".md"):
            continue
        text = open(os.path.join(WIKI_DIR, f), encoding="utf-8").read()
        lines = [ln.strip() for ln in text.splitlines()
                 if any(t in ln.lower() for t in terms) and len(ln.strip()) > 8]
        if lines:
            hits.append((f[:-3], lines[:4]))
    return hits[:limit]
