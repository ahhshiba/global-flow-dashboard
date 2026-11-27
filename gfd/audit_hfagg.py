"""數字稽核 J（2026-11-27）：「熱錢部位」分頁的對沖基金業整體卡（data/hfagg/site.json）由獨立程式從 data/raw/hfagg/ 的原始回應重算比對。

獨立性：不呼叫 gfd/hfagg.py 的讀取與計算函式（load_ofr、load_fed、make_site、_seen…）；只 import 常數（代碼族清單、市場對照、原文句子、聯準會欄位分組），
  常數本身另外檢查（市場對照要和 OFR metadata 原文一致、hf_cohort.toml 的 style 要和 inst_scale.toml 一致）。
  OFR 每個代碼一檔 JSON、聯準會 CSV／Data Dictionary／說明頁，都由本檔自己讀。

檢查清單（事前寫死；容許誤差見 gfd/audit_core.py）：
  C1 季別：日期清單＝FPF-ALLQHF_NAV_SUM 原始檔的日期（完全相等）；季標籤；最新一季。
  C2 全體：淨資產、總資產、總名目、檔數（copy）；總名目占淨資產（pct，2 位）。
  C3 七類資產（股票、美國政府債、外國主權債、信用、利率衍生品、外匯、其他）每季：多、空、總名目（copy）、多／空／淨占淨資產（pct，2 位）、
     前 10 大占該類（copy）；多＋空＝總名目（money）。
  C4 五大市場每季：股市＝EQUITIES；債市＝USGOV＋SOVEREIGN＋CREDIT 三項相加（money），多／空／淨（pct）；匯市＝FX；利率衍生品另列；
     「其他」列的數字來自 OTHER 代碼；「商品」列沒有任何數字（long/short/net 全是空值）；股票現貨／衍生品、美國公債拆項（copy＋pct）；
     附買回、附賣回（copy＋pct）；最新一季、第一季卡片數字。
  C5 現金回推：每季 Σ（九種策略 CASHRATIO_GAVWMEAN ÷ 100 × GAV_SUM）（money）、淨資產加權版、占淨資產與占總資產（pct）；
     任一策略缺值的季要是空值，且列在 gaps。
  C6 聯準會資產負債表每季：八組（現金類四欄相加、附買回、公債、公司與外國債、其他債、放款、股票、其他資產）十億美元（money）÷ Total assets（pct）；
     衍生品多方 ÷ Total assets（pct）；淨資產 ÷ 總資產（pct）；Total assets／net／liabilities（copy）；最新一季表。
  C7 策略分群（九種）每季：檔數、GAV、NAV、GNE、借款、槓桿與現金比四個比率（copy）、占全體淨資產（pct）；最新一季與第一季（copy）；
     規模分群（前 10 大／11–50／51 以後）槓桿、現金比、債權人數、前 3 大債權人占比、總資產占比（copy）；N10_GNE_PERCENT（copy）。
  C8 規則產生的句子（市場、拆項、聯準會各組、策略、規模、strat_lead）：起點→最新、最高最低各在哪一季、2019Q4→2020Q1 與 2021Q4→2022Q4，
     照印出來的位數對重算值（半個顯示單位）；點名的最高（最低）那一季值在半個顯示單位內就算對。
  C9 原文定義：site.json defs／considered 的 name、notes、unit、last_update、start 要和快取的 OFR 原始回應逐字相同；
     網站引用的 OFR／聯準會原文句子（quotes）要真的在快取的說明頁裡（找不到＝待人工核對；網站寫 found 的旗標要和重找的結果一致）；
     聯準會欄位定義要和 Data Dictionary 原文相同；網站自己的中文說明（市場 note）裡提到的對應，要在 OFR metadata 原文找得到關鍵字（找不到＝待人工核對）。
  C10 分群表：hf_cohort.toml 每家的 cohort／alt 是九種策略之一或 none、key 與順序同 inst_scale.toml；網頁 cohort 列的 style、style_url、style_quality、
     style_quote 要和 inst_scale.toml 逐字相同；波克夏＝none。
  C11 對帳（網站 recon）：網站列的每一項對帳，由本檔從原始值重算 n、不相符筆數、最大差（money／exact）。
"""
