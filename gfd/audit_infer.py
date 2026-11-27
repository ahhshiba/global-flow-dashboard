"""數字稽核 P：「推論」分頁的推論 1、3、4（data/infer/site.json，gfd/infer.py 產生），由獨立程式從上游資料重算後逐項比對（2026-11-28）。

獨立性：不呼叫 gfd/infer.py 的任何函式；只 import 它的常數＝登記內容（PREREG、ACTIONS、PRICES、LEAD、NOW、GRADE_RULES、POST_REG_CHANGES、
SIGN_*、CORR_GRADE_TABLE、TREND_SHARE、NOW_MIN_INST、FEW_INST、CORR_SHOW、PRICE_GRADE、SEED、DRAWS）。這些常數本身由「登記紀律」一項另查
（和登記 commit 的版本逐項比對，每個差異都要對到 POST_REG_CHANGES 的一條）。CFTC 原始檔用本稽核自己的讀取器（gfd/audit_cot.py），
價格的壞價修正照 casestudy 的規則常數自己再寫一次。

檢查清單（2026-11-28 事前寫死；先 commit 清單與容許誤差，再跑）：
  A 設定與登記
    A1 site.prereg／post_reg／grade_rules／actions 和程式常數逐條相同（json 正規化後完全相等）
    A2 登記紀律：git log 裡登記判準的 commit（6fb5757、3baa588）早於第一次產出結果的 commit（實作 dc19069）；
       登記 commit 的判準區（檔案開頭到「以下是實作」那一行）和現在逐項比對，每個差異（PREREG 鍵、新增或改值的常數）
       要對到 POST_REG_CHANGES 的某一條；對不到＝不符。實作區裡登記後才出現的判準常數（CORR_GRADE_TABLE、SIGN_RAW_P、FEW_INST、CORR_SHOW）同樣要對得到
  B 分段：moves.segs＝data/cot/site.json crisis 裡 group 為 crisis／correction 的段（依開始日排）；groups 的段數（危機 3、修正 13）
  C 推論 1「動作 × 事件」每一格（32 個動作 × 16 段＋5 個價格背景列）
    C1 市場合成（cot_equity／bond／fx／commodity）：頁面 a、b＝cot site long.weekly.pos 在 pre_rep／trough_rep（照抄）；d＝b−a；
       另從 CFTC 原始 zip 重算未四捨五入的市場合成 → |d − d_raw| ≤ 0.01（ends）；方向用 d_raw 重判，不同而 |d_raw| 離門檻 ≤ 0.01＝已揭露的差異（COT_ROUND_NOTE）
    C2 逐標的（cot_es…cot_wti）：頁面 d＝cot crisis[].insts[x].d；a、b 從 CFTC 原始 zip 依段的口徑（basis tff／long）重算淨部位占未平倉（不乘方向），
       |頁面 − 重算| ≤ 半個顯示單位（0.05）；方向依門檻重判
    C3 13F：每家每格的變化量自己從 profiles.json／holdings_*.json 算（年底點、持股 ≥ 10 檔、跨年主動買賣逐年相加、PUT÷(PUT＋CALL)）；
       多數規則、↑／↓／持平家數、ya／yb／yc、段後方向與家數
    C4 單一序列（波克夏、Form PF、聯準會）與 N-PORT：自己寫時點規則（段前＝開始日以前最後一筆；低點附近＝離低點最近、季 ≤ 62／年 ≤ 183 天、在段前之後；
       段後＝低點 + 84 天以後第一筆、而且在低點那一筆之後），a、b、da、db、d、d_post、dc、方向
    C5 價格背景：data/raw/daily_cascade.json 自己讀、自己套壞價規則，部位日那一週週五以前最後一個收盤；殖利率 bp、日圓取倒數
    C6 每格文字（txt、txt_post）照 ROUND_HALF_UP 自己格式化後逐字比
  D 每一列的彙總：同一筆讀數只算一次（共用）、n、↑／↓／持平／不一致段數、一致與否、方向、k/n、top、等級（自己照 GRADE_RULES 寫一次；價格＝背景）
  E 推論 1 整卡：資金動作數 32、危機組可比的動作數（n ≥ 2，頁面寫 17）、一致的個數、純運氣預期 Σ2×0.5^n、整卡等級
  F 修正組逐動作符號檢定：每列 n／up／k／方向、精確雙尾 p（math.comb）、BH（q＝0.10）判定、等級（CORR_GRADE_TABLE）、檢定數 m（頁面寫 22）、原始 p ≤ 0.10 個數；
    隨機翻轉對照：(a) 用登記種子與自己重寫的抽樣迴圈重現（numpy default_rng(SIGN_SEED).binomial 依動作順序）→ 成立數百分位、中位數、最大、
    原始 p ≤ 0.10 個數的第 95 百分位（numpy 預設的線性內插，自己寫）逐位元比；(b) 另一個種子獨立重做 2000 次，百分位 mcpct、第 95 百分位 mcint；卡片等級照規則重判
  G 「跌 50%／70%」：dd ≥ 45 的段、每列的值、範圍、方向是否相同、文字；dd ≥ 65 的段數＝0 時的回答
  H 推論 3：每個量每個高點：13F 每家高點前一年／後一年（自己算）、多數、先減幾家、後才減幾家、中位數讀數；序列讀數（高點以前最後一筆 vs 往前 N 期）；
    可得性：讀數日期都 ≤ 高點日；13F 高點前那個年底的申報期限（年底 + 45 天）≤ 高點日；「提前一期」重算（窗口往前一期）讀數要不同；
    隨機對照：可抽的讀數池自己建（離任何高點 26 週／2 季／1 年以外）、池大小；(a) numpy default_rng([SEED, 序號]).integers 重現百分位逐位元比；
    (b) 池的精確累積分布（不抽樣）的百分位 vs 頁面的 500 次抽樣，mcpct；平均百分位、分不分得開、等級、先離開、修正組計數（共用只算一次）；整卡
  I 推論 4：13F 合計自己加總（家數 ≥ 5 的年份）、每個指標的最新值與日期、自己歷史的百分位、和四個高點前參考日的比較（參考日以前最後一筆、距離上限）、
    走向（年底對年底上升年數、75% 規則、歷史最高／最低）、筆數與家數範圍
  J 規則產生的句子：推論 1 的事實句與推論句、跌 50% 的事實句、推論 3／4 的事實句、三個總表答案、每段圖的「看到什麼」——用自己的數字照同樣句型重組後逐字比
  K 正負號：日圓期貨（CFTC 代碼 097741）的原始市場名稱是 JAPANESE YEN（淨多＝做多日圓）；美元指數（098662）在外匯市場合成裡方向是 −1（做多外幣為正）；
    N-PORT 與 Form PF 的匯市淨曝險正負號沒有出處＝待人工核對
狀態：照 audit_core（通過／不符／待人工核對／無法驗證／已揭露的差異）；容許誤差寫在 audit_core 檔頭，不因結果調整。
"""
