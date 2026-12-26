"""国自然历史项目辅助：本地项目库 + 学科代码跨年映射 + 批准号反查论文。

数据源说明：结题报告全文 2014 年起在 kd.nsfc.cn 与 nstrs.cn 公开，
但 kd 平台接口有加密保护、无公开 API，本模块不做程序化抓取：
提供官方平台引导检索链接，项目资料由用户在官方平台查询后导入本地库
（粘贴表格/CSV），再做跨年统计与成果反查。"""
import csv, io, json, os, re, urllib.parse, urllib.request
from .core import ROOT, db

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS nsfc_projects(
      id INTEGER PRIMARY KEY, grant_no TEXT UNIQUE, title TEXT, pi TEXT, org TEXT,
      code_raw TEXT, code_norm TEXT, year INTEGER, amount REAL, type TEXT,
      abstract TEXT, report_url TEXT, source TEXT);
    CREATE TABLE IF NOT EXISTS nsfc_outputs(
      id INTEGER PRIMARY KEY, grant_no TEXT, title TEXT, doi TEXT, journal TEXT, year INTEGER);
    """)

def code_map():
    p = os.path.join(ROOT, "config", "nsfc_code_map.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}

def normalize_code(code):
    """归一到二级代码口径，消除 2019-2020 代码调整对跨年统计的影响。"""
    code = (code or "").strip().upper()
    m = code_map()
    if code in m.get("renames", {}):
        code = m["renames"][code]
    if m.get("normalize_to_level2") and len(code) > 5:
        code = code[:5]
    return code

def import_projects(text):
    """导入 CSV/TSV：列序 批准号,项目名称,负责人,依托单位,学科代码,批准年度,金额(万),项目类型,摘要"""
    c = db(); _init(c); n = 0
    delim = "\t" if "\t" in text.splitlines()[0] else ","
    for row in csv.reader(io.StringIO(text), delimiter=delim):
        if len(row) < 2 or not row[0].strip() or row[0].strip() in ("批准号", "项目批准号"):
            continue
        row += [""] * (9 - len(row))
        grant, title, pi, org, code, year, amount, typ, abstract = [x.strip() for x in row[:9]]
        c.execute("""INSERT OR REPLACE INTO nsfc_projects
            (grant_no,title,pi,org,code_raw,code_norm,year,amount,type,abstract,report_url,source)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (grant, title, pi, org, code, normalize_code(code),
             int(year) if year.isdigit() else None,
             float(amount) if re.fullmatch(r"[\d.]+", amount or "") else None,
             typ, abstract, f"https://kd.nsfc.cn/", "import"))
        n += 1
    c.commit(); return n

def stats():
    c = db(); _init(c)
    by_year = c.execute("""SELECT year, COUNT(*) n, ROUND(SUM(amount),1) amt
                           FROM nsfc_projects WHERE year IS NOT NULL GROUP BY year ORDER BY year""").fetchall()
    by_code = c.execute("""SELECT code_norm, COUNT(*) n FROM nsfc_projects
                           WHERE code_norm!='' GROUP BY code_norm ORDER BY n DESC""").fetchall()
    total = c.execute("SELECT COUNT(*) n FROM nsfc_projects").fetchone()["n"]
    names = code_map().get("level2_names", {})
    return {"total": total,
            "by_year": [dict(r) for r in by_year],
            "by_code": [{"code": r["code_norm"], "name": names.get(r["code_norm"], ""), "n": r["n"]}
                        for r in by_code]}

def list_projects(q="", limit=50):
    c = db(); _init(c)
    like = f"%{q}%"
    return [dict(r) for r in c.execute(
        """SELECT * FROM nsfc_projects WHERE title LIKE ? OR pi LIKE ? OR grant_no LIKE ?
           ORDER BY year DESC LIMIT ?""", (like, like, like, limit))]

