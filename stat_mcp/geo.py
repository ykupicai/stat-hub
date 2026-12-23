"""「取對縣市」檢查：縣市／行政區名冊比對。

名冊來源：資料庫/索引/行政區.json（由 scripts/build_行政區名冊.py 依內政部鄉鎮市區界產生，現行名稱）。
兩個檢查：
  1. check_area_tokens(tokens, county=None)：事前檢查使用者給的地區參數。
     - 縣市名與資料來源縣市不符 → 拒絕
     - 縣市片段對到多個縣市（嘉義→嘉義縣／嘉義市、新竹→新竹縣／新竹市）→ 拒絕，要求寫完整縣市名
     - 行政區名不屬於指定縣市 → 拒絕；沒有指定縣市而行政區重名（東區、中正區…）→ 拒絕，要求指定縣市
  2. verify_labels(values, county)：事後檢查取回的資料。
     - 資料中出現其他縣市的名稱，或行政區名稱不屬於該縣市 → 警告（foreign 清單）
結果格式：{"結論": "通過"|"警告"|"拒絕", "說明": [...], ...}。
歷史名稱（臺南縣、高雄縣、桃園縣、臺北縣、臺中縣）不在現行名冊，會被視為「未知」而不是錯誤，並提示換算。
"""
import json
import re
from pathlib import Path

_F = Path(__file__).resolve().parent.parent / "資料庫" / "索引" / "行政區.json"
_ROSTER = json.loads(_F.read_text(encoding="utf-8"))["縣市"]
COUNTIES = sorted(_ROSTER)
_SUFFIX = "縣市區鄉鎮"
HISTORICAL = {"臺南縣": "99 年與臺南市合併為臺南市", "高雄縣": "99 年與高雄市合併為高雄市", "臺北縣": "99 年改制為新北市",
              "臺中縣": "100 年與臺中市合併為臺中市", "桃園縣": "103 年升格為桃園市"}
# 行政區名 → 所屬縣市（可重名）
_DIST = {}
for _c, _ds in _ROSTER.items():
    for _d in _ds:
        _DIST.setdefault(_d, []).append(_c)
_TOTAL = {"全市", "全縣", "合計", "總計", "全國", "計", "總數", "小計"}


def norm(s):
    return re.sub(r"\s+", "", str(s or "")).replace("台", "臺")


def counties_matching(token):
    """token 是縣市全名，或縣市名去掉「縣／市」的片段（嘉義 → 嘉義縣、嘉義市）。"""
    t = norm(token)
    if not t:
        return []
    exact = [c for c in COUNTIES if c == t]
    if exact:
        return exact
    return [c for c in COUNTIES if len(t) >= 2 and c[:-1] == t]


def districts_matching(token):
    """行政區全名，或去掉「區／鄉／鎮／市」的片段（板橋 → 新北市板橋區）。回傳 {行政區全名: [縣市…]}。"""
    t = norm(token)
    out = {}
    if t in _DIST:
        out[t] = _DIST[t]
    if len(t) >= 2:
        for d, cs in _DIST.items():
            if d[:-1] == t and d != t:
                out[d] = cs
    return out


def check_area_tokens(tokens, county=None):
    """事前檢查地區參數。county＝資料來源（或使用者指定）的縣市全名，None＝未限定。"""
    county = norm(county) if county else None
    if county and county not in COUNTIES:
        return {"結論": "拒絕", "說明": [f"縣市「{county}」不在現行 22 縣市名冊內" +
                                    (f"（{HISTORICAL[county]}）" if county in HISTORICAL else "")]}
    errors, notes = [], []
    for raw in tokens or []:
        t = norm(raw)
        if not t or t in _TOTAL:
            continue
        cs = counties_matching(t)
        if cs:
            if len(cs) > 1:
                errors.append(f"「{raw}」對到多個縣市 {cs}，請寫完整縣市名")
            elif county and cs[0] != county:
                errors.append(f"地區「{raw}」是 {cs[0]}，但資料來源／指定縣市是 {county}")
            continue
        if t in HISTORICAL:
            notes.append(f"「{raw}」是歷史名稱（{HISTORICAL[t]}），現行資料請改用新名稱；舊年度要分縣市另行處理")
            continue
        ds = districts_matching(t)
        if ds:
            owners = sorted({c for v in ds.values() for c in v})
            if county:
                if county not in owners:
                    errors.append(f"「{raw}」是 {owners} 的行政區，不屬於 {county}")
            elif len(owners) > 1:
                errors.append(f"「{raw}」在多個縣市都有（{owners}），請指定縣市")
            else:
                notes.append(f"「{raw}」推定為 {owners[0]} 的行政區")
        else:
            notes.append(f"「{raw}」無法對應縣市或行政區名稱，將以文字片段比對（可能是村里、地區別或統計分類）")
    if errors:
        return {"結論": "拒絕", "說明": errors + notes}
    return {"結論": "通過", "說明": notes}


