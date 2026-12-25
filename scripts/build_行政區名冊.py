"""由內政部鄉鎮市區界（TOWN_MOI_*.shp）產生 資料庫/索引/行政區.json：{縣市: [行政區…]}。
縣市與行政區名冊是 stat_mcp/geo.py「取對縣市」檢查的依據。界線資料夾路徑放 local_paths.json 的「鄉鎮市區界線」。
執行：python scripts/build_行政區名冊.py
"""
import io
import json
import sys
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from _local_paths import case_dir  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
shp = sorted(Path(case_dir("鄉鎮市區界線")).glob("TOWN_MOI_*.shp"))[-1]
g = gpd.read_file(shp, encoding="utf-8")  # 這份 dbf 實為 UTF-8
out = {}
for c, t in zip(g["COUNTYNAME"], g["TOWNNAME"]):
    out.setdefault(c, []).append(t)
out = {c: sorted(set(v)) for c, v in sorted(out.items())}
dst = ROOT / "資料庫" / "索引" / "行政區.json"
dst.write_text(json.dumps({"_說明": f"由 {shp.name} 產生（現行行政區；歷史名稱如臺南縣、高雄縣、桃園縣不在內）", "縣市": out},
                          ensure_ascii=False, indent=1), encoding="utf-8")
print(len(out), "縣市", sum(len(v) for v in out.values()), "鄉鎮市區 ->", dst)
