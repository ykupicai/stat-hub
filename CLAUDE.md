# CLAUDE.md － 統計資料庫專案交接

## 這個專案在做什麼

收納「案件實際用過的統計資料庫」，並為每個資料庫留下**爬到最上層後的完整目錄結構**，
讓後續任何案件要更新統計圖表時，能直接查到「資料該去哪裡索取」。
案件層的取數與改書件成果放在 `案件/<案名>/`。

## 接手時先讀

0. 找資料直接用 MCP 工具 **stat-hub**（`stat_search` 起手），見下方「統計資料機器人」。
1. `README.md`（專案總覽＋兩個資料庫的選用原則）
2. 要用哪個資料庫 → 讀該資料庫的 `操作說明.md`（**口徑與陷阱**那段一定要看）
3. 要找哪張表 → 查該資料庫的 `目錄.md`（或程式用 `目錄.json`）

## 鐵律

1. **要寫進書件的縣內數字走「公務統計報表查詢」**（有鄉鎮別又有原始小數）；
   縣市比較／全國序列走農業部統計處。資料庫查詢平台只適合快速看趨勢（**它把小數四捨五入掉了**）。
   各來源口徑不一定相同，同一張表不可混用。
2. **改書件前先回測**：用新來源重算書中既有年度的數字，逐格比對相符後，才寫入新年度。
   對不起來時**一定要追到原始報表查出差在哪一欄**，不要急著換口徑。
   （實例：農業部 `AB04` 少的 125 公頃是「休養」欄，追出來後就不必換口徑，只補新年度即可。）
3. **平均年變化率沿用原書算法**（各年年增率的算術平均，不是 CAGR）。
   改動前先用原書既有數字反推驗證算法一致。
4. **不覆寫原始 docx**，另存日期版新檔；改寫用「錨定索引＋內容比對」的腳本，
   對不上就中止（見 `scripts/patch_docx_嘉義農再_114年.py` 的 `chk()`）。
5. 政府網站須驗證 TLS 憑證。必要時用 REQUESTS_CA_BUNDLE 指向已核准的 CA 檔，遇憑證錯誤應回報站名。
6. Windows 中文路徑的檔案操作一律用 PowerShell，不要用 Bash 的 cp/mv。
7. **成果 docx 若使用者已手改過，只能原地修補、不可從原始檔重跑舊腳本**（會蓋掉手改）。
   原地修補的腳本要先自動備份（見 `scripts/patch_docx_嘉義農再_表2-14_2-15.py`）。
8. **本專案獨立，不摻入其他專案的資料**（2026-10-07 使用者指示）：審議資料庫、衍古知識庫、案件 GIS 分析等其他專案
   可以「參考」，但不轉錄其內容（委員姓名與發言、會議紀錄、審查意見原文等）進本專案。取數紀錄只寫本專案的事實與決定
   （來源、口徑、回測結果、使用者指示），需要依據時寫「依使用者指示」或指向該專案，不貼原文。

## 統計資料機器人 stat-hub（MCP，2026-10-04 建立）

仿 TwinkleHub 的「搜尋 → 看 metadata → 拉資料」作法，把本專案的來源知識包成 MCP 工具，
任何 Claude session 都能直接問「OO 資料去哪裡拿、口徑是什麼」並即時取數。
**使用者要的是資料機器人 agent，不是網頁入口**（2026-10-04 使用者指示），擴充一律做成 MCP 工具。

- 程式：`stat_mcp/server.py`（工具定義）、`index.py`（彙整索引）、`fetchers.py`（即時取數）
- 註冊：**使用者層（全域）** `~/.claude.json` 的 `mcpServers.stat-hub`（絕對路徑，任何專案都能用，2026-10-04 登記；改前備份 `~/.claude.json.bak-20261004-stathub`）；
  另有 repo 根目錄 `.mcp.json`（專案範圍，給 clone 本 repo 的同事用）。啟動指令 `python stat_mcp/server.py`。
  ⚠ **repo 搬家要同步改 `~/.claude.json` 裡的絕對路徑**。
