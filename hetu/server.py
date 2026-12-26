"""河图科研工作台本地服务：python3 -m hetu.server → http://127.0.0.1:8765
仅标准库。脚本优先，模型可选。"""
import html, json, os, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import core, model
from .collectors import collect_direction, collect_top_journals, crossref_search
from .tools import bibliometrics_html, knowledge_graph, bibtex, gbt7714
from . import nsfc as nsfc_mod

CSS = """body{font-family:'PingFang SC','Microsoft YaHei',sans-serif;background:#f4f7f5;color:#17352b;margin:0;line-height:1.7}
header{background:linear-gradient(135deg,#064e3b,#0f766e);color:#fff;padding:18px 28px}
header a{color:#ccfbf1;margin-right:18px;text-decoration:none}main{max-width:980px;margin:24px auto;padding:0 18px}
.card{background:#fff;border:1px solid #d8e4de;border-radius:12px;padding:16px 20px;margin:14px 0}
.tag{background:#ccfbf1;color:#115e59;border-radius:999px;padding:0 9px;font-size:12px;margin-right:6px}
.mut{color:#5b6f68;font-size:14px}button{background:#0f766e;color:#fff;border:0;border-radius:8px;padding:9px 20px;font-size:15px;cursor:pointer}
input,textarea,select{width:100%;padding:9px;border:1px solid #cbd5d1;border-radius:8px;font-size:15px;margin:6px 0}
pre{white-space:pre-wrap;background:#f8faf9;border:1px solid #e2e8e5;border-radius:8px;padding:12px;font-size:13px}"""

def page(title, body):
    return (f"<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<title>{title} · 河图科研工作台</title><style>{CSS}</style></head><body>"
            f"<header><b style='font-size:19px'>🌊 河图科研工作台</b><nav style='margin-top:6px'>"
            f"<a href='/'>📡 文献雷达</a><a href='/qa'>📚 知识库问答</a><a href='/tools'>🧰 流域工具箱</a>"
            f"<a href='/nsfc'>🎯 国自然文献包</a><a href='/nsfc-history'>🏛 国自然历史项目</a><a href='/settings'>⚙️ 设置</a></nav></header>"
            f"<main>{body}</main></body></html>")

def paper_card(p, note=""):
    doi = p["doi"] if not str(p["doi"]).startswith("title:") else ""
    link = f"<a href='https://doi.org/{html.escape(doi)}' target='_blank'>DOI 原文</a>" if doi else ""
    return (f"<div class='card'><span class='tag'>{html.escape(p['journal'] or '未知期刊')}</span>"
            f"<span class='tag'>{html.escape(p['date'] or '')}</span><b>{html.escape(p['title'])}</b>"
            f"<div class='mut'>{html.escape(p['authors'] or '')}</div>"
            + (f"<div>💡 {html.escape(note)}</div>" if note else "")
            + f"<div class='mut'>{(html.escape(p['abstract'][:280]) + '…') if p['abstract'] else '（无摘要）'} {link}</div></div>")

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_html(self, s):
        b = s.encode(); self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def form(self):
        n = int(self.headers.get("Content-Length", 0))
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode()).items()}

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        c = core.db()
        if u.path == "/":
            dirs = core.load_directions()
            total = c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"]
            today = time.strftime("%Y-%m-%d")
            rows = c.execute("SELECT * FROM papers ORDER BY score DESC, date DESC LIMIT 30").fetchall()
            body = (f"<h2>文献雷达日报 · {today}</h2><p class='mut'>本地库共 {total} 篇。"
                    f"方向：{'、'.join(d['name'] for d in dirs)}</p>"
                    f"<form method='post' action='/collect'><button>🔄 立即采集今日文献</button> "
                    f"<span class='mut'>（Crossref + 顶刊监控，约 1 分钟）</span></form>")
            body += "".join(paper_card(dict(r)) for r in rows) or "<p>库中暂无文献，点上方按钮采集。</p>"
            self.send_html(page("文献雷达", body))
        elif u.path == "/qa":
            self.send_html(page("知识库问答",
                "<h2>知识库问答</h2><p class='mut'>先本地检索，再由模型组织带引用回答；无模型时返回检索片段。</p>"
                "<form method='post' action='/qa'><input name='q' placeholder='例如：拆坝后鱼类上溯受什么因素影响？'>"
                "<button>提问</button></form>"))
        elif u.path == "/tools":
            rows = [dict(r) for r in c.execute("SELECT * FROM papers").fetchall()]
            svg, _ = knowledge_graph(rows)
            self.send_html(page("工具箱",
                "<h2>🧰 文献计量分析</h2>" + bibliometrics_html(rows)
                + "<h2>🕸 知识图谱（流域 → 压力 → 响应 → 方法）</h2>" + svg
                + "<p class='mut'>由脚本按词表标注本地库文献自动生成，节点大小=出现频次。</p>"))
        elif u.path == "/nsfc-history":
            st = nsfc_mod.stats()
            links = "".join(f"<div class='card'><a href='{url}' target='_blank'><b>{name}</b></a>"
                            f"<div class='mut'>{desc}</div></div>" for name, url, desc in nsfc_mod.GUIDE_LINKS)
            years = "、".join(f"{r['year']}年 {r['n']}项" for r in st["by_year"]) or "暂无"
            codes = "、".join(f"{r['code']} {r['name']} {r['n']}项" for r in st["by_code"]) or "暂无"
            projects = nsfc_mod.list_projects(q.get("q", [""])[0])
            plist = "".join(f"<div class='card'><span class='tag'>{html.escape(p['grant_no'])}</span>"
                            f"<span class='tag'>{html.escape(p['code_norm'] or '')}</span>"
                            f"<b>{html.escape(p['title'])}</b><div class='mut'>{html.escape(p['pi'] or '')} · "
                            f"{html.escape(p['org'] or '')} · {p['year'] or ''} · {p['amount'] or ''}万</div></div>"
                            for p in projects)
            self.send_html(page("国自然历史项目",
                "<h2>🏛 国自然历史项目辅助</h2>"
                "<p class='mut'>结题报告全文 2014 年起在基金委大数据平台与国家科技报告系统公开。"
                "官方平台无公开 API，请在下列平台检索后把项目清单导入本地库，再做跨年统计与成果反查。</p>"
                + links
                + f"<div class='card'><b>本地项目库：{st['total']} 项</b><div>按批准年度：{years}</div>"
                  f"<div>按学科代码（已归一二级口径，消除 2019–2020 代码调整影响）：{codes}</div></div>"
                + "<h3>在线查询国自然项目</h3><p class='mut'>经 OpenAlex awards 查询（数据溯源基金委大数据平台 nsfc_kd，含批准号/负责人/单位/金额/结题报告链接）。需在设置页填免费 OpenAlex key。</p>"
                  "<form method='post' action='/nsfc-search'><input name='q' placeholder='例如：黑水河 / 水华 / 生态调度'><button>查询并入库</button></form>"
                + "<h3>导入项目清单</h3><p class='mut'>粘贴 CSV/TSV，列序：批准号,项目名称,负责人,依托单位,学科代码,批准年度,金额(万),项目类型,摘要</p>"
                  "<form method='post' action='/nsfc-import'><textarea name='data' rows='6'></textarea><button>导入</button></form>"
                + "<h3>批准号反查成果论文</h3><p class='mut'>结题报告成果清单常只写题名无 DOI，靠批准号在论文致谢/资助信息中反查。</p>"
                  "<form method='post' action='/nsfc-reverse'><input name='grant' placeholder='例如 41771000'><button>反查</button></form>"
                + "<h3>项目清单</h3>" + (plist or "<p class='mut'>暂无，先导入。</p>")))
        elif u.path == "/nsfc":
            self.send_html(page("国自然文献包",
                "<h2>国自然文献包</h2><p class='mut'>输入方向关键词（英文效果最佳），生成近 5 年文献清单、热点素材与引用导出。</p>"
                "<form method='post' action='/nsfc'><input name='q' placeholder='例如：dam removal fish habitat restoration'>"
                "<button>生成文献包</button></form>"))
        elif u.path == "/settings":
            cfg = core.load_local()
            self.send_html(page("设置",
                "<h2>设置</h2><p class='mut'>模型 key 只存本机 config/local.json，不上传。"
                "默认 Agnes 免费模型（platform.agnes-ai.cn 注册获取 key）；也可填任意 OpenAI 兼容接口。"
                "不填 key 工作台照常运行，只是没有智能摘要与问答组织。</p>"
                "<form method='post' action='/settings'>"
                f"<label>模型 API Key</label><input name='model_key' value='{html.escape(cfg.get('model_key',''))}'>"
                f"<label>接口地址</label><input name='model_base' value='{html.escape(cfg.get('model_base','https://apihub.agnes-ai.cn/v1'))}'>"
                f"<label>模型名</label><input name='model_name' value='{html.escape(cfg.get('model_name','agnes-2.0-flash'))}'>"
                f"<label>OpenAlex Key（可选）</label><input name='openalex_key' value='{html.escape(cfg.get('openalex_key',''))}'>"
                "<button>保存</button></form>"))
        else:
            self.send_response(404); self.end_headers()

    def do_POST(self):
        u = urllib.parse.urlparse(self.path); f = self.form(); c = core.db()
        if u.path == "/collect":
            since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 30 * 86400))
            from concurrent.futures import ThreadPoolExecutor
            dirs = core.load_directions()
            all_kw = [k for d in dirs for k in d.get("keywords", [])]
            added, errors = 0, []
            with ThreadPoolExecutor(max_workers=6) as ex:
                jobs = [ex.submit(collect_direction, d, since, 15) for d in dirs]
                jobs.append(ex.submit(collect_top_journals, all_kw, since))
                for job in jobs:
                    papers, errs = job.result()
                    errors += errs
                    for p in papers:
                        core.upsert(c, p); added += 1
            c.commit()
            rows = c.execute("SELECT * FROM papers ORDER BY score DESC, date DESC LIMIT 15").fetchall()
            notes = model.summarize([dict(r) for r in rows])
            body = (f"<h2>采集完成</h2><p>本次入库/更新 {added} 篇"
                    + ("，已生成智能要点。" if notes else "（未配置模型，显示摘要摘录）。") + "</p>"
                    + (f"<p class='mut'>部分来源提示：{html.escape('; '.join(errors[:3]))}</p>" if errors else "")
                    + "".join(paper_card(dict(r), notes.get(i, "")) for i, r in enumerate(rows))
                    + "<p><a href='/'>← 返回雷达首页</a></p>")
            self.send_html(page("采集结果", body))
        elif u.path == "/qa":
            q = f.get("q", "")
            rows = [dict(r) for r in core.search(c, q, 8)]
            if not rows:
                self.send_html(page("问答", f"<h2>「{html.escape(q)}」</h2><p>本地库未检索到相关文献。先到雷达页采集，或换关键词。</p>"))
                return
            listing = "\n".join(f"[{i+1}] {r['title']}（{r['journal']}, {r['year']}）{r['abstract'][:600]}"
                                for i, r in enumerate(rows))
            ans = model.chat(f"问题：{q}\n\n文献：\n{listing}\n\n依据文献回答，每条论断后标 [序号]。")
            body = f"<h2>「{html.escape(q)}」</h2>"
            body += (f"<div class='card'>{html.escape(ans)}</div>" if ans
                     else "<p class='mut'>未配置模型，以下为检索到的相关文献片段：</p>")
            body += "".join(paper_card(r) for r in rows)
            self.send_html(page("问答", body))
        elif u.path == "/nsfc-search":
            q = f.get("q", "")
            try:
                total, projects = nsfc_mod.search_openalex(q)
                saved = nsfc_mod.save_search_results(projects)
                body = f"<h2>「{html.escape(q)}」国自然项目查询</h2><p>共 {total} 项，显示并入库 {saved} 项。</p>"
                body += "".join(f"<div class='card'><span class='tag'>{html.escape(p['grant_no'])}</span>"
                                f"<span class='tag'>{html.escape(p['type'])}</span><b>{html.escape(p['title'])}</b>"
                                f"<div class='mut'>{html.escape(p['pi'])} · {html.escape(p['org'])} · "
                                f"{p['year']}–{p['end_year']} · {p['amount']}万 · 成果 {p['outputs']} 项 "
                                + (f"<a href='{html.escape(p['report_url'])}' target='_blank'>结题报告（基金委平台）</a>" if p['report_url'] else "")
                                + "</div></div>" for p in projects)
            except Exception as e:
                body = (f"<h2>查询失败</h2><p>{html.escape(str(e))}</p>"
                        "<p class='mut'>多为未填 OpenAlex key 且共享额度耗尽：到 openalex.org 免费注册 key 后在设置页填写。</p>")
            body += "<p><a href='/nsfc-history'>← 返回历史项目</a></p>"
            self.send_html(page("国自然查询", body))
        elif u.path == "/nsfc-import":
            n = nsfc_mod.import_projects(f.get("data", ""))
            self.send_html(page("导入完成", f"<h2>已导入 {n} 项</h2><p><a href='/nsfc-history'>← 返回历史项目</a></p>"))
        elif u.path == "/nsfc-reverse":
            grant = f.get("grant", "")
            out, errors = nsfc_mod.reverse_lookup(grant)
            body = f"<h2>批准号 {html.escape(grant)} 反查成果</h2>"
            body += "".join(f"<div class='card'><span class='tag'>{html.escape(r['via'])}</span>"
                            f"<b>{html.escape(r['title'])}</b><div class='mut'>{html.escape(r['journal'])} "
                            f"{r['year'] or ''} " + (f"<a href='https://doi.org/{html.escape(r['doi'])}' target='_blank'>DOI</a>" if r['doi'] else "")
                            + "</div></div>" for r in out) or "<p>未反查到带该批准号致谢/资助信息的论文（覆盖率有限，不代表无成果）。</p>"
            if errors:
                body += f"<p class='mut'>通道提示：{html.escape('; '.join(errors))}</p>"
            body += "<p><a href='/nsfc-history'>← 返回</a></p>"
            self.send_html(page("反查结果", body))
        elif u.path == "/nsfc":
            q = f.get("q", "")
            since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 5 * 365 * 86400))
            try:
                papers = crossref_search(q, rows=40, since=since)
            except Exception as e:
                papers = []; err = str(e)
            else:
                err = ""
            for p in papers:
                p["directions"] = ["nsfc"]; core.upsert(c, p)
            c.commit()
            listing = "\n".join(f"[{i+1}] {p['title']}（{p['journal']}, {p['year']}）{p['abstract'][:300]}"
                                for i, p in enumerate(papers[:20]))
            brief = model.chat(f"方向：{q}\n文献：\n{listing}\n\n归纳：1) 研究热点 2) 研究空白 3) 立项依据素材提纲。每条标 [序号]。") if papers else None
            body = f"<h2>国自然文献包 · {html.escape(q)}</h2>"
            body += f"<p>近 5 年相关文献 {len(papers)} 篇，已入库。</p>"
            if err: body += f"<p class='mut'>采集提示：{html.escape(err)}</p>"
            if brief: body += f"<div class='card'><b>热点 / 空白 / 立项素材</b><br>{html.escape(brief)}</div>"
            body += "".join(paper_card(p) for p in papers[:15])
            body += (f"<h3>参考文献（GB/T 7714）</h3><pre>{html.escape(gbt7714(papers))}</pre>"
                     f"<h3>BibTeX</h3><pre>{html.escape(bibtex(papers))}</pre>")
            self.send_html(page("国自然文献包", body))
        elif u.path == "/settings":
            path = os.path.join(core.ROOT, "config", "local.json")
            json.dump({k: f.get(k, "") for k in ("model_key", "model_base", "model_name", "openalex_key")},
                      open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            self.send_html(page("设置", "<h2>已保存</h2><p><a href='/'>← 返回首页</a></p>"))
        else:
            self.send_response(404); self.end_headers()

def main():
    port = int(os.environ.get("HETU_PORT", "8765"))
    print(f"河图科研工作台已启动：http://127.0.0.1:{port} （Ctrl+C 停止）")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()

if __name__ == "__main__":
    main()
