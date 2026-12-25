"""「取對縣市」回測：已知數字比對＋縣市檢查的正反向測試。需要網路（即時查詢各縣市平台）。
執行：python scripts/test_county_integrity.py        全部（約 1～3 分鐘）
      python scripts/test_county_integrity.py --offline   只跑不需網路的名冊與檢查邏輯測試
結果：每項印 PASS／FAIL／SKIP；有 FAIL 時結束碼為 1，只有 SKIP 而無 FAIL 時為 2。
已知數字出處：各縣市取數當時與原始報表、農業部 AB01 核對相符者（見 CLAUDE.md 與 stat-hub 取數紀錄）。
"""
import io
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "stat_mcp"))
if "--offline" not in sys.argv:
    import pandas  # noqa  (Windows 上要先 import)
import geo  # noqa: E402

try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
except Exception:
    pass
DB = ROOT / "資料庫"
res = []


def rec(name, ok, detail=""):
    res.append((name, ok))
    print(("PASS" if ok is True else "SKIP" if ok is None else "FAIL"), name, detail)


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ValueError as e:
        return str(e)


def _numbers(obj):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, str):
        for m in re.findall(r"-?\d[\d,\s]*\.?\d*", obj):
            try:
                yield float(re.sub(r"[,\s]", "", m))
            except ValueError:
                pass
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _numbers(v)


def has_number(obj, target, tol=0.005):
    """資料裡任何格子的數字（字串去掉千分位與空白、或數值）等於 target。"""
    return any(abs(x - target) <= tol for x in _numbers(obj))


# ------------------------------------------------------------------ A. 名冊與檢查邏輯（離線）
roster = json.loads((DB / "索引" / "行政區.json").read_text(encoding="utf-8"))["縣市"]
rec("名冊 22 縣市", len(roster) == 22, f"{len(roster)} 縣市、{sum(map(len, roster.values()))} 鄉鎮市區")
rec("名冊 臺北市 12 區", len(roster["臺北市"]) == 12)
rec("嘉義片段被拒", geo.check_area_tokens(["嘉義"])["結論"] == "拒絕")
rec("新竹片段被拒", geo.check_area_tokens(["新竹"])["結論"] == "拒絕")
rec("東區重名被拒", geo.check_area_tokens(["東區"])["結論"] == "拒絕")
rec("東區指定臺南市通過", geo.check_area_tokens(["東區"], "臺南市")["結論"] == "通過")
rec("東區指定嘉義縣被拒", geo.check_area_tokens(["東區"], "嘉義縣")["結論"] == "拒絕")
rec("縣市與來源不符被拒", geo.check_area_tokens(["臺南市"], "嘉義縣")["結論"] == "拒絕")
rec("台/臺 通用", geo.check_area_tokens(["台南市"], "臺南市")["結論"] == "通過")
rec("歷史名稱提示", "歷史名稱" in "".join(geo.check_area_tokens(["臺南縣"])["說明"]))
rec("事後驗證 抓到外縣市", geo.verify_labels(["嘉義縣", "民雄鄉", "臺南市"], "嘉義縣")["結論"] == "警告")
rec("事後驗證 正常通過", geo.verify_labels(["臺南市", "新營區", "東區", "中西區"], "臺南市")["結論"] == "通過")
rec("事後驗證 縣市前綴", geo.verify_labels(["新北市板橋區", "臺北市中正區"], "新北市")["結論"] == "警告")
if "--offline" in sys.argv:
    bad = [n for n, ok in res if ok is False]
    print(f"\n{len(res)} 項，失敗 {len(bad)}")
    sys.exit(1 if bad else 0)

import fetchers, ntpc, kcg, tpe, tyc, hcc, lvr, server  # noqa: E402


def catalog_urls(path, kw):
    out = []

    def w(x):
        if isinstance(x, dict):
            u = x.get("url") or x.get("u")
            n = x.get("name", "")
            if isinstance(u, str) and "varval3" in u and any(k in n for k in kw):
                out.append((n, u))
            for v in x.values():
                w(v)
        elif isinstance(x, list):
            for v in x:
                w(v)
    w(json.loads(Path(path).read_text(encoding="utf-8")))
    return out


