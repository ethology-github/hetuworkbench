"""河图科研工作台核心：本地 SQLite 文献库 + 全文检索。仅标准库。"""
import functools, html, json, os, re, sqlite3, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 外呼一律直连：显式禁用代理，不读系统/环境代理设置
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def http_open(req, timeout=30):
    return _OPENER.open(req, timeout=timeout)
DB = os.path.join(ROOT, "data", "hetu.db")

_INITED = False
def db():
    global _INITED
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10, check_same_thread=False); c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=10000")
    if _INITED:
        return c
    _INITED = True
    c.executescript("""
    CREATE TABLE IF NOT EXISTS papers(
      id INTEGER PRIMARY KEY, doi TEXT UNIQUE, title TEXT, authors TEXT,
      journal TEXT, year INTEGER, date TEXT, abstract TEXT, url TEXT,
      source TEXT, directions TEXT, score REAL DEFAULT 0, fetched_at TEXT);
    CREATE TABLE IF NOT EXISTS paper_links(
      id INTEGER PRIMARY KEY, pid INTEGER NOT NULL, other_doi TEXT,
      other_title TEXT, other_journal TEXT, other_year INTEGER,
      kind TEXT, via TEXT, fetched_at TEXT);
    CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(title, abstract, journal, tokenize='trigram');
    CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, ts TEXT, note TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(papers)")]
    for col, ddl in [("fav","INTEGER DEFAULT 0"),("feedback","INTEGER DEFAULT 0"),
                     ("summary","TEXT DEFAULT ''"),("issn","TEXT DEFAULT ''"),
                     ("hidden","INTEGER DEFAULT 0"),("fav_at","TEXT DEFAULT ''"),
                    ("added_at","TEXT DEFAULT ''"),("summary_zh","TEXT DEFAULT ''"),
                    ("via","TEXT DEFAULT ''")]:  # F6-10a 跨源去重合并来源标注（幂等迁移）
        if col not in cols:
            c.execute(f"ALTER TABLE papers ADD COLUMN {col} {ddl}")
    # added_at 只记首次入库（fetched_at 每次更新都会刷新，不能作时效依据）
    c.execute("UPDATE papers SET added_at=COALESCE(NULLIF(fetched_at,''),?) "
              "WHERE COALESCE(added_at,'')=''", (time.strftime("%Y-%m-%d %H:%M"),))
    # D-1 静默迁移：存量低质（score=0 且非收藏）打 hidden，不进榜单/检索，不物理删
    c.execute("UPDATE papers SET hidden=1 WHERE COALESCE(score,0)=0 AND COALESCE(fav,0)=0")
    c.commit()
    return c

def _dedup_merge(c, p):
    """F6-10a 入库反查合并：无 DOI 或 DOI 未命中库内时，反查同一 work 的既有记录并合并。
    命中返回既有 pid（已合并，不新插行）；未命中/降级返回 None，走原 upsert 路径。
    合并口径：fav/feedback 取较新值（fav_at 判定）、score 取 max、directions 并集、
    摘要只补不删、via 记 openalex、source 追加来源标注。"""
    doi = (p.get("doi") or "").lower().replace("https://doi.org/", "").strip() or None
    if doi and c.execute("SELECT 1 FROM papers WHERE doi=?", (doi,)).fetchone():
        return None  # DOI 已命中：原路径更新，不反查
    from . import dedup
    target = dedup.lookup(c, p)
    if target is None:
        return None
    cur = c.execute("SELECT * FROM papers WHERE id=?", (target,)).fetchone()
    if not cur:
        return None
    journal = re.sub(r"\s+", " ", html.unescape(p.get("journal") or "")).strip()
    old_dirs = [x for x in (cur["directions"] or "").split(",") if x]
    for d in (p.get("directions") or []):
        if d not in old_dirs:
            old_dirs.append(d)
    abstract = p.get("abstract") or cur["abstract"] or ""
    score = max(cur["score"] or 0, p.get("score") or 0)
    fav = cur["fav"] or 0
    fav_at = cur["fav_at"] or ""
    if p.get("fav") and (not fav_at or fav_at < (p.get("fav_at") or "9999")):
        fav, fav_at = 1, p.get("fav_at") or fav_at
    feedback = cur["feedback"] or 0
    if p.get("feedback"):
        feedback = p["feedback"]  # 新值覆盖（±1 口径）
    hidden = 1 if p.get("pending") else (cur["hidden"] or 0)
    if not p.get("pending") and score > 0:
        hidden = 0
    source = (cur["source"] or "") + ("；" if cur["source"] else "") + (p.get("source") or "")
    c.execute("""UPDATE papers SET title=?,authors=?,journal=?,year=?,date=?,abstract=?,
                 url=?,source=?,directions=?,score=?,fetched_at=?,issn=?,hidden=?,
                 fav=?,fav_at=?,feedback=?,via=? WHERE id=?""",
              (p.get("title") or cur["title"], p.get("authors") or cur["authors"],
               journal or cur["journal"], p.get("year") or cur["year"], p.get("date") or cur["date"],
               abstract, p.get("url") or cur["url"], source, ",".join(old_dirs), score,
               time.strftime("%Y-%m-%d %H:%M"), p.get("issn") or cur["issn"], hidden,
               fav, fav_at, feedback, "openalex", target))
    c.execute("DELETE FROM papers_fts WHERE rowid=?", (target,))
    c.execute("INSERT INTO papers_fts(rowid,title,abstract,journal) VALUES(?,?,?,?)",
              (target, p.get("title") or cur["title"], abstract, journal or cur["journal"]))
    c.commit()
    return target


def norm_journal(j):
    return re.sub(r"\s+", " ", html.unescape(j or "").replace("\n", " ")).strip().lower()

def upsert(c, p):
    # F6-10a：无 DOI 或 DOI 未命中库内时，先走 OpenAlex 反查合并（命中则并入既有 pid）
    _merge = _dedup_merge(c, p)
    if _merge is not None:
        return _merge
    doi = (p.get("doi") or "").lower().replace("https://doi.org/", "").strip() or None
    key = doi or ("title:" + re.sub(r"\W+", "", (p.get("title") or "").lower())[:80])
    cur = c.execute("SELECT id, directions, abstract, score, issn, hidden FROM papers WHERE doi=?", (key,)).fetchone()
    p = dict(p); p["journal"] = re.sub(r"\s+", " ", html.unescape(p.get("journal") or "")).strip()
    if cur:  # 合并方向标签，不覆盖；摘要只补不删
        old = [x for x in (cur["directions"] or "").split(",") if x]
        for d in p.get("directions", []):
            if d not in old: old.append(d)
        p["directions"] = old
        if not p.get("abstract") and cur["abstract"]:
            p["abstract"] = cur["abstract"]
    score = p.get("score", 0) or 0
    if cur:
        score = max(cur["score"] or 0, score)  # P0-3：不被直插通道清零
    hidden = 1 if p.get("pending") else 0
    if cur and not p.get("pending"):
        hidden = cur["hidden"] or 0
        if score > 0:
            hidden = 0
    vals = (key, p.get("title",""), p.get("authors",""), p.get("journal",""),
            p.get("year"), p.get("date",""), p.get("abstract",""), p.get("url",""),
            p.get("source",""), ",".join(p.get("directions",[])), score,
            time.strftime("%Y-%m-%d %H:%M"), p.get("issn","") or (cur["issn"] if cur else ""), hidden)
    if cur:
        c.execute("""UPDATE papers SET title=?,authors=?,journal=?,year=?,date=?,abstract=?,url=?,source=?,directions=?,score=?,fetched_at=?,issn=?,hidden=? WHERE doi=?""",
                  vals[1:] + (key,)); pid = cur["id"]
    else:
        pid = c.execute("""INSERT INTO papers(doi,title,authors,journal,year,date,abstract,url,source,directions,score,fetched_at,issn,hidden,added_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        vals + (time.strftime("%Y-%m-%d %H:%M"),)).lastrowid
    c.execute("DELETE FROM papers_fts WHERE rowid=?", (pid,))
    c.execute("INSERT INTO papers_fts(rowid,title,abstract,journal) VALUES(?,?,?,?)",
              (pid, p.get("title",""), p.get("abstract",""), p.get("journal","")))
    return pid

EXPIRY_DAYS = 10
def purge_expired(c, days=EXPIRY_DAYS):
    """雷达求新不求量：未收藏文献入库超 days 天自动退出（含顶刊）；
    收藏永久保留。启动与采集时调用，返回删除数。"""
    cutoff = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - days * 86400))
    ids = [r[0] for r in c.execute(
        "SELECT id FROM papers WHERE COALESCE(fav,0)=0 "
        "AND COALESCE(NULLIF(added_at,''),fetched_at) < ?", (cutoff,))]
    for pid in ids:
        c.execute("DELETE FROM papers_fts WHERE rowid=?", (pid,))
        c.execute("DELETE FROM papers WHERE id=?", (pid,))
    if ids:
        c.commit()
    return len(ids)