- 知識來源：`資料庫/索引/來源與用表.json`（**人工維護**：來源、主題速查、案件用表、補充地雷）
  ＋各資料庫 `目錄*.json`＋`來源總表.md` 地雷表（自動解析）。改完重開 session 即生效，不用建置。
- 工具：

| 類 | 工具 | 用途 |
|---|---|---|
| 找 | `stat_search` | 關鍵字同時查主題、案件用表、地雷、來源、全部目錄細項（數量以 index.py 自檢為準） |
| 找 | `stat_topic` / `stat_case_usage` / `stat_pitfalls` | 主題速查／兩案用表／口徑地雷 |
| 看 | `stat_get_source` | 來源規格＋操作說明.md 全文 |
| 拉 | `stat_query_dgbas` | 嘉義（01a）、臺南（06a）、屏東（10a）與縣市平台設定檔中的主計處平台 varval3 即時查詢 |
| 拉 | `stat_afa_crops` / `stat_query_afa` | 農糧署鄉鎮×作物 |
| 拉 | `stat_climate` | CODiS 測站逐月 → 期間氣候表（快取 7 天於 `stat_mcp/.cache/`） |
| 拉 | `stat_cyhg_reports` | 嘉義公務統計報表清冊（表號／期別） |
| 拉 | `stat_list_local_files` / `stat_read_local` | 讀案件已歸檔的原始報表 |

| 普查 | `stat_census_items` / `stat_census_query` | 主計總處三大普查動態查詢（人口／農林漁牧／工商，可到鄉鎮別），即時查並入庫（來源 09） |
| 屏東 | `stat_pingtung_yearbook` | 屏東縣統計年報 107～114：列表／全文搜尋／取表（試算表回數值、PDF 回原文＋10a 對應網址） |
| 普查 | `stat_census_tables` | 普查結果統計表（靜態 ODS／XLSX，按業別／按縣市別），不給 table 只列表、給 table 才下載入庫（來源 09t） |
| 庫 | **`stat_fetch`** | **用到才下載**：資料庫已有就直接查，沒有（或年度不夠）就當場下載入庫再回傳。一般取數都用這支 |
| 庫 | `stat_db_harvest` | 自動下載→解析→入庫：`agrstat`（qcode 全選）、`fa`（漁業署年報分包）、`tainan`（臺南年報各章 ODS） |
| 庫 | `stat_agrstat_meta` | 看 agrstat 某 qcode 的統計量、維度、可選年度 |
| 庫 | `stat_db_list` / `stat_db_find` / `stat_db_sheet` / `stat_db_query` | 列表、關鍵字找數、看原始格子、唯讀 SQL |

### 結構先建、數值用到才抓（2026-10-04）

- `python stat_mcp/crawl_structure.py [agrstat|fa|tainan|all]` 只抓 metadata（可續跑）：
  - `資料庫/02_農業部統計處_農業統計業務查詢/結構.json`：207 表的統計量、各維度與項目、可選年度、每年格數、能否單年一次下載。
  - `資料庫/索引/年報結構.json`：漁業署各年度分包（95～114）、臺南市統計年報各年度各章（100～114；100、101 年版型不同只抓到 1 項）。
- 這兩份會進索引：`stat_search` 搜得到維度項目（例：搜「鳳梨」會找到含該作物維度的表），並標示「已入庫」與每年格數。
- 2026-10-04 爬取結果：207 表中 205 張成功；**CL01、CL02 平台本身回錯誤頁**（非程式問題）。
  **8 張單年就超過 15,000 格**，`stat_fetch` 目前抓不了（需改依維度拆查，未實作）：CB04、CC06（蔬菜×縣市×期作）、CF02、CF13（魚類×漁業別）、
  DA02、DA04（生產成本）、CK01、CK03（綜合查詢，格數為維度相乘的上限估計，實際組合較少）。
- 平台改版或新年度發布後重跑 crawl_structure（先刪該 json 或對應鍵）。

### 本機統計資料庫 `資料庫/stat.sqlite`（2026-10-04）

- 程式：`stat_mcp/harvest.py`（三個抓取器，亦可 CLI：`python stat_mcp/harvest.py agrstat AB01 104 114`／`fa 114 7`／`tainan 114 04`）、
  `stat_mcp/store.py`（SQLite 結構＋通用表格解析器）。
