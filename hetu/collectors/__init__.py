"""采集器：Crossref（主力，免费无 key）+ OpenAlex（可选 key）+ 顶刊 ISSN 监控。
只收集公开元数据与摘要，遵守限速。"""
import html, json, re, threading, time, urllib.error, urllib.parse, urllib.request
from ..core import load_local, is_top_journal, is_core_journal, top_journals

UA = {"User-Agent": "HetuWorkbench/1.1 (local research tool)"}
# Crossref 礼貌池并发上限 3、3 次/秒：全局信号量 + 节流，避免 429 丢方向
_SEM = threading.Semaphore(3)
_LAST = [0.0]; _LOCK = threading.Lock()
def _throttle():
    with _LOCK:
        wait = _LAST[0] + 0.34 - time.time()
        if wait > 0: time.sleep(wait)
        _LAST[0] = time.time()
TOP_JOURNALS = {  # 顶刊热点监控（Crossref ISSN 通道，替代爬官网）
    "Nature": "0028-0836", "Science": "0036-8075",
    "Nature Communications": "2041-1723", "Nature Climate Change": "1758-678X",
    "Nature Water": "2731-6084", "Science Advances": "2375-2548",
}

def _get(url):
    last = None
    for attempt in range(4):
        try:
            with _SEM:
                _throttle()
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429 or attempt == 3: raise
            retry = e.headers.get("Retry-After") if e.headers else None
            time.sleep(float(retry) if retry and str(retry).isdigit() else 2 ** attempt * 2)
        except (TimeoutError, urllib.error.URLError) as e:
            last = e
            if attempt == 3: raise
            time.sleep(2 ** attempt * 2)
    raise last

def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def _crossref_item(it, source):
    date = ""
    for k in ("published", "published-online", "issued"):
        try:
            p = it[k]["date-parts"][0]
            date = "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate(p)); break
        except Exception:
            pass
    authors = ", ".join(f"{a.get('family','')} {a.get('given','')}".strip()
                        for a in it.get("author", [])[:8])
    return {"doi": it.get("DOI", ""), "title": _clean((it.get("title") or [""])[0]),
            "authors": authors, "journal": _clean((it.get("container-title") or [""])[0]), "issn": (it.get("ISSN") or [""])[0],
            "year": int(date[:4]) if date[:4].isdigit() else None, "date": date,
            "abstract": _clean(it.get("abstract", "")),
            "url": it.get("URL", ""), "source": source}

def crossref_search(query, rows=25, since=None, issn=None):
    params = {"query.title": query, "rows": rows,
              "select": "DOI,title,author,container-title,published,published-online,abstract,URL,ISSN"}
    filt = ["type:journal-article", f"until-pub-date:{time.strftime('%Y-%m-%d')}"]
    if since: filt.append(f"from-pub-date:{since}")
    if issn: filt.append(f"issn:{issn}")
    params["filter"] = ",".join(filt)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    return [_crossref_item(it, "crossref") for it in _get(url)["message"]["items"]]

def openalex_search(query, rows=25, since=None):
    key = load_local().get("openalex_key", "")
    params = {"search": query, "per-page": rows, "sort": "publication_date:desc"}
    if since: params["filter"] = f"from_publication_date:{since}"
    if key: params["api_key"] = key
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    out = []
    for w in _get(url).get("results", []):
        inv = w.get("abstract_inverted_index") or {}
        words = sorted(((i, word) for word, idxs in inv.items() for i in idxs))
        out.append({"doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                    "title": w.get("title") or "",
                    "authors": ", ".join(a["author"]["display_name"] for a in w.get("authorships", [])[:8]),
                    "journal": _clean(((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")),
                    "issn": ((w.get("primary_location") or {}).get("source") or {}).get("issn_l", ""),
                    "year": w.get("publication_year"), "date": w.get("publication_date", ""),
                    "abstract": " ".join(word for _, word in words),
                    "url": w.get("doi") or "", "source": "openalex"})
    return out

def collect_direction(direction, since, rows=25):
    """按方向检索式采集，关键词命中打分。返回 (papers, errors)。"""
    papers, errors = {}, []
    for q in direction.get("queries_en", []):
        fns = [(crossref_search, "crossref")]
        if load_local().get("openalex_key"):
            fns.append((openalex_search, "openalex"))
        for fn, name in fns:
            try:
                for p in fn(q, rows=rows, since=since):
                    if p["title"]:
                        papers[p["doi"] or p["title"]] = p
            except Exception as e:
                errors.append(f"{name}: {e}")
            time.sleep(0.4)
    kws = [k.lower() for k in direction.get("keywords", [])]
    kept = []
    for p in papers.values():
        if re.search(r"publisher correction|correction to|corrigendum|erratum|^correction$|retraction", p["title"], re.I):
            continue
        text = (p["title"] + " " + p["abstract"]).lower()
        hits = [k for k in kws if k in text]
        top = is_top_journal(p.get("journal"), p.get("issn"))
        if top and not hits:
            continue
        if not top:
            # D-1 质量优先：普通期刊须过核心刊名白名单且命中≥2关键词；中文文献≥2硬门槛
            if len(hits) < 2 or not is_core_journal(p.get("journal"), p.get("issn")):
                continue
        p["score"] = sum(2 if k in p["title"].lower() else 1 for k in hits) + (10 if top else 0)
        p["hit_reason"] = "、".join(hits) + (f"；顶刊：{p['journal']}" if top else "")
        p["directions"] = [direction["id"]]
        kept.append(p)
    return sorted(kept, key=lambda x: -x["score"]), errors

def collect_top_journals(keywords, since, rows=40):
    """顶刊热点：Nature/Science 等按 ISSN 拉新文，关键词筛相关。"""
    out, errors = [], []
    monitored = [(name, issn) for _, name, issn in top_journals() if issn][:12] or list(TOP_JOURNALS.items())
    for journal, issn in monitored:
        try:
            for p in crossref_search(" ".join(keywords[:6]), rows=rows, since=since, issn=issn):
                text = (p["title"] + " " + p["abstract"]).lower()
                hits = [k for k in keywords if k.lower() in text]
                if hits:
                    p["score"] = 10 + len(hits); p["source"] = "top-journal"
                    p["directions"] = ["top"]; out.append(p)
        except Exception as e:
            errors.append(f"{journal}: {e}")
        time.sleep(0.4)
    return out, errors


def fill_abstracts_openalex(papers):
    """用 OpenAlex 按 DOI 批量补全缺失摘要（需 key）。"""
    key = load_local().get("openalex_key") or ""
    missing = [p for p in papers if not p.get("abstract") and p.get("doi")]
    if not key or not missing:
        return 0
    filled = 0
    for i in range(0, len(missing), 25):
        batch = missing[i:i+25]
        params = {"filter": "doi:" + "|".join(p["doi"] for p in batch),
                  "per-page": 25, "api_key": key,
                  "select": "doi,abstract_inverted_index"}
        try:
            data = _get("https://api.openalex.org/works?" + urllib.parse.urlencode(params))
        except Exception:
            continue
        by_doi = {}
        for w in data.get("results", []):
            inv = w.get("abstract_inverted_index") or {}
            words = sorted(((j, word) for word, idxs in inv.items() for j in idxs))
            by_doi[(w.get("doi") or "").replace("https://doi.org/", "").lower()] = " ".join(x for _, x in words)
        for p in batch:
            ab = by_doi.get(p["doi"].lower())
            if ab:
                p["abstract"] = ab; filled += 1
    return filled