def delete_paper(c, pid):
    """「不感兴趣」立即删除该文献（收藏亦删——用户明确点击）。"""
    c.execute("DELETE FROM papers_fts WHERE rowid=?", (pid,))
    n = c.execute("DELETE FROM papers WHERE id=?", (pid,)).rowcount
    c.commit()
    return n

def search(c, q, limit=20):
    q = (q or "").strip()
    if not q: return []
    try:
        rows = c.execute("""SELECT p.* FROM papers_fts f JOIN papers p ON p.id=f.rowid
                            WHERE papers_fts MATCH ? AND COALESCE(p.hidden,0)=0 ORDER BY rank LIMIT ?""",
                         ('"' + q.replace('"','') + '"', limit)).fetchall()
        if rows: return rows
    except sqlite3.Error:
        pass
    terms = [t for t in q.replace("，", " ").split() if len(t) > 1] or [q]
    cond = " OR ".join("(title LIKE ? OR abstract LIKE ?)" for _ in terms)
    args = [x for t in terms for x in (f"%{t}%", f"%{t}%")]
    return c.execute(f"SELECT * FROM papers WHERE COALESCE(hidden,0)=0 AND ({cond}) ORDER BY score DESC, date DESC LIMIT ?",
                     args + [limit]).fetchall()

