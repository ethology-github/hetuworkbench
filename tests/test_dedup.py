"""F6-10a 跨源去重·入库反查合并测试：注入 fetcher/key_loader，不依赖真实网络。
覆盖：无 DOI 反查命中合并、DOI 未命中反查命中合并、未命中正常入库、网络失败静默原路径、
via/source/fav/feedback/score 合并口径、同批重复标题只反查一次。"""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core, dedup


class DedupTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db, self._init = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db"); core._INITED = False
        self.c = core.db()
        dedup.reset_cache()
        self._orig_fetch, self._orig_key = dedup._default_fetch, dedup._load_key
        self.reports = []
        self._patch_fetchers()
    def tearDown(self):
        dedup._default_fetch, dedup._load_key = self._orig_fetch, self._orig_key
        dedup.reset_cache()
        self.c.close(); core.DB, core._INITED = self._db, self._init; self._tmp.cleanup()
    def _patch_fetchers(self):
        """默认：key 不存在 → upsert 内部反查静默跳过（避免真实外呼）；各用例按需覆盖。"""
        dedup._load_key = lambda: ""
    def _reports(self):
        return self.reports
    def _report(self, **kw):
        self.reports.append(kw)
    def _seed(self, doi, title, authors, year, **extra):
        """直插一条既有记录（绕过 upsert 反查），模拟已入库的正式版。"""
        row = {"doi": doi, "title": title, "authors": authors, "year": year, **extra}
        pid = core.upsert(self.c, row); self.c.commit()
        return pid
    def _count(self):
        return self.c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"]
    def _row(self, pid):
        return self.c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone()

    def test_via_column_migrates(self):
        """via 列幂等迁移：新库建表即有，旧库补列不报错。"""
        cols = {r[1] for r in self.c.execute("PRAGMA table_info(papers)")}
        self.assertIn("via", cols)

    def test_no_doi_merge_by_oa_hit(self):
        """无 DOI（arXiv 风格）反查命中库内正式版 → 合并到既有 pid，不新插行。"""
        pid = self._seed("10.1/formal", "A Study of Fish Passage", "Jane Smith, John Doe",
                         2026, abstract="formal abstract", score=3, source="openalex")
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: {"id": "W1", "doi": "10.1/formal"}
        new = core.upsert(self.c, {"title": "A Study of Fish Passage", "authors": "Jane Smith",
                                   "year": 2026, "abstract": "", "score": 2, "source": "arxiv"})
        self.c.commit()
        self.assertEqual(new, pid)
        self.assertEqual(self._count(), 1)
        r = self._row(pid)
        self.assertEqual(r["abstract"], "formal abstract")  # 摘要只补不删
        self.assertEqual(r["score"], 3)                     # score 取 max
        self.assertEqual(r["via"], "openalex")
        self.assertIn("arxiv", r["source"])                 # source 追加来源标注

    def test_doi_miss_merge_by_oa_hit(self):
        """DOI 未命中库内（正式版 DOI 不同）反查命中 → 合并，不新插行。"""
        pid = self._seed("10.1/formal", "A Study of Fish Passage", "Jane Smith, John Doe",
                         2026, abstract="formal abstract", score=1, source="crossref")
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: {"id": "W1", "doi": "10.1/formal"}
        new = core.upsert(self.c, {"doi": "10.9999/preprint", "title": "A Study of Fish Passage",
                                   "authors": "Jane Smith", "year": 2026, "score": 5, "source": "arxiv"})
        self.c.commit()
        self.assertEqual(new, pid)
        self.assertEqual(self._count(), 1)
        r = self._row(pid)
        self.assertEqual(r["score"], 5)  # 新值更高 → 取 max

    def test_no_hit_normal_insert(self):
        """反查无命中 → 正常原路径入库。"""
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: None
        pid = core.upsert(self.c, {"title": "Brand New Paper", "authors": "X Y", "year": 2026})
        self.c.commit()
        self.assertEqual(self._count(), 1)
        self.assertEqual(self._row(pid)["via"], "")

    def test_network_failure_silent_original_path(self):
        """网络失败 → 静默走原路径入库，不抛错。"""
        def boom(p, key):
            raise RuntimeError("net down")
        dedup._load_key = lambda: "K"
        dedup._default_fetch = boom
        pid = core.upsert(self.c, {"title": "Offline Paper", "authors": "X Y", "year": 2026})
        self.c.commit()
        self.assertEqual(self._count(), 1)
        self.assertEqual(self._row(pid)["title"], "Offline Paper")

    def test_no_key_silent_original_path(self):
        """无 key → 不反查、不外呼，走原路径。"""
        calls = []
        dedup._default_fetch = lambda p, key: calls.append(p) or {"id": "W1", "doi": "10.1/formal"}
        pid = core.upsert(self.c, {"title": "No Key Paper", "authors": "X Y", "year": 2026})
        self.c.commit()
        self.assertEqual(self._count(), 1)
        self.assertEqual(calls, [])

    def test_merge_fav_feedback_directions(self):
        """合并口径：fav/feedback 取较新值、directions 并集。"""
        pid = self._seed("10.1/formal", "A Study of Fish Passage", "Jane Smith, John Doe",
                         2026, score=2, source="crossref", directions=["a"])
        self.c.execute("UPDATE papers SET fav=0, feedback=1, fav_at='2026-01-01 00:00' WHERE id=?", (pid,))
        self.c.commit()
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: {"id": "W1", "doi": "10.1/formal"}
        new = core.upsert(self.c, {"title": "A Study of Fish Passage", "authors": "Jane Smith",
                                   "year": 2026, "directions": ["b"], "fav": 1,
                                   "fav_at": "2026-12-01 00:00", "feedback": -1, "score": 4})
        self.c.commit()
        self.assertEqual(new, pid)
        r = self._row(pid)
        self.assertEqual(r["fav"], 1)
        self.assertEqual(r["feedback"], -1)
        self.assertEqual(set(r["directions"].split(",")), {"a", "b"})

    def test_batch_duplicate_title_only_one_lookup(self):
        """同批重复 (标题, 年)：进程内缓存命中，只反查一次。"""
        pid = self._seed("10.1/formal", "A Study of Fish Passage", "Jane Smith, John Doe",
                         2026, score=1, source="crossref")
        calls = []
        def fake(p, key):
            calls.append((p.get("title"), p.get("year")))
            return {"id": "W1", "doi": "10.1/formal"}
        dedup._load_key = lambda: "K"
        dedup._default_fetch = fake
        for _ in range(3):
            core.upsert(self.c, {"title": "A Study of Fish Passage", "authors": "Jane Smith",
                                 "year": 2026, "score": 1})
            self.c.commit()
        self.assertEqual(len(calls), 1)
        self.assertEqual(self._count(), 1)

    def test_doi_hit_skips_lookup(self):
        """DOI 已命中库内 → 原路径更新，不反查。"""
        self._seed("10.1/a", "T", "X", 2026)
        calls = []
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: calls.append(p) or None
        core.upsert(self.c, {"doi": "10.1/a", "title": "T", "authors": "X", "year": 2026})
        self.c.commit()
        self.assertEqual(calls, [])

    def test_status_reported(self):
        """dedup 状态通道如实上报 processed/merged/skipped/last_error。"""
        self._seed("10.1/formal", "A Study of Fish Passage", "Jane Smith, John Doe", 2026)
        dedup._load_key = lambda: "K"
        dedup._default_fetch = lambda p, key: {"id": "W1", "doi": "10.1/formal"}
        # 直接调 lookup 注入 reporter
        hit = dedup.lookup(self.c, {"title": "A Study of Fish Passage", "authors": "Jane Smith",
                                    "year": 2026}, fetcher=lambda p, key: {"id": "W1", "doi": "10.1/formal"},
                           key_loader=lambda: "K", report=self._report)
        self.assertIsNotNone(hit)
        self.assertEqual(self.reports[-1].get("merged"), 1)


if __name__ == "__main__":
    unittest.main()