- 表：`datasets`（網址、sha256、本機原始檔）→ `sheets`（原始格子 raw_json）→ `facts`（長表 row_label × col_label → value，推定 year／area）。
- **`stat.sqlite` 與 `資料庫/原始檔/` 不進版控**（可由 harvest 重建）；要保存某次取數請把原始檔另存到 `案件/<案名>/原始報表/`。
- **共用快照（2026-10-07 起）**：`python scripts/publish_db_snapshot.py` 以 SQLite backup 產生一致快照、VACUUM、完整性檢查，
  複製到 `local_paths.json` 的「資料庫快照」資料夾（公司 NAS）並逐 byte 核對、改寫同資料夾 README.txt。同事複製到本機使用，不直接讀寫 NAS 檔。
- **保存與更新政策（2026-11-26 使用者決定）**：`stat.sqlite`、`lvr.sqlite` 都保留（約 2.1 GB 含原始檔），不定期全量重抓。
  每月由月檢（排程 `yangu-monthly-checkup` 第 4 項）做兩件事：Codex 經 Herdr 跑離線健檢（index 自檢、SQLite integrity／quick_check 與筆數、JSON 可解析）；
  Claude 跑 **`scripts/check_updates.py`（只偵測、不下載）** 比對各來源網站最新期別 vs 本機（12 實價登錄季別、03 漁業署、06b 臺南、10c 屏東年報、02 已入庫 qcode）。
  有新期別只列報告；**等有案件需要時才補抓新期別**（stat_fetch／harvest／`lvr.py harvest <季別>`，會寫入資料庫）。
  `check_updates.py` 只偵測「有沒有新的一期」，偵測不到平台對舊年度數字的回溯修正。
  首次發布：2026-10-07，223 MB，SHA-256 63EF0EE8…7400。
- agrstat 破解要點：統計量與維度代碼以 **AES-ECB（金鑰 `2025000000000000`，寫在頁面 JS）** 加密於隱藏欄位；
  全選＝解密→Selected=true→把各維度 OriginCodeArray 塞進 `hidInquireGroup`（Position/SerialNo 用 Default 值）→
  補 `chkYearData=on` 與統計量 checkbox `..._ucItemCode_panCode_{SerialNo}=on` → POST `btnInquire`。結果表 `#..._tabResult`。單次上限 15,000 格，程式依年度分段。
  平台改版（金鑰換年份等）時先在瀏覽器解 `DecryptCode` 比對。
- 合併格依檔案內實際合併範圍填滿（ODS 讀 `number-columns/rows-spanned`、xls 用 `merged_cells`、HTML 展開 colspan/rowspan），不用猜。
- **解析是推定的**：col_label 偶有表頭版型怪異造成的層級錯置（例：AB01「長期耕作地」掛在「短期耕作地」下）。
  寫進書件前用 `stat_db_sheet` 對照原始格子。
- 驗證（2026-10-04）：臺南 114 年報 04 章、漁業署 114 年 11409 下載檔與案件既存檔 **SHA-256 完全相同**；
  AB01 嘉義縣 114 年 73,087.21／實際耕作 72,956.26／長期休閒 130.95、漁業署嘉義縣 114 年總計 6,407.57／休養 122.77 皆與取數紀錄相符。
- ⚠ Windows 上 `pandas` 必須在 `mcp.run()` 前 import，否則服務中首次 import 會卡死（server.py 開頭已處理）。
- 自我檢查：`python stat_mcp/index.py` 印出各來源項目數。
### 「取對縣市」檢查（2026-12-01 新增）

- `stat_mcp/geo.py`＋名冊 `資料庫/索引/行政區.json`（22 縣市 368 鄉鎮市區，現行名稱；由 `scripts/build_行政區名冊.py` 依內政部鄉鎮市區界產生）。
- **事前檢查**（拒絕＝丟 ValueError／回「縣市檢查未通過」）：縣市名與資料來源不符；縣市片段對到多個縣市（嘉義、新竹）；行政區不屬於該縣市；
  沒指定縣市而行政區重名（東區、中正區…）；非現行縣市全名的 county。台／臺通用。歷史名稱當地區詞只提示，指定 county 須用現行縣市全名。
