"""采集器：Crossref（主力，免费无 key）+ OpenAlex（可选 key）+ 顶刊 ISSN 监控。
只收集公开元数据与摘要，遵守限速。
顶刊政策（2026-12-27 用户定）：顶刊全收、不设关键词过滤——顶刊不是工具性
读物，用户要全面领会顶刊为什么选这些话题讨论，故按刊拉最新全量入库。"""
import html, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from ..core import ROOT, load_local, is_top_journal, is_core_journal, top_journals, http_open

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
    # rows=100 带摘要时响应可达数 MB，易被中间链路截断（IncompleteRead）：
    # 请求 gzip 压缩并对截断/断连重试，实测 2026-12-27 顶刊全量拉取必需
    import gzip, http.client
    last = None
    for attempt in range(4):
        try:
            with _SEM:
                _throttle()
                headers = dict(UA); headers["Accept-Encoding"] = "gzip"
                req = urllib.request.Request(url, headers=headers)
                with http_open(req, timeout=30) as r:
                    raw = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429 or attempt == 3: raise
            retry = e.headers.get("Retry-After") if e.headers else None
            time.sleep(float(retry) if retry and str(retry).isdigit() else 2 ** attempt * 2)
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException,
                ConnectionError) as e:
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
        # 顶刊全收：方向检索命中的顶刊文章不设关键词门槛
        if not top:
            # D-1 质量优先：普通期刊须过核心刊名白名单且命中≥2关键词；中文文献≥2硬门槛
            if len(hits) < 2 or not is_core_journal(p.get("journal"), p.get("issn")):
                continue
        p["score"] = sum(2 if k in p["title"].lower() else 1 for k in hits) + (10 if top else 0)
        p["hit_reason"] = "、".join(hits) or (f"顶刊全收：{p['journal']}" if top else "")
        if hits and top:
            p["hit_reason"] += f"；顶刊：{p['journal']}"
        p["directions"] = [direction["id"]]
        kept.append(p)
    return sorted(kept, key=lambda x: -x["score"]), errors

TOP_STATE = os.path.join(ROOT, "data", "top_state.json")
_TIER_SCORE = {"综合": 15, "子刊": 12, "领域顶刊": 10}

def _load_top_state():
    try:
        return json.load(open(TOP_STATE, encoding="utf-8"))
    except Exception:
        return {}

def _save_top_state(state):
    os.makedirs(os.path.dirname(TOP_STATE), exist_ok=True)
    tmp = TOP_STATE + ".tmp"
    json.dump(state, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, TOP_STATE)

def crossref_journal_latest(issn, since, rows=10):
    """按 ISSN 直拉该刊最新文章（不带 query.title，避免相关性排序漏掉新文）。
    分页拉取（每页 50）：rows=100 带摘要的单响应达数 MB，易被链路截断
    （2026-12-27 实测 IncompleteRead），分页后单请求体积小、成功率高。"""
    items, offset, page = [], 0, 50
    use_works = False
    while len(items) < rows:
        params = {"rows": min(page, rows - len(items)), "offset": offset,
                  "sort": "published", "order": "desc",
                  "select": "DOI,title,author,container-title,published,published-online,abstract,URL,ISSN",
                  "filter": f"from-pub-date:{since},until-pub-date:{time.strftime('%Y-%m-%d')},type:journal-article"}
        if use_works:
            params["filter"] += f",issn:{issn}"
            url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
        else:
            url = f"https://api.crossref.org/journals/{urllib.parse.quote(issn)}/works?" + urllib.parse.urlencode(params)
        try:
            batch = _get(url)["message"]["items"]
        except urllib.error.HTTPError as e:
            if e.code == 404 and not use_works:
                # 部分中文刊未在 Crossref 注册期刊实体（/journals 404），改走 issn 过滤
                use_works = True
                continue
            raise
        items += batch
        if len(batch) < params["rows"]:
            break
        offset += len(batch)
    return [_crossref_item(it, "top-journal") for it in items]

def collect_top_journals(keywords=None, since=None, rows=10):
    """顶刊雷达：全部顶刊按 ISSN 增量拉最新、全收不设关键词过滤。
    keywords/since 参数保留兼容旧调用，已不使用：起始日取每刊上次采集日
    （data/top_state.json），但窗口最多回溯 7 天、每刊最多最新 10 篇
    （2026-12-27 用户定：雷达重在“新”不在“全”，控制量与耗时）。
    返回 (papers, errors)，
    papers 按 DOI 去重；单刊失败跳过并记录，不推进该刊状态。"""
    monitored, seen = [], set()
    for tier, name, issn in top_journals():
        key = (issn or "").strip().upper()
        if key and key not in seen:
            seen.add(key); monitored.append((tier, name, issn.strip()))
    if not monitored:
        monitored = [("综合", n, i) for n, i in TOP_JOURNALS.items()]
    state = _load_top_state()
    today = time.strftime("%Y-%m-%d")
    default_since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))

    def run(entry):
        tier, name, issn = entry
        start = max(state.get(issn.upper()) or default_since, default_since)  # 窗口封顶 7 天
        papers = []
        try:
            items = crossref_journal_latest(issn, start, rows=rows)
        except Exception as e:
            raise RuntimeError(f"{name}({issn}): {e}")
        for p in items:
            if not p["title"]:
                continue
            if re.search(r"publisher correction|correction to|corrigendum|erratum|^correction$|retraction", p["title"], re.I):
                continue
            if not p["journal"]:
                p["journal"] = name
            if not p["issn"]:
                p["issn"] = issn
            p["score"] = _TIER_SCORE.get(tier, 10)
            p["hit_reason"] = f"顶刊全收：{name}"
            p["directions"] = ["top"]
            papers.append(p)
        return entry, papers

    out, errors, done = {}, [], {}
    with ThreadPoolExecutor(max_workers=3) as ex:  # 并发≤3，另有全局信号量+节流
        for fut in [ex.submit(run, e) for e in monitored]:
            try:
                (tier, name, issn), papers = fut.result()
            except Exception as e:
                errors.append(str(e)); continue
            done[issn.upper()] = today
            for p in papers:
                out[p["doi"] or p["title"]] = p
    if done:
        state.update(done)
        try:
            _save_top_state(state)
        except Exception as e:
            errors.append(f"top_state 保存失败: {e}")
    return sorted(out.values(), key=lambda x: x.get("date") or "", reverse=True), errors


def fill_abstracts_openalex(papers, max_batches=None):
    """用 OpenAlex 按 DOI 批量补全缺失摘要（需 key）。"""
    key = load_local().get("openalex_key") or ""
    missing = [p for p in papers if not p.get("abstract") and p.get("doi")]
    if not key or not missing:
        return 0
    filled = 0
    if max_batches is not None:
        missing = missing[:max_batches * 25]  # 限批：OpenAlex 慢时不串行堵住采集请求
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
