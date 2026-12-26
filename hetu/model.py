"""模型层（可选）：Agnes 免费模型默认，可换任意 OpenAI 兼容接口。
无 key / 调用失败时返回 None，调用方走脚本降级。"""
import json, urllib.request
from .core import load_local

def chat(prompt, system="你是流域生态科研助手。只依据给定文献回答，每条论断标注文献序号，查不到出处就说查不到。"):
    cfg = load_local()
    key = cfg.get("model_key", "")
    if not key:
        return None
    base = cfg.get("model_base", "https://apihub.agnes-ai.cn/v1")
    model = cfg.get("model_name", "agnes-2.0-flash")
    body = json.dumps({"model": model, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)["choices"][0]["message"]["content"]
    except Exception:
        return None

def summarize(papers):
    """批量一句话要点；无模型返回 {}。"""
    if not papers:
        return {}
    listing = "\n".join(f"[{i+1}] {p['title']} | {p.get('abstract','')[:500]}"
                        for i, p in enumerate(papers))
    out = chat(f"为下列每篇文献写一句中文要点（≤60字），严格按序号逐行输出，格式 [序号] 要点：\n{listing}")
    if not out:
        return {}
    result = {}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("[") and "]" in line:
            try:
                result[int(line[1:line.index(']')]) - 1] = line[line.index(']') + 1:].strip()
            except ValueError:
                pass
    return result