- **事後驗證**：取回資料含其他縣市名稱或不屬於該縣市的行政區標籤 → `result["縣市檢查"]["結論"]="警告"`＋`外縣市標籤`。
- 掛載位置：`@geo.county_guard(...)` 裝飾 `fetchers.dgbas_query`（縣市由網址主機決定）、`ntpc/kcg/tyc/tpe.query`、`hcc.fetch`、`lvr.query`；
  `server.py` 的 `_area_gate`／`_attach_check` 掛在 `stat_db_find`、`stat_fetch`、`stat_census_query`、`stat_census_tables`、`stat_pingtung_yearbook`。
- **限制**：「通過」只代表地區名稱沒有衝突，不保證數字口徑正確（各縣市同名表欄位、四捨五入、含不含休耕可能不同）；
  資料庫 `facts.area` 仍是解析器推定；村里、地區別等非行政區名稱不會被驗證。
- **回測**：`python scripts/test_county_integrity.py`（約 1～3 分鐘，34 項：已知數字＋正反向測試；`--offline` 只跑名冊與邏輯）。
  已知數字：彰化 114 耕地 60,829.35、臺中 113 45,698.22、新北 113 22,417.16、高雄 114 46,811、臺北農牧戶 109 年底 9,033、桃園 113 30,263.82、
  新竹市 114 2,201.18、農業部 AB01 嘉義縣 114 73,087.21、漁業署嘉義縣 114 6,407.57。**新增縣市模組時要掛 county_guard，並在測試加一筆已知數字。**

### 來源 09 三大普查動態查詢（2026-10-07 新增）

- `stat_mcp/census.py`：主頁內嵌 `gfld`／`gcode1`／`clsfld` 解析成 `資料庫/09_主計總處_三大普查動態查詢/結構.json`＋`目錄.md`（342 統計項、351 複分類）；
  查詢＝POST 條件到 `setid` session → GET `webQuery.aspx` → 頁內 `var gData=[…]` JSON。細節見該目錄 `操作說明.md`。
- 案件關聯：嘉義表2-4、臺南表4-7（普查數字）可用 `stat_census_query` 回測 104／109 年值。
- **09t 普查結果統計表**（2026-10-07）：`stat_mcp/census_tables.py crawl` 遞迴爬統計資訊網三種普查各年度頁 → `資料庫/09_…/統計表結構.json`（只存檔名與網址）；
  `stat_census_tables` 依 普查／年／子頁（縣市或業別）／表名 用到才下載入庫（dataset_id `censustab:…`）。動態查詢沒有鄉鎮別的細項改走這裡。
- 09t 結構：三種普查 14 個年度、37,730 個檔案（約 16,800 張表）。人口／工商統計表的連結文字只有「(ODS)」，表名取連結前文；
  工商「地區別」子頁都叫「報告書統計表」，以頁面 `<title>`（如「110年臺南市-報告書統計表」）區分，`part="臺南市"` 會比對子頁、頁標題與表名。
- 解析器 2026-10-07 修正（`python stat_mcp/store.py reparse` 可用原始格子重算全庫，不必重抓）：
  左側整欄空白的版型以資料列第一個有內容的欄當標籤欄；「表N…」優先當表名；資料區起點須 3 列內還有另一列資料（排除表頭上的「民國109年｜2020」）；
  全為「-」且只夾一個文字標籤的列算資料列。重算後全庫 facts 71,761 → 89,124，先前驗證的關鍵值不變。
- 普查統計表下載依**檔案內容**判斷格式（105 工商「.ods」實為 OLE 格式 xls，存檔改成 .xls），失敗再依序改抓 XLSX／XLS。
- `census.query` 的「整欄為 0」警告也會比對帶表頭分類時的「項目_類別」欄名（先前會誤報）。
- `harvest_agrstat` 重抓會與既有年度範圍合併（曾因只給 113–114 把 AB01 的 104–114 蓋掉）。

### 來源 10 屏東縣主計處（2026-10-07 新增，SOP 情境 C 實例）

