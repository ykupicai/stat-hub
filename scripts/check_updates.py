"""只偵測、不下載：比對各來源網站「最新一期」與本機資料庫已有的期別，列出可更新項目。

用途：月檢時跑一次，讓使用者知道哪些來源有新資料；要不要下載由使用者決定，
     有案件需要時再用 stat_fetch／harvest／lvr.harvest 補抓（只補新的期別）。

鐵律（2026-11-26 使用者決定）：
  - 全程唯讀：本機資料庫一律 mode=ro 開啟；不呼叫任何 harvest／crawl／save 函式；不寫入 資料庫/ 底下任何檔案。
  - 只抓各平台的清單頁或查詢頁 metadata（每來源 1～數個請求），不下載資料檔。

涵蓋：
  12  實價登錄（plvr 季別清單）              vs lvr.sqlite 的 lvr_seasons
  03  漁業署漁業統計年報（年報列表）         vs stat.sqlite datasets(source='03')
  06b 臺南市統計年報（年報列表）             vs stat.sqlite datasets(source='06b')
  10c 屏東縣統計年報（統計刊物最新＋歷年）   vs stat.sqlite datasets(source='10c')
  02  農業部農業統計（已入庫的 qcode 逐表）  vs stat.sqlite datasets(source='02')
  不涵蓋：09／09t 普查（每 5 年一次，人工注意即可）；01a／06a／10a／11 各縣市查詢平台（即時查詢，不入庫）。

用法：python -X utf8 scripts/check_updates.py [--out 報告.md]
"""
import argparse
import io
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin

from lxml import html as LH

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "stat_mcp"))
import harvest  # noqa: E402  只用 _session／_agr_form／FA_LIST／TN_LIST（皆不寫檔）
import lvr  # noqa: E402  只用 seasons()（純 HTTP）

STAT_DB = ROOT / "資料庫" / "stat.sqlite"
LVR_DB = ROOT / "資料庫" / "lvr.sqlite"
PT_MAIN = "https://pthg.dgbas.gov.tw/STATWeb/Page/BookCatalog_Main.aspx"
PT_RECORD = ("https://pthg.dgbas.gov.tw/STATWeb/Page/BookCatalog_Record.aspx"
             "?rbno=4&orgno=3001&bookname=屏東縣統計年報&uid=57")


def ro(path):
    return sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True)


def local_years(source):
    with ro(STAT_DB) as c:
        return sorted({r[0] for r in c.execute("select year from datasets where source=? and year is not null", (source,))})


def season_key(s):
    return int(s[:3]) * 10 + int(s[-1])


# ---------------------------------------------------------------- 各來源
def check_lvr():
    remote = lvr.seasons()
    if not remote:
        raise ValueError("實價登錄無季別，無法判斷更新")
    with ro(LVR_DB) as c:
        have = sorted((r[0] for r in c.execute("select season from lvr_seasons")), key=season_key)
    latest_local = have[-1] if have else None
    new = [s for s in remote if not latest_local or season_key(s) > season_key(latest_local)]
    gaps = [s for s in remote if s not in have and s not in new]
    return {"來源": "12 實價登錄", "網站最新": remote[-1] if remote else "?", "本機最新": latest_local or "無",
            "可更新": new, "備註": f"本機 {len(have)} 季；較舊未入庫 {len(gaps)} 季（用到才抓，不列為待更新）"}


def check_fa():
    s = harvest._session()
    d = LH.fromstring(s.get(harvest.FA_LIST, timeout=60).text)
    remote = sorted({int(m.group(1)) for a in d.xpath('//a[contains(@href,"view.php?theme=FS_AR")]')
                     if (m := re.search(r"民國(\d+)年", a.text_content()))})
    have = local_years("03")
    return _year_result("03 漁業署漁業統計年報", remote, have)


