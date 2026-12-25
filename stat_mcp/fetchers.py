"""即時查詢層：直接向各政府統計平台取數。邏輯沿用 scripts/ 內已驗證的擷取器，
差別在於回傳結構化資料（給 MCP 工具用），而不是寫檔。

使用預設憑證驗證，必要時指定可信的 REQUESTS_CA_BUNDLE。
"""
import json
import re
import statistics as st
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from lxml import html as LH

import geo

import stat_http as http_client
ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(__file__).resolve().parent / ".cache"
sys.path.insert(0, str(ROOT / "scripts"))


def _session(referer=None):
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    if referer:
        s.headers["Referer"] = referer
    return s


def _year_match(label, years):
    return any(http_client.year_matches(label, y) for y in years)


# ---------------------------------------------------------------- 01a / 06a 主計處資料庫查詢平台
DGBAS_HOSTS = {"cyhg.dgbas.gov.tw": "嘉義縣", "tainan.dgbas.gov.tw": "臺南市", "pthg.dgbas.gov.tw": "屏東縣"}
_COUNTY_CONF = ROOT / "資料庫" / "索引" / "縣市平台.json"
if _COUNTY_CONF.exists():  # 11 各縣市主計處平台（同一套系統）
    for _c, _v in json.loads(_COUNTY_CONF.read_text(encoding="utf-8"))["縣市"].items():
        DGBAS_HOSTS[urlparse(_v["base"]).netloc.lower()] = _c


@geo.county_guard(lambda b: DGBAS_HOSTS.get(urlparse(b["varval_url"]).netloc.lower()), "areas")
def dgbas_query(varval_url, years=None, areas=None):
    """嘉義／臺南主計處資料庫查詢平台（同一套系統）varval3.aspx 統計項目查詢。
    回傳 {years_available, areas_available, rows}；rows[0..1] 為表頭。"""
    host = urlparse(varval_url).netloc.lower()
    if host not in DGBAS_HOSTS or "varval3.aspx" not in varval_url:
        raise ValueError("只接受 " + "、".join(DGBAS_HOSTS) + " 的 varval3.aspx 網址（可由 stat_search 取得）")
    show = f"https://{host}/%e7%b6%b2%e9%a0%81%e8%b3%87%e6%96%99%e6%9f%a5%e8%a9%a2/ShowQuery.aspx"
    s = _session()
    d = LH.fromstring(http_client.read(s, varval_url).text)
    h = {i.get("name"): (i.get("value") or "") for i in d.xpath('//input[@type="hidden"]') if i.get("name")}
    dopts = [(o.get("value"), o.text_content().strip()) for o in d.xpath('//select[@id="LBDate"]/option')]
    alist = [(a.get("target"), ((a.get("aria-label") or a.get("title") or a.text_content().strip() or a.tail or "").strip().strip("'")))  # 臺中無 aria-label，名稱在 </a> 後的文字
             for a in d.xpath('//div[@id="TMenu"]//a[@target]')]
    years_avail = [lbl for _, lbl in dopts]
    areas_avail = [n for _, n in alist]
    dates = [v for v, lbl in dopts if not years or _year_match(lbl, years)]
    if areas:
        alist = [x for x in alist if any(geo.norm(a) in geo.norm(x[1]) for a in areas)]
    if not years_avail or not areas_avail:
        raise ValueError("主計平台缺少年度或地區選單，請確認版型")
    if not dates or not alist:
        return {"years_available": years_avail, "areas_available": areas_avail, "rows": [],
                "note": "年度或地區篩選後為空，請改用 years_available／areas_available 中的值"}
    acodes = [x[0] for x in alist]
    cx = {}
    for n in range(1, 6):
        opts = [o.get("value") for o in d.xpath(f'//select[@id="LBComplex{n}"]/option')]
        if opts:
            cx[n] = opts
    h["axX"] = "[Measures]" + "".join(";" + cx[n][0][:5] for n in sorted(cx))
    h["axY"] = "[Date];[Place]"
    h["axDate"] = "','".join(dates)
    h["axPlace"] = ";".join(acodes)
    h["axCode"] = "".join(";".join(cx[n]) + ";" for n in sorted(cx)) + ";".join(acodes)
    h["axFunction"] = ""
    p = list(h.items()) + [("functiontype", "")]
    p += [("LBDate", x) for x in dates] + [("chkBox", x) for x in acodes]
    for n in sorted(cx):
        p += [(f"LBComplex{n}", x) for x in cx[n]]
    p.append(("goon", "查詢"))
    r = http_client.read(s, show, data=p, headers={"Referer": varval_url})
    rows = http_client.table_rows(LH.fromstring(r.text), host)
    return {"years_available": years_avail, "areas_available": areas_avail, "rows": rows}


