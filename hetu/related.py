"""F6-8a 相关文献数据层：仅收藏文献，OpenAlex works 的 references / cited_by 各 top 20。
静默降级：无 key 或请求失败不抛错、不阻断页面，状态经 hetu.status 通道可见。
OpenAlex 抓取走 core.http_open（禁用代理）；本模块函数接受 fetcher 注入便于 mock 测试。"""
import time, urllib.parse
from . import core, status

TOP_N = 20
FRESH_DAYS = 30
KINDS = ("references", "cited_by")
_BASE = "https://api.openalex.org/works"


def _now_str(now=None):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))


def _load_key():
    return core.load_local().get("openalex_key") or ""


def _report(**fields):
    status.update("related", **fields)


def _oa_get(url, key):
    """OpenAlex 轻量 GET：沿用 collectors 的请求方式，返回解析后的 JSON。"""
    import json
    if key:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}api_key={urllib.parse.quote(key)}"
    import urllib.request
    request = urllib.request.Request(url, headers={"User-Agent": "HetuWorkbench/1.1 (local research tool)"})
    with core.http_open(request, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _work_by_doi(doi, key):
    # OpenAlex work 路径：/works/https://doi.org/{doi}，select 只要所需字段
    return _oa_get(f"{_BASE}/https://doi.org/{urllib.parse.quote(doi, safe='/:')}"
                   "?select=id,referenced_works,cited_by_api_url,doi", key)


def _summarize(w):
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    return {"doi": (w.get("doi") or "").replace("https://doi.org/", ""),
            "title": w.get("title") or "", "journal": src.get("display_name") or "",
            "year": w.get("publication_year")}


def _fetch_references(doi, key):
    work = _work_by_doi(doi, key)
    ids = (work.get("referenced_works") or [])[:TOP_N]
    if not ids:
        return []
    q = urllib.parse.urlencode({"filter": "openalex_id:" + "|".join(ids),
                                "per-page": TOP_N,
                                "select": "doi,title,publication_year,primary_location"})
    by_id = {w.get("id"): _summarize(w) for w in _oa_get(f"{_BASE}?{q}", key).get("results", [])}
    return [by_id[i] for i in ids if i in by_id]


def _fetch_cited_by(doi, key):
    work = _work_by_doi(doi, key)
    url = work.get("cited_by_api_url") or ""
    if not url:
        return []
    sep = "&" if "?" in url else "?"
    q = f"per-page={TOP_N}&sort=publication_year:desc&select=doi,title,publication_year,primary_location"
    return [_summarize(w) for w in _oa_get(f"{url}{sep}{q}", key).get("results", [])[:TOP_N]]


def _default_fetch(kind, doi, key):
    return _fetch_references(doi, key) if kind == "references" else _fetch_cited_by(doi, key)


def _fresh(c, pid, kind, now):
    row = c.execute("SELECT MAX(fetched_at) AS m FROM paper_links WHERE pid=? AND kind=?",
                    (pid, kind)).fetchone()
    if not row or not row["m"]:
        return False
    try:
        t = time.mktime(time.strptime(row["m"], "%Y-%m-%d %H:%M"))
    except ValueError:
        return False
    return (now - t) < FRESH_DAYS * 86400


def _store(c, pid, kind, items, now):
    c.execute("DELETE FROM paper_links WHERE pid=? AND kind=?", (pid, kind))
    fetched = _now_str(now)
    for it in items:
        c.execute("INSERT INTO paper_links(pid,other_doi,other_title,other_journal,other_year,kind,via,fetched_at)"
                  " VALUES(?,?,?,?,?,?,?,?)",
                  (pid, it.get("doi") or None, it.get("title") or "", it.get("journal") or "",
                   it.get("year"), kind, "openalex", fetched))
    c.commit()


def collect_related(c, fetcher=None, key_loader=None, now=None, report=None):
    """收藏文献相关文献抓取。返回统计 dict；无 key / 失败均静默，状态写入 related 通道。"""
    fetch = fetcher or _default_fetch
    get_key = key_loader or _load_key
    do_report = report if report is not None else _report
    now = time.time() if now is None else now
    stats = {"done": 0, "skipped": 0, "failed": 0, "total": 0, "last_error": ""}
    key = get_key()
    favs = c.execute("SELECT id, doi FROM papers WHERE COALESCE(fav,0)=1").fetchall()
    stats["total"] = len(favs) * len(KINDS)
    do_report(state="running", done=0, total=stats["total"], skipped=0, failed=0, last_error="")
    if not key:
        stats["skipped"] = stats["total"]
        stats["last_error"] = "no openalex_key"
        do_report(state="done", done=0, total=stats["total"], skipped=stats["skipped"],
                  failed=0, last_error=stats["last_error"])
        return stats
    for row in favs:
        if not row["doi"]:
            stats["skipped"] += len(KINDS)
            continue
        for kind in KINDS:
            if _fresh(c, row["id"], kind, now):
                stats["skipped"] += 1
                continue
            try:
                items = fetch(kind, row["doi"], key)
                if kind == "cited_by":
                    items = sorted(items, key=lambda x: (x.get("year") or 0), reverse=True)
                _store(c, row["id"], kind, items[:TOP_N], now)
                stats["done"] += 1
            except Exception as e:
                stats["failed"] += 1
                stats["last_error"] = f"{kind} {row['doi']}: {e}"
            do_report(state="running", done=stats["done"], total=stats["total"],
                      skipped=stats["skipped"], failed=stats["failed"], last_error=stats["last_error"])
    do_report(state="done", done=stats["done"], total=stats["total"],
              skipped=stats["skipped"], failed=stats["failed"], last_error=stats["last_error"])
    return stats
