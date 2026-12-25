"""13 內政部戶政司 村里戶數、單一年齡人口（www.ris.gov.tw/rs-opendata，免金鑰 REST API）。

2026-12-25 實測：
  /rs-opendata/api/v1/datastore/ODRP014/<yyymm>?page=N → {responseCode, totalPage, responseData:[村里…]}
  約 7,781 村里分 4 頁；欄位 site_id（縣市＋鄉鎮市區）、village、household_no、people_total(_m/_f)、各單一年齡男女。
  ODRP014 為 107 年起按月；查無資料回 OD-0102-S。文件：https://www.ris.gov.tw/rs-opendata/api/Main/docs/v1
整月全國資料抓一次後彙整快取於 stat_mcp/.cache/ris_<yyymm>.json（發布後不常改，refresh=True 重抓）。
CLI：python stat_mcp/ris.py 嘉義縣 [鄉鎮市區] [--ym 11412]
"""
import io
import json
import re
import sys
from datetime import date
from pathlib import Path

import geo
import stat_http

API = "https://www.ris.gov.tw/rs-opendata/api/v1/datastore/ODRP014/{}?page={}"
CACHE = Path(__file__).resolve().parent / ".cache"
AGE = re.compile(r"people_age_(\d{3})(?:up)?_[mf]$")


class NoData(LookupError):
    pass


def _fetch_month(ym):
    client = stat_http.session()
    first = stat_http.get_json(client, API.format(ym, 1))
    if first.get("responseCode") != "OD-0101-S":
        raise NoData(f"戶政司沒有 {ym} 的資料（{first.get('responseMessage')}）")
    records = list(first["responseData"])
    for page in range(2, int(first["totalPage"]) + 1):
        j = stat_http.get_json(client, API.format(ym, page))
        if j.get("responseCode") != "OD-0101-S":
            raise RuntimeError(f"{ym} 第 {page} 頁取數失敗：{j.get('responseMessage')}")
        records += j["responseData"]
    if len(records) != int(first["totalDataSize"]):
        raise RuntimeError(f"{ym} 筆數不符：取得 {len(records)}，平台標示 {first['totalDataSize']}")
    out = []
    for r in records:
        site = geo.norm(r["site_id"])
        county = next((c for c in geo.COUNTIES if site.startswith(c)), None)
        ages = {"0-14": 0, "15-64": 0, "65+": 0}
        for key, value in r.items():
            m = AGE.match(key)
            if m:
                a = int(m.group(1))
                ages["0-14" if a < 15 else "15-64" if a < 65 else "65+"] += int(value)
        total = int(r["people_total"])
        if sum(ages.values()) != total:
            raise RuntimeError(f"{ym} {site}{r['village']} 年齡加總與總人口不符")
        out.append([county or site[:3], site[len(county or site[:3]):], r["village"], int(r["household_no"]), total,
                    int(r["people_total_m"]), int(r["people_total_f"]), ages["0-14"], ages["15-64"], ages["65+"]])
    return out


def month(ym, refresh=False):
    path = CACHE / f"ris_{ym}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = _fetch_month(ym)
    CACHE.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return data


def _ym(ym):
    s = str(ym)
    if re.fullmatch(r"\d{3}", s):
        s += "12"
    if not re.fullmatch(r"\d{3}(0[1-9]|1[0-2])", s):
        raise ValueError("年月請用民國 yyymm（或年度 yyy＝該年 12 月底）")
    return s


def latest(today=None):
    d = today or date.today()
    y, m = d.year - 1911, d.month
    for _ in range(8):
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        ym = f"{y:03d}{m:02d}"
        try:
            month(ym)
            return ym
        except NoData:
            continue
    raise NoData("最近 8 個月查無戶政司資料")


def _row(labels, items):
    hh, total, male, female, young, work, old = (sum(x[i] for x in items) for i in range(3, 10))
    return {**labels, "村里數": len(items), "戶數": hh, "人口數": total, "男": male, "女": female,
            "0-14歲": young, "15-64歲": work, "65歲以上": old,
            "老年人口比率%": round(old / total * 100, 2) if total else None,
            "老化指數": round(old / young * 100, 2) if young else None,
            "扶養比": round((young + old) / work * 100, 2) if work else None}


@geo.county_guard(lambda b: geo.norm(b["county"]), "district", fields=("縣市", "鄉鎮市區"))
def query(county, district=None, village=None, ym=None, level=None, refresh=False):
    """level：county｜district｜village；未給時，沒指定鄉鎮列各鄉鎮、指定鄉鎮列各村里。district／village 須為全名或唯一片段。"""
    county = geo.norm(county)
    if county not in geo.COUNTIES:
        raise ValueError(f"請用現行縣市全名：{county}")
    ym = _ym(ym) if ym else latest()
    items = [x for x in month(ym, refresh) if x[0] == county]
    if district:
        d = geo.norm(district)
        names = sorted({x[1] for x in items})
        hit = [n for n in names if n == d] or [n for n in names if d in n]
        if len(hit) != 1:
            raise ValueError(f"{county} 的鄉鎮市區「{district}」對到 {len(hit)} 個，可用：{names}")
        district = hit[0]
        items = [x for x in items if x[1] == district]
    if village:
        items = [x for x in items if village in x[2]]
        if not items:
            raise ValueError(f"{county}{district or ''} 找不到村里「{village}」")
    level = level or ("village" if district or village else "district")
    total = _row({"縣市": county, "鄉鎮市區": district or "（全部）"}, items)
    if level == "county":
        rows = [total]
    else:
        n = 2 if level == "district" else 3
        groups = {}
        for x in items:
            groups.setdefault(tuple(x[:n]), []).append(x)
        rows = [_row(dict(zip(("縣市", "鄉鎮市區", "村里"), k)), v) for k, v in groups.items()]
    return {"資料年月": ym, "層級": level, "合計": total, "rows": rows,
            "來源": "內政部戶政司 村里戶數、單一年齡人口（ODRP014），戶籍登記人口、月底值"}


if __name__ == "__main__":
    import argparse
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("county")
    ap.add_argument("district", nargs="?")
    ap.add_argument("--ym")
    ap.add_argument("--level")
    a = ap.parse_args()
    print(json.dumps(query(a.county, a.district, ym=a.ym, level=a.level), ensure_ascii=False, indent=1))
