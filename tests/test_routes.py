"""路由冒烟 + 转义测试（F6-6）：主要页面 200、旧路径重定向、404、注入 <script> 不被执行。
起临时库 + 真实 HTTP 服务（临时端口）；屏蔽采集与模型调用，绝不外呼、不触碰真实数据。"""
import http.client, json, os, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core

# —— 临时库初始化（模块级，discover 导入时执行）——
_TMP = tempfile.TemporaryDirectory()
core.DB = os.path.join(_TMP.name, "hetu.db")
core._INITED = False

from hetu import server

# 隔离：路由测试不触发真实顶刊采集、不写状态文件、不调模型
server.maybe_auto_collect_top = lambda c: False
server.ensure_summaries = lambda *a, **k: None
server._has_model_key = lambda: False

_c = core.db()
pid_xss = core.upsert(_c, {"doi": "10.9/xss", "title": "<script>alert(1)</script>",
                           "journal": "<img src=x onerror=alert(1)>", "abstract": "safe text"})
core.upsert(_c, {"doi": "10.9/wet", "title": "Wetland fish passage study",
                 "journal": "Nature", "abstract": "fish migration patterns"})
_c.commit()

_srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
PORT = _srv.server_address[1]
threading.Thread(target=_srv.serve_forever, daemon=True).start()


def _get(path):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    conn.request("GET", path)
    r = conn.getresponse()
    body = r.read().decode("utf-8", "ignore")
    loc = r.getheader("Location")
    conn.close()
    return r.status, body, loc


class TestRoutesSmoke(unittest.TestCase):
    def test_main_pages_200(self):
        for p in ("/", "/search?q=wetland", "/qa", "/wiki", "/settings",
                  "/nsfc", "/audio", "/health"):
            st, _, _ = _get(p)
            self.assertEqual(st, 200, f"{p} -> {st}")

    def test_health_json(self):
        st, body, _ = _get("/health")
        d = json.loads(body)
        self.assertTrue(d["ok"])
        self.assertIn("version", d)

    def test_legacy_paths_redirect_to_wiki(self):
        for p in ("/tools", "/favorites", "/fav"):
            st, _, loc = _get(p)
            self.assertEqual(st, 303, p)
            self.assertTrue((loc or "").startswith("/wiki"), f"{p} -> {loc}")

    def test_unknown_path_404(self):
        st, _, _ = _get("/no-such-page")
        self.assertEqual(st, 404)


class TestEscapeAndHighlight(unittest.TestCase):
    def test_injected_script_is_escaped(self):
        """标题/期刊注入 <script>/<img onerror> 只作转义文本展示，不构成可执行标签。"""
        st, body, _ = _get("/")
        self.assertEqual(st, 200)
        self.assertNotIn("<script>alert(1)", body)
        self.assertNotIn("<img src=x", body)
        self.assertIn("&lt;script&gt;alert(1)", body)   # 以转义形态出现

    def test_search_marks_hit_words(self):
        st, body, _ = _get("/search?q=wetland")
        self.assertEqual(st, 200)
        self.assertIn("<mark>", body)


def tearDownModule():
    _srv.shutdown()
    _srv.server_close()
    _TMP.cleanup()


if __name__ == "__main__":
    unittest.main()