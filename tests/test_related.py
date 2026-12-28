"""F6-8a/b 相关文献测试：窗口跳过/过期重抓、无 key 静默降级、top 20 与 cited_by 年份倒序、
kind/via 写入；F6-8b 增补 links_for 展示数据、add_to_radar 幂等入库、wiki 折叠区与空态渲染。"""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core
from hetu import related, server


class RelatedTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db, self._init = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db"); core._INITED = False
        self.c = core.db()
        self.reports = []
        self.report = lambda **kw: self.reports.append(kw)
    def tearDown(self):
        self.c.close(); core.DB, core._INITED = self._db, self._init; self._tmp.cleanup()
    def _fav(self, doi="10.1/a", fav=1):
        pid = core.upsert(self.c, {"doi": doi, "title": doi, "score": 1})
        self.c.execute("UPDATE papers SET fav=? WHERE id=?", (fav, pid)); self.c.commit()
        return pid
    def _fake(self, calls=None, n_ref=25, n_cite=25):
        def fetch(kind, doi, key):
            if calls is not None: calls.append((kind, doi, key))
            if kind == "references":
                return [{"doi": f"10.r/{i}", "title": f"ref {i}", "journal": "J", "year": 2000 + i}
                        for i in range(n_ref)]
            return [{"doi": f"10.c/{i}", "title": f"cite {i}", "journal": "J", "year": 1900 + i}
                    for i in range(n_cite)]
        return fetch
    def _rows(self, pid, kind):
        return self.c.execute("SELECT * FROM paper_links WHERE pid=? AND kind=? ORDER BY other_doi",
                              (pid, kind)).fetchall()

    def test_window_inside_skip_outside_refetch(self):
        pid = self._fav(); now = time.time()
        calls = []
        stats = related.collect_related(self.c, fetcher=self._fake(calls), key_loader=lambda: "K", now=now, report=self.report)
        self.assertEqual((stats["done"], stats["skipped"]), (2, 0))
        self.assertEqual(len(self._rows(pid, "references")), 20)
        self.assertEqual(len(self._rows(pid, "cited_by")), 20)
        stats = related.collect_related(self.c, fetcher=self._fake(calls), key_loader=lambda: "K", now=now + 86400, report=self.report)
        self.assertEqual(stats["skipped"], 2); self.assertEqual(len(calls), 2)
        stats = related.collect_related(self.c, fetcher=self._fake(calls), key_loader=lambda: "K", now=now + 31 * 86400, report=self.report)
        self.assertEqual(stats["done"], 2); self.assertEqual(len(calls), 4)

    def test_no_key_silent_degrade(self):
        self._fav()
        calls = []
        stats = related.collect_related(self.c, fetcher=self._fake(calls), key_loader=lambda: "", report=self.report)
        self.assertEqual(stats["skipped"], 2); self.assertEqual(stats["last_error"], "no openalex_key")
        self.assertEqual(calls, [])
        self.assertEqual(self.c.execute("SELECT COUNT(*) n FROM paper_links").fetchone()["n"], 0)
        self.assertTrue(self.reports[-1]["last_error"])

    def test_cited_by_year_desc_and_kind_via(self):
        pid = self._fav()
        related.collect_related(self.c, fetcher=self._fake(), key_loader=lambda: "K", now=time.time(), report=self.report)
        rows = self.c.execute("SELECT * FROM paper_links WHERE pid=? AND kind='cited_by' ORDER BY other_year DESC", (pid,)).fetchall()
        years = [r["other_year"] for r in rows]
        self.assertEqual(years, sorted(years, reverse=True))
        self.assertTrue(all(r["kind"] == "cited_by" and r["via"] == "openalex" and r["fetched_at"] for r in rows))
        self.assertTrue(all(r["kind"] == "references" and r["via"] == "openalex" for r in self._rows(pid, "references")))

    def test_fetch_failure_silent_and_reported(self):
        self._fav()
        def boom(kind, doi, key): raise RuntimeError("net down")
        stats = related.collect_related(self.c, fetcher=boom, key_loader=lambda: "K", now=time.time(), report=self.report)
        self.assertEqual(stats["failed"], 2); self.assertIn("net down", stats["last_error"])

    def test_non_fav_ignored(self):
        self._fav(fav=0)
        stats = related.collect_related(self.c, fetcher=self._fake(), key_loader=lambda: "K", report=self.report)
        self.assertEqual(stats["total"], 0)


