"""F6-10a 跨源去重·入库反查合并：arXiv 预印本与期刊正式版 DOI/标题都不同，
DOI UNIQUE 与标题归一去重覆盖不了。入库时无 DOI 或 DOI 未命中库内记录时，
用 OpenAlex 反查一次（search 标题 + 客户端严格匹配：标题归一、年份差≤1、首作者姓氏一致），
命中库内同一 work 的既有记录则合并到既有 pid，不新插行。

静默降级：无 key、网络失败、反查无命中时一律走原 upsert 路径，不阻断；
命中状态经 hetu.status 通道「dedup」任务上报 processed/merged/skipped/last_error。
反查节流：进程内按 (归一标题, 年) 缓存结果，同批重复标题只外呼一次；单条仅一次，失败不重试。
外呼走 core.http_open（禁代理）；fetcher / key_loader / reporter 可注入便于 mock 测试。
"""
import json, re, threading, time, urllib.parse, urllib.request
from . import core, status

_OA_BASE = "https://api.openalex.org/works"
_cache = {}
_cache_lock = threading.Lock()
YEAR_TOL = 1  # 预印本与正式版发表年份可差 1 年


def _load_key():
    return core.load_local().get("openalex_key") or ""


def _report(**fields):
    status.update("dedup", **fields)


def _oa_get(url, key):
    if key:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}api_key={urllib.parse.quote(key)}"
    req = urllib.request.Request(url, headers={"User-Agent": "HetuWorkbench/1.1 (local research tool)"})
    with core.http_open(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _norm_title(title):
    return re.sub(r"\W+", "", (title or "").lower())


def _first_surname(authors):
    """作者字符串首作者姓氏（粗口径）：取第一个分隔符前的最后一个词。"""
    first = re.split(r"[,;]\s*| and ", (authors or "").strip(), maxsplit=1)[0].strip()
    parts = first.replace(",", " ").split()
    return parts[-1].lower() if parts else ""


def _matches(p, w):
    """候选与 OpenAlex work 是否同一篇：标题归一相等、年份差≤1、首作者姓氏一致。"""
    if _norm_title(p.get("title")) != _norm_title(w.get("title")):
        return False
    y = p.get("year") or w.get("publication_year")
    if not y or abs((y or 0) - (w.get("publication_year") or 0)) > YEAR_TOL:
        return False
    auth = w.get("authorships") or []
    if not auth:
        return False
    surname = _first_surname(p.get("authors"))
    if not surname:
        return False
    return surname in (auth[0].get("author") or {}).get("display_name", "").lower()


def _default_fetch(p, key):
    """OpenAlex search 标题反查：实测 search 召回宽（数万条），故客户端严格匹配取唯一命中，
    不用 filter=title.search（实测与 search 同样返回同题相关文，无法单独定 work）。
    select 只取匹配所需字段。"""
    q = urllib.parse.urlencode({"search": p.get("title") or "", "per-page": 10,
                                "select": "id,doi,title,publication_year,authorships"})
    data = _oa_get(f"{_OA_BASE}?{q}", key)
    hits = [w for w in data.get("results", []) if _matches(p, w)]
    if len(hits) != 1:
        return None  # 0 或多于 1 个命中：不合并，保守走原路径
    w = hits[0]
    return {"id": w.get("id"), "doi": (w.get("doi") or "").replace("https://doi.org/", "")}


def lookup(c, p, fetcher=None, key_loader=None, report=None):
    """入库反查：返回命中的库内既有 pid（合并目标），无命中/静默降级时返回 None。

    仅在「无 DOI 或 DOI 未命中库内记录」时由 core.upsert 调用；缓存键 (归一标题, 年)。
    """
    fetch = fetcher or _default_fetch
    get_key = key_loader or _load_key
    do_report = report if report is not None else _report
    title_norm = _norm_title(p.get("title"))
    if not title_norm:
        return None
    cache_key = (title_norm, p.get("year") or 0)
    with _cache_lock:
        if cache_key in _cache:
            return _resolve(c, _cache[cache_key], do_report)
        else:
            hit = None
    key = get_key()
    if not key:
        do_report(state="done", skipped=1, last_error="no openalex_key")
        return None
    try:
        hit = fetch(p, key)
    except Exception as e:
        do_report(state="done", skipped=1, last_error=f"lookup failed: {e}")
        return None  # 失败不重试、不阻断
    with _cache_lock:
        _cache[cache_key] = hit or False
    return _resolve(c, hit, do_report)


def _resolve(c, hit, do_report):
    """反查结果 → 库内既有 pid：仅当该 work 的 DOI（或归一标题）已有库内记录才合并；
    无库内记录不新插，返回 None 走原路径。"""
    if not hit:
        do_report(state="done", skipped=1, last_error="")
        return None
    if hit.get("doi"):
        row = c.execute("SELECT id FROM papers WHERE doi=?", (hit["doi"].lower(),)).fetchone()
        if row:
            do_report(state="done", merged=1, last_error="")
            return row["id"]
    # 无 DOI 的 work 命中：以归一标题键在库内找（与 upsert 无 DOI 键口径一致）
    key_title = "title:" + _norm_title(hit.get("title") or "")[:80]
    if key_title.startswith("title:") and len(key_title) > 6:
        row = c.execute("SELECT id FROM papers WHERE doi=?", (key_title,)).fetchone()
        if row:
            do_report(state="done", merged=1, last_error="")
            return row["id"]
    do_report(state="done", skipped=1, last_error="")
    return None


def reset_cache():
    """测试用：清空进程内反查缓存。"""
    with _cache_lock:
        _cache.clear()