- 10a 資料庫查詢平台 `pthg.dgbas.gov.tw/DgbasWeb/`：統計年報查詢 575＋其他常用查詢 33 項，目錄存 `資料庫/10_屏東縣主計處_資料庫查詢平台/`；
  `fetchers.DGBAS_HOSTS` 加入 pthg 即可用 `stat_query_dgbas`。**屏東平台保留小數**（嘉義平台會四捨五入）。
- 10b 公務統計報表（stat08）：`fetchers.stat08_report_list(county, office, year)` 泛化嘉義擷取器，機關代碼即時讀下拉選單（屏東農業處 3005、海洋及漁業事務管理所 5007）；
  MCP `stat_cyhg_reports(county="屏東縣", …)`。清冊 `公務統計報表_農業清冊.md`（36 表號）。
- 10c 屏東縣統計年報（統計刊物 zip，107～114）：`stat_mcp/pingtung_yearbook.py`，MCP `stat_pingtung_yearbook`。107～113 試算表解析入 facts；
  114 只有 PDF → 全文存新表 `docs`（doc_id `ptyb:<年>:<表號>`），數值走 10a 同號表。首頁的 PX-Web「統計年報資料庫」（winstapx）已下線。
- `store._num`／`_fmt` 把浮點誤差四捨五入到 8 位（XLS 的 32480.309999999998）；已 reparse 全庫（facts 約 120 萬筆，DB 約 240 MB）。
- ⚠ 屏東站會對連續請求重設連線（WinError 10054）：`fetchers._retry` 退避重試，批次查詢間隔 5 秒。
- 主題速查新增「屏東縣」欄（耕地、養殖、家畜家禽、作物、普查）；`stat_topic` 缺欄顯示「尚未整理」。
- `stat_search` 排序：名稱／路徑／代碼／來源地區直接命中者優先，區域來源先於 09t 普查統計表，只有 PDF 的排最後。

### 來源 11 各縣市主計處資料庫查詢平台（2026-10-07 新增）

- 12 縣市：臺中、新竹縣、苗栗、彰化、南投、雲林、花蓮、澎湖、金門（官方清單）＋基隆、嘉義市、臺東（探查補到）；目錄共約 1.1 萬項。
  設定 `資料庫/索引/縣市平台.json`（fetchers 依此認主機與 stat08）、目錄 `資料庫/11_各縣市主計處資料庫查詢平台/<縣市>/目錄.json`、
  爬蟲 `stat_mcp/crawl_counties.py`（臺中走「依機關」模式）。細節見該目錄 `操作說明.md`。
- 臺東平台無資料庫內容，只登記公務統計報表。
- 非同系統的 7 縣市各一支模組（全 22 縣市已涵蓋）：新北 `ntpc.py`／`stat_query_ntpc`、高雄 `kcg.py`／`stat_query_kcg`（Big5 參數）、
  臺北 `tpe.py`／`stat_query_tpe`、桃園 `tyc.py`／`stat_query_tyc`（REST API，最好用）、新竹市 `hcc.py`／`stat_hcc_report`
  （發布時間表報表檔）；宜蘭、連江只有 Power BI，登記為來源但無法取數。index.py 依縣市名分支（代碼前綴 ntpc:/kcg:/tpe:/tyc:/hcc:）。
- `fetchers._retry` 改為攔所有 `requests.RequestException`（含回傳途中斷線的 ChunkedEncodingError）。

### 來源 12 實價登錄（2026-10-08 新增）

- `stat_mcp/lvr.py`／MCP `stat_lvr`：季別 zip（101S1～，全國一包約 15 MB）用到才下載，入**獨立**的 `資料庫/lvr.sqlite`（`lvr_tx` 主檔、`lvr_land` 地號明細、`lvr_seasons`），不進 stat.sqlite 快照與版控。
- 季別＝登記期間，依交易日期查詢會多抓後續季再篩；`target="土地"` 精確比對；統計預設排除特殊交易。細節見 `資料庫/12_內政部_實價登錄/操作說明.md`。
- 2026-10-14 加篩選：`building_type`、`main_use`、`rooms`（全部）與 `rent_type`、`furnished`、`elevator`、`rent_service`（租賃，比對 extra 欄）；
  租賃另回「租賃_依出租型態」分組中位數。租賃申報約半數是社宅包租代管，比較市場租金前先看 `rent_service`。