# ---------------------------------------------------------------- 04 農糧署 農情報告資源網
AFA_COND = "https://agr.afa.gov.tw/afa/pgcroptown_cond.jsp"
AFA_RES = "https://agr.afa.gov.tw/afa/pgcroptown.jsp"
AFA_CROPS = "https://agr.afa.gov.tw/afa/ajax/jsonAfaCode1.jsp?corn001={}&input803="
AFA_CATS = {"01": "雜糧", "02": "蔬菜", "03": "果品", "04": "牧草", "05": "特用作物", "06": "花卉", "07": "綠肥", "08": "其他"}


def _afa_session():
    s = _session()
    d = LH.fromstring(s.get(AFA_COND, timeout=60).text)
    cities = {o.text_content().strip().split(".", 1)[-1]: o.get("value") for o in d.xpath('//select[@name="city"]/option')}
    return s, cities


def afa_crops(category):
    """作物代號清單（優先用 repo 內已驗證的 scripts/afa_crop_codes.json，缺的類別才連網）。"""
    local = json.loads((ROOT / "scripts" / "afa_crop_codes.json").read_text(encoding="utf-8"))
    if category in local:
        return [{"code": c, "name": n} for c, n in local[category]]
    r = _session().get(AFA_CROPS.format(category), timeout=60)
    try:
        data = r.json()
    except ValueError:
        data = json.loads(r.text.strip().strip(";"))
    out = []
    for x in data if isinstance(data, list) else data.get("data", []):
        if isinstance(x, dict):
            vals = list(x.values())
            out.append({"code": str(vals[0]), "name": str(vals[1]) if len(vals) > 1 else ""})
    return out


def afa_query(year, county, category, crop, season="03"):
    """單一年度×縣市×作物 → 各鄉鎮 結實(收穫)面積(公頃)、收量(公斤)。"""
    s, cities = _afa_session()
    code = cities.get(county.replace("台", "臺"))
    if not code:
        raise ValueError(f"縣市名稱不符，可用：{list(cities)}")
    r = s.post(AFA_RES, data={"accountingyear": str(year).zfill(3), "item": season, "corn001": category,
                              "crop": crop, "city": code, "btnSend": "送　出", "isPrint": ""}, timeout=120)
    d = LH.fromstring(r.text)

    def num(x):
        x = x.replace(",", "").strip()
        try:
            return float(x)
        except ValueError:
            return None

    out = []
    for t in d.xpath("//table"):
        rows = [[" ".join(c.text_content().split()) for c in tr.xpath("./td|./th")] for tr in t.xpath(".//tr")]
        if len(rows) < 2 or not rows[0] or "縣市鄉鎮名稱" not in rows[0][0]:
            continue
        for row in rows[2:]:
            if len(row) < 5:
                continue
            place = row[0].replace(" ", "").replace("台", "臺").replace(county.replace("台", "臺"), "")
            out.append({"鄉鎮": "合計" if place.startswith("合") else place,
                        "種植面積_公頃": num(row[1]), "收穫面積_公頃": num(row[2]),
                        "每公頃收量_公斤": num(row[3]), "收量_公斤": num(row[4])})
    return out


