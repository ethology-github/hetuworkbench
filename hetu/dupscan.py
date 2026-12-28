"""F6-10b 存量库疑似重复扫描：只读扫描 papers 表，输出疑似重复对报告。
本地启发判定（不外呼）：标题归一相似（复用 hetu.dedup 归一化）、年份差 ≤1、
首作者姓氏一致加分。DOI 不同但归一标题近似 = 高置信；拿不准的归低置信并标注。
只报告、不合并、不删改任何行——人工确认后再处理。
用法：python3 -m hetu.dupscan（报告写 data/dup_report-<YYYYMMDD>.md）"""
import difflib, os, sqlite3, time
from . import core, dedup

RATIO_HIGH = 0.9
RATIO_MIN = 0.85


def _connect_readonly(path):
    """只读打开数据库（mode=ro）：扫描不写库、不建表、不迁移。"""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _reason(a, b, ratio, year_ok, surname_ok, surname_mismatch):
    parts = [f"标题归一相似度 {ratio:.2f}"]
    if a["year"] and b["year"]:
        parts.append(f"年份差 {abs(a['year'] - b['year'])}")
    else:
        parts.append("年份缺失")
    if surname_ok:
        parts.append("首作者姓氏一致")
    elif surname_mismatch:
        parts.append("首作者姓氏不一致")
    else:
        parts.append("首作者姓氏未知")
    if a["doi"] and b["doi"]:
        parts.append("DOI 不同")
    else:
        parts.append("一方无 DOI")
    return "；".join(parts)


def _pair(a, b):
    """两条记录是否疑似重复：返回 (confidence, reason) 或 None。宁漏勿误。"""
    if a["doi"] and a["doi"] == b["doi"]:
        return None  # 同 DOI 已由 UNIQUE 约束去重
    na, nb = dedup._norm_title(a["title"]), dedup._norm_title(b["title"])
    if not na or not nb:
        return None
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    if ratio < RATIO_MIN:
        return None
    year_ok = bool(a["year"] and b["year"] and abs(a["year"] - b["year"]) <= dedup.YEAR_TOL)
    sa, sb = dedup._first_surname(a["authors"]), dedup._first_surname(b["authors"])
    surname_ok = bool(sa and sb and sa == sb)
    surname_mismatch = bool(sa and sb and sa != sb)
    confidence = "high" if ratio >= RATIO_HIGH and year_ok and not surname_mismatch else "low"
    return confidence, _reason(a, b, ratio, year_ok, surname_ok, surname_mismatch)


def scan_db(path=None):
    """只读扫描 papers 表，返回疑似重复对列表（高置信在前、相似度降序）。
    每对：{"confidence": "high"|"low", "a": dict, "b": dict, "reason": str}。"""
    path = path or core.DB
    if not os.path.isfile(path):
        return []
    c = _connect_readonly(path)
    try:
        # via 列由 F6-10a 迁移引入，旧库（或未升级的库）可能缺列：按实际 schema 取
        cols = {r[1] for r in c.execute("PRAGMA table_info(papers)")}
        sel = "id, doi, title, authors, journal, year, source"
        if "via" in cols:
            sel += ", via"
        if "fav" in cols:
            sel += ", fav"
        if "fetched_at" in cols:
            sel += ", fetched_at"
        if "added_at" in cols:
            sel += ", added_at"
        rows = [dict(r) for r in c.execute(
            f"SELECT {sel} FROM papers ORDER BY id")]
        for r in rows:  # 缺列补默认值，保持报告字段齐全
            r.setdefault("via", "")
            r.setdefault("fav", 0)
            r.setdefault("fetched_at", "")
            r.setdefault("added_at", "")
    finally:
        c.close()
    pairs = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            hit = _pair(rows[i], rows[j])
            if hit:
                confidence, reason = hit
                pairs.append({"confidence": confidence, "a": rows[i], "b": rows[j],
                              "reason": reason})
    pairs.sort(key=lambda p: (p["confidence"] != "high",
                              -difflib.SequenceMatcher(
                                  None, dedup._norm_title(p["a"]["title"]),
                                  dedup._norm_title(p["b"]["title"])).ratio()))
    return pairs


def _row_line(r):
    return (f"- id={r['id']} DOI={r['doi'] or '（无）'} 标题={r['title']} "
            f"年份={r['year'] or '（无）'} 期刊={r['journal'] or '（无）'} "
            f"source={r['source'] or '（无）'} via={r['via'] or '（无）'} "
            f"fav={r['fav'] or 0} fetched_at={r['fetched_at'] or '（无）'} "
            f"added_at={r['added_at'] or '（无）'}")


def write_report(pairs, out_path=None):
    """生成 Markdown 报告并返回路径。不合并、不删改任何行。"""
    if out_path is None:
        out_path = os.path.join(core.ROOT, "data",
                                "dup_report-" + time.strftime("%Y%m%d") + ".md")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    high = sum(1 for p in pairs if p["confidence"] == "high")
    low = len(pairs) - high
    lines = [f"# 存量疑似重复扫描报告（{time.strftime('%Y-%m-%d %H:%M')}）", "",
             "仅报告，不合并、不删改。以下各对请人工核对后再决定是否合并。", ""]
    for n, p in enumerate(pairs, 1):
        label = "高置信" if p["confidence"] == "high" else "低置信"
        lines += [f"## 对 {n}（{label}）", _row_line(p["a"]), _row_line(p["b"]),
                  f"- 判定依据：{p['reason']}", "- 建议人工核对", ""]
    lines.append(f"共 {len(pairs)} 对，高置信 {high} 对，低置信 {low} 对。")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def main():
    pairs = scan_db()
    path = write_report(pairs)
    high = sum(1 for p in pairs if p["confidence"] == "high")
    print(f"共 {len(pairs)} 对，高置信 {high} 对，低置信 {len(pairs) - high} 对。"
          f"报告：{os.path.relpath(path, core.ROOT)}")


if __name__ == "__main__":
    main()
