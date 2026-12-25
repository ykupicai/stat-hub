"""14 SEGIS 最小統計區人口 → 基地周邊人口（內政部統計處，經 data.gov.tw）。

資料（2026-12-25 實測）：
  data.gov.tw 25128 最小統計區圖（各縣市 SHP zip，EPSG:3826，含 CODEBASE、TOWN、AREA）
  data.gov.tw 18255 統計區五歲年齡組人口（各縣市 XML，以 CODEBASE 併圖；臺南最新 113Y12M）
  服務偶爾回傳不完整或尾端多雜訊的 XML：取到 </Result> 為止並核對 OutTotal，失敗重試。
基地定位：經緯度，或地籍圖（local_paths.json 的「地籍圖資」資料夾，各縣市 2022 地籍 shp，dbf 為 Big5）。
口徑：以基地邊界（或點）向外環域，邊界上的統計區按面積比例分攤 → **估計值**，不是戶籍實數。
CLI：python stat_mcp/segis.py 臺南市 --district 安定區 --section 海寮段 --parcel 1177
"""
import io
import json
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import geo
import market
import stat_http

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "資料庫" / "原始檔" / "14-SEGIS"
META = "https://data.gov.tw/api/v2/rest/dataset/{}"
MAP_ID, POP_ID = "25128", "18255"
AGES = ["0-4", "5-9", "10-14", "15-19", "20-24", "25-29", "30-34", "35-39", "40-44", "45-49", "50-54",
        "55-59", "60-64", "65-69", "70-74", "75-79", "80-84", "85-89", "90-94", "95-99", "100+"]


def _resource(client, dataset, county, must=""):
    items = stat_http.get_json(client, META.format(dataset))["result"]["distribution"]
    for y in items:
        d = geo.norm(y.get("resourceDescription"))
        if d.startswith(county) and must in d:
            return y.get("resourceDownloadUrl") or y.get("downloadURL")
    raise LookupError(f"data.gov.tw {dataset} 沒有 {county} {must} 的資源")


def _parse_pop(content):
    end = content.find(b"</Result>")
    if end < 0:
        raise ValueError("XML 不完整")
    root = ET.fromstring(content[:end + 9])
    names = [c.findtext("COLUMN_NAME") for c in root.iter("Column")]
    cols = [n for n in names if n.endswith("_CNT")]
    if len(cols) != len(AGES):
        raise ValueError(f"年齡欄位數不符：{len(cols)}")
    data, times = {}, set()
    for e in root.iter():
        if e.find("CODEBASE") is not None and e.find("INFO_TIME") is not None:
            data[e.findtext("CODEBASE")] = [int(e.findtext(c) or 0) for c in cols]
            times.add(e.findtext("INFO_TIME"))
    total = root.findtext("Info/OutTotal")
    if not data or len(times) != 1:
        raise ValueError("沒有資料或混有多個年月")
    return {"資料時間": times.pop(), "平台筆數": int(total) if total else None, "data": data}


def ensure(county, refresh=False):
    """下載（或讀快取）某縣市的統計區圖與人口 → (shp 路徑, 人口 dict)。"""
    folder = CACHE / county
    shp_list = list(folder.glob("map/**/*.shp"))
    pop_file = folder / "population.json"
    if shp_list and pop_file.exists() and not refresh:
        return shp_list[0], json.loads(pop_file.read_text(encoding="utf-8"))
    client = stat_http.session()
    folder.mkdir(parents=True, exist_ok=True)
    if refresh or not shp_list:
        content = stat_http.read(client, _resource(client, MAP_ID, county, "最小統計區"), timeout=600).content
        if content[:2] != b"PK":
            raise RuntimeError("統計區圖下載內容不是 zip")
        dst = Path(tempfile.mkdtemp(dir=folder, prefix="map_new_"))
        zipfile.ZipFile(io.BytesIO(content)).extractall(dst)
        if (folder / "map").exists():
            (folder / "map").rename(folder / f"map_old_{int(time.time())}")
        dst.rename(folder / "map")
    url = _resource(client, POP_ID, county, "最小統計區")
    for attempt in range(3):
        try:
            pop = _parse_pop(stat_http.read(client, url, timeout=600).content)
            break
        except (ValueError, ET.ParseError):
            if attempt == 2:
                raise
            time.sleep(10)
    pop_file.write_text(json.dumps(pop, ensure_ascii=False), encoding="utf-8")
    return list(folder.glob("map/**/*.shp"))[0], pop


def _cadastre_dir():
    conf = ROOT / "local_paths.json"
    d = json.loads(conf.read_text(encoding="utf-8")).get("地籍圖資") if conf.exists() else None
    if not d or not Path(d).is_dir():
        raise LookupError("找不到地籍圖資：請在 local_paths.json 設「地籍圖資」資料夾，或改給經緯度（lon、lat）")
    return Path(d)


def locate_parcel(county, district, section, parcels):
    """地號 → (幾何, 說明)。section 可寫「海寮段」或「太子宮段埤子底小段」。"""
    import pyogrio
    path = next((p for n in (county, county.replace("臺", "台")) if (p := _cadastre_dir() / f"{n}.shp").exists()), None)
    if path is None:
        raise LookupError(f"地籍圖資沒有 {county}")
    nos = [market.parcel_no(p) for p in parcels]
    m = re.fullmatch(r"(.+?)段?(?:(?<=段)(.+?)小段)?", section.strip())
    sec, sub = m.group(1), m.group(2)
    where = " OR ".join(f"(\"宗地母\"='{n[:4]}' AND \"宗地子\"='{n[4:]}')" for n in nos)
    g = pyogrio.read_dataframe(path, where=where, encoding="cp950",
                               columns=["鄉鎮", "段", "小段", "宗地母", "宗地子", "登面積"])
    g = g[(g["鄉鎮"].map(geo.norm) == district) & (g["段"] == sec)]
    if sub:
        g = g[g["小段"] == sub]
    elif g["小段"].dropna().nunique() > 1:
        raise ValueError(f"{section} 有多個小段 {sorted(g['小段'].dropna().unique())}，請寫完整段小段名")
    found = set(g["宗地母"] + g["宗地子"])
    if set(nos) - found:
        raise LookupError(f"地籍圖（111 年版）查不到地號：{sorted(set(nos) - found)}；可能已分割合併，請改給經緯度")
    return g.geometry.union_all(), {"定位": "地籍圖（111 年版）", "筆數": len(g),
                                    "登記面積合計_平方公尺": float(g["登面積"].sum())}


def nearby(county, district=None, section=None, parcels=None, lon=None, lat=None, radii=(500, 1000), refresh=False):
    import geopandas as gpd
    from shapely.geometry import Point
    county = geo.norm(county)
    if county not in geo.COUNTIES:
        raise ValueError(f"請用現行縣市全名：{county}")
    radii = sorted({int(r) for r in radii})
    if not radii or radii[0] <= 0 or radii[-1] > 10000:
        raise ValueError("半徑請給 1～10000 公尺")
    if lon is not None and lat is not None:
        if not (116 < lon < 123 and 21 < lat < 27):
            raise ValueError("經緯度不在臺灣範圍（lon＝經度、lat＝緯度）")
        base = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(3826).iloc[0]
        info = {"定位": "經緯度點", "lon": lon, "lat": lat}
    elif district and section and parcels:
        district = geo.norm(district)
        chk = geo.check_area_tokens([district], county)
        if chk["結論"] == "拒絕":
            raise ValueError("；".join(chk["說明"]))
        base, info = locate_parcel(county, district, section, parcels)
    else:
        raise ValueError("請給 district＋section＋parcels，或 lon＋lat")
    shp, pop = ensure(county, refresh)
    biggest = base.buffer(radii[-1])
    areas = gpd.read_file(shp, bbox=biggest.bounds)
    if areas.empty or not areas.geometry.intersects(base).any():
        raise ValueError(f"基地不在{county}的統計區內，請確認縣市與座標")
    missing = [c for c in areas["CODEBASE"] if c not in pop["data"]]
    rows = []
    for r in radii:
        ring = base.buffer(r)
        hit = areas[areas.geometry.intersects(ring)]
        share = hit.geometry.intersection(ring).area / hit.geometry.area
        total = [0.0] * len(AGES)
        by_town = {}
        for code, town, w in zip(hit["CODEBASE"], hit["TOWN"], share):
            v = pop["data"].get(code)
            if v:
                total = [a + b * w for a, b in zip(total, v)]
                by_town[town] = by_town.get(town, 0) + sum(v) * w
        n, young, old = sum(total), sum(total[:3]), sum(total[13:])
        covered = hit.geometry.intersection(ring).area.sum() / ring.area
        row = {"半徑_公尺": r, "人口_估計": round(n), "0-14歲": round(young), "15-64歲": round(n - young - old),
               "65歲以上": round(old), "老年人口比率%": round(old / n * 100, 1) if n else None,
               "老化指數": round(old / young * 100, 1) if young else None,
               "各鄉鎮市區": {k: round(v) for k, v in sorted(by_town.items(), key=lambda kv: -kv[1])},
               "五歲年齡組": {a: round(v) for a, v in zip(AGES, total)}, "統計區數": len(hit),
               "完全在範圍內統計區數": int((share > 0.999).sum())}
        if covered < 0.98:
            row["注意"] = f"範圍有 {round((1 - covered) * 100)}% 不在{county}統計區內（鄰縣市或海域），鄰縣市人口未計入"
        rows.append(row)
    return {"縣市": county, "基地": info, "資料時間": pop["資料時間"], "rows": rows,
            "缺人口統計區數": len(missing),
            "說明": "最小統計區人口按面積比例分攤的估計值（假設區內人口均勻分布），不是戶籍實數；鄉鎮正式人口用戶政司 stat_population。",
            "來源": "內政部統計處 社會經濟資料服務平台（data.gov.tw 18255、25128）"}


if __name__ == "__main__":
    import argparse
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("county")
    ap.add_argument("--district")
    ap.add_argument("--section")
    ap.add_argument("--parcel", nargs="*")
    ap.add_argument("--lon", type=float)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--radius", type=int, nargs="*", default=[500, 1000])
    a = ap.parse_args()
    out = nearby(a.county, a.district, a.section, a.parcel, a.lon, a.lat, a.radius)
    for r in out["rows"]:
        r.pop("五歲年齡組")
    print(json.dumps(out, ensure_ascii=False, indent=1))
