"""數字稽核 H、I（2026-11-27）：每家機構的「五大市場」卡（five）與波克夏債券附註明細（brknote），由獨立程式從原始檔重算比對。

獨立性：不呼叫 gfd/inst_five.py、brk_bs.py、inst13f*.py、inst_alloc.py 的解析與計算函式；只 import 常數（市場清單、前 N 名的 N、門檻）。
  13F 的股票部位沿用本稽核 audit_13f 的獨立解析（R13["R"]["stock"]），「是不是基金」用 audit_13f 的獨立產業分類器（Sectors）；
  N-PORT 沿用 audit_nport 的獨立重算（每檔基金每季的多空名目）；波克夏資產負債表沿用 audit_alloc.audit_bs 的獨立 R 頁讀取；
  規則表 settings/etf_asset_class.toml 由本檔自己讀（tomllib）、自己套（照檔頭寫的規則另寫一次比對程式）。
  債券附註頁（data/raw/berkshire_bs/<受理號>/）用本檔自己的表格讀取器（逐列 <tr>／<td> 讀，不是網站的逐字切法）。

檢查清單（事前寫死；容許誤差見 gfd/audit_core.py）：
 five（類別 H）
  A1 每家每期（每年年底＋最新一季）：期別、報告日、受理號完全相等；分母＝13F 股票部位市值（usd0）；部位數、各類檔數完全相等；
     六類市值（usd0）、六類比例（frac）；六類加總＝100%（frac）；各規則命中市值（usd0，規則集合完全相等）；子類（個股／ETF／PRN／未細分）市值（usd0）；
     「基金未細分」比例（frac）；profiles.json 的 f13.series 每期 eq、六類比例、未細分（frac，存 6 位）、標籤與橫軸位置（完全相等）。
  A2 five_<key>.json 每期每市場：檔數、列出筆數（完全相等）；前 30 大（瘦身過的期是前 10 大）每一列的名稱、title、CUSIP、規則（完全相等）、
     市值（usd0）、占 13F 比重（frac，存 6 位）；股市的個股檔數與個股市值。
  A3 N-PORT（aqr、man、bridgewater）每季各市場多／空／淨（frac，存 6 位；cash 進來、usdx 併進 fx）、基金數（完全相等）、淨資產合計（usd0）；
     最新一季卡片的多空淨（frac）、多空金額（usd0）、日期、基金數。
  A4 波克夏資產負債表五類＋其餘：每年現金、國庫券、固定到期、上市股票、權益法、其餘（usd0）、各占總資產（frac）、加總 100%、現金＋國庫券＝cashtb；
     卡片上股市（上市＋權益法，分開列）、債市、現金（現金、國庫券分開列）、其餘；外匯與商品要寫明「資產負債表沒有這一類」、不放數字。
  A5 規則產生的句子（看到什麼、sub、denom）：句子裡的每個數字照印出來的位數對重算值（半個顯示單位）；起點與終點那一期、最高最低那一期、
     變化最大的那一段（點名的那一期值在半個顯示單位內就算對）；金額（$xx.xB）照印出來的位數。
  A6 沒有來源的市場：只有 13F 的非股市市場、或完全沒有來源，gap 要寫「沒有公開資料（Form PF 不公開）」；有其他來源時 gap 要是空的。
  A7 跨機構摘要 five_site：每條規則命中的 CUSIP 數（完全相等）與市值（usd0）、規則覆蓋率（frac）、覆核表筆數、基金未細分超過 2% 的機構年清單、
     focus 五家 2010 年以後的最高未細分（frac）。
  A8 etf_class_review.csv：每一列（CUSIP 前 8 碼）的名稱、title、類別、規則、用來判定的寫法、歷年最大市值（usd0）、最大在哪家哪年、出現在哪幾家、
     期數、寫法數、寫法衝突（完全相等）；排序依最大市值。
  A9 規則表本身：每條規則格式、class、scope、pattern 編譯得過、id 不重複；每條 example 用本檔的比對程式要命中「這一條」；CUSIP 覆寫格式；
     沒有命中任何 CUSIP 的規則只列出（通過，附註）。
  A10 分類合理性（待人工核對，不判不符）：用和規則表無關的獨立線索（名稱／title 含 BOND、TREASURY、GOLD、CURRENCY、BITCOIN…）
     找「線索說是 X、被判成 Y」的 CUSIP，逐一列出、依歷年最大市值排序；etf_class_review.csv 標「寫法衝突」的 CUSIP 也逐一列出（依市值）；
     規則表檔頭的說明（取市值最大的那種寫法）與程式行為（取規則表排最前面的那條）不同而判到不同類別的 CUSIP 也列出。
 brknote（類別 I）
  B1 每年：附註頁檔名＝本檔自己從 FilingSummary.xml 找到的「Investments in fixed maturity securities」全文頁；受理號＝資產負債表那一年的受理號。
  B2 每年每類：列名、小標（group）完全相等；當年底一段 Fair Value 欄（money）；占附註合計（frac）；類數完全相等。
  B3 各類加總＝附註合計（money）；頁面的 sum_gap（num，9 位）。
  B4 附註合計 vs 資產負債表固定到期證券（audit_alloc 的獨立 R 頁讀取）：頁面 bs_fixed（money）、bs_gap（num，9 位）；
     兩者相差 ≤ 1% 通過，> 1% 而網站已寫原因記「已揭露的差異」，沒寫記不符（rel1）。
  B5 卡片上的債市 sub 句、bond_notes.see 句的數字；列名清單、解析不出的年份清單（完全相等）。
"""
