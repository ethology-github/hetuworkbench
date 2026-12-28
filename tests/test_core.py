"""核心逻辑测试（F6-6）：schema 迁移幂等、upsert 去重、排序公式、FTS trigram 检索。
每个用例独立临时库，绝不触碰真实 data/hetu.db。"""
import os, sqlite3, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hetu import core


class DbTestCase(unittest.TestCase):
    """每用例切换 core.DB 到独立临时文件并重置初始化标记。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._real_db, self._real_inited = core.DB, core._INITED
        core.DB = os.path.join(self._tmp.name, "hetu.db")
        core._INITED = False
        self.c = core.db()

    def tearDown(self):
        try:
            self.c.close()
        except Exception:
            pass
        core.DB, core._INITED = self._real_db, self._real_inited
        self._tmp.cleanup()


class TestSchemaMigrate(DbTestCase):
    def test_fresh_db_reinit_idempotent(self):
        """全新库重复初始化不炸，迁移列齐全。"""
        c2 = core.db(); c2.close()
        cols = {r[1] for r in self.c.execute("PRAGMA table_info(papers)")}
        for col in ("fav", "feedback", "summary", "issn", "hidden", "fav_at", "added_at", "summary_zh"):
            self.assertIn(col, cols)

    def test_old_db_upgrade_idempotent(self):
        """旧库（无新增列）经 db() 补列；重复执行不报错；added_at 回填。"""
        old = os.path.join(self._tmp.name, "old.db")
        con = sqlite3.connect(old)
        con.execute("""CREATE TABLE papers(
            id INTEGER PRIMARY KEY, doi TEXT UNIQUE, title TEXT, authors TEXT,
            journal TEXT, year INTEGER, date TEXT, abstract TEXT, url TEXT,
            source TEXT, directions TEXT, score REAL DEFAULT 0, fetched_at TEXT)""")
        con.execute("INSERT INTO papers(doi,title,score,fetched_at) "
                    "VALUES('10.1/x','旧文献',3,'2026-01-01 00:00')")
        con.commit(); con.close()
        core.DB = old; core._INITED = False
        c1 = core.db(); c1.close()          # 第一次：补列 + 建 FTS
        c2 = core.db()                      # 第二次：列已存在，应无操作不报错
        cols = {r[1] for r in c2.execute("PRAGMA table_info(papers)")}
        self.assertIn("fav", cols); self.assertIn("summary_zh", cols)
        row = c2.execute("SELECT title, added_at FROM papers WHERE doi='10.1/x'").fetchone()
        self.assertEqual(row["title"], "旧文献")
        self.assertTrue(row["added_at"])    # added_at 只记首次入库
        c2.close()


class TestUpsert(DbTestCase):
    def test_same_doi_updates_and_merges(self):
        """同 DOI（含前缀/大小写差异）归一为一条：方向合并、摘要只补不删、分数取最大。"""
        a = {"doi": "10.1000/ABC", "title": "T", "directions": ["qingjiang"],
             "abstract": "orig", "score": 5}
        b = {"doi": "https://doi.org/10.1000/abc", "title": "T2", "directions": ["sturgeon"],
             "abstract": "", "score": 2}
        id1 = core.upsert(self.c, a); self.c.commit()
        id2 = core.upsert(self.c, b); self.c.commit()
        self.assertEqual(id1, id2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"], 1)
        r = self.c.execute("SELECT * FROM papers WHERE id=?", (id1,)).fetchone()
        self.assertEqual(r["doi"], "10.1000/abc")                       # 归一化
        self.assertIn("qingjiang", r["directions"])
        self.assertIn("sturgeon", r["directions"])                       # 方向合并不覆盖
        self.assertEqual(r["abstract"], "orig")                          # 摘要只补不删
        self.assertEqual(r["score"], 5)                                  # 分数取 max 不被清零

    def test_no_doi_dedup_by_normalized_title(self):
        """无 DOI 按标题归一（去标点/空白/大小写）去重。"""
        id1 = core.upsert(self.c, {"title": "Same Title Here!", "directions": ["top"]}); self.c.commit()
        id2 = core.upsert(self.c, {"title": "same   title here", "directions": ["profile"]}); self.c.commit()
        self.assertEqual(id1, id2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"], 1)

    def test_different_doi_separate_rows(self):
        core.upsert(self.c, {"doi": "10.1/a", "title": "A"}); self.c.commit()
        core.upsert(self.c, {"doi": "10.1/b", "title": "B"}); self.c.commit()
        self.assertEqual(self.c.execute("SELECT COUNT(*) n FROM papers").fetchone()["n"], 2)


class TestOrderFormula(DbTestCase):
    """排序公式：score + feedback×5 + fav×3，日期次之，id 兜底。"""

    def _insert(self, doi, score, feedback=0, fav=0, date="2026-01-01"):
        self.c.execute("INSERT INTO papers(doi,title,score,feedback,fav,date) VALUES(?,?,?,?,?,?)",
                       (doi, doi, score, feedback, fav, date))

    def test_weights(self):
        from hetu.server import RADAR_ORDER
        self._insert("a", 10)                 # 10
        self._insert("b", 0, feedback=1)      # 5
        self._insert("c", 0, fav=1)           # 3
        self._insert("d", 0)                  # 0
        self.c.commit()
        ids = [r["doi"] for r in self.c.execute("SELECT doi FROM papers" + RADAR_ORDER)]
        self.assertEqual(ids, ["a", "b", "c", "d"])

    def test_date_tiebreak(self):
        from hetu.server import RADAR_ORDER
        self._insert("old", 1, date="2020-01-01")
        self._insert("new", 1, date="2026-06-01")
        self.c.commit()
        ids = [r["doi"] for r in self.c.execute("SELECT doi FROM papers" + RADAR_ORDER)]
        self.assertEqual(ids, ["new", "old"])

    def test_id_tiebreak_stable(self):
        from hetu.server import RADAR_ORDER
        self._insert("first", 1, date="2026-01-01")
        self._insert("second", 1, date="2026-01-01")
        self.c.commit()
        ids = [r["doi"] for r in self.c.execute("SELECT doi FROM papers" + RADAR_ORDER)]
        self.assertEqual(ids, ["second", "first"])  # 同分同日 id 大者前，切片稳定


class TestFtsSearch(DbTestCase):
    def test_english_hit(self):
        core.upsert(self.c, {"doi": "10.2/en", "title": "Wetland networks and fish passage",
                             "abstract": "Connectivity matters for fish."})
        self.c.commit()
        ids = [r["doi"] for r in core.search(self.c, "wetland")]
        self.assertIn("10.2/en", ids)

    def test_chinese_hit(self):
        core.upsert(self.c, {"doi": "10.2/zh", "title": "水生态修复与鱼类洄游研究",
                             "abstract": "河流连通性对洄游影响大。"})
        self.c.commit()
        ids = [r["doi"] for r in core.search(self.c, "水生态")]
        self.assertIn("10.2/zh", ids)

    def test_like_fallback_for_short_query(self):
        """单字查询 FTS trigram 不中，退回 LIKE 仍能命中。"""
        core.upsert(self.c, {"doi": "10.3/zh", "title": "水生态研究", "abstract": ""})
        self.c.commit()
        ids = [r["doi"] for r in core.search(self.c, "水")]
        self.assertIn("10.3/zh", ids)

    def test_no_match(self):
        core.upsert(self.c, {"doi": "10.4/x", "title": "Only about sturgeon", "abstract": ""})
        self.c.commit()
        self.assertEqual(core.search(self.c, "quantum"), [])


if __name__ == "__main__":
    unittest.main()