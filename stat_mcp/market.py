"""實價登錄行情摘要（給程式直接呼叫，例如評估工具 LINE bot）。

parcel_market()：基地地號有無成交紀錄＋同段、同鄉鎮市區的土地成交中位數。
area_market()：某鄉鎮市區（可限使用分區／編定）的土地成交行情。
兩者只讀本機 lvr.sqlite、不連網；資料先用 prepare() 下載。DB 位置可由呼叫端改 lvr.DB。
口徑：買賣、交易標的＝「土地」、排除 lvr.SPECIAL 備註的特殊交易；單價空白以 總價÷土地移轉面積 補算。
CLI：python stat_mcp/market.py prepare 臺南市 ｜ parcel 臺南市 安定區 海寮段 1177 --zoning 農牧用地 ｜ area 臺南市 新營區 --zoning 農牧用地
"""
import io
import json
import re
import sqlite3
import statistics
import sys

import geo
import lvr

SEASONS = 12          # 預設取最近 12 季（約 3 年）
FEW = 5               # 少於此筆數標示樣本不足
NOTE = "資料來源：內政部不動產交易實價查詢服務網。成交行情僅供參考，不是估價；特殊交易已排除於統計。"


def parcel_no(s):
    """「1177」→ 11770000；「160-423」「160之423」→ 01600423（實價登錄 8 碼地號）。"""
    m = re.fullmatch(r"(\d{1,4})(?:[-之](\d{1,4}))?", str(s).strip().replace("地號", ""))
    if not m:
        raise ValueError(f"地號格式不符：{s}")
    return f"{int(m.group(1)):04d}{int(m.group(2) or 0):04d}"


def prepare(counties, n=SEASONS):
    """下載最近 n 季並入庫指定縣市（已入庫的季略過）。需要連網。"""
    return [lvr.harvest(s, counties=list(counties)) for s in lvr.seasons()[-n:]]


def _open(county, district):
    county = geo.norm(county)
    if county not in geo.COUNTIES:
        raise ValueError(f"請用現行縣市全名：{county}")
    if district:
        chk = geo.check_area_tokens([district], county)
        if chk["結論"] == "拒絕":
            raise ValueError("；".join(chk["說明"]))
    if not lvr.DB.exists():
        raise LookupError("尚未下載實價登錄資料，請先執行 prepare")
    return county, sqlite3.connect(f"file:{lvr.DB.as_posix()}?mode=ro", uri=True)


def _land_rows(c, county, seasons, district):
    c.row_factory = sqlite3.Row
    sql = (f"select * from lvr_tx where county=? and kind='a' and 交易標的='土地' and season in ({','.join('?' * len(seasons))})")
    args = [county, *seasons]
    if district:
        sql += " and 鄉鎮市區=?"
        args.append(district)
    return c.execute(sql, args).fetchall()


def _special(r):
    return any(w in (r["備註"] or "") for w in lvr.SPECIAL)


def _unit(r):
    if r["單價"]:
        return r["單價"]
    return r["總價"] / r["土地面積"] if r["總價"] and r["土地面積"] else None


def _zone(r):
    return r["非都市土地使用編定"] or r["都市土地使用分區"] or "未標示"


def _summ(rows):
    v = sorted(x for x in (_unit(r) for r in rows if not _special(r)) if x)
    if not v:
        return {"筆數": 0, "說明": "期間內沒有可統計的成交"}
    q = statistics.quantiles(v, n=4) if len(v) >= 4 else [v[0], 0, v[-1]]
    m = statistics.median(v)
    out = {"筆數": len(v), "中位數_元每坪": round(m * lvr.PING), "中位數_元每平方公尺": round(m),
           "P25_元每坪": round(q[0] * lvr.PING), "P75_元每坪": round(q[-1] * lvr.PING)}
    if len(v) < FEW:
        out["說明"] = f"樣本不足（少於 {FEW} 筆），不宜當行情"
    return out


def _by_zone(rows, zoning, top=4):
    if zoning:
        return {zoning: _summ([r for r in rows if zoning in _zone(r)])}
    groups = {}
    for r in rows:
        groups.setdefault(_zone(r), []).append(r)
    return {z: _summ(v) for z, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:top]}


def _seasons(c, county, n):
    ss = [r[0] for r in c.execute("select distinct season from lvr_tx where county=? order by season desc limit ?", (county, n))]
    if not ss:
        raise LookupError(f"{county} 尚未下載實價登錄資料，請先執行 prepare")
    return sorted(ss)


def _period(rows, seasons):
    d = [r["交易日"] for r in rows if r["交易日"] and r["交易日"] > 1000000]
    return {"季別": f"{seasons[0]}～{seasons[-1]}", "季數": len(seasons), "最新交易日": max(d) if d else None}


def area_market(county, district=None, zoning=None, n=SEASONS):
    """鄉鎮市區（未給＝全縣市）土地成交行情；zoning＝使用分區或編定片段，未給則列筆數最多的幾類。"""
    county, c = _open(county, district)
    try:
        ss = _seasons(c, county, n)
        rows = _land_rows(c, county, ss, district)
    finally:
        c.close()
    return {"縣市": county, "鄉鎮市區": district, "期間": _period(rows, ss), "土地行情": _by_zone(rows, zoning), "注意": NOTE}


def house_market(county, district=None, building_type=None, n=SEASONS):
    """房價（房地交易，含附車位者）：依建物型態列單價、總價、建物面積中位數。building_type＝型態片段（透天、公寓、華廈、大樓）。"""
    county, c = _open(county, district)
    try:
        ss = _seasons(c, county, n)
        c.row_factory = sqlite3.Row
        sql = (f"select * from lvr_tx where county=? and kind='a' and 交易標的 like '房地%' "
               f"and season in ({','.join('?' * len(ss))})")
        args = [county, *ss]
        if district:
            sql += " and 鄉鎮市區=?"
            args.append(district)
        if building_type:
            sql += " and 建物型態 like ?"
            args.append(f"%{building_type}%")
        rows = c.execute(sql, args).fetchall()
    finally:
        c.close()
    groups = {}
    for r in rows:
        if not _special(r) and r["單價"] and r["總價"] and r["建物面積"]:
            groups.setdefault((r["建物型態"] or "未標示").split("(")[0], []).append(r)
    stats = {}
    for name, g in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        def med(key):
            return statistics.median(r[key] for r in g)
        stats[name] = {"筆數": len(g), "單價中位數_元每坪": round(med("單價") * lvr.PING),
                       "總價中位數_元": round(med("總價")), "建物面積中位數_坪": round(med("建物面積") / lvr.PING, 1)}
        if len(g) < FEW:
            stats[name]["說明"] = f"樣本不足（少於 {FEW} 筆），不宜當行情"
    return {"縣市": county, "鄉鎮市區": district, "期間": _period(rows, ss), "房價行情": stats,
            "注意": NOTE + "單價為平台單價（含土地與建物），不可當地價；建物面積含公設與車位，總價含車位。"}


def parcel_market(county, district, section, parcels, zoning=None, n=SEASONS):
    """基地行情。section＝段（含小段）全名；parcels＝地號字串清單。"""
    county, c = _open(county, district)
    try:
        ss = _seasons(c, county, n)
        nos = [parcel_no(p) for p in parcels]
        c.row_factory = sqlite3.Row
        hit = c.execute(
            f"select distinct t.* from lvr_tx t join lvr_land l on l.kind=t.kind and l.編號=t.編號 "
            f"where t.county=? and t.鄉鎮市區=? and t.kind='a' and l.土地位置=? and l.地號 in ({','.join('?' * len(nos))}) "
            f"order by t.交易日 desc", (county, district, section, *nos)).fetchall()
        rows = _land_rows(c, county, ss, district)
        in_section = {r[0] for r in c.execute(
            "select distinct l.編號 from lvr_land l join lvr_tx t on t.kind=l.kind and t.編號=l.編號 "
            "where t.county=? and t.鄉鎮市區=? and t.kind='a' and l.土地位置=?", (county, district, section))}
    finally:
        c.close()
    history = [{"交易日": r["交易日"], "交易標的": r["交易標的"], "總價元": r["總價"], "土地面積平方公尺": r["土地面積"],
                "使用分區或編定": _zone(r), "特殊交易": _special(r), "備註": r["備註"] or ""} for r in hit]
    return {"縣市": county, "鄉鎮市區": district, "段": section, "地號": list(parcels), "期間": _period(rows, ss),
            "基地成交紀錄": history,
            "基地紀錄說明": "查詢範圍為本機已下載的各季；沒有紀錄不代表從未交易",
            "同段土地行情": _by_zone([r for r in rows if r["編號"] in in_section], zoning),
            "同鄉鎮市區土地行情": _by_zone(rows, zoning), "注意": NOTE}


if __name__ == "__main__":
    import argparse
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prepare", "parcel", "area"])
    ap.add_argument("county")
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--zoning")
    a = ap.parse_args()
    if a.cmd == "prepare":
        out = prepare([a.county])
    elif a.cmd == "area":
        out = area_market(a.county, a.rest[0] if a.rest else None, a.zoning)
    else:
        out = parcel_market(a.county, a.rest[0], a.rest[1], a.rest[2:], a.zoning)
    print(json.dumps(out, ensure_ascii=False, indent=1))
