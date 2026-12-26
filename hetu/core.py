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
    c = sqlite3.connect(DB, timeout=10); c.row_factory = sqlite3.Row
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
    CREATE VIRTUAL TABLE IF NOT EXISTS papers_fts USING fts5(title, abstract, journal, tokenize='trigram');
    CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, ts TEXT, note TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(papers)")]
    for col, ddl in [("fav","INTEGER DEFAULT 0"),("feedback","INTEGER DEFAULT 0"),
                     ("summary","TEXT DEFAULT ''"),("issn","TEXT DEFAULT ''"),
                     ("hidden","INTEGER DEFAULT 0"),("fav_at","TEXT DEFAULT ''")]:
        if col not in cols:
            c.execute(f"ALTER TABLE papers ADD COLUMN {col} {ddl}")
    # D-1 静默迁移：存量低质（score=0 且非收藏）打 hidden，不进榜单/检索，不物理删
    c.execute("UPDATE papers SET hidden=1 WHERE COALESCE(score,0)=0 AND COALESCE(fav,0)=0")
    c.commit()
    return c

def norm_journal(j):
    return re.sub(r"\s+", " ", html.unescape(j or "").replace("\n", " ")).strip().lower()

def upsert(c, p):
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
        pid = c.execute("""INSERT INTO papers(doi,title,authors,journal,year,date,abstract,url,source,directions,score,fetched_at,issn,hidden)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", vals).lastrowid
    c.execute("DELETE FROM papers_fts WHERE rowid=?", (pid,))
    c.execute("INSERT INTO papers_fts(rowid,title,abstract,journal) VALUES(?,?,?,?)",
              (pid, p.get("title",""), p.get("abstract",""), p.get("journal","")))
    return pid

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
    return any(j == norm_journal(name) or (issn and issn == (i or "").upper())
               for name, i in core_journals())