# ---------------------------------------------------------------- 05b CODiS
def codis_monthly(station_id, refresh=False):
    import tempfile
    if not re.fullmatch(r"[A-Za-z0-9_-]+", station_id):
        raise ValueError("無效測站代碼")
    CACHE.mkdir(exist_ok=True)

    def validate(j):
        try:
            dts = j["data"][0]["dts"]
            if not dts or any(not re.match(r"^\d{4}-(0[1-9]|1[0-2])", dt["DataYearMonth"]) for dt in dts):
                raise ValueError("觀測月份不完整")
        except (IndexError, KeyError, TypeError) as exc:
            raise ValueError("測站回應結構異常") from exc
        return j
    f = CACHE / f"codis_{station_id}.json"
    if f.exists() and not refresh and time.time() - f.stat().st_mtime < 7 * 86400:
        try:
            return validate(json.loads(f.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            pass  # 快取損壞，重新取得並驗證後才替換
    from cwa_codis_fetch import fetch_monthly
    j = validate(fetch_monthly(station_id))
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
        tmp.write(json.dumps(j, ensure_ascii=False).encode("utf-8"))
    Path(tmp.name).replace(f)
    return j


def climate_stats(station_id, start_year, end_year, refresh=False):
    """依原書口徑統計期間氣候表：溫度取月平均之平均、降水取中位數、日照取平均；
    全年降水＝各完整年總量之中位數。回報每月有效年數與缺測月份。"""
    if start_year > end_year:
        raise ValueError("起年不可晚於迄年")
    j = codis_monthly(station_id, refresh)
    rec = {}
    for dt in j["data"][0]["dts"]:
        ym = dt["DataYearMonth"][:7]
        y, m = int(ym[:4]), int(ym[5:7])
        at = dt.get("AirTemperature") or {}
        pr = dt.get("Precipitation") or {}
        sd = dt.get("SunshineDuration") or {}
        rec[(y, m)] = {"最高溫度": at.get("MeanDailyMaximum"), "平均溫度": at.get("Mean"),
                       "最低溫度": at.get("MeanDailyMinimum"), "降水量": pr.get("Accumulation"),
                       "日照時數": sd.get("Total")}
    keys = ["最高溫度", "平均溫度", "最低溫度", "降水量", "日照時數"]
    missing_by_key = {k: [f"{y}-{m:02d}" for y in range(start_year, end_year + 1) for m in range(1, 13)
                          if rec.get((y, m), {}).get(k) is None] for k in keys}
    missing = sorted(set().union(*missing_by_key.values()))
    counts = {k: [] for k in keys}
    table = {k: [] for k in keys}
    n_years = []
    for m in range(1, 13):
        for k in keys:
            vs = [rec[(y, m)][k] for y in range(start_year, end_year + 1)
                  if rec.get((y, m)) and rec[(y, m)][k] is not None]
            counts[k].append(len(vs))
            agg = st.median if k == "降水量" else st.mean
            table[k].append(round(agg(vs), 1) if vs else None)
        n_years.append(len([1 for y in range(start_year, end_year + 1)
                            if rec.get((y, m)) and rec[(y, m)]["平均溫度"] is not None]))

    def annual(k):
        tot = []
        for y in range(start_year, end_year + 1):
            vs = [rec[(y, m)][k] for m in range(1, 13) if rec.get((y, m)) and rec[(y, m)][k] is not None]
            if len(vs) == 12:
                tot.append(sum(vs))
        return tot

    def temperature(k):
        values = [v for v in table[k] if v is not None]
        return round(st.mean(values), 1) if values else None

    full = {"最高溫度": temperature("最高溫度"), "平均溫度": temperature("平均溫度"), "最低溫度": temperature("最低溫度"),
            "降水量": round(st.median(annual("降水量")), 1) if annual("降水量") else None,
            "日照時數": round(st.mean(annual("日照時數")), 1) if annual("日照時數") else None}
    dts = j["data"][0]["dts"]
    return {"station": station_id, "period": f"{start_year}-{end_year}",
            "data_range": f"{dts[0]['DataYearMonth'][:7]} ~ {dts[-1]['DataYearMonth'][:7]}",
            "months": [f"{m}月" for m in range(1, 13)], "monthly": table, "annual": full,
            "years_per_month": n_years, "missing_months": missing,
            "各指標有效年數": counts, "各指標缺測月份": missing_by_key,
            "口徑": "最高/最低溫度＝月平均最高/最低（非極端值）；降水量月值與全年皆取中位數；溫度、日照取平均"}


# ---------------------------------------------------------------- 01b 嘉義縣公務統計報表清冊
STAT08 = {"嘉義縣": "https://cyhg.dgbas.gov.tw/statweb/Page/stat08.aspx",
          "屏東縣": "https://pthg.dgbas.gov.tw/statweb/Page/stat08.aspx"}
if _COUNTY_CONF.exists():
    for _c, _v in json.loads(_COUNTY_CONF.read_text(encoding="utf-8"))["縣市"].items():
        if _v.get("stat08"):
            STAT08[_c] = _v["stat08"]


_OFFICES = {}


def _retry(fn, tries=5):
    """縣市站對連續請求會重設連線（WinError 10054），退避重試。"""
    for k in range(tries):
        try:
            return fn()
        except requests.RequestException:  # 含 ConnectionError、ChunkedEncodingError（回傳途中被斷）、Timeout
            if k == tries - 1:
                raise
            time.sleep(5 * (k + 1))


def stat08_offices(county="嘉義縣"):
    """各縣市機關代碼不同（嘉義農業處 3007、屏東農業處 3005），從下拉選單讀一次後快取。"""
    if county not in _OFFICES:
        d = LH.fromstring(http_client.read(_session(), STAT08[county], timeout=60).text)
        _OFFICES[county] = {o.get("value"): o.text_content().strip()
                            for o in d.xpath('//select[contains(@name,"ddlOffice")]/option') if o.get("value", "").isdigit()}
    if not _OFFICES[county]:
        del _OFFICES[county]
        raise ValueError(f"{county} 查無機關選單，請確認平台版型")
    return _OFFICES[county]


def stat08_report_list(county="嘉義縣", office="", year=""):
    """縣市主計處「公務統計報表查詢」(stat08.aspx) 的報表清冊。同一套系統，欄位名與翻頁陷阱見 scripts/cyhg_stat08_清冊.py。"""
    import cyhg_stat08_清冊 as m
    county = county.replace("台", "臺")
    if county not in STAT08:
        raise ValueError(f"縣市不符，可用：{list(STAT08)}")
    offices = stat08_offices(county)
    if office not in offices:
        raise ValueError(f"{county} 機關代碼不符，可用：{offices}")
    rows = _retry(lambda: m.fetch_office(_session(), office, year, url=STAT08[county], offices=offices))
    return {"county": county, "office": offices[office], "rows": rows}



def cyhg_report_list(office="3007", year=""):
    return stat08_report_list("嘉義縣", office, year)


# ---------------------------------------------------------------- 本機原始報表
READABLE = {".ods", ".xlsx", ".xls", ".csv", ".json"}


def _allowed(p):
    base = ROOT / "案件"
    resolved = p.resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file():
        return False
    return not any(x.startswith((".", "不上傳", "_備份", "~$")) or "備份" in x or
                   x in {"中山區_權屬", "中山區_私有人數API", "中山區_全量"}
                   for x in resolved.relative_to(base).parts)


def list_local(sub=""):
    base = ROOT / "案件"
    out = []
    for p in sorted(base.rglob("*")):
        if p.suffix.lower() in READABLE | {".pdf"} and sub in str(p.relative_to(base)) and _allowed(p):
            out.append({"path": str(p.relative_to(ROOT)).replace("\\", "/"), "size": p.stat().st_size})
    return out


def read_local(path, sheet=None, max_rows=200):
    import pandas as pd
    p = (ROOT / path).resolve()
    if not _allowed(p) or p.suffix.lower() not in READABLE:
        raise ValueError("只允許讀取案件內已歸檔的試算表、CSV 或 JSON")
    ext = p.suffix.lower()
    if ext == ".json":
        txt = p.read_text(encoding="utf-8")
        return {"path": path, "json_preview": txt[:20000], "truncated": len(txt) > 20000}
    if ext == ".csv":
        df = pd.read_csv(p, encoding="utf-8-sig", dtype=str)
        return {"path": path, "rows": [list(df.columns)] + df.fillna("").values.tolist()[:max_rows], "total_rows": len(df)}
    engine = {".ods": "odf", ".xls": "xlrd", ".xlsx": "openpyxl"}[ext]
    xl = pd.ExcelFile(p, engine=engine)
    if sheet is None:
        return {"path": path, "sheets": xl.sheet_names, "note": "指定 sheet 參數讀取分頁內容"}
    df = xl.parse(sheet, header=None, dtype=str).fillna("")
    rows = [[c for c in r] for r in df.values.tolist()]
    while rows and not any(rows[-1]):
        rows.pop()
    return {"path": path, "sheet": sheet, "rows": rows[:max_rows], "total_rows": len(rows)}
