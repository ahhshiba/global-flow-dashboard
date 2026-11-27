"""數字稽核 Q：「推論」分頁的兩個事前登記檢定（data/infer/tests.json，gfd/infer_tests.py 產生），由獨立程式重算後逐項比對（2026-11-28）。

獨立性：不呼叫 gfd/infer_tests.py 的任何函式；只 import 它的常數＝登記內容（A_GROUPS、A、B、SECTOR_PX、SECTOR_UNMATCHED、SECTOR_PX_EXTRA、
POST_REG_CHANGES、CARD_RULE_V2、FIRST_RUN、GAP_DAYS、REGISTERED、VERSION）。CFTC 週資料用本稽核自己的讀取器（gfd/audit_cot.py），不用 gfd/cot.py 的解析；
價格自己讀 data/raw/daily_cascade.json 與 data/raw/infer_sectors.json、自己套壞價規則；相關、Spearman、區塊重排、AR(1)、BH 全部另寫。

檢查清單（2026-11-28 事前寫死；先 commit 清單與容許誤差，再跑）：
  A 設定與登記
    A1 tests.json 的 prereg（A_groups、A、B、sector_px、sector_unmatched）、post_reg 和程式常數逐條相同
    A2 登記紀律：登記 commit（2da1260、9df29af）早於實作（6efc40c）與第一次結果紀錄（06cbaad）；登記 commit 的判準區和現在逐項比對，
       每個差異要對到 POST_REG_CHANGES 的一條，對不到＝不符
    A3 多重比較的分母：自己數 A_GROUPS（16 組）→ 主要 32、可得性 16；檢定 B 的檢定清單（主要 1＋次要 14＝15）× 兩版（8／11 產業）＋各自的反向檢查 1＝32；
       對頁面 m_main、m_avail、n_tests、B.m、B.n_tests_all 與 sections 的「N 個檢定」
  B 檢定 A 的資料：每組的部位序列自己重建（Form PF 照抄 data/hfagg/site.json；CFTC 兩個口徑從原始 zip；13F 從 profiles.json 的拆解取跨機構中位數、至少 3 家）、
    價格（daily_cascade＋自己的壞價修正；修正筆數對 px_fixes）；期數 T、起訖日、AR(1) 的 φ／平均／殘差標準差／配對數
  C 檢定 A 每組：k＝−L…+L 每格的相關與配對數；H1（k＝−1）、H2（k＝+1）、H2_avail 的相關、n、起訖日、配對內容（季／年逐對比；週比雜湊）；k0
    正負號：用自己造的合成序列（部位變化＝上一期報酬）確認 k＝−1 是追價、k＝+1 是領先；頁面 H1 的相關＝頁面 leadlag 的 k＝−1 那一格
  D 可得性（最重要）：自己從日期算「公布後第一期」的起點（Form PF 季末＋180 天、13F 年底＋45 天、CFTC 部位日＋7 天後第一個收盤；政府停擺的週不算），
    配對內容要和頁面一致；「故意提前一期」（起點往前一期）重算的配對雜湊與相關要和頁面不同（證明窗口位置真的被用到）；
    檢定 B：每年的窗口起點＝隔年 3 月第一個交易日、晚於年底 13F 的申報期限（年底＋45 天）；提前一年重算平均 IC 要和頁面不同
  E 隨機模擬的量：區塊重排 p、AR(1) 隨機對照百分位、打亂標籤 p 與分位數
    (a) 用登記的種子（sha256 規則）與自己重寫的抽樣流程（random.Random）重現 → 逐位元比（exact／corr）；
    (b) 另一組種子獨立重做同樣次數 → mcp／mcpct／mcint（統計一致）
  F BH（q＝0.10）兩族（主要 32、可得性 16）、每格等級（四級規則）、卡片等級（原規則 v1 與更動 1 的 v2；v2 的隨機對照組數第 95 百分位：(a) 重現、(b) 統計一致）、
    BH 後成立數、原始 p ≤ 0.10 個數
  G 檢定 B：每家每年的拆解（年底對年底、相鄰）、等權／市值加權合計、窗口（m12、m3、pre12）、每個產業的相對報酬、每年 rank IC（平均名次 Spearman）、
    平均、t、年數、p（(a)(b)）、百分位、打亂分布的 5／50／95 分位、BH、等級、反向檢查、15 個檢定的組數門檻、11 產業版（更動 2）
  H 會議案例：主動加碼最多的那一家、比重、之後 12 個月相對報酬；「23% → 7%」等三個比重型態的搜尋
  I 規則產生的句子：檢定 A／B 的 seen、answer、effect、sections 的 summary——用自己的數字照同樣句型重組後逐字比
  J 對帳：CFTC 對沖基金口徑最新一週淨部位 vs data/cot/site.json now；data_until
  K 正負號：^TNX 的單位（殖利率百分比，bp＝×100）、美元指數「-%」單位；Form PF 匯市正負號沒有出處＝待人工核對
狀態與容許誤差照 audit_core。
"""