- 2026-10-16：`harvest(season, counties=[…], need_build=True)` 可只入指定縣市並補建物明細 `lvr_build`（`lvr_seasons.scope／has_build` 記範圍）；
  原始 zip 存在 `資料庫/原始檔/12-實價登錄/`，已有就不重抓。`stat_lvr` 查哪個縣市就只補哪個縣市。
- 案件：`案件/臺北市_不動產交易分析/`（臺北市 105/10～115/6 買賣：土地利用、建物現況、權屬），腳本 `scripts/analyze_臺北市_實價登錄_10年.py`；
  子資料夾 `行政區土地利用/`（各區使用分區組成、十年變化、純土地與房地交易），腳本 `scripts/analyze_臺北市_行政區土地利用.py`；
  `行政區建物分析/`（各區建物樓層、用途、型態＋分層設色圖 M1～M3＋`shp/臺北市行政區_建物交易分析.shp`），腳本 `scripts/analyze_臺北市_行政區建物.py`。
  行政區界線用內政部 `TOWN_MOI_*.shp`，資料夾路徑放 `local_paths.json` 的「鄉鎮市區界線」；**該 dbf 實為 UTF-8**，讀取要 `encoding="utf-8"`（預設會亂碼、篩不到臺北市）。
  輸出 shp 為 EPSG:3826、dbf UTF-8＋`.cpg`，欄位名用英文代碼（十碼限制），對照在 `shp/欄位說明.csv`。
  Word 版一律由 md 轉：`node scripts/build_md_to_docx.js <報告.md> <輸出.docx>`（md 內 `![圖說](檔名.png)` 即插圖；需 npm `docx`，可裝在暫存資料夾並設 `NODE_PATH`）。
  三份報告 docx 存 `案件/臺北市_不動產交易分析/`，檔名帶日期（20261017 版；20261016 版為較早的全市報告，內容已被取代）。
  使用分區字串有簡稱（住、商、農、道）、括號說明、公告日期、錯別字等，歸類函式 `zone()`／`zone_raw()` 已處理；改過歸類或特殊交易字眼後，md 裡的數字要整份對 CSV 重核。
  **口徑陷阱**：建物型態 110 年起平台只剩 4 類（套房、店面、辦公商業大樓併入）；備註「增建」寫法 109 年前後不同（`lvr.SPECIAL` 的「含增建」會漏）；「電梯」欄 109 年才完整；
  開放資料沒有買賣雙方身分與公私有地，「權屬」只能看移轉情形、持分、筆棟數。

### 來源 13 戶政司村里人口（2026-12-25 新增）

- `stat_mcp/ris.py`／MCP `stat_population`：ODRP014 免金鑰 API，整月全國抓一次彙整快取 `stat_mcp/.cache/ris_<yyymm>.json`；掛 `county_guard`。
- **戶籍人口、月底值**，不是常住人口。回測：彰化 114 年 12 月 1,210,206（與縣府平台相符）。細節見 `資料庫/13_內政部戶政司_村里人口/操作說明.md`。
- 未接：104～106 年（ODRP005）、出生死亡結婚離婚（ODRP010）。

### 來源 14 SEGIS 基地周邊人口（2026-12-25 新增）

- `stat_mcp/segis.py`／MCP `stat_nearby_population`：最小統計區圖＋五歲年齡組人口，依地號（NAS 地籍圖，`local_paths.json`「地籍圖資」）或經緯度環域，按面積比例分攤。
- **估計值**；鄉鎮正式人口用來源 13。geopandas 要在 server.py 頂端先 import。細節見 `資料庫/14_內政部_SEGIS統計區人口/操作說明.md`。

## stat-hub 擴充 SOP（2026-10-07）

依擴充類型由輕到重，**每一種做完都要：回測（拿已知數字核對）→ `python stat_mcp/index.py` 自檢 → 重開 session 驗工具 → commit**。