def dgbas_known(county, folder, kw, year, area, value, max_tables=25):
    name = f"{county} {year} {'/'.join(kw)}＝{value:,}"
    f = DB / "11_各縣市主計處資料庫查詢平台" / county / "目錄.json"
    tabs = catalog_urls(f, kw)
    responses = 0
    for n, u in tabs[:max_tables]:
        try:
            r = fetchers.dgbas_query(u, [year], [area])
        except ValueError as e:
            rec(name, False, f"縣市檢查拒絕了正確查詢：{e}")
            return
        except Exception:
            continue
        responses += 1
        if has_number(r.get("rows"), value):
            c = r["縣市檢查"]
            rec(name, c["結論"] == "通過", f"表「{n[:20]}」；縣市檢查={c['結論']}")
            return
    rec(name, False if responses or not tabs else None, f"前 {min(len(tabs), max_tables)} 張相關表內找不到此數字（可能表名不同）")


# ------------------------------------------------------------------ B. 已知數字回測（即時查詢）
dgbas_known("彰化縣", "", ["農耕土地面積"], 114, "彰化縣", 60829.35)
dgbas_known("臺中市", "", ["耕地", "農耕", "耕作"], 113, "臺中市", 45698.22)

for county, mod, ids, yr, val, label in [("新北市", ntpc, None, 113, 22417.16, "耕地"), ]:
    f = DB / "11_各縣市主計處資料庫查詢平台" / "新北市" / "目錄.json"
    tabs = []

    def walk(x):
        if isinstance(x, dict):
            if "id" in x and "農耕土地面積" in x.get("name", ""):
                tabs.append((x["name"], x["id"]))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(json.loads(f.read_text(encoding="utf-8")))
    ok = None
    responses = 0
    for n, i in tabs[:12]:
        try:
            r = ntpc.query(i, [yr])
        except Exception:
            continue
        responses += 1
        if has_number(r.get("rows"), val):
            ok = r["縣市檢查"]["結論"] == "通過"
            rec(f"新北市 {yr} 耕地＝{val:,}", ok, f"表「{n[:20]}」；縣市檢查={r['縣市檢查']['結論']}")
            break
    if ok is None:
        rec(f"新北市 {yr} 耕地＝{val:,}", False if responses or not tabs else None, "前 12 張農耕土地面積表內找不到此數字")

def benchmark(label, result, numeric):
    status = result["縣市檢查"]["結論"]
    ok = False if not numeric or status == "警告" else (True if status == "通過" else None)
    rec(label, ok, f"數值相符={numeric}；地區={status}")


import ris  # noqa: E402

r = ris.query("彰化縣", ym="11412", level="county")
benchmark("彰化縣 114 年底人口＝1,210,206（戶政司）", r, r["合計"]["人口數"] == 1210206)
import segis  # noqa: E402

_, pop = segis.ensure("臺南市")
rec("SEGIS 臺南市 113Y12M 最小統計區加總＝1,857,810",
    pop["資料時間"] == "113Y12M" and sum(map(sum, pop["data"].values())) == 1857810, f"資料時間={pop['資料時間']}")
r = kcg.query("AG300401RA", [114])
benchmark("高雄市 114 耕地＝46,811", r, has_number(r["rows"], 46811))
r = tpe.query("a05013901", [109])
benchmark("臺北市 農牧戶 109 年底＝9,033", r, has_number(r["rows"], 9033))
r = tyc.query("10282", "Y", [113])
vals = [row[-1] for row in r["rows"] if row and isinstance(row[-1], (int, float))]
tot = round(sum(vals), 2)
rec("桃園市 113 農耕土地合計＝30,263.82", abs(tot - 30263.82) < 0.01 and r["縣市檢查"]["結論"] == "通過", f"加總 {tot:,}；縣市檢查={r['縣市檢查']['結論']}")
r = hcc.fetch("132", "114")
benchmark("新竹市 114 農耕土地總計＝2,201.18", r, has_number(r["sheets"], 2201.18))

