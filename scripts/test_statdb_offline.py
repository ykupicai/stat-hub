"""統計資料庫離線回歸。只使用固定回應、暫存檔及記憶體資料庫。"""
import gc
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "stat_mcp"), str(ROOT / "scripts")]

import requests
from lxml import html
import server
import afa_harvest
import census_tables
import check_updates
import cyhg_stat08_清冊 as reports
import fetchers
import geo
import kcg
import lvr
import publish_db_snapshot as snapshot
import stat_http
import store


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(gc.collect)
        self.tmp = Path(tmp.name)
        for obj, key, value in [
            (requests.Session, "request", Mock(side_effect=AssertionError("禁止連網"))),
            (lvr, "DB", self.tmp / "lvr.sqlite"), (lvr, "RAW", self.tmp),
            (store, "DB_PATH", self.tmp / "stat.sqlite"), (store, "RAW_DIR", self.tmp),
            (store, "ROOT", self.tmp), (fetchers, "CACHE", self.tmp), (fetchers, "ROOT", self.tmp)
        ]:
            p = patch.object(obj, key, value)
            p.start()
            self.addCleanup(p.stop)

    def test_year(self):
        self.assertEqual([store._year(s) for s in ("2024年", "2024", "民國113年", "99年", "12345年")],
                         [113, 113, 113, 99, None])
        self.assertTrue(stat_http.year_matches("99年", 2010))

    def test_axis(self):
        for prefix in ([], [["地區", "收量", "收量"]]):
            meta, facts = store.parse_grid(prefix + [["地區", "2023", "2024"], ["甲區", "10", "20"], ["乙區", "-", "40"]])
            self.assertEqual(meta["body_rows"][0], len(prefix) + 1)
            self.assertEqual([(x["area"], x["year"], x["value"]) for x in facts],
                             [("甲區", 112, 10), ("甲區", 113, 20), ("乙區", 112, None), ("乙區", 113, 40)])

    def test_ods(self):
        from odf.opendocument import OpenDocumentSpreadsheet
        from odf.table import Table, TableRow, TableCell
        from odf.text import P
        doc = OpenDocumentSpreadsheet()
        tab = Table(name="表")
        doc.spreadsheet.addElement(tab)
        tab.addElement(TableRow(numberrowsrepeated=6))
        row = TableRow(numberrowsrepeated=51)
        row.addElement(TableCell(numbercolumnsrepeated=301))
        cell = TableCell()
        cell.addElement(P(text="123"))
        row.addElement(cell)
        tab.addElement(row)
        f = self.tmp / "sample.ods"
        doc.save(str(f))
        grid = store.read_workbook(f)[0][1]
        self.assertEqual(len(grid), 57)
        self.assertEqual(grid[56][301], "123")

    def test_existing_table(self):
        c = store.connect()
        self.addCleanup(c.close)
        args = (c, "agrstat:AX", "02", "表", 114, "", None)
        store.save_dataset(*args, [("s", [["年度", "值"], ["113年", "1"], ["114年", "2"]])])
        for bad in ([], [["甲區", "9"]]):
            with self.assertRaises(ValueError):
                store.save_dataset(*args, [("s", bad)])
            self.assertEqual(c.execute("select sum(value) from facts").fetchone()[0], 3)

    def test_county(self):
        self.assertEqual(geo.verify_labels([], "臺南市")["結論"], "未驗證")
        self.assertEqual(geo.verify_labels(geo.flat_strings(["1"] * 20000 + ["新北市"]), "臺南市")["結論"], "警告")
        self.assertEqual(server._attach_check({"rows": [{"地區": "臺南市"}], "還有更多": True},
                                             {"說明": []}, "臺南市")["縣市檢查"]["結論"], "抽查通過")
        self.assertEqual(geo.check_area_tokens([], "臺南縣")["結論"], "拒絕")

    def test_sql(self):
        c = store.connect()
        store.save_dataset(c, "s", "06b", "試驗", 114, "", None,
                           [("s", [["地區", "收量"], ["台南市", "10"], ["嘉義縣", "20"]])])
        c.close()
        for area in ("台 南市", "臺南市"):
            r = server.stat_db_find("收量", area=area)
            self.assertEqual([x["數值"] for x in r["rows"]], [10])

    def test_kcg(self):
        form = '<form><input name="noofvar" value="1"><input name="var1" value="年度"><select name="values1"><option value="x">113年</option></select></form>'
        with patch.object(kcg, "find", return_value=dict(ma="x", ti="x", path="x")), patch.object(
                kcg, "_get", return_value=Mock(text=form)), patch.object(stat_http, "read") as read:
            for years in ([115], [113, 114]):
                with self.assertRaisesRegex(ValueError, "缺少指定年度"):
                    kcg.query("x", years)
            read.assert_not_called()
            read.return_value.text = "<table><tr><th>年度</th><th>量</th></tr><tr><td>113年</td><td>42</td></tr></table>"
            self.assertEqual(kcg.query("x", [2024])["selected"]["年度"], ["113年"])

    def test_stat08(self):
        s = Mock()
        s.get.return_value.text = s.post.return_value.text = "<html/>"
        with patch.object(reports, "parse", return_value=([{"office": "錯誤機關"}], [])):
            with self.assertRaisesRegex(RuntimeError, "第1頁"):
                reports.fetch_office(s, "1", url="offline", offices={"1": "正確機關"})

    def test_climate(self):
        import cwa_codis_fetch
        (self.tmp / "codis_A.json").write_text("{")
        data = {"data": [{"dts": [{"DataYearMonth": "2025-01", "AirTemperature": {"Mean": 20}}]}]}
        with patch.object(cwa_codis_fetch, "fetch_monthly", return_value=data) as fetch:
            result = fetchers.climate_stats("A", 2025, 2025)
            self.assertEqual(result["各指標有效年數"]["降水量"][0], 0)
            self.assertEqual(result["各指標有效年數"]["平均溫度"][0], 1)
            self.assertIsNone(fetchers.climate_stats("A", 2026, 2026)["annual"]["平均溫度"])
            fetch.assert_called_once()

    def test_snapshot(self):
        new, old = self.tmp / "new", self.tmp / "stat.sqlite"
        new.write_bytes(b"new")
        old.write_bytes(b"old")
        with self.assertRaises(RuntimeError):
            snapshot.publish_verified(new, old, "bad")
        self.assertEqual(old.read_bytes(), b"old")
        snapshot.publish_verified(new, old, snapshot.sha256(new))
        self.assertEqual(old.read_bytes(), b"new")
        self.assertEqual((self.tmp / "stat.sqlite.bak").read_bytes(), b"old")

    def test_lvr_bad(self):
        f = self.tmp / "lvr_landcsv_115S1.zip"
        for manifest in (None, "name,schema,description\na_lvr_land_a.csv,s,臺北市不動產買賣"):
            with zipfile.ZipFile(f, "w") as z:
                z.writestr("padding", "0"*1200)
                if manifest:
                    z.writestr("manifest.csv", manifest)
            with self.assertRaises(ValueError):
                lvr.harvest("115S1", counties=["臺北市"])
            c = sqlite3.connect(lvr.DB)
            self.assertEqual(c.execute("select count(*) from lvr_seasons").fetchone()[0], 0)
            c.close()

    def test_lvr_empty(self):
        with zipfile.ZipFile(self.tmp / "lvr_landcsv_115S1.zip", "w") as z:
            z.writestr("padding", "0"*1200)
            z.writestr("manifest.csv", "name,schema,description\na_lvr_land_a.csv,s,臺北市不動產買賣")
            z.writestr("a_lvr_land_a.csv", "編號,鄉鎮市區,交易年月日\nid,town,date\n")
        self.assertEqual(lvr.harvest("115S1", counties=["臺北市"])["rows"], 0)
        with self.assertRaises(ValueError):
            lvr.harvest("115S1", counties=["臺北市"], need_build=True)

    def test_lvr_filters(self):
        with self.assertRaises(ValueError):
            lvr.query("臺北市", date_from="11301")
        r = lvr.rent_summary([dict(extra={}, 總價=None, 建物面積=0, 單價=None)])["（未填）"]
        self.assertEqual(r["建物面積有效筆數"], 1)
        self.assertIsNone(r["月租金中位數_元"])

    def test_retry(self):
        c = Mock()
        c.get.side_effect = [requests.ConnectionError("reset"), Mock(text="ok")]
        with patch.object(stat_http.time, "sleep"):
            self.assertEqual(stat_http.read(c, "offline").text, "ok")
        self.assertTrue(stat_http.session().verify)
        with self.assertRaises(ValueError):
            stat_http.table_rows(html.fromstring("<p>error</p>"), "offline")

    def test_local(self):
        for name in ["local_paths.json", "案件/_備份/x.csv", "案件/中山區_權屬/x.json"]:
            f = self.tmp / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("{}")
            with self.assertRaises(ValueError):
                fetchers.read_local(name)
        self.assertEqual(fetchers.list_local(), [])

    def test_updates(self):
        with self.assertRaises(ValueError):
            check_updates._year_result("未知", [], [114])

    def test_farm(self):
        s = Mock()
        s.post.return_value.text = "<table><tr><th>縣市鄉鎮名稱</th></tr><tr/><tr><td>民雄鄉</td><td></td><td>…</td><td></td><td>0</td></tr></table>"
        self.assertEqual(afa_harvest.query(s, "114", "x", "y")["民雄鄉"], (None, 0.0))


    def test_format_fallback(self):
        from openpyxl import Workbook
        f = self.tmp / "x.xlsx"
        book = Workbook()
        book.active.append(["地區", "收量"])
        book.active.append(["甲區", 8])
        book.save(f)
        files = [{"title": "x." + ext, "url": "offline"} for ext in ("ods", "xlsx")]
        client = Mock()
        client.get.side_effect = [Mock(content=b"PK invalid"), Mock(content=f.read_bytes())]
        with patch.object(census_tables, "_census_name", return_value="普查"), patch.object(
                census_tables, "_session", return_value=client):
            r = census_tables.harvest("普查", 109, pending=[dict(sub="測試", path="測試", table="x", files=files)])
            self.assertEqual(r[0]["facts"], 1)
            self.assertEqual(client.get.call_count, 2)

    def test_package_partial(self):
        with patch.object(server.harvest, "harvest_fa", return_value=[{"facts": 5}, {"error": "缺表"}]) as load:
            for _ in range(2):
                self.assertIn("錯誤", server.stat_fetch("fa", year=114))
            self.assertEqual(load.call_count, 2)

    def test_local_editions(self):
        c = store.connect()
        c.execute(server.pingtung_yearbook.DOCS_SQL)
        c.execute("INSERT INTO docs(doc_id,source,year,title,text) VALUES('x','10c',114,'統計','資料')")
        c.commit()
        c.close()
        with patch.object(server.pingtung_yearbook, "editions", return_value={"113": {}, "114": {}}), patch.object(
                server.pingtung_yearbook, "ensure", return_value={}):
            r = server.stat_pingtung_yearbook(query="統計")
            self.assertEqual(r["已下載年度"], [114])

    def test_lease(self):
        with zipfile.ZipFile(self.tmp / "lvr_landcsv_115S1.zip", "w") as z:
            z.writestr("padding", "0"*1200)
            z.writestr("manifest.csv", "name,schema,description\na_lvr_land_c.csv,s,臺北市不動產租賃")
            z.writestr("a_lvr_land_c.csv", "編號,鄉鎮市區,租賃年月日,有無電梯\nid,town,date,lift\n1,中正區,1141101,\n2,中正區,1141102,無\n")
        r = lvr.query("台北市", kind="租賃", season_list=["115S1"], elevator=False)
        self.assertEqual([row["編號"] for row in r["rows"]], ["2"])
        self.assertTrue(lvr.harvest("115S1", counties=["臺北市"])["cached"])


    def test_archive_agrstat(self):
        files = sorted((ROOT / "資料庫/原始檔/agrstat").glob("*_*-*.json"))
        if not files:
            self.skipTest("本機無農業部原始表")
        for p in files:
            start, end = map(int, p.stem.rsplit("_", 1)[1].split("-"))
            _, facts = store.parse_grid(json.loads(p.read_text(encoding="utf-8")), filled=True)
            self.assertEqual({f["year"] for f in facts}, set(range(start, end + 1)), p.name)
            if p.stem.startswith("AB01_") and start <= 114 <= end:
                hits = [f["value"] for f in facts if f["area"] == "嘉義縣" and f["year"] == 114
                        and f["col_label"].startswith("耕地面積") and f["col_label"].endswith("合計 / 嘉義縣")]
                self.assertIn(73087.21, hits)

    def test_archive_lvr(self):
        import shutil
        src = ROOT / "資料庫/原始檔/12-實價登錄/lvr_landcsv_115S3.zip"
        if not src.exists():
            self.skipTest("本機無 115S3 季包")
        shutil.copyfile(src, self.tmp / src.name)
        result = lvr.harvest("115S3", counties=["臺北市"], need_build=True)
        self.assertGreater(result["rows"], 0)
        self.assertTrue(lvr.harvest("115S3", counties=["臺北市"], need_build=True)["cached"])
        with sqlite3.connect(lvr.DB) as con:
            self.assertEqual(con.execute("select distinct county from lvr_tx").fetchall(), [("臺北市",)])
            self.assertGreater(con.execute("select count(*) from lvr_build").fetchone()[0], 0)
        con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
