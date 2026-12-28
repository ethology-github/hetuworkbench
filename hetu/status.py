"""F6-5 后台任务状态：worker 在关键节点写 data/status.json。
结构 {任务名: {state: idle|running|done|error, done, total, last_error, updated_at}}。
短事务写入：临时文件 + os.replace 原子替换，读侧永远看不到半截 JSON，无锁竞争。"""
import json, os, time
from . import core

TASK_NAMES = {"summaries": "中文要点", "abstract_zh": "中文译文",
              "wiki": "wiki 编译", "top_collect": "顶刊采集", "related": "相关文献",
              "dedup": "跨源去重"}
STATE_NAMES = {"idle": "空闲", "running": "进行中", "done": "完成", "error": "出错"}


def update(name, **fields):
    """合并更新某任务状态字段并原子落盘；写失败静默（状态可见性是增强，不能反噬主流程）。"""
    p = os.path.join(core.ROOT, "data", "status.json")
    try:
        data = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    except Exception:
        data = {}
    t = dict(data.get(name) or {})
    t.update(fields)
    t["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    data[name] = t
    try:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except OSError:
        pass


def read():
    try:
        return json.load(open(os.path.join(core.ROOT, "data", "status.json"), encoding="utf-8"))
    except Exception:
        return {}


def summary_lines():
    """设置页一行式状态文案：「中文译文：进行中 12/31；最近错误：无」。"""
    data = read()
    if not data:
        return ["（暂无后台任务记录）"]
    lines = []
    for key in ("summaries", "abstract_zh", "wiki", "top_collect", "related", "dedup"):
        t = data.get(key)
        if not t:
            continue
        st = STATE_NAMES.get(t.get("state"), t.get("state") or "?")
        prog = ""
        if t.get("state") == "running" and t.get("total"):
            prog = f" {t.get('done', 0)}/{t['total']}"
        elif t.get("state") == "done" and t.get("total") is not None:
            prog = f" {t.get('done', 0)}/{t['total']}"
        err = t.get("last_error") or ""
        extra = ""
        if key == "related" and (t.get("skipped") or t.get("failed")):
            extra = f"；跳过 {t.get('skipped', 0)}，失败 {t.get('failed', 0)}"
        if key == "dedup" and (t.get("merged") or t.get("skipped")):
            extra = f"；合并 {t.get('merged', 0)}，跳过 {t.get('skipped', 0)}"
        lines.append(f"{TASK_NAMES.get(key, key)}：{st}{prog}{extra}；最近错误：{err or '无'}"
                     f"（{t.get('updated_at', '?')}）")
    return lines or ["（暂无后台任务记录）"]