class RelatedUI(unittest.TestCase):
    """F6-8b：links_for / add_to_radar / related_block 渲染（不起 HTTP 服务，直接调函数）。"""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db, self._init = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db"); core._INITED = False
        self.c = core.db()
    def tearDown(self):
        self.c.close(); core.DB, core._INITED = self._db, self._init; self._tmp.cleanup()
    def _fav_with_links(self):
        pid = core.upsert(self.c, {"doi": "10.1/a", "title": "parent", "score": 1})
        self.c.execute("UPDATE papers SET fav=1 WHERE id=?", (pid,)); self.c.commit()
        related._store(self.c, pid, "references",
                       [{"doi": "10.r/1", "title": "ref one", "journal": "JR", "year": 2020}], None)
        return pid

    def test_links_for_groups_and_fetched_at(self):
        pid = self._fav_with_links()
        data = related.links_for(self.c, pid)
        self.assertEqual(len(data["references"]["items"]), 1)
        self.assertTrue(data["references"]["fetched_at"])
        self.assertEqual(data["cited_by"]["items"], [])  # 未抓取组为空列表
        self.assertEqual(data["cited_by"]["fetched_at"], "")

    def test_add_to_radar_idempotent_by_doi(self):
        pid = self._fav_with_links()
        lid = self.c.execute("SELECT id FROM paper_links WHERE pid=? AND kind='references'",
                             (pid,)).fetchone()["id"]
        new_pid, added = related.add_to_radar(self.c, pid, lid)
        self.assertTrue(added); self.assertIsNotNone(new_pid)
        row = self.c.execute("SELECT * FROM papers WHERE id=?", (new_pid,)).fetchone()
        self.assertEqual(row["doi"], "10.r/1")
        self.assertEqual(row["source"], related.SOURCE_TAG)  # 引用扩展标注
        # 重复点击：DOI 幂等键已存在，不再产生新候选
        new_pid2, added2 = related.add_to_radar(self.c, pid, lid)
        self.assertFalse(added2); self.assertIsNone(new_pid2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"], 2)

    def test_add_to_radar_no_doi_uses_title_key(self):
        pid = self._fav_with_links()
        self.c.execute("UPDATE paper_links SET other_doi=NULL WHERE pid=?", (pid,))
        lid = self.c.execute("SELECT id FROM paper_links WHERE pid=?", (pid,)).fetchone()["id"]
        new_pid, added = related.add_to_radar(self.c, pid, lid)
        self.assertTrue(added)
        _, added_again = related.add_to_radar(self.c, pid, lid)
        self.assertFalse(added_again)

    def test_add_to_radar_rejects_other_pid(self):
        pid = self._fav_with_links()
        lid = self.c.execute("SELECT id FROM paper_links LIMIT 1").fetchone()["id"]
        _, added = related.add_to_radar(self.c, pid + 999, lid)
        self.assertFalse(added)  # link 不属于该 pid，防串号入库

    def test_related_block_renders_items_and_empty_state(self):
        pid = self._fav_with_links()
        p = dict(self.c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone())
        html_ = server.related_block(self.c, p, related.links_for(self.c, pid))
        self.assertIn("相关文献", html_)
        self.assertIn("ref one", html_)          # 有数据组渲染条目
        self.assertIn("https://doi.org/10.r/1", html_)
        self.assertIn("加入雷达", html_)          # 未入库条目给按钮
        self.assertIn("尚未抓取", html_)          # 空态组
        self.assertIn("/related-fetch", html_)   # 空态给触发表单路径（无 JS 可用）
        self.assertIn("/related-add", html_)     # 入库按钮保留表单路径

    def test_related_block_hides_button_when_already_in_library(self):
        pid = self._fav_with_links()
        # 该相关文献已入库：按钮消失（防重复展示），仅剩 DOI 链接
        core.upsert(self.c, {"doi": "10.r/1", "title": "ref one", "journal": "JR", "year": 2020})
        self.c.commit()
        p = dict(self.c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone())
        html_ = server.related_block(self.c, p, related.links_for(self.c, pid))
        self.assertNotIn("加入雷达", html_)
        self.assertIn("https://doi.org/10.r/1", html_)

    def test_wiki_page_renders_related_section(self):
        """wiki 收藏卡片带出「相关文献」折叠区（整页渲染路径）。"""
        pid = self._fav_with_links()
        p = dict(self.c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone())
        _wstate, _mg = server.wiki.STATE, server.wiki.maybe_generate
        server.wiki.STATE = os.path.join(self._tmp.name, "wiki_state.json")
        server.wiki.maybe_generate = lambda c: None  # 不触碰真实 wiki 状态、不起编译
        try:
            body = server.wiki_block(self.c)
        finally:
            server.wiki.STATE, server.wiki.maybe_generate = _wstate, _mg
        self.assertIn("相关文献", body)
        self.assertIn("ref one", body)


class RelatedAsync(unittest.TestCase):
    """F6-8c：全量抓取后台化——触发即返回、进度/完成/失败写入、重复启动防重、窗口跳过。
    注入 runner 替身，不依赖真实网络、不真等长线程；状态文件写临时目录。"""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db, self._init = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db"); core._INITED = False
        # 把 status.update 的落盘路径隔离到内存字典，不写真实 data/status.json
        import hetu.status as st
        self._orig_update = st.update
        def isolated_update(name, **fields):
            return self._write_status(name, fields)
        st.update = isolated_update
        self._store = {}
        self.c = core.db()
    def tearDown(self):
        import hetu.status as st
        st.update = self._orig_update
        self.c.close(); core.DB, core._INITED = self._db, self._init; self._tmp.cleanup()
    def _write_status(self, name, fields):
        import time as _t
        t = dict(self._store.get(name) or {})
        t.update(fields); t["updated_at"] = _t.strftime("%Y-%m-%d %H:%M:%S")
        self._store[name] = t
        return t
    def _status(self):
        return self._store.get("related") or {}
    def _wait_done(self, timeout=5):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self._status().get("state") in ("done", "error"):
                return True
            time.sleep(0.02)
        return False
    def _wait_lock_free(self, timeout=5):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not server._related_lock.locked():
                return True
            time.sleep(0.01)
        return False
    def _fav(self, doi="10.1/a"):
        pid = core.upsert(self.c, {"doi": doi, "title": doi, "score": 1})
        self.c.execute("UPDATE papers SET fav=1 WHERE id=?", (pid,)); self.c.commit()
        return pid

    def test_trigger_returns_immediately_and_progress_written(self):
        """触发即返回：注入慢 runner 时 start 返回真值；后台线程完成后状态 done。"""
        def slow_runner(c):
            from hetu import status as st
            st.update("related", state="running", done=1, total=2, skipped=0, failed=0, last_error="")
            time.sleep(0.2)
            return related.collect_related(c, fetcher=lambda kind, doi, key: [], key_loader=lambda: "K",
                                           report=lambda **kw: st.update("related", **kw))
        self.assertTrue(server.start_related_fetch_async(runner=slow_runner, db_factory=lambda: self.c))
        self.assertTrue(self._wait_done())
        self.assertEqual(self._status()["state"], "done")
        self.assertEqual(self._status()["total"], 0)  # 无 fav 时 total=0（无请求）

    def test_duplicate_trigger_not_started_while_running(self):
        def runner(c):
            time.sleep(0.3)
            from hetu import status as st
            st.update("related", state="done", done=0, total=0, last_error="")
        self.assertTrue(server.start_related_fetch_async(runner=runner, db_factory=lambda: self.c))
        self.assertFalse(server.start_related_fetch_async(runner=runner, db_factory=lambda: self.c))  # 进行中不重复启动
        self.assertTrue(self._wait_done())
        # 完成后锁释放，可再次启动
        def quick(c):
            from hetu import status as st
            st.update("related", state="done", done=0, total=0, last_error="")
        self.assertTrue(self._wait_lock_free())  # 等线程退出释放锁（状态已 done 不代表锁已释放）
        self.assertTrue(server.start_related_fetch_async(runner=quick, db_factory=lambda: self.c))
        self.assertTrue(self._wait_done())

    def test_failure_writes_error_state(self):
        def boom(c):
            raise RuntimeError("openalex down")
        self.assertTrue(server.start_related_fetch_async(runner=boom, db_factory=lambda: self.c))
        self.assertTrue(self._wait_done())
        self.assertEqual(self._status()["state"], "error")
        self.assertIn("openalex down", self._status()["last_error"])

    def test_window_skip_full_run_no_duplicate_requests(self):
        """30 天窗口：首次抓取后同 now 重复全量运行，fetcher 不再被调用（跳过不重复请求）。"""
        self._fav()
        calls = []
        def fake(kind, doi, key):
            calls.append((kind, doi))
            return [{"doi": f"10.x/{kind}", "title": "t", "journal": "J", "year": 2020}]
        now = time.time()
        stats1 = related.collect_related(self.c, fetcher=fake, key_loader=lambda: "K", now=now,
                                         report=lambda **kw: None)
        self.assertEqual(stats1["done"], 2)
        stats2 = related.collect_related(self.c, fetcher=fake, key_loader=lambda: "K", now=now + 3600,
                                         report=lambda **kw: None)
        self.assertEqual((stats2["done"], stats2["skipped"]), (0, 2))
        self.assertEqual(len(calls), 2)  # 第二次零新增请求
        # 30 天后过期才重抓
        stats3 = related.collect_related(self.c, fetcher=fake, key_loader=lambda: "K",
                                         now=now + 31 * 86400, report=lambda **kw: None)
        self.assertEqual(stats3["done"], 2)
        self.assertEqual(len(calls), 4)


if __name__ == "__main__":
    unittest.main()
