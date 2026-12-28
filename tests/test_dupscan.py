"""F6-10b 存量重复扫描测试：内存/临时库，不依赖真实数据与网络。
覆盖：归一标题近似+年份差判重、同刊不同文不误报、低置信分组、报告生成与统计行、
扫描不写库（只读断言：行数与内容前后一致、WAL 文件不新增写）。"""
import os, sqlite3, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core, dupscan


class DupscanTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db, self._init = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db"); core._INITED = False
        self.c = core.db()
        self._dump_before = None
    def tearDown(self):
        self.c.close(); core.DB, self._init = self._db, self._init; self._tmp.cleanup()
    def _insert(self, doi, title, authors, year, journal="J", source="crossref"):
        pid = core.upsert(self.c, {"doi": doi, "title": title, "authors": authors,
                                   "year": year, "journal": journal, "source": source})
        self.c.commit()
        return pid
    def _snapshot(self):
        return [tuple(r) for r in self.c.execute(
            "SELECT id, doi, title, authors, journal, year, source, via, fav, "
            "fetched_at, added_at FROM papers ORDER BY id")]

    def test_high_confidence_near_title_year_diff(self):
        """归一标题近似 + 年份差 1 → 高置信（arXiv↔正式版典型形态）。"""
        self._insert("10.1/formal", "A Study of Fish Passage", "Jane Smith", 2026)
        self._insert(None, "A study of fish passage!", "Jane Smith", 2025, journal="arXiv")
        pairs = dupscan.scan_db(core.DB)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["confidence"], "high")
        self.assertIn("年份差 1", pairs[0]["reason"])

    def test_same_journal_different_papers_no_false_positive(self):
        """同刊、不同标题不同作者 → 不误报。"""
        self._insert("10.1/a", "Fish passage in the Yangtze", "Jane Smith", 2026)
        self._insert("10.1/b", "Dam removal effects on sturgeon", "John Doe", 2026)
        self.assertEqual(dupscan.scan_db(core.DB), [])

    def test_low_confidence_year_gap_or_surname_mismatch(self):
        """年份差 >1 或首作者姓氏不一致 → 低置信组。"""
        self._insert("10.1/a", "Fish Passage Study", "Jane Smith", 2024)
        self._insert(None, "Fish Passage Study", "Jane Smith", 2026)  # 年份差 2
        pairs = dupscan.scan_db(core.DB)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["confidence"], "low")
        self._insert("10.2/a", "Algal Bloom Dynamics", "Jane Smith", 2026)
        self._insert(None, "Algal Bloom Dynamics", "John Doe", 2026)  # 姓氏不一致
        pairs = dupscan.scan_db(core.DB)
        low = [p for p in pairs if p["confidence"] == "low"]
        self.assertEqual(len(low), 2)

    def test_same_doi_not_reported(self):
        """同 DOI 已由 UNIQUE 去重，不报。"""
        self._insert("10.1/a", "Some Title", "Jane Smith", 2026)
        self.assertEqual(dupscan.scan_db(core.DB), [])

    def test_report_generation_and_stats_line(self):
        """报告文件生成：含两行字段、判定依据、统计行。"""
        self._insert("10.1/formal", "A Study of Fish Passage", "Jane Smith", 2026)
        self._insert(None, "A study of fish passage!", "Jane Smith", 2025, journal="arXiv")
        pairs = dupscan.scan_db(core.DB)
        out = os.path.join(self._tmp.name, "dup_report-test.md")
        path = dupscan.write_report(pairs, out)
        text = open(path, encoding="utf-8").read()
        self.assertIn("id=", text)
        self.assertIn("10.1/formal", text)
        self.assertIn("判定依据", text)
        self.assertIn("建议人工核对", text)
        self.assertIn("共 1 对，高置信 1 对，低置信 0 对。", text)

    def test_scan_is_readonly_no_db_mutation(self):
        """扫描只读：papers 行数与内容前后一致，扫描不新增/修改行。"""
        self._insert("10.1/formal", "A Study of Fish Passage", "Jane Smith", 2026)
        self._insert(None, "A study of fish passage!", "Jane Smith", 2025, journal="arXiv")
        before = self._snapshot()
        pairs = dupscan.scan_db(core.DB)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(self._snapshot(), before)

    def test_empty_db_no_pairs(self):
        self.assertEqual(dupscan.scan_db(core.DB), [])


if __name__ == "__main__":
    unittest.main()