con = sqlite3.connect(DB / "stat.sqlite")
v = con.execute("select value from facts where dataset_id='agrstat:AB01' and year=114 and area='嘉義縣' "
                "and col_label like '耕地面積%合計 / 嘉義縣'").fetchall()
rec("農業部 AB01 嘉義縣 114 耕地＝73,087.21", any(abs((x[0] or 0) - 73087.21) < 0.005 for x in v))
v = con.execute("select count(*) from facts where dataset_id like 'fa:114%' and area='嘉義縣' and abs(value-6407.57)<0.005").fetchone()[0]
rec("漁業署 嘉義縣 114 總計＝6,407.57", v > 0)
# db 查詢帶縣市時，取回的地區必須是該縣市
r = server.stat_db_find("耕地面積", year=114, area="嘉義縣", source="02", limit=50)
rec("stat_db_find 嘉義縣 資料驗證通過", r["縣市檢查"].get("資料驗證") in ("通過", "抽查通過") and r["筆數"] > 0, f"{r['縣市檢查']}")

# ------------------------------------------------------------------ C. 縣市檢查（需網路的正反向）
cy = catalog_urls(next((DB / "01_嘉義縣主計處_資料庫查詢平台").glob("目錄*.json")), [""])[0][1]
tn = catalog_urls(next(iter((DB / "06_臺南市主計處_資料庫查詢平台").glob("目錄*.json"))), [""])[0][1]
rec("dgbas 嘉義縣網址查臺南市 → 拒絕", raises(fetchers.dgbas_query, cy, [113], ["臺南市"]) is not None)
rec("dgbas 嘉義縣網址寫「嘉義」→ 拒絕", raises(fetchers.dgbas_query, cy, [113], ["嘉義"]) is not None)
rec("dgbas 臺南市網址寫「東區」→ 通過", raises(fetchers.dgbas_query, tn, [113], ["東區"]) is None)
rec("dgbas 臺南市網址寫「中正區」→ 拒絕", raises(fetchers.dgbas_query, tn, [113], ["中正區"]) is not None)
rec("tyc 寫「板橋」→ 拒絕", raises(tyc.query, "10282", "Y", [113], ["板橋"]) is not None)
rec("lvr「台北」→ 拒絕", raises(lvr.query, "台北", None, "買賣", None, None, "11401", "11401") is not None)
rec("lvr 臺南市「中正區」→ 拒絕", raises(lvr.query, "臺南市", "中正區", "買賣", None, None, "11401", "11401") is not None)
r = lvr.query("臺北市", "中正區", "買賣", "土地", None, "11401", "11412", limit=20)
rec("lvr 臺北市中正區 → 通過且筆數>0", r["縣市檢查"]["結論"] in ("通過", "抽查通過") and r["總筆數"] > 0, f"{r['總筆數']} 筆")
chk, err = server._area_gate("東區")
rec("stat 工具 area=東區 無縣市 → 拒絕", err is not None)
chk, err = server._area_gate("東區", "臺南市")
rec("stat 工具 area=東區 指定臺南 → 通過", err is None)
cm = catalog_urls(DB / "11_各縣市主計處資料庫查詢平台" / "嘉義市" / "目錄.json", [""])[0][1]
r = fetchers.dgbas_query(cm, [113])
rec("嘉義市資料冒充嘉義縣 → 事後驗證警告", geo.verify_labels(geo.flat_strings(r["areas_available"]), "嘉義縣")["結論"] == "警告")

bad = [n for n, ok in res if ok is False]
skip = [n for n, ok in res if ok is None]
print(f"\n共 {len(res)} 項：失敗 {len(bad)}、跳過 {len(skip)}")
for n in bad:
    print("  FAIL:", n)
sys.exit(1 if bad else 2 if skip else 0)