def load_directions():
    d = os.path.join(ROOT, "config", "directions"); out = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".json"):
            out.append(json.load(open(os.path.join(d, f), encoding="utf-8")))
    return out

def load_local():
    p = os.path.join(ROOT, "config", "local.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return {}


def search_keywords(c, terms, limit=8):
    """多关键词命中数排序检索。返回 (rows, {term: 命中数})。"""
    terms = [t for t in terms if t]
    if not terms: return [], {}
    cond = " OR ".join("(title LIKE ? OR abstract LIKE ?)" for _ in terms)
    args = [x for t in terms for x in (f"%{t}%", f"%{t}%")]
    rows = c.execute(f"SELECT * FROM papers WHERE COALESCE(hidden,0)=0 AND ({cond})", args).fetchall()
    counts = {t: 0 for t in terms}
    scored = []
    for r in rows:
        text = ((r["title"] or "") + " " + (r["abstract"] or "")).lower()
        hits = [t for t in terms if t.lower() in text]
        for t in hits: counts[t] += 1
        if re.search(r"[\u4e00-\u9fff]", (r["title"] or "") + (r["journal"] or "")) and len(hits) < 2:
            continue  # D-1：中文文献须命中≥2关键词才作引用来源
        scored.append((len(hits), r["score"] or 0, r))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [r for _, _, r in scored[:limit]], counts


@functools.lru_cache(maxsize=1)
def top_journals():
    p = os.path.join(ROOT, "config", "journals_top.json")
    if not os.path.exists(p):
        return []
    data = json.load(open(p, encoding="utf-8"))
    return [(t["tier"], j["name"], j.get("issn", ""))
            for t in data.get("tiers", []) for j in t.get("journals", [])]

def is_top_journal(journal, issn=""):
    j = norm_journal(journal)
    issn = (issn or "").strip().upper()
    return any(j == norm_journal(name) or (issn and issn == (i or "").upper())
               for _, name, i in top_journals())

@functools.lru_cache(maxsize=1)
def core_journals():
    p = os.path.join(ROOT, "config", "journals_core.json")
    if not os.path.exists(p):
        return []
    data = json.load(open(p, encoding="utf-8"))
    return [(j.get("name", ""), j.get("issn", "")) for j in data.get("journals", [])]

def is_core_journal(journal, issn=""):
    if is_top_journal(journal, issn):
        return True
    j = norm_journal(journal); issn = (issn or "").strip().upper()
    # 个性化期刊（初始化设置保存）并入收录白名单
    return any(j == norm_journal(name) or (issn and issn == (i or "").upper())
               for name, i in core_journals() + profile_journals())

# ---------- 项目初始化 / 个性化 profile（本地 config/profile.json，不外发） ----------
PROFILE_PATH = os.path.join(ROOT, "config", "profile.json")

def load_profile():
    if os.path.exists(PROFILE_PATH):
        try:
            return json.load(open(PROFILE_PATH, encoding="utf-8"))
        except Exception:
            return {}
    return {}

def profile_exists():
    return os.path.exists(PROFILE_PATH)

def save_profile(profile):
    json.dump(profile, open(PROFILE_PATH, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

def profile_journals():
    return [(j.get("name", ""), j.get("issn", ""))
            for j in load_profile().get("journals", []) if j.get("name")]

# 概念词 -> 期刊名子串（规则推荐用；无模型 key 时的主路径）
_CONCEPTS = [
    (["fish", "fisheries", "sturgeon", "aquatic", "鱼", "水产", "水生"],
     ["fisheries", "hydrobiologia", "aquatic", "水生生物", "水产"]),
    (["water", "hydrology", "hydrological", "river", "reservoir", "dam", "flow",
      "水文", "水利", "河流", "水库", "流域", "生态流量", "调度"],
     ["water", "hydrology", "水利", "水资源", "长江", "河海"]),
    (["ecology", "ecological", "habitat", "biodiversity", "restoration", "生态", "生境", "栖息地", "修复"],
     ["ecology", "ecological", "生态"]),
    (["environment", "pollution", "contaminant", "microplastic", "pfas", "toxic",
      "环境", "污染", "新污染物", "微塑料"],
     ["environment", "pollution", "chemosphere", "hazardous", "环境"]),
    (["algal", "cyanobacteria", "eutrophication", "bloom", "水华", "藻", "富营养"],
     ["hydrobiologia", "aquatic", "湖泊", "水生生物", "ecology"]),
    (["geography", "geomorphology", "land", "地理", "地貌", "土地", "自然资源"],
     ["geograph", "geomorphology", "地理", "自然资源", "地球科学"]),
    (["model", "machine learning", "neural", "physics-informed", "simulation",
      "模型", "机器学习", "模拟", "智能"],
     ["modelling", "modeling", "ecological indicators"]),
    (["climate", "carbon", "气候", "碳"],
     ["climate", "global and planetary"]),
    (["great lakes", "lake", "湖泊"],
     ["great lakes", "湖泊", "hydrobiologia"]),
]

def _tokens(text):
    return [t for t in re.split(r"[^a-z0-9\u4e00-\u9fff]+", (text or "").lower()) if len(t) > 1]

def recommend_journals(specialty, keywords, limit=15):
    """规则推荐：专业+关键词 -> 核心刊候选打分排序。返回 [{name,issn,score,reason}]。
    顶刊为共有必选，不在此列。"""
    text = (specialty or "") + " " + " ".join(keywords or [])
    low = text.lower()
    toks = set(_tokens(text))
    # 与方向配置的契合度：命中方向关键词/名称时，该方向概念加权
    dir_boost = []
    for d in load_directions():
        dk = [k.lower() for k in d.get("keywords", [])]
        if any(k in low for k in dk) or any(t in d.get("name", "") for t in toks if len(t) > 1):
            dir_boost += dk + [d.get("name", "")]
    boost_text = " ".join(dir_boost).lower()
    out = []
    for name, issn in core_journals():
        nlow = name.lower()
        score, reasons = 0, []
        for t in toks:
            if t in nlow:
                score += 3; reasons.append("刊名含「%s」" % t)
        for words, subs in _CONCEPTS:
            hit = [w for w in words if w in low]
            if hit and any(s in nlow for s in subs):
                score += 2 + len(hit); reasons.append("与「%s」相关" % hit[0])
            elif boost_text and any(w in boost_text for w in words) and any(s in nlow for s in subs):
                score += 1; reasons.append("与匹配方向相关")
        if score > 0:
            out.append({"name": name, "issn": issn, "score": score,
                        "reason": "；".join(dict.fromkeys(reasons))})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]
