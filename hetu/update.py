"""增量更新提示：后台查 GitHub VERSION，有新版导航提示，设置页一键升级。

只更新代码：本地设置/收藏/文献库都在 .gitignore 排除的文件里，
git pull 永不覆盖；升级前再自动备份一份到 data/backup-日期/。
查不到新版（断网/被墙/格式异常）一律静默，不打扰用户。
"""
import os, re, shutil, subprocess, threading, time, urllib.request
from . import core

RAW_VERSION_URL = "https://raw.githubusercontent.com/ethology-github/hetuworkbench/main/VERSION"
CHECK_INTERVAL = 6 * 3600  # 每 6 小时查一次
_VER_RE = re.compile(r"^v?(\d+(?:\.\d+){0,3})$")

_state = {"remote": "", "checked_at": 0.0}
_lock = threading.Lock()
_started = False


def parse_version(s):
    """'v1.5'/'1.5.2' -> (1,5)/(1,5,2)；非法返回 None。"""
    m = _VER_RE.match((s or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def is_newer(remote, local):
    r, l = parse_version(remote), parse_version(local)
    if r is None or l is None:
        return False
    n = max(len(r), len(l))
    return r + (0,) * (n - len(r)) > l + (0,) * (n - len(l))


def local_version():
    try:
        return open(os.path.join(core.ROOT, "VERSION"), encoding="utf-8").read().strip() or "未知"
    except OSError:
        return "未知"


def fetch_remote_version(url=None, timeout=8):
    """拉远端 VERSION 文本；任何失败返回 ''（静默）。"""
    try:
        req = urllib.request.Request(url or RAW_VERSION_URL,
                                     headers={"User-Agent": "hetu-workbench"})
        text = core.http_open(req, timeout=timeout).read(200).decode("utf-8", "ignore").strip()
        return text if parse_version(text) else ""
    except Exception:
        return ""


def check_once(fetch=None):
    remote = (fetch or fetch_remote_version)()
    with _lock:
        _state["checked_at"] = time.time()
        if remote:
            _state["remote"] = remote.lstrip("v")
    return remote


def remote_version():
    """已查到的 GitHub 最新版本号；查不到（未查/网络未通）返回 ''。"""
    with _lock:
        return _state["remote"]


def available_version():
    """有新版返回远端版本号字符串，否则 ''。"""
    with _lock:
        remote = _state["remote"]
    return remote if remote and is_newer(remote, local_version()) else ""


def start_background():
    """启动时查一次，之后每 6 小时查一次（守护线程，失败静默）。"""
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        while True:
            check_once()
            time.sleep(CHECK_INTERVAL)

    threading.Thread(target=loop, daemon=True, name="update-check").start()


def backup_local(root=None):
    """备份本地数据到 data/backup-日期/，返回备份目录。"""
    root = root or core.ROOT
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(root, "data", f"backup-{stamp}")
    os.makedirs(dest, exist_ok=True)
    for rel in ("config/local.json", "config/profile.json",
                "data/hetu.db", "data/hetu.db-wal", "data/hetu.db-shm",
                "data/top_state.json", "data/wiki_state.json"):
        src = os.path.join(root, rel)
        if os.path.isfile(src):
            shutil.copy2(src, dest)
    for rel in ("data/wiki", "data/guanlan", "data/audio"):
        src = os.path.join(root, rel)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dest, os.path.basename(rel)),
                            dirs_exist_ok=True)
    return dest


def run_upgrade():
    """备份 -> git pull --ff-only。返回 dict(ok, msg, backup, no_git)。"""
    root = core.ROOT
    if not shutil.which("git") or not os.path.isdir(os.path.join(root, ".git")):
        return {"ok": False, "no_git": True, "backup": "",
                "msg": "未检测到 git 环境（或本目录不是 git 仓库），无法一键升级。"}
    try:
        backup = backup_local(root)
    except OSError as e:
        return {"ok": False, "no_git": False, "backup": "",
                "msg": f"备份本地数据失败，已中止升级：{e}"}
    try:
        r = subprocess.run(["git", "pull", "--ff-only"], cwd=root,
                           capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "no_git": False, "backup": backup,
                "msg": f"拉取新版本失败（{e}），本地数据未受影响。"}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip()[-500:]
        return {"ok": False, "no_git": False, "backup": backup,
                "msg": f"git pull 失败，本地数据未受影响。{tail}"}
    with _lock:
        _state["remote"] = ""  # 已升级，清掉提示
    out = (r.stdout or "").strip()
    if "Already up to date" in out or "Already up-to-date" in out:
        return {"ok": True, "no_git": False, "backup": backup, "already": True,
                "msg": f"已是最新版本 v{local_version()}，无需更新。"}
    return {"ok": True, "no_git": False, "backup": backup, "already": False,
            "msg": f"已更新到最新版，当前版本 v{local_version()}。"}
