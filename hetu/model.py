"""模型层（可选）：Agnes 免费模型默认，可换任意 OpenAI 兼容接口。
无 key / 调用失败时返回 (None, 状态说明)，调用方走脚本降级并如实提示。"""
import json, re, urllib.error, urllib.request
from .core import load_local, http_open

DEFAULT_BASE = "https://api.agnes-ai.cn/v1"   # 官方地址；apihub.* 已失效
DEFAULT_MODEL = "agnes-3.0-flash"

def _cfg():
    cfg = load_local()
    return (cfg.get("model_key") or "", cfg.get("model_base") or DEFAULT_BASE,
            cfg.get("model_name") or DEFAULT_MODEL)

def chat_status(prompt, system="你是流域生态科研助手。只依据给定文献回答，每条论断标注文献序号，查不到出处就说查不到。"):
    key, base, model = _cfg()
    if not key:
        return None, "未配置模型 key"
    try:
        body = json.dumps({"model": model, "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt}],
            "chat_template_kwargs": {"enable_thinking": False}}).encode()
        req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        with http_open(req, timeout=60) as r:
            return json.load(r)["choices"][0]["message"]["content"], "ok"
    except urllib.error.HTTPError as e:
        return None, {401: "模型鉴权失败（key 无效或接口地址不对）",
                      404: "模型不可用（模型名或接口地址不对）",
                      500: "模型暂时不可用"}.get(e.code, f"模型接口返回 HTTP {e.code}")
    except TimeoutError:
        return None, "模型调用超时"
    except Exception as e:
        return None, f"模型调用失败：{e}"

def chat(prompt, system="你是流域生态科研助手。只依据给定文献回答，每条论断标注文献序号，查不到出处就说查不到。"):
    return chat_status(prompt, system)[0]

def summarize(papers):
    if not papers:
        return {}
    listing = "\n".join(f"[{i+1}] {p['title']} | {p.get('abstract','')[:500]}"
                        for i, p in enumerate(papers))
    out = chat(f"为下列每篇文献写一句中文要点（≤60字），严格按序号逐行输出，格式 [序号] 要点：\n{listing}")
    if not out:
        return {}
    result = {}
    for line in out.splitlines():
        m = re.match(r"^\s*\[?(\d+)[\].、）)]\s*(.+)$", line)
        if not m:
            continue
        text = re.sub(r"\s*\[\d+\]\s*$", "", m.group(2)).strip()
        if len(text) >= 4 and not re.fullmatch(r"[。.、，,；;：:！!？?\s]+", text):
            result[int(m.group(1)) - 1] = text
    return result

def is_chinese_text(text):
    """摘要含足够汉字即视为中文（中文原文保持原样，不翻译）。"""
    return len(re.findall(r"[\u4e00-\u9fff]", text or "")) >= 15

def translate_abstracts(papers, chunk=3, max_chars=1500):
    """把英文摘要批量译成中文，返回 {文献id: 译文}。无 key / 失败返回 {}，调用方降级显示原文。"""
    if not papers:
        return {}
    if not _cfg()[0]:
        return {}
    todo = [p for p in papers
            if (p.get("abstract") or "").strip() and p.get("id")
            and not is_chinese_text(p.get("abstract"))]
    out = {}
    for i in range(0, len(todo), chunk):
        batch = todo[i:i + chunk]
        listing = "\n".join(f"[{j+1}] {p['abstract'][:max_chars]}"
                            for j, p in enumerate(batch))
        res, _st = chat_status(
            "把下列每篇英文文献摘要译成准确流畅的中文，保留专业术语、人名地名与单位，"
            "译文须完整忠实，不添加原文没有的内容。"
            "严格按序号逐篇输出，每篇以 [序号] 开头，只输出译文本身：\n" + listing,
            system="你是学术翻译，精通流域生态、水文水资源与鱼类生态学。")
        if not res:
            continue
        # 译文可能多行：按行首 [序号] 切块
        parts = re.split(r"(?m)^\s*\[(\d+)\][.、）)]?\s*", res)
        for k in range(1, len(parts) - 1, 2):
            try:
                idx = int(parts[k]) - 1
            except ValueError:
                continue
            text = (parts[k + 1] or "").strip()
            text = re.sub(r"^(摘要|译文|中文摘要|Abstract)\s*[:：]?\s*", "", text)
            if 0 <= idx < len(batch) and len(text) >= 10:
                out[batch[idx]["id"]] = text
    return out
