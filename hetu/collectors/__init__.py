"""采集器：Crossref（主力，免费无 key）+ OpenAlex（可选 key）+ 顶刊 ISSN 监控。
只收集公开元数据与摘要，遵守限速。"""
import json, re, time, urllib.parse, urllib.request
from ..core import load_local

UA = {"User-Agent": "HetuWorkbench/0.1 (local research tool; mailto:user@example.com)"}
TOP_JOURNALS = {  # 顶刊热点监控（Crossref ISSN 通道，替代爬官网）
    "Nature": "0028-0836", "Science": "0036-8075",
    "Nature Communications": "2041-1723", "Nature Climate Change": "1758-678X",
    "Nature Water": "2731-6084", "Science Advances": "2375-2548",
}

def _get(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            if attempt == 2 or "429" not in str(e):
                raise
            time.sleep(3 * (attempt + 1))

def _clean(s):
    return re.sub(r"<[^>]+>", " ", s or "").replace("\n", " ").strip()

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
            "authors": authors, "journal": (it.get("container-title") or [""])[0],
            "year": int(date[:4]) if date[:4].isdigit() else None, "date": date,
            "abstract": _clean(it.get("abstract", "")),
            "url": it.get("URL", ""), "source": source}

def crossref_search(query, rows=25, since=None, issn=None):
    params = {"query.bibliographic": query, "rows": rows, "mailto": "hetu-workbench@example.com",
              "select": "DOI,title,author,container-title,published,published-online,abstract,URL"}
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
                    "journal": ((w.get("primary_location") or {}).get("source") or {}).get("display_name", ""),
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
    for p in papers.values():
        text = (p["title"] + " " + p["abstract"]).lower()
        p["score"] = sum(2 if k in p["title"].lower() else 1 for k in kws if k in text)
        p["directions"] = [direction["id"]]
    return sorted(papers.values(), key=lambda x: -x["score"]), errors

def collect_top_journals(keywords, since, rows=40):
    """顶刊热点：Nature/Science 等按 ISSN 拉新文，关键词筛相关。"""
    out, errors = [], []
    for journal, issn in TOP_JOURNALS.items():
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