def _strip_county_prefix(label):
    for c in sorted(COUNTIES, key=len, reverse=True):
        if label.startswith(c):
            return c, label[len(c):]
    return None, label


def verify_labels(values, county):
    """事後檢查：values 為取回資料中的字串（地區欄或全部格子）。回傳 {結論, 外縣市標籤, 檢查筆數}。"""
    county = norm(county)
    foreign, seen, recognized = {}, 0, 0
    for v in values:
        s = norm(v)
        if not s or s in _TOTAL or len(s) > 40 or re.fullmatch(r"[-\d.,%()]+", s):
            continue
        seen += 1
        pre, rest = _strip_county_prefix(s)
        if pre or s in _DIST:
            recognized += 1
        if pre and pre != county:
            foreign[s] = f"屬於 {pre}"
            continue
        if pre and not rest:
            continue
        name = rest if pre else s
        if name in _DIST and county not in _DIST[name]:
            foreign[s] = f"{name} 是 {_DIST[name]} 的行政區"
        elif not pre:
            cs = [c for c in COUNTIES if c == s]
            if cs and cs[0] != county:
                foreign[s] = f"屬於 {cs[0]}"
    out = {"結論": "警告" if foreign else ("通過" if recognized else "未驗證"),
           "檢查筆數": seen, "可辨識標籤": recognized}
    if not recognized:
        out["說明"] = ["無可辨識的地區標籤"]
    if foreign:
        out["外縣市標籤"] = dict(list(foreign.items())[:15])
        out["說明"] = [f"取回的資料含 {len(foreign)} 個不屬於 {county} 的地區標籤，請確認縣市是否取對"]
    return out


def flat_strings(obj, limit=None):
    """把巢狀的 rows／dict 攤成字串清單（供 verify_labels 用）。"""
    out = []

    def w(x):
        if limit is not None and len(out) >= limit:
            return
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                w(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                w(v)
    w(obj)
    return out


# ---------------------------------------------------------------- 取數函式的檢查裝飾器
import functools  # noqa: E402
import inspect  # noqa: E402


def county_guard(county, area_arg="areas", fields=None):
    """包住「回傳 dict 且含 rows」的取數函式：事前檢查地區參數（拒絕＝丟 ValueError），事後驗證資料並加入 result["縣市檢查"]。

    county：縣市全名，或 callable(bound_arguments)->縣市（例如由網址主機決定）。
    area_arg：函式中的地區參數名（list 或 str；None＝沒有）。
    fields：rows 為 list[dict] 時，只驗證這些欄位（避免地址、備註等長文字誤判）。
    """
    def deco(fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*a, **k):
            b = sig.bind_partial(*a, **k)
            c = county(b.arguments) if callable(county) else county
            tokens = b.arguments.get(area_arg) if area_arg else None
            if isinstance(tokens, str):
                tokens = [tokens]
            pre = check_area_tokens(tokens, c)
            if pre["結論"] == "拒絕":
                raise ValueError("縣市檢查未通過（" + str(c) + "）：" + "；".join(pre["說明"]))
            r = fn(*a, **k)
            if isinstance(r, dict):
                rows = r.get("rows") or []
                if fields and rows and isinstance(rows[0], dict):
                    vals = [x.get(f) for x in rows for f in fields]
                else:
                    vals = flat_strings(rows)
                vals += flat_strings(r.get("sheets"))
                post = verify_labels(vals, c)
                post["縣市"] = c
                post["範圍"] = "完整結果" if "總筆數" not in r else f"回傳 {len(rows)} / {r['總筆數']} 筆"
                if len(rows) < r.get("總筆數", 0) and post["結論"] == "通過":
                    post["結論"] = "抽查通過"
                if pre["說明"]:
                    post["參數說明"] = pre["說明"]
                r["縣市檢查"] = post
            return r
        return wrapper
    return deco