| 情境 | 要改哪裡 | 不用改程式 |
|---|---|---|
| **A. 案件用了新表／新結論** | `資料庫/索引/來源與用表.json` 的「案件用表」（必要時加「主題速查」「補充地雷」） | ✔ |
| **B. 新年度發布** | 數值：`stat_fetch(..., year_end=新年度)` 即可。年度清單：`python stat_mcp/crawl_structure.py fa`／`tainan` 會自動補新年度；agrstat 的可選年度要刪 `結構.json` 後重跑 `agrstat` | ✔ |
| **C. 同款主計處系統的新縣市**（varval3／statfile2） | 1. `python scripts/dgbas_statfile_tree.py <base> <CateNo> <檔名>` 存目錄樹到 `資料庫/<編號>_…/`；2. `stat_mcp/fetchers.py` 的 `DGBAS_HOSTS` 加主機；3. `stat_mcp/index.py` 讀入新目錄；4. `來源與用表.json` 登記來源 | 小改 |
| **D. 新的「下載檔案型」來源**（年報 zip／ODS／XLS） | `harvest.py` 照 `harvest_fa`／`harvest_tainan` 寫 `harvest_xxx`（找連結→`_download`→`store.read_workbook`→`store.save_dataset`）；`crawl_structure.py` 加 metadata 爬取；`server.py` 的 `stat_fetch`／`stat_db_harvest` 加 source 分支；`index.py` 納入結構；`來源與用表.json` 登記 | 中改 |
| **E. 新的「線上查詢型」來源**（表單／API） | 先在內建瀏覽器實際操作一次，用 JS 抓送出前的表單欄位（agrstat 就是這樣破解的），再寫成 `fetchers.py`（即時查）或 `harvest.py`（入庫）；查詢結果表用 `store.html_table_grid` 轉格子 | 大改 |
| **F. 補做不到的** | agrstat 8 張單年超限表：`harvest_agrstat` 改為依某維度分批（每批只選部分項目）再合併 | 中改 |

- 來源 id 規則：沿用 `01a/01b/…/08`，新來源接 `09` 起；無公開來源的索取窗口用 `X` 開頭。
- `stat.sqlite`、`資料庫/原始檔/` 不進版控，可由 harvest 重建；**結構類 json（目錄、結構、年報結構、來源與用表）一定要 commit**。
- 平台改版的徵兆：`stat_fetch` 回「查無結果表」、agrstat `KeyError hidCode`、年度頁抓到 0 章。先用瀏覽器看頁面，再修抓取器。

## 新增資料庫的標準流程

1. 使用者給深層網址 → 往上找平台入口（麵包屑／logo／網站導覽）。
2. 列舉分類代碼，把整棵樹存成 `目錄.md` + `目錄.json`。
   - 主計處：`statfile2.aspx?Mode=3&CateNo=1..40` 逐一試
   - 農業部：左側選單只展開當前大類 → 每個大類各開一頁（`AA01/BA01/CA01/DB01/EA01/FA01/HA01`）
3. 寫 `操作說明.md`，務必記錄：網站層級、查詢頁操作、**空間解析度／精度／最新年度／與其他來源的差異**。
4. 能 script 化的放 `scripts/`。
5. 在 `資料庫/索引/來源與用表.json` 登記來源（及主題速查），stat-hub 才找得到。

## 版本控制（2026-09-22 起）

本專案已納入 git，遠端為 **GitHub 私人 repo** <https://github.com/ykupicai/stat-hub>（2026-10-07 建立，分支 `main`）。
**已有遠端後不要再重寫歷史**（filter-repo、rebase、force-push），否則已 clone 的同事都得重來。

- **進版控的**：`資料庫/`（目錄與操作說明）、`scripts/`、`案件/*/`（取數紀錄、原始報表、中繼 json/csv）。
  原始報表與 API 原始回應刻意保留，因為口徑追溯（哪一欄差多少）靠的就是它們。
- **不進版控的**（見 `.gitignore`）：`*.docx`／`*.pptx` 書件成果。
  成果一律以日期版存放於 NAS 案件資料夾，本專案只留「取數紀錄＋原始資料＋可重跑的腳本」。
- `core.autocrlf=false`，換行由 `.gitattributes` 統一為 LF；`core.quotepath=false` 讓中文檔名正常顯示。
- 作者資訊設在 repo 層級（`git config --local`），未動全域設定。