def check_tainan():
    s = harvest._session()
    d = LH.fromstring(s.get(harvest.TN_LIST, timeout=60).text)
    remote = sorted({int(m.group(1)) for a in d.xpath('//a[contains(@href,"News_Content")]')
                     if (m := re.match(r"^(\d+)年臺南市統計年報", a.text_content().strip()))})
    have = local_years("06b")
    return _year_result("06b 臺南市統計年報", remote, have,
                        note="列表頁只列近期數年；本機只收案件用到的章")


def check_pingtung():
    s = harvest._session()
    remote = set()
    for page in (PT_MAIN, PT_RECORD):
        d = LH.fromstring(s.get(page, timeout=60).text)
        for a in d.xpath("//a[@href]"):
            h = urljoin(page, a.get("href"))
            if m := re.search(r"(\d+)年\+?\s*屏東縣統計年報\.zip", unquote(h)):
                remote.add(int(m.group(1)))
        time.sleep(0.5)
    have = local_years("10c")
    with ro(STAT_DB) as c:  # 屏東近年版只抽文字入 docs，年度也要算
        have = sorted(set(have) | {r[0] for r in c.execute("select distinct year from docs where source='10c'")})
    return _year_result("10c 屏東縣統計年報", sorted(remote), have)


def check_agrstat():
    with ro(STAT_DB) as c:
        rows = c.execute("select dataset_id, max(year) from datasets where source='02' group by dataset_id").fetchall()
    s = harvest._session()
    out = []
    for dsid, y in rows:
        q = dsid.split(":", 1)[1]
        try:
            _, _, years, _ = harvest._agr_form(s, q)
            last = max(map(int, years))
        except Exception as exc:
            out.append({"失敗": f"02 {q} 偵測失敗或無年度：{exc}"})
            continue
        out.append({"來源": f"02 農業部 {q}", "網站最新": last, "本機最新": y,
                    "可更新": [last] if last and y and last > y else [], "備註": ""})
        time.sleep(0.5)
    return out


def _year_result(name, remote, have, note=""):
    if not remote:
        raise ValueError(f"{name} 無年度，無法判斷更新")
    latest_local = max(have) if have else None
    new = [y for y in remote if latest_local is None or y > latest_local]
    return {"來源": name, "網站最新": max(remote) if remote else "?", "本機最新": latest_local or "無",
            "可更新": new, "備註": note}


# ---------------------------------------------------------------- 主程式
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="另存 markdown 報告的路徑（預設只印出）")
    a = ap.parse_args()
    rows, errors = [], []
    for fn in (check_lvr, check_fa, check_tainan, check_pingtung, check_agrstat):
        try:
            r = fn()
            for item in r if isinstance(r, list) else [r]:
                if "失敗" in item:
                    errors.append(item["失敗"])
                else:
                    rows.append(item)
        except Exception as e:  # noqa: BLE001  單一來源失敗不影響其他來源
            errors.append(f"{fn.__name__}：{type(e).__name__} {str(e)[:150]}")
    upd = [r for r in rows if r["可更新"]]
    lines = [f"# 統計資料庫更新偵測（{datetime.now():%Y-%m-%d %H:%M}，只偵測、未下載）", "",
             f"結論：{len(upd)} 個來源有新期別可抓" + (f"；{len(errors)} 個來源偵測失敗" if errors else "") + "。", "",
             "| 來源 | 網站最新 | 本機最新 | 可更新 | 備註 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['來源']} | {r['網站最新']} | {r['本機最新']} | "
                     f"{'、'.join(map(str, r['可更新'])) or '—'} | {r['備註']} |")
    if errors:
        lines += ["", "## 偵測失敗", *[f"- {e}" for e in errors]]
    lines += ["", "要更新時，依案件需要只補新期別：stat_fetch／`harvest.py`／`lvr.py harvest <季別>`（會寫入資料庫，需使用者同意）。"]
    text = "\n".join(lines)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    return (2 if rows else 1) if errors else 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.exit(main())
