"""F6-8a 相关文献测试：窗口跳过/过期重抓、无 key 静默降级、top 20 与 cited_by 年份倒序、kind/via 写入。"""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core
from hetu import related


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


if __name__ == "__main__":
    unittest.main()