### 敏感資訊處理（2026-10-07 清理並重寫歷史）

- **內網 NAS 路徑、同事個人目錄一律不寫進 repo**：放在根目錄 `local_paths.json`（已 gitignore），
  格式見 `local_paths.example.json`；腳本用 `scripts/_local_paths.py` 的 `case_file("鍵", "檔名")` 讀取，
  文件裡寫 `<嘉義農再書件>\…`、`<臺南農再期中報告書>\…` 這類代號。新接手者先複製範例檔並填本機路徑。
- **人名不進 repo**：審議委員（鐵律 8）、同事（書件檔名的署名改寫 `-<同事>`）。
- 2026-10-07 已用 git-filter-repo 把歷史中的內網 IP、個人目錄、委員與同事姓名全部替換為代號，
  重寫前的完整備份在 `.git-backup/`（已 gitignore，含舊歷史，**勿上傳**）。
- 推 GitHub 仍**務必用 private repo**；書件內容與取數紀錄屬內部資料。

## 目前狀態（2026-09-22）

- 已收錄 5 個資料庫：嘉義縣統計資訊服務網（資料庫查詢平台 616 細項＋公務統計報表查詢＋歷年統計年報）、
  農業部統計處農業統計業務查詢（207 表）、農業部漁業署漁業統計年報、農糧署農情報告資源網（鄉鎮×作物）、
  中央氣象署 CODiS 觀測資料查詢＋氣候月平均。
- 已完成案件：
  - 嘉義農再 表2-7／2-8／2-9／2-11／2-12／2-13／2-14／2-15 更新至 114 年，成果與待辦見
    `案件/嘉義農再/取數紀錄.md`、全書盤點見 `案件/嘉義農再/114年可更新清單.md`。
  - 臺南農再（115年臺南市農村再生總體計畫規劃階段案，期中報告書）：
    表3-1 與圖3-1／3-3 氣候資料改為近十年 2016-2025；第三章表3-7／3-8／3-9／3-10／3-11／3-17
    更新至 114 年（來源統一為 114年臺南市統計年報）；表4-16 換為臺南市農村社區土地重劃資料。
    見 `案件/臺南農再/取數紀錄.md`、`案件/臺南農再/農業圖表可更新盤點.md`。
  - 屏東縣（2026-10-07）：各鄉鎮第二、三級產業場所單位數及從業員工數 105→110 成長表（格式比照臺南表4-8），
    `案件/屏東_二三級產業/`，腳本 `scripts/build_屏東_二三級產業_105_110.py`。**忠實呈現、不反推**：「(D)」照原樣，成長數遇非數值填「-」（使用者指示）。
- **兩個已知的「等資料」缺口**：鄉鎮別水產養殖面積（表2-10）、製糖甘蔗（表2-13 特用作物三列沿用 113 年、表2-14／2-15 特用作物欄沿用 113 年值）。
  前者等 114 年嘉義縣統計年報，後者等台糖 114 年期資料發布。
- **表2-10（鄉鎮別水產養殖面積）確認無公開來源可更新到 114 年**：農業部、漁業署都只到縣市別，
  嘉義縣公務統計報表只有「按魚類別分」，鄉鎮別只出現在統計年報（最新 113 年）。
  要更新只能等 114 年統計年報或直接向嘉義縣農業處索取。



## 2026-12-19 離線回測與相容性

- 執行 python -B -X utf8 scripts/test_statdb_offline.py 與 python -B -X utf8 scripts/test_county_integrity.py --offline。前者使用專案依賴和暫存資料，後者只驗名冊。線上測試跳過基準時結束碼 2。
- 縣市檢查區分未驗證、抽查通過、通過、警告與拒絕。查無命中不得改查全選。日期需同時指定起訖。租賃缺值保留空值。
- 既有實價季別首次使用需由本機 ZIP 重驗，缺檔才會連網。舊漁業分包無完成紀錄時首次使用會重抓。正式資料未批次重算。快照先在目的資料夾驗證再替換，保留 stat.sqlite.bak。
- check_updates.py 部分失敗回 2，全部失敗回 1。收到非零狀態應查明失敗來源。