def reverse_lookup(grant_no):
    """批准号反查成果论文：结题报告成果清单常只写论文题名无 DOI，
    靠批准号在论文致谢/资助信息中反查。通道：Europe PMC 致谢检索 + Crossref 资助检索。"""
    grant_no = grant_no.strip(); results, errors = [], []
    queries = [
        ("europepmc", "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" +
         urllib.parse.urlencode({"query": f'ACK:"{grant_no}" OR GRANT_ID:"{grant_no}"',
                                 "format": "json", "pageSize": 25, "resultType": "core"})),
        ("crossref", "https://api.crossref.org/works?" +
         urllib.parse.urlencode({"query.bibliographic": grant_no, "rows": 25,
                                 "mailto": "hetu-workbench@example.com",
                                 "select": "DOI,title,container-title,published,funder"})),
    ]
    for name, url in queries:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "HetuWorkbench/0.2"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            if name == "europepmc":
                for it in data.get("resultList", {}).get("result", []):
                    results.append({"title": it.get("title", ""), "doi": it.get("doi", ""),
                                    "journal": (it.get("journalInfo") or {}).get("journal", {}).get("title", ""),
                                    "year": it.get("pubYear"), "via": "Europe PMC 致谢"})
            else:
                for it in data["message"]["items"]:
                    funders = it.get("funder") or []
                    awards = [a for f in funders for a in (f.get("award") or [])]
                    if grant_no in awards:  # 只保留资助信息确含批准号者，避免误报
                        results.append({"title": (it.get("title") or [""])[0], "doi": it.get("DOI", ""),
                                        "journal": (it.get("container-title") or [""])[0],
                                        "year": None, "via": "Crossref 资助信息"})
        except Exception as e:
            errors.append(f"{name}: {e}")
    seen, out = set(), []
    for r in results:
        k = r["doi"] or r["title"]
        if k and k not in seen:
            seen.add(k); out.append(r)
    return out, errors

GUIDE_LINKS = [
    ("基金委大数据知识管理平台 kd.nsfc.cn", "https://kd.nsfc.cn/",
     "资助/结题项目与成果检索、结题报告全文浏览。未登录可查近 5 年结题项目，更早年份需 Grants 账号登录。"),
    ("国家科技报告服务系统 nstrs.cn", "https://www.nstrs.cn/",
     "同一批结题报告的科技报告汇交版，注册后可看公开全文。"),
]

NSFC_FUNDER = "F4320321001"  # OpenAlex 中 NSFC 资助方 ID，数据来源标注 nsfc_kd

def search_openalex(keyword, rows=25):
    """国自然项目在线查询：OpenAlex awards（数据溯源 nsfc_kd，即基金委大数据平台）。
    需用户自备免费 OpenAlex key（设置页填写）；无 key 时共享额度常耗尽。"""
    from .core import load_local
    key = load_local().get("openalex_key", "")
    params = {"filter": f"funder.id:{NSFC_FUNDER}", "search": keyword, "per-page": rows}
    if key:
        params["api_key"] = key
    url = "https://api.openalex.org/awards?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "HetuWorkbench/0.3"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    out = []
    for a in data.get("results", []):
        pi = a.get("lead_investigator") or {}
        out.append({
            "grant_no": a.get("funder_award_id") or "", "title": a.get("display_name") or "",
            "pi": (pi.get("family_name", "") + pi.get("given_name", "")),
            "org": (pi.get("affiliation") or {}).get("name", ""),
            "year": a.get("start_year"), "end_year": a.get("end_year"),
            "amount": round(a["amount"] / 10000, 1) if a.get("amount") else None,
            "type": a.get("funder_scheme") or "",
            "outputs": a.get("funded_outputs_count") or 0,
            "report_url": a.get("landing_page_url") or "",
        })
    return data.get("meta", {}).get("count", 0), out

def save_search_results(projects):
    c = db(); _init(c); n = 0
    for p in projects:
        if not p["grant_no"]:
            continue
        c.execute("""INSERT OR REPLACE INTO nsfc_projects
            (grant_no,title,pi,org,code_raw,code_norm,year,amount,type,abstract,report_url,source)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["grant_no"], p["title"], p["pi"], p["org"], "", "", p["year"],
             p["amount"], p["type"], "", p["report_url"], "openalex-nsfc_kd"))
        n += 1
    c.commit(); return n
