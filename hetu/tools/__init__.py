"""流域工具箱：纯脚本计算，零 token。输出 SVG 图 + 统计结论。"""
import math, statistics

def mann_kendall(x):
    n = len(x); s = sum((1 if x[j] > x[i] else -1 if x[j] < x[i] else 0)
                        for i in range(n) for j in range(i + 1, n))
    var = n * (n - 1) * (2 * n + 5) / 18
    z = (s - 1) / math.sqrt(var) if s > 0 else (s + 1) / math.sqrt(var) if s < 0 else 0
    slopes = [(x[j] - x[i]) / (j - i) for i in range(n) for j in range(i + 1, n)]
    return {"S": s, "Z": round(z, 3), "sen_slope": round(statistics.median(slopes), 4),
            "trend": "显著上升" if z > 1.96 else "显著下降" if z < -1.96 else "趋势不显著"}

def _svg_line(series, title):
    w, h, pad = 720, 320, 46
    xs = [p[0] for p in series]; ys = [p[1] for p in series]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if y1 == y0: y1 += 1
    pts = " ".join(f"{pad+(x-x0)/(x1-x0 or 1)*(w-2*pad):.1f},{h-pad-(y-y0)/(y1-y0)*(h-2*pad):.1f}"
                   for x, y in series)
    return (f'<svg viewBox="0 0 {w} {h}" style="width:100%;background:#fff;border:1px solid #d8e4de;border-radius:10px">'
            f'<text x="{w//2}" y="24" text-anchor="middle" font-size="15" font-weight="700">{title}</text>'
            f'<polyline points="{pts}" fill="none" stroke="#0f766e" stroke-width="2.5"/>'
            f'<text x="{pad}" y="{h-12}" font-size="12">{x0}</text>'
            f'<text x="{w-pad-30}" y="{h-12}" font-size="12">{x1}</text>'
            f'<text x="6" y="{pad}" font-size="12">{y1:g}</text>'
            f'<text x="6" y="{h-pad}" font-size="12">{y0:g}</text></svg>')

def trend_tool(csv_text):
    series = []
    for line in csv_text.strip().splitlines():
        parts = [p.strip() for p in line.replace("\t", ",").split(",") if p.strip()]
        if len(parts) >= 2:
            try: series.append((float(parts[0]), float(parts[1])))
            except ValueError: pass
    if len(series) < 4:
        return None, "数据不足：至少 4 行「年份,数值」。"
    series.sort(); mk = mann_kendall([y for _, y in series])
    return _svg_line(series, "时序过程线"), (f"n={len(series)}，Mann-Kendall Z={mk['Z']}，"
           f"Sen 斜率={mk['sen_slope']}/年，结论：{mk['trend']}（α=0.05）。")

def bibtex(papers):
    out = []
    for i, p in enumerate(papers):
        key = (p.get("doi") or f"paper{i}").replace("/", "_").replace(".", "_")
        out.append(f"@article{{{key},\n  title={{{p.get('title','')}}},\n"
                   f"  author={{{p.get('authors','')}}},\n  journal={{{p.get('journal','')}}},\n"
                   f"  year={{{p.get('year') or ''}}},\n  doi={{{p.get('doi','')}}}\n}}")
    return "\n\n".join(out)

def gbt7714(papers):
    return "\n".join(f"[{i+1}] {p.get('authors','')}. {p.get('title','')}[J]. "
                     f"{p.get('journal','')}, {p.get('year') or ''}. DOI:{p.get('doi','')}"
                     for i, p in enumerate(papers))
