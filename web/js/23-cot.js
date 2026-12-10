"use strict";
/* 分頁：熱錢部位（2026-11-21，gfd/cot.py）
   CFTC 持倉報告 2006 起的週資料：(a) 四大市場合成線（綜整一張圖／分開四張小圖；縱軸＝金額〔預設〕／z 分數／占未平倉 %；危機段直帶、聯準會色帶、事件圓點要開才畫）；(b) 標的熱度表（資料有金額時多一欄「金額（億美元）」）；(c) 危機段撤退表；
   (d) 事前登記的檢定結果；(e) 常駐限制。資料＝GFD.cot（延後載入鍵 cot；公開版 docs/data/cot.json）。純 SVG，沒有圖表函式庫。 */

/* 商品由 --s4（琥珀）改 --s7（紫）：2026-11-28 跑調色盤驗證，琥珀和股票的橘在亮色模式「一般視力下的分辨度」ΔE 13.7（門檻 15）不及格；改紫之後亮／暗都過（本檔所有圖、圖例共用這一個常數） */
const COT_COLOR = { fx: "var(--s1)", bond: "var(--s3)", equity: "var(--s2)", commodity: "var(--s7)" };
/* 2026-12-07：合成線那張卡（.cot-c1）裡的債券改用 --cot-bond——亮色主題是比 --s3 深的綠（--s3 對卡片底色只有 2.8:1），暗色主題＝--s3（app.css）。
   全站代幣不動；這個分頁其他圖（危機段、平時走向、標的熱度）仍用 COT_COLOR */
const COT_LINE_COLOR = { ...COT_COLOR, bond: "var(--cot-bond, var(--s3))" };
const COT_RANGES = [["all", "全期"], ["10", "10 年"], ["5", "5 年"]];
/* 2026-12-07（規格 HS1，高中生看得懂）：預設看法改成「四張小圖」（各自刻度、共用時間軸；疊成一張時債券把其他三條壓成一條直線）；
   預設只露「期間」與「看法」兩組鈕，縱軸三選、統計哪一群人、只看一個市場、重大事件、聯準會色帶收進預設關閉的「進階」。
   看法換了 store 鍵（cot:look；擁有者的瀏覽器存過舊的 cot:view＝綜整，舊鍵不再讀）。 */
/* 切換鈕：[鍵, 主要的字, 括號裡的補充, 手機上也顯示括號]——括號那段在手機上不顯示，只有「金額（億美元）」例外：手機上也要帶單位 */
/* 縱軸「金額（億美元）」排第一、是預設（擁有者：「縱軸寫錢橫軸寫時間」）。資料沒有金額鍵（舊資料、後端金額那段出錯）時不顯示這顆鈕，退回 z */
const COT_MODES = [["usd", "金額", "（億美元）", true], ["z", "和自己平常比", "（z 分數）"], ["pos", "占全部合約的比例", "（%）"]];
const COT_VIEWS = [["split", "四張小圖"], ["all", "疊成一張"]];
const COT_BASES = [["tff", "對沖基金", "（2006 起）"], ["long", "大型投機客", "（1995 起）"]];
/* 四個市場的順序：高中生最熟的股票放最上面（規格 HS1） */
const COT_ORDER = ["equity", "bond", "fx", "commodity"];
/* 標題列的方向短句（往上、往下各代表賭什麼）；完整的 S.markets[].dir（含美元指數、VIX 反過來算）在「這張圖怎麼讀」 */
const COT_UP = { fx: "↑賭美元跌（外幣漲）／↓賭美元漲（外幣跌）", bond: "↑賭債券漲（利率跌）／↓賭債券跌（利率漲）", equity: "↑賭股票漲／↓賭股票跌", commodity: "↑賭商品漲／↓賭商品跌" };
/* 一句結論裡的方向詞：[往上那一邊, 往下那一邊] */
const COT_BET = { fx: ["賭美元跌（外幣漲）", "賭美元漲（外幣跌）"], bond: ["賭債券漲", "賭債券跌"], equity: ["賭漲", "賭跌"], commodity: ["賭漲", "賭跌"] };
const COT_HEAD_BET = { fx: ["賭美元跌", "賭美元漲"], bond: ["賭漲", "賭跌"], equity: ["賭漲", "賭跌"], commodity: ["賭漲", "賭跌"] };   // 頁首那一句用的短說法
const COT_ZERO = { usd: "0＝賭漲賭跌一樣多", z: "0＝和平常一樣", pos: "0＝賭漲賭跌一樣多" };
/* 兩軸的名稱：縱軸轉 90 度放在刻度左邊（分開看的小圖用短的）；橫軸在年份刻度正下方置中 */
const COT_YNAME = { usd: "賭漲減賭跌（億美元）", z: "和自己平常比（z 分數）", pos: "占全部合約的比例（%）" };
const COT_YSHORT = { usd: "賭漲減賭跌（億美元）", z: "和平常比", pos: "占全部合約（%）" };
const COT_XNAME = "年份";
const COT_AXIS = { usd: "縱軸＝賭漲減賭跌的金額（億美元）：0＝一樣多，往上＝賭漲的多、往下＝賭跌的多",
  z: "縱軸＝和自己過去 3 年平均比（z 分數）：0＝和平常一樣，往上＝比平常偏賭漲、往下＝比平常偏賭跌（不代表實際在賭漲或賭跌）",
  pos: "縱軸＝賭漲減賭跌占全部合約的比例（%）：0＝一樣多，往上＝賭漲的多、往下＝賭跌的多；這個縱軸可以拿四個市場互相比" };
const COT_ARROW = { usd: ["賭漲的多", "賭跌的多"], z: ["比平常偏賭漲", "比平常偏賭跌"], pos: ["賭漲的多", "賭跌的多"] };
const COT_USD_BIG = "債券的金額比其他市場大很多，其他三條會貼近 0；選「四張小圖」看得比較清楚。";
/* 圖正下方常駐的一行灰字（原則 3：會改變結論的限制，不是橘色框、不會被 89-limfold.js 收起來）；金額怎麼算那一整段進「這張圖怎麼讀」 */
const COT_KEEP_CMP = "四個市場的金額不能互相比大小，只能各自和過去比。";
const COT_USD_NOTE = "金額＝淨口數 × 一口的合約規模 × 當時價格，是這些合約代表的總值（名目金額），不是保證金，也不是流進流出的錢。債券用面額。各市場金額只適合自己和自己的過去比。";
const COT_USD_BOND = "債券（美債期貨）", COT_USD_FF = "短期利率期貨另外算";
/* 債券小圖收起來的「短期利率期貨」（第 2 輪驗收）：摘要由 usd.bond_split.{口徑}.ff 最後一筆組出方向與金額；點開首句說明它和美債期貨分開算、
   兩者加起來＝weekly.usd.bond（大型投機客口徑用 long.weekly.usd.bond）最後一筆。正負號照程式既有約定：ff＝30 天聯邦基金期貨，後端 orient=1（不反過來）、
   債券市場的方向「做多美債期貨（賭殖利率下跌）為正」；利率期貨的價格＝100 − 利率，所以多單比空單多（正）＝賭短期利率跌 */
const COT_FF_BET = ["賭短期利率跌", "賭短期利率漲"];
function cotFfSum(v) {
  if (!fin(v)) return `${COT_USD_FF}（點開）`;
  if (Number(Math.abs(v).toFixed(1)) === 0) return "另外，短期利率期貨現在賭漲賭跌差不多一樣多（點開）";
  return `另外，短期利率期貨現在${v > 0 ? COT_FF_BET[0] : COT_FF_BET[1]}的多 ${cotAbsText(v, "usd")} 億美元（點開）`;
}
function cotFfLead(total, date) {
  const s = "這是賭未來幾個月短期利率的合約，和上面的美債期貨分開算";
  if (!fin(total)) return `${s}。`;
  const [up, dn] = COT_BET.bond;
  return Number(Math.abs(total).toFixed(1)) === 0 ? `${s}；加起來看，債券這一類 ${date} 賭漲賭跌差不多一樣多。`
    : `${s}；加起來看，債券這一類 ${date} 是${total > 0 ? up : dn}的多 ${cotAbsText(total, "usd")} 億美元。`;
}
const COT_HINT = "點圖上方的編號或灰色直帶，看那一次大跌的說明和當週四個市場的數字。";
const COT_ADV = "進階：換縱軸、換統計的人群、只看一個市場、顯示重大事件與升降息時期";
/* 原則 3（會改變結論的限制）常駐的句子：頁首兩句、合成線圖下一句（COT_KEEP_CMP）、標的熱度與檢定各一句（cotKeepTest） */
const COT_KEEP_US = "只看得到美國期貨這一塊，不是全部的錢。";
const COT_KEEP_BASIS = "債券的賭跌多半是套利交易（買債券、同時賣期貨）的另一半，不等於看壞債券。";   // 依據 normal.basis_trade、limits 第 4 句（基差交易：買現貨、賣期貨）
/* 檢定結論（test）：0 組成立＝「看不出來」；有成立的就照 verdict 原文 */
const cotKeepTest = (T) => (T && T.n_sig === 0 ? "賭得特別多（3 年來最極端）不代表接下來會漲或會跌，歷史上看不出來。" : T ? T.verdict : null);
/* 標的的白話名稱（規格 HS1）：原名放在括號、滑過提示與「看數字」的表 */
const COT_PLAIN = { es: "美股大盤（S&P 500）", nq: "美股科技股（那斯達克 100）", rty: "美股小型股（羅素 2000）", nk: "日股（日經 225）", vix: "恐慌指數（VIX）",
  ust2: "2 年期美國公債", ust5: "5 年期美國公債", ust10: "10 年期美國公債", tbond: "美國長期公債（15 年以上）", ultra: "美國超長期公債（25 年以上）", ff: "美國短期利率（30 天聯邦基金）",
  eur: "歐元", jpy: "日圓", gbp: "英鎊", chf: "瑞士法郎", aud: "澳幣", cad: "加幣", mxn: "墨西哥披索", dxy: "美元指數",
  wti: "美國原油（WTI）", ng: "天然氣", gold: "黃金", silver: "白銀", copper: "銅", corn: "玉米", soy: "黃豆", wheat: "小麥" };
const cotPlainName = (S, id) => COT_PLAIN[id] || ((S.insts.find((x) => x.id === id) || {}).name) || id;
/* 頁首的一句結論：先講四大市場最新一週的金額方向（weekly.usd 最後一筆、債券用 usd.bond_split.tff.ust），再講和自己過去 3 年比最偏賭漲／賭跌的標的 */
function cotHeadTake(S) {
  const U = cotHasUsd(S) ? S.usd : null, W = S.weekly, n = W.dates.length;
  const groups = new Map();   // 同一種說法的市場併成一句：「股票、債券賭跌的多」
  if (U) for (const id of COT_ORDER) {
    const m = S.markets.find((x) => x.id === id);
    if (!m) continue;
    const bond = id === "bond" && U.bond_split && U.bond_split.tff && U.bond_split.tff.ust;
    const v = (bond ? U.bond_split.tff.ust : W.usd[id] || [])[n - 1];
    if (!fin(v)) continue;
    const [up, dn] = COT_HEAD_BET[id], zero = Number(Math.abs(v).toFixed(1)) === 0;
    const say = zero ? "賭漲賭跌差不多" : `${v > 0 ? up : dn}的多`;   // 金額寫在第一張圖每張小圖的那一句；這裡只講方向，五秒讀得完
    groups.set(say, [...(groups.get(say) || []), m.name]);
  }
  const ranked = S.now.filter((x) => fin(x.pct) && fin(x.npct)).slice().sort((a, b) => b.pct - a.pct);
  let s = groups.size ? `最新一週${[...groups].map(([say, ns]) => ns.join("、") + say).join("，")}。` : "";
  if (ranked.length >= 2) {
    const a = ranked[0], b = ranked[ranked.length - 1];
    s += `和過去 3 年比：${cotPlainName(S, a.id)}${cotRankWord(a)}；${cotPlainName(S, b.id)}${cotRankWord(b)}。`;
  }
  return plainTakeaway(s || null, S.data_until);
}
/* 單一標的「賭漲／賭跌」的說法（驗收第 3 輪）：多數標的照合約價格的方向；30 天聯邦基金的白話名是「美國短期利率」，
   要照利率講——價格＝100 − 利率（後端 gfd/cot.py 的 ff orient=1、債券「做多為正」），所以多單比空單多（正）＝賭短期利率跌 */
const COT_INST_BET = { ff: ["賭短期利率跌", "賭短期利率漲"] };
const cotInstBet = (x) => COT_INST_BET[x && x.id] || ["賭漲", "賭跌"];
/* 「和自己過去 3 年比」的白話（原則 2：百分位高 ≠ 在賭漲，一律先講現在實際是賭漲還是賭跌的多＝now[].npct 的正負號，再講和 3 年比的位置；排第 90 以上但實際賭跌的多＝「仍是賭跌的多，只是 3 年來賭跌最少」） */
function cotRankWord(x) {
  if (!fin(x.pct) || !fin(x.npct)) return null;
  const hi = x.pct >= 50, ext = x.pct >= 90 || x.pct <= 10, z = Number(Math.abs(x.npct).toFixed(1)) === 0;
  if (z) return `賭漲賭跌差不多一樣多（和自己 3 年比的分數 ${fmtNum(x.pct, 0)}）`;
  const longNow = x.npct > 0, same = hi === longNow, side = cotInstBet(x)[longNow ? 0 : 1];
  if (ext) return same ? `${side}的多，而且是 3 年來${side}最多` : `仍是${side}的多，只是 3 年來${side}最少`;
  return same ? `${side}的多，比 3 年來多數時候多` : `${side}的多，比 3 年來多數時候少`;
}
/* 標的熱度的一句結論：排第 90 以上、第 10 以下的標的（now[].pct），每個後面標現在實際賭漲還是賭跌的多（now[].npct 的正負號；原則 2） */
function cotExtTag(x) {
  if (!fin(x.npct) || Number(Math.abs(x.npct).toFixed(1)) === 0) return "賭漲賭跌差不多";
  const longNow = x.npct > 0, side = cotInstBet(x)[longNow ? 0 : 1];
  return (x.pct >= 50) === longNow ? `${side}的多` : `仍是${side}的多`;
}
function cotHeatTake(S) {
  const xs = S.now.filter((x) => fin(x.pct));
  if (!xs.length) return null;
  const hi = xs.filter((x) => x.pct >= 90).sort((a, b) => b.pct - a.pct), lo = xs.filter((x) => x.pct <= 10).sort((a, b) => a.pct - b.pct);
  // 驗收第 1 輪：用「分數」不用「排第」；同一種說法的標的併在一起，括號裡把「仍是賭跌的多，只是賭跌 3 年來最少」講完整（原則 2）
  const list = (arr) => {
    const grp = new Map();
    for (const x of arr) { const k = cotExtLong(x); grp.set(k, [...(grp.get(k) || []), cotPlainName(S, x.id)]); }
    return [...grp].map(([k, ns]) => `${ns.join("、")}（${ns.length < 2 ? k : k.startsWith("仍是") ? "都" + k : k.startsWith("賭漲賭跌") ? "都" + k : "都是" + k}）`).join("；");
  };
  const mid = xs.length - hi.length - lo.length;
  const s = `和自己 3 年比，分數最高（90 以上）：${hi.length ? list(hi) : "沒有"}。分數最低（10 以下）：${lo.length ? list(lo) : "沒有"}。其餘 ${mid} 個在中間。`;
  return plainTakeaway(s, S.data_until);
}
/* 標的熱度那一句用的完整說法：現在實際的方向（now[].npct 的正負號）＋和自己 3 年比在哪一端（pct ≥ 90／≤ 10） */
function cotExtLong(x) {
  if (!fin(x.npct) || Number(Math.abs(x.npct).toFixed(1)) === 0) return "賭漲賭跌差不多";
  const side = cotInstBet(x)[x.npct > 0 ? 0 : 1];
  return (x.pct >= 50) === (x.npct > 0) ? `${side}的多，而且${side} 3 年來最多` : `仍是${side}的多，只是${side} 3 年來最少`;
}
/* 檢定的一句結論＋等級：0 組通過＝「看不出來」；只用 test 的 m、n_sig */
function cotTestTake(S) {
  const T = S.test;
  if (!T || !fin(T.m) || !fin(T.n_sig)) return null;
  const s = T.n_sig === 0 ? `看不出價格會照他們賭的方向走、還是反過來：我們比了 ${T.m} 種情況，通過嚴格標準的是 0 種。`
    : `我們比了 ${T.m} 種情況，通過嚴格標準的有 ${T.n_sig} 種（細節在進階）。`;
  const el = plainTakeaway(s, S.data_until);
  // 評等（一個小標籤）接在句子後面
  const t = el && el.querySelector(".plain-take-t");
  if (t) t.append(" ", h("span", { class: `pill ${T.n_sig === 0 ? "pill-meh" : "pill-neutral"} cot-grade` }, T.n_sig === 0 ? "結論：看不出來" : "結論：有通過的"));
  return el;
}
const cotDay = (iso) => Date.parse(iso.length === 7 ? iso + "-01T00:00:00Z" : iso + "T00:00:00Z") / 86400000;
const cotMonthEnd = (m) => { const [y, mo] = m.split("-").map(Number); return Date.UTC(y, mo, 0) / 86400000; };
const cotSide = { hi: "高檔 ≥90", lo: "低檔 ≤10" };
/* 資料裡有沒有金額（規格 Z 的 usd、weekly.usd；有大型投機客口徑時它也要有） */
const cotHasUsd = (S) => !!(S && S.usd && S.weekly && S.weekly.usd && (!S.long || (S.long.weekly && S.long.weekly.usd)));

/* 金額（億美元）：千分位、小數 1 位；顯示出來是 0 的不帶正負號。只是格式化，數字是後端給的 */
function cotUsdNum(v) {
  const t = Number(Math.abs(v).toFixed(1));
  return (t === 0 ? "" : v > 0 ? "+" : "−") + t.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}
const cotUsdAmt = (v) => (fin(v) ? `${cotUsdNum(v)} 億美元` : "—");
/* 絕對值滿 1 萬億：後面加括號換算成兆（1 兆＝1 萬億） */
const cotUsdBig = (v) => (fin(v) && Math.abs(v) >= 10000 ? `（約 ${(Math.abs(v) / 10000).toFixed(2)} 兆美元）` : "");
/* 金額軸的刻度：千分位、不帶單位（單位在縱軸名稱）、不用 k／M 縮寫 */
const cotUsdTick = (v) => (v < 0 ? "−" : "") + Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 1 });

/* 一週的值：金額「−1,057.5 億美元」、z 兩位小數、占比一位小數加 %；沒有值寫「—」 */
const cotValText = (v, mode) => (mode === "usd" ? cotUsdAmt(v) : fin(v) ? fmtSigned(v, mode === "z" ? 2 : 1, mode === "z" ? "" : "%") : "—");
/* 值後面的白話：只看正負號（顯示出來是 0 的寫「一樣多」），不分級。early＝z 分數還沒開始的那幾年；m＝市場（外匯、債券的方向詞不一樣） */
function cotWord(v, mode, early, m) {
  if (!fin(v)) return mode === "usd" ? "這一週算不出金額" : mode === "z" && early ? "還沒滿 3 年歷史" : "";
  const zero = Number(Math.abs(v).toFixed(mode === "z" ? 2 : 1)) === 0, [up, dn] = COT_BET[m] || ["賭漲", "賭跌"];
  if (mode === "z") return zero ? "和平常一樣" : v > 0 ? `比平常偏${up}` : `比平常偏${dn}`;
  return zero ? "賭漲賭跌一樣多" : v > 0 ? `${up}的多` : `${dn}的多`;
}
/* 顯示用的數字（不帶正負號的絕對值）：金額千分位 1 位、占比 1 位、z 2 位 */
const cotAbsText = (v, mode) => (mode === "usd" ? cotUsdNum(Math.abs(v)).replace(/^\+/, "") : Number(Math.abs(v).toFixed(mode === "z" ? 2 : 1)).toFixed(mode === "z" ? 2 : 1));
/* 小圖標題列的一句結論（規格 HS1）：只用這條線最後一週、往前第 13 週（約 3 個月前）兩個既有的值，和它們的正負號。
   act＝同一週「實際方向」那條序列（z 模式用：z 偏多不代表在賭漲，要同時講實際是賭漲還是賭跌的多）。最後一週沒有值就不寫（回傳 null） */
function cotSay(l, mode, n, act) {
  const v = l.values[n - 1], p = n >= 14 ? l.values[n - 14] : null;
  if (!fin(v)) return null;
  const [up, dn] = COT_BET[l.id] || ["賭漲", "賭跌"], d = mode === "z" ? 2 : 1;
  const r = (x) => Number(x.toFixed(d)), zero = r(Math.abs(v)) === 0;
  const fmt = (x) => (mode === "usd" ? cotUsdNum(x) : fmtSigned(x, d, mode === "pos" ? "%" : ""));
  if (mode === "z") {
    const a = act && fin(act[n - 1]) ? act[n - 1] : null;
    // 「仍是」只在 z 的方向和實際方向相反時才寫（驗收第 3 輪）；同方向（或 z 差不多是 0）只寫「實際上是」
    const contra = a != null && !zero && (v > 0) !== (a > 0);
    const real = a == null ? "" : r(Math.abs(a)) === 0 ? "；實際上賭漲賭跌差不多一樣多" : `；實際上${contra ? "仍是" : "是"}${a > 0 ? up : dn}的多`;
    return zero ? `現在和自己過去 3 年平均差不多（${fmt(v)}）${real}` : `現在比自己過去 3 年平均偏${v > 0 ? up : dn}（${fmt(v)}）${real}`;
  }
  const unit = mode === "usd" ? " 億美元" : "";
  let s = zero ? "現在賭漲賭跌差不多一樣多" : mode === "usd" ? `現在${v > 0 ? up : dn}的多 ${cotAbsText(v, mode)}${unit}`
    : `現在${v > 0 ? up : dn}的多，每 100 份合約裡多 ${cotAbsText(v, mode)} 份`;
  if (fin(p)) {
    const sv = zero ? 0 : Math.sign(v), sp = r(Math.abs(p)) === 0 ? 0 : Math.sign(p);
    let cmp;
    if (sv === sp) cmp = !sv ? "，和 3 個月前一樣" : r(Math.abs(v)) > r(Math.abs(p)) ? "，比 3 個月前多" : r(Math.abs(v)) < r(Math.abs(p)) ? "，比 3 個月前少" : "，和 3 個月前一樣";
    else if (!sp) cmp = "；3 個月前賭漲賭跌差不多一樣多";
    else cmp = `；3 個月前是${sp > 0 ? up : dn}的多`;
    s += `${cmp}（${fmt(p)} → ${fmt(v)}）`;
  }
  return s;
}
/* 「這張最大約 ±N」：期間內這條線離 0 最遠的值，取兩位有效數字（只是把既有的值讀成整數，讓「四張刻度不同」看得見） */
function cotScaleText(vals, i0) {
  let m = 0;
  for (let i = i0; i < vals.length; i++) if (fin(vals[i])) m = Math.max(m, Math.abs(vals[i]));
  if (!m) return null;
  const k = Math.pow(10, Math.floor(Math.log10(m)) - 1), r = Math.round(m / k) * k;
  return `這張最大約 ±${cotUsdTick(Number(r.toPrecision(2)))} 億美元`;
}
/* 圖上小字大約多寬（px）：全形字算一個字寬、英數標點算 0.6 個。只用來決定左邊界與「放不放得下」 */
const cotTextW = (s, size) => Array.from(String(s)).reduce((a, c) => a + (c.charCodeAt(0) > 0x2e7f ? size : size * 0.6), 0);
/* 刻度數字實際多寬：用畫布量（等寬字體沒載到時，退回的字體可能比 0.6 個字寬還寬）；量不到就用上面的估計。取兩者較大的 */
let cotCtx = null, cotClipN = 0;      // cotClipN：每張圖塗色用的裁切框編號（同一頁不可撞 id）
function cotMonoW(s, size) {
  const est = cotTextW(s, size);
  try {
    cotCtx = cotCtx || document.createElement("canvas").getContext("2d");
    cotCtx.font = `${size}px ${getComputedStyle(document.documentElement).getPropertyValue("--f-mono").trim() || "monospace"}`;
    return Math.max(est, cotCtx.measureText(s).width);
  } catch (e) { return est; }
}

/* 圖上內文字體的字實際多寬、基線上下各多高（畫布量；量不到用估計）：找「不壓線的位置」時算字框用 */
function cotTextM(s, size, weight) {
  const m = { w: cotTextW(s, size), a: size * 1.2, d: size * 0.3 };
  try {
    cotCtx = cotCtx || document.createElement("canvas").getContext("2d");
    cotCtx.font = `${weight || 400} ${size}px ${getComputedStyle(document.documentElement).getPropertyValue("--f-body").trim() || "sans-serif"}`;
    const t = cotCtx.measureText(s);
    if (t.width > 0) m.w = t.width;
    if (t.fontBoundingBoxAscent > 0) { m.a = t.fontBoundingBoxAscent; m.d = t.fontBoundingBoxDescent || 0; }
  } catch (e) { /* 用估計 */ }
  return m;
}
/* 目前量到的字寬（圖上會出現的幾種字各量一次，串成一個字串）：字型載入前後不一樣，用來判斷要不要重畫 */
function cotFontSig() {
  const body = [...Object.values(COT_ZERO), ...Object.values(COT_ARROW).flat(), ...Object.values(COT_YNAME), "↑↓0123456789-（）年起"].map((t) => cotTextM(t, 11, 500).w.toFixed(1));
  let mono = "";      // 刻度數字（等寬字體）直接量畫布，不取估計值：左邊界是照它算的
  try {
    cotCtx.font = `10.5px ${getComputedStyle(document.documentElement).getPropertyValue("--f-mono").trim() || "monospace"}`;
    mono = cotCtx.measureText("−0123456789,.%").width.toFixed(1);
  } catch (e) { /* 量不到就只比內文字體 */ }
  return `${body.join(",")}|${mono}`;
}

/* 線段 (x1,y1)→(x2,y2) 有沒有經過方框 [bx0,bx1]×[by0,by1]（Liang–Barsky）：圖上的字要不要避開線用 */
function cotSegInBox(x1, y1, x2, y2, bx0, by0, bx1, by1) {
  let t0 = 0, t1 = 1;
  const dx = x2 - x1, dy = y2 - y1;
  for (const [pp, q] of [[-dx, x1 - bx0], [dx, bx1 - x1], [-dy, y1 - by0], [dy, by1 - y1]]) {
    if (pp === 0) { if (q < 0) return false; continue; }
    const r = q / pp;
    if (pp < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; }
  }
  return true;
}

/* Y 軸：範圍＝資料的最小最大（已含 0）上下各留 6%，不撐到整數刻度（小圖才不會空一大截）；刻度是範圍內的整數倍，最多 max 個，0 一定在裡面 */
function cotTicks(lo, hi, max) {
  const pad = ((hi - lo) || 1) * 0.06, min = lo - pad, top = hi + pad;
  let ticks = [0];
  for (let c = max; c >= 1; c--) {
    ticks = linTicks(lo, hi, c).ticks.filter((v) => v >= min && v <= top);
    if (ticks.length <= max) break;
  }
  return { min, max: top, ticks };
}

/* 四大市場熱錢合成線（2026-12-06 規格 Y，做法同時間軸的 lngStack：一張小圖一條線、灰色直帶、十字線同步、數字在圖上方的標題列）
   st：{ mode（usd／z／pos）, yrs, basis, view（all＝綜整一張圖／split＝四張小圖）, solo（綜整時只看哪個市場；all＝四條都畫）,
         events（畫不畫事件庫的圓點）, sel（選了哪一段或哪個事件）, set(key, value)（記進 store 並重畫） }
   Y 範圍＝畫出來的線在目前期間內的最小最大（含 0）。z／占比：四張小圖共用同一個範圍（可以互相比高低）；金額：分開看時每張小圖用自己的範圍
   （債券的金額比其他市場大很多，共用就只剩一條線看得到）。兩種看法共用同一排直帶編號、同一條聯準會色帶與同一個說明區 info。
   金額模式（規格 W）：債券那條線畫「美債期貨（不含聯邦基金）」＝S.usd.bond_split.{口徑}.ust，聯邦基金那一週的金額另外寫在讀數旁
   （債券合計的正負號常由聯邦基金決定，標成「債券」會讓人誤以為對沖基金在做多美債）。
   測試用的座標：每張 svg 的 data-ml／data-pw（X）、data-oy／data-ph／data-y0／data-y1（Y）、data-d0／data-d1（期間頭尾的日數）。 */
const COT_YA = 21;        // 四張小圖裡不是最下面那幾張：圖下方留給年份的高度
function cotChart(host, S, st, info) {
  const bk = st.basis === "long" && S.long ? "long" : "tff";
  const W8 = bk === "long" ? S.long.weekly : S.weekly, dates = W8.dates, n = dates.length;
  const xs = dates.map(cotDay), last = xs[n - 1];
  let i0 = 0;
  if (st.yrs !== "all") { const from = last - Number(st.yrs) * 365.25; i0 = Math.max(0, xs.findIndex((x) => x >= from)); }
  const U = S.usd || null;
  const mode = st.mode === "usd" && U && W8.usd ? "usd" : st.mode === "pos" ? "pos" : "z";      // 沒有金額資料時退回 z
  const src = mode === "usd" ? W8.usd : mode === "z" ? W8.comp : W8.pos;
  const bsplit = mode === "usd" && U.bond_split && U.bond_split[bk] && U.bond_split[bk].ust && U.bond_split[bk].ff ? U.bond_split[bk] : null;
  // 「實際方向」的序列（z 模式的一句結論用）：有金額就用金額（債券＝美債期貨），沒有就用占比
  const bUst = U && U.bond_split && U.bond_split[bk] && U.bond_split[bk].ust;
  const actOf = (id) => (U && W8.usd ? (id === "bond" && bUst ? bUst : W8.usd[id]) : W8.pos[id]) || null;
  const mkts = [...COT_ORDER.map((id) => S.markets.find((m) => m.id === id)).filter(Boolean), ...S.markets.filter((m) => !COT_ORDER.includes(m.id))];
  const all = mkts.map((m) => {
    const ust = m.id === "bond" && bsplit;
    const values = (ust ? bsplit.ust : src[m.id]) || [];
    const l = { id: m.id, name: ust ? COT_USD_BOND : m.name, short: m.name, up: COT_UP[m.id] || m.dir, values, extra: ust ? bsplit.ff : null, color: COT_LINE_COLOR[m.id], first: values.findIndex(fin) };
    l.say = cotSay(l, mode, n, actOf(m.id));
    return l;
  });
  const split = st.view === "split";
  const solo = !split && all.some((l) => l.id === st.solo) ? st.solo : null;
  const live = solo ? all.filter((l) => l.id === solo) : all;      // 畫出來的線（分開＝四條各一張圖）
  const scale = (lines, max) => {
    let lo = Infinity, hi = -Infinity;
    for (const l of lines) for (let i = i0; i < n; i++) { const v = l.values[i]; if (fin(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    if (!isFinite(lo)) { lo = -1; hi = 1; }
    return cotTicks(Math.min(lo, 0), Math.max(hi, 0), max);
  };
  const own = split && mode === "usd";        // 金額＋分開：每張小圖自己的 Y 範圍
  const tAll = own ? null : scale(live, split ? 5 : 8);
  const panels = (split ? all.map((l) => ({ id: l.id, lines: [l] })) : [{ id: solo || "all", lines: live }]).map((p) => ({ ...p, t: own ? scale(p.lines, 5) : tAll }));
  const tick = (v) => (mode === "usd" ? cotUsdTick(v) : fmtAxis(v) + (mode === "z" ? "" : "%"));
  const W = Math.max(280, host.clientWidth || 640), narrow = W < 560;
  // 聯準會色帶預設不畫（進階打開）；沒畫的時候年份直接接在圖下面
  const fedOn = !!st.fed, FY = fedOn ? 11 : -7;
  const PH = split ? (narrow ? 120 : 130) : (narrow ? 220 : 300), PT = 6, AX = fedOn ? 58 : 40;
  // 左邊界：縱軸名稱（轉 90 度，約 18px）＋最寬的刻度數字；每張小圖都一樣（週才會上下對齊）
  const YN = 18, tw = Math.max(...panels.flatMap((p) => p.t.ticks.map((v) => cotMonoW(tick(v), 10.5))));
  const ml = Math.max(narrow ? 42 : 50, Math.ceil(YN + tw + 10)), mr = narrow ? 8 : 12, pw = W - ml - mr;
  const d0 = xs[i0], X = (d) => ml + ((d - d0) / ((last - d0) || 1)) * pw;

  // 危機／修正段：段前 4 週 → 段內低點，照時間順序編號 1…N（只算碰到目前期間的段；很短的段至少 2.5px）
  const BMIN = 2.5, RR = S.crisis_rules || null;
  const bands = (S.crisis || []).map((c) => ({ c, a: cotDay(c.pre_rep), b: cotDay(c.trough_rep) })).filter((b) => b.b > d0 && b.a < last)
    .sort((p, q) => p.a - q.a).map((b, k) => {
      let x0 = Math.max(X(b.a), ml), x1 = Math.min(X(b.b), ml + pw);
      if (x1 - x0 < BMIN) { x1 = Math.min(x0 + BMIN, ml + pw); x0 = Math.min(x0, x1 - BMIN); }
      const c = b.c;
      return { k: k + 1, x0, x1, xc: (x0 + x1) / 2, m: { kind: "seg", id: c.id, date: c.pre_rep, name: c.name, crisis: c,
        note: `${c.group === "crisis" ? `股市大跌（跌 ${RR ? RR.crisis_dd : 30}% 以上）` : c.group === "correction" ? `股市中型下跌（跌 ${RR ? `${RR.corr_dd}～${RR.crisis_dd}` : "10～30"}%）` : "股市大跌的時期"}・大跌前一個月 ${c.pre_rep} → 最低那週 ${c.trough_rep}` } };
    });
  const evs = (S.events || []).map((e) => ({ x: cotDay(e.date), m: { kind: "ev", id: `${e.date}|${e.name}`, date: e.date, name: e.name, note: e.cat } }))
    .filter((e) => e.x >= d0 && e.x <= last);
  // 編號放在直帶正上方；靠太近的錯開成最多三排（第 0 排最靠近圖）
  const LR = narrow ? 7.5 : 8, LD = LR * 2 + 2, EVH = st.events ? 15 : 0;
  const lanes = [];
  for (const b of bands) {
    let ln = lanes.findIndex((x) => b.xc - x >= LD);
    if (ln < 0 && lanes.length < 3) ln = lanes.length;
    if (ln < 0) ln = lanes.indexOf(Math.min(...lanes));
    lanes[ln] = b.xc; b.lane = ln;
  }
  const laneH = EVH + (bands.length ? lanes.length * LD + 6 : 0);
  const pickAt = (px) => {        // 點在哪一條直帶上（左右各放寬 4px，很窄的帶子也點得到）
    let best = null, bd = Infinity;
    for (const b of bands) if (px >= b.x0 - 4 && px <= b.x1 + 4) { const d = Math.abs(px - b.xc); if (d < bd) { bd = d; best = b; } }
    return best;
  };
  // 離這一天最近的那一週（說明區用；段前 4 週早於目前期間時照樣顯示那一週）／十字線用的不早於期間起點
  function idxNear(day) { let a = 0, b = n - 1; while (b - a > 1) { const m = (a + b) >> 1; if (xs[m] < day) a = m; else b = m; } return Math.abs(xs[a] - day) <= Math.abs(xs[b] - day) ? a : b; }
  const idxOf = (day) => Math.max(i0, idxNear(day));

  // 說明區：點編號、直帶或事件圓點（段名、日期、說明、那一週四個市場的數字；金額模式顯示金額，債券同樣用美債期貨並附聯邦基金）
  const unit = mode === "z" ? "" : " 個百分點";
  const valHTML = (i) => all.map((l) => (mode === "usd"
    ? tipRow(l.color, l.name, cotUsdAmt(l.values[i])) + (l.extra ? tipRow("transparent", COT_USD_FF, cotUsdAmt(l.extra[i])) : "")
    : tipRow(l.color, l.name, fin(l.values[i]) ? fmtSigned(l.values[i], mode === "z" ? 2 : 1) + unit : "—"))).join("");
  function showInfo(m) {
    const i = idxNear(cotDay(m.date));
    const kids = [h("div", { class: "tw-info-h" }, m.date, h("span", { class: "sub" }, m.kind === "seg" ? "股市大跌的時期" : "重大事件")),
      h("div", { class: "tw-info-m" }, h("b", {}, m.name), m.note ? h("span", { class: "tag" }, m.note) : null)];
    if (m.crisis && m.crisis.title_dates) kids.push(h("p", { class: "sub" }, m.crisis.title_dates));
    if (m.crisis && m.crisis.text) kids.push(h("p", {}, m.crisis.text));
    kids.push(h("div", { class: "tw-info-v", html: `<div class="sub">${esc(dates[i])} 那週</div>` + valHTML(i) }));
    info.replaceChildren(...kids);
  }

  // 線開始之前的空白：金額「從哪個月起（更早沒有價格資料）」、z 分數「要滿 3 年才有」。日期：金額取 S.usd.first，z 取第一個有值的週
  const gapOf = (l) => {
    if (l.first <= i0) return null;                 // 期間一開始就有值（或整段沒有值：另外寫「這段期間沒有資料」）
    if (mode === "usd") { const d = (U.first && U.first[bk] && U.first[bk][l.id]) || dates[l.first]; return [`金額從 ${d.slice(0, 7)} 起`, "（更早沒有價格資料）"]; }
    if (mode === "z") return ["z 分數要滿 3 年才有", `（${dates[l.first].slice(0, 7)} 起）`];
    return null;
  };
  for (const l of all) { l.gap = gapOf(l); l.gapText = l.gap ? l.gap.join("") : ""; }
  // 綜整＋四條都畫：每條線各寫一行太擠。四條的說明一樣就在圖上方寫一次，不一樣就寫在各自的讀數格裡
  const gapAll = !split && !solo && live.every((l) => l.gap && l.gapText === live[0].gapText) ? live[0].gapText : "";

  // 讀數：每個市場一格（四張小圖：各圖的標題列；疊成一張：圖上方一排）
  //   第一行＝色塊＋市場名＋一句結論（最新一週和 3 個月前，cotSay）；第二行（小字）＝往上／往下各代表賭什麼、十字線那一週的值與白話、
  //   這張圖的刻度（四張小圖＋金額：每張刻度不同，寫出來）。金額模式的債券：聯邦基金另計收在標題列的點開處
  const cells = [];
  const mkCell = (l, own1) => {
    const d = own1 ? h("span", { class: "cot-cell-d" }) : null, v = h("b", { class: "cot-cell-v" }), w = h("span", { class: "cot-cell-w" });
    const big = mode === "usd" ? h("span", { class: "cot-cell-big" }) : null, x = l.extra ? h("span", { class: "cot-cell-x" }) : null;
    const c = { l, d, v, w, big, x, gap: h("span", { class: "cot-cell-gap" }) };
    cells.push(c);
    const sc = own1 && own ? cotScaleText(l.values, i0) : null;
    c.el = h("div", { class: "cot-cell", "data-m": l.id },
      h("span", { class: "cot-cell-k" }, h("i", { class: "cot-sw", style: `background:${l.color}`, "aria-hidden": "true" }), h("b", { class: "cot-cell-nm" }, l.name)),
      l.say ? h("span", { class: "cot-cell-say" }, l.say) : null,
      h("span", { class: "cot-cell-row" }, h("span", { class: "cot-cell-up" }, l.up), h("span", { class: "cot-cell-n" }, d, v, big, w),
        sc ? h("span", { class: "cot-cell-scale" }, sc) : null),
      x ? h("details", { class: "cot-ff" }, h("summary", {}, cotFfSum(l.extra[n - 1])),
        h("span", { class: "cot-ff-lead" }, cotFfLead((W8.usd.bond || [])[n - 1], dates[n - 1])), x) : null);
    return c.el;
  };

  const basisName = bk === "long" ? "大型投機客口徑" : "對沖基金口徑", modeName = mode === "usd" ? "金額（億美元）" : mode === "z" ? "z 分數" : "淨部位占未平倉比";
  const stack = h("div", { class: "cot-stack", tabindex: "0", role: "group",
    "aria-label": `四大市場熱錢合成（${basisName}，${modeName}）：${dates[i0]}～${dates[n - 1]}。左右方向鍵逐週查看，圖上方的數字會換成那一週。` });
  const views = [];
  // X 軸：年份刻度（放得下就每年，放不下每 2／5／10 年）
  const pxY = pw / (((last - d0) / 365.25) || 1), step = [1, 2, 5, 10].find((s) => s * pxY >= (narrow ? 40 : 52)) || 10;
  const xt = [];
  for (let y = Number(dates[i0].slice(0, 4)); y <= Number(dates[n - 1].slice(0, 4)); y++) {
    const d = cotDay(`${y}-01-01`);
    if (d >= d0 && d <= last && y % step === 0) xt.push({ x: X(d), y });
  }
  let zeroOut = false;      // 有哪張圖的「0＝…」在 0 線旁找不到不壓線的位置（例：綜整圖四條線都貼著 0）：改寫在圖下方的圖例，不壓在線上
  panels.forEach((p, k) => {
    const first = k === 0, end = k === panels.length - 1, top = first ? laneH : 0, oy = top + PT, t = p.t;
    const H = oy + PH + (end ? AX : COT_YA);    // 2026-12-10「都要加時間在橫軸」：四張小圖每張都標年份（聯準會色帶、橫軸名稱仍只在最下面那張）
    const Y = (v) => oy + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: first ? "group" : "img", class: `cot-chart cot-mp${p.lines.length > 1 ? " cot-many" : split ? "" : " cot-one"}`,
      "data-m": p.id, "data-ml": ml, "data-pw": pw, "data-oy": oy, "data-ph": PH, "data-y0": t.min, "data-y1": t.max, "data-d0": d0, "data-d1": last,
      "aria-label": `${split ? p.lines[0].name : p.lines.length > 1 ? "四大市場" : p.lines[0].name}熱錢合成（${basisName}，${modeName}）：${dates[i0]}～${dates[n - 1]}。縱軸＝${COT_YNAME[mode]}，橫軸＝${COT_XNAME}` });
    for (const x of xt) svg.append(sv("line", { x1: x.x, x2: x.x, y1: oy, y2: oy + PH, class: "cot-vgrid" }));
    for (const v of t.ticks) {
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "cot-zero" : "cot-grid", "data-v": v }));
      svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.6, "text-anchor": "end", class: "cot-tk", "data-v": v }, tick(v)));
    }
    // 縱軸名稱：轉 90 度、對著這張圖的中間，放在刻度數字左邊
    svg.append(sv("text", { transform: `translate(14,${(oy + PH / 2).toFixed(1)}) rotate(-90)`, "text-anchor": "middle", class: "cot-yname" }, split ? COT_YSHORT[mode] : COT_YNAME[mode]));
    for (const b of bands) svg.append(sv("rect", { x: b.x0, y: oy, width: b.x1 - b.x0, height: PH, class: "cot-band", "data-id": b.m.id }));
    // 一張圖一條線時（四張小圖、或只看一個市場）：線和 0 線之間塗滿淡色——0 線上面塗「賭漲」色、下面塗「賭跌」色（規格 HS1）。
    // 做法：每一段連續的線圍到 0 線成一塊，畫兩次，各用一個只露出 0 線上方／下方的裁切框。線本身仍是市場色、畫在上面
    if (p.lines.length === 1) {
      const l = p.lines[0], zy0 = Y(0);
      let d = "", run = [];
      const close = () => { if (run.length) d += `M${run[0][0].toFixed(2)},${zy0.toFixed(2)}` + run.map(([x, y]) => `L${x.toFixed(2)},${y.toFixed(2)}`).join("") + `L${run[run.length - 1][0].toFixed(2)},${zy0.toFixed(2)}Z`; run = []; };
      for (let i = i0; i < n; i++) { const v = l.values[i]; if (!fin(v)) { close(); continue; } run.push([X(xs[i]), Y(v)]); }
      close();
      if (d) {
        const id = `cotclip${++cotClipN}`, defs = sv("defs", {});
        defs.append(sv("clipPath", { id: `${id}u` }), sv("clipPath", { id: `${id}d` }));
        defs.firstChild.append(sv("rect", { x: ml, y: oy, width: pw, height: Math.max(0, zy0 - oy) }));
        defs.lastChild.append(sv("rect", { x: ml, y: zy0, width: pw, height: Math.max(0, oy + PH - zy0) }));
        svg.append(defs,
          sv("path", { d, class: "cot-fill cot-fill-up", "clip-path": `url(#${id}u)`, "data-m": l.id, "data-y0": oy, "data-y1": zy0.toFixed(2) }),
          sv("path", { d, class: "cot-fill cot-fill-dn", "clip-path": `url(#${id}d)`, "data-m": l.id, "data-y0": zy0.toFixed(2), "data-y1": oy + PH }));
      }
    }
    // 線。runs＝這張圖上每一段連續的線的折點（px）：圖上的字（0＝…、方向字）用它找不壓線的位置
    const runs = [];
    for (const l of p.lines) {
      let d = "", run = null;
      for (let i = i0; i < n; i++) {
        const v = l.values[i];
        if (!fin(v)) { run = null; continue; }      // 中途算不出來的那一週：線斷開，不連過去
        const x = X(xs[i]), y = Y(v);
        d += `${run ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`;
        if (!run) runs.push(run = []);
        run.push([x, y]);
      }
      if (d) svg.append(sv("path", { d, class: "cot-line", "data-m": l.id, style: `stroke:${l.color}` }));
      else svg.append(sv("text", { x: ml + pw / 2, y: oy + PH / 2 - 8, "text-anchor": "middle", class: "cot-none", "data-m": l.id },
        `${p.lines.length > 1 ? l.name + "：" : ""}這段期間沒有資料`));
    }
    // 圖上的字一律不壓線、不互相疊（2026-12-07）：每個字照順序試幾個位置，字框（四周多留 2px：字外圈有一圈底色描邊）
    // 碰到任何一段線、或碰到已經放好的字就換下一個；都不行就不畫在圖上（0＝…改寫在圖例；方向字圖上方那句本來就有）
    const lineIn = (x0, y0, x1, y1) => runs.some((r) => {
      let a = 0, b = r.length;
      while (a < b) { const m = (a + b) >> 1; if (r[m][0] < x0) a = m + 1; else b = m; }      // 第一個 x ≥ x0 的點；往前一點的那一段可能穿進來
      for (let i = Math.max(0, a - 1); i < r.length && r[i][0] <= x1; i++) {
        const q = r[i + 1] || r[i];
        if (cotSegInBox(r[i][0], r[i][1], q[0], q[1], x0, y0, x1, y1)) return true;
      }
      return false;
    });
    const placed = [];        // 已經放在圖上的字框 [x0, y0, x1, y1]
    const boxOf = (m, x, yb) => [x, yb - m.a, x + m.w, yb + m.d];
    const clear = (b) => placed.every((q) => b[2] + 4 <= q[0] || q[2] + 4 <= b[0] || b[3] + 2 <= q[1] || q[3] + 2 <= b[1]);
    const inPlot = (b) => b[0] >= ml + 2 && b[2] <= ml + pw - 2 && b[1] >= oy && b[3] <= oy + PH;
    const free = (b) => inPlot(b) && clear(b) && !lineIn(b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2);
    // 一個字的候選位置：每一排先試左端、右端，都不行再由左往右每 8px 試一次（rows＝基線 y，照優先順序；ok(框)＝這個字自己的條件）
    const spot = (m, rows, ok) => {
      const xl = ml + 6, xr = ml + pw - 6 - m.w, cand = [];
      for (const yb of rows) cand.push([xl, yb], [xr, yb]);
      for (let x = xl + 8; x < xr; x += 8) for (const yb of rows) cand.push([x, yb]);
      return cand.find(([x, yb]) => { const b = boxOf(m, x, yb); return ok(b) && free(b); }) || null;
    };
    const put = (cls, text, m, at, attrs) => {
      svg.append(sv("text", { x: at[0].toFixed(1), y: at[1].toFixed(1), class: cls, ...attrs }, text));
      placed.push(boxOf(m, at[0], at[1]));
    };
    // 0 那條線是什麼意思直接寫在線旁邊（緊貼 0 線的上面或下面）：左端、右端、再來是 0 線上任何一段不壓線的空白
    // 四張小圖：只在第一張標一次（四張的 0 意思一樣，每張都寫是重複）
    const zy = Y(0), zm = cotTextM(COT_ZERO[mode], 11, 600);
    if (!split || first) {
      const zat = spot(zm, [zy - 5, zy + 15], () => true);
      if (zat) put("cot-zero-t", COT_ZERO[mode], zm, zat); else zeroOut = true;
    }
    if (!split) {
      // 綜整圖另外標上下方向（小圖的標題列已經寫了「往上＝…」）：「↑」在 0 線上面靠圖頂、「↓」在 0 線下面靠圖底，
      // 靠邊那一排放不下就往 0 線靠一排、兩排；整個放不下（線全在 0 的另一邊、或到處都是線）就不寫
      const um = cotTextM(`↑ ${COT_ARROW[mode][0]}`, 11, 500), dm = cotTextM(`↓ ${COT_ARROW[mode][1]}`, 11, 500);
      const uat = spot(um, [0, 12, 24].map((k) => oy + 14 + k), (b) => b[3] <= zy - 2);
      if (uat) put("cot-dir", `↑ ${COT_ARROW[mode][0]}`, um, uat, { "data-dir": "up" });
      const dat = spot(dm, [0, 12, 24].map((k) => oy + PH - 7 - k), (b) => b[1] >= zy + 2);
      if (dat) put("cot-dir", `↓ ${COT_ARROW[mode][1]}`, dm, dat, { "data-dir": "down" });
    }
    // 線開始之前的空白處：一行小字說明為什麼沒有線（只看一個市場、或分開看的小圖；放不下就改寫在讀數格）。不壓 0 線、不疊到上面放好的字
    if (p.lines.length === 1 && p.lines[0].gap) {
      const l = p.lines[0], room = X(xs[l.first]) - ml - 12, FS = 10.5, LH = 13;
      const gm = l.gap.map((t) => cotTextM(t, FS, 400)), g1 = cotTextM(l.gapText, FS, 400);
      const rows = g1.w <= room ? [[l.gapText, g1]] : Math.max(...gm.map((m) => m.w)) <= room ? l.gap.map((t, r) => [t, gm[r]]) : null;
      let gy = null;
      if (rows) {
        const boxes = (y) => rows.map(([, m], r) => boxOf(m, ml + 6, y + r * LH));
        const fits = (y) => boxes(y).every((b) => inPlot(b) && clear(b) && (b[3] <= zy - 2 || b[1] >= zy + 2));
        const want = zy + 16;       // 最好就在 0 線下面
        for (let dlt = 0; dlt <= PH && gy == null; dlt += 2) for (const y of [want + dlt, want - dlt]) if (fits(y)) { gy = y; break; }
        if (gy != null) {
          const tx = sv("text", { x: ml + 6, y: gy, class: "cot-gap", "data-m": l.id });
          rows.forEach(([t], r) => tx.append(sv("tspan", { x: ml + 6, dy: r ? LH : 0 }, t)));
          svg.append(tx);
          placed.push(...boxes(gy));
          l.gapDrawn = true;
        }
      }
    }
    if (end) {
      // 聯準會循環（進階打開才畫）：圖正下方一條色帶，左邊標「聯準會」；年份在色帶下面，再下面是橫軸名稱
      const fy = oy + PH + FY;
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: oy + PH, y2: oy + PH, class: "cot-axis" }));
      if (fedOn) svg.append(sv("text", { x: ml - 6, y: fy + 7.5, "text-anchor": "end", class: "cot-fed-t" }, "聯準會"));
      if (fedOn) for (const f of S.fed || []) {
        const fa = cotDay(f.start), fb = cotMonthEnd(f.end);
        if (fb <= d0 || fa >= last) continue;
        const a = Math.max(X(fa), ml), b = Math.min(X(fb), ml + pw);
        svg.append(sv("rect", { x: a, y: fy, width: Math.max(2, b - a), height: 8, class: `cot-fed cot-fed-${f.dir}` }));
      }
      for (const x of xt) if (x.x <= ml + pw - 6) svg.append(sv("text", { x: x.x, y: fy + 24, "text-anchor": "middle", class: "cot-yr xtime" }, String(x.y)));
      svg.append(sv("text", { x: ml + pw / 2, y: fy + 42, "text-anchor": "middle", class: "cot-xname" }, COT_XNAME));
    } else {
      // 不是最下面那張：圖框底線＋年份（和最下面那張同一組刻度，四張上下對齊）
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: oy + PH, y2: oy + PH, class: "cot-axis" }));
      for (const x of xt) if (x.x <= ml + pw - 6) svg.append(sv("text", { x: x.x, y: oy + PH + 15, "text-anchor": "middle", class: "cot-yr xtime" }, String(x.y)));
    }
    const xl = sv("line", { x1: 0, x2: 0, y1: oy, y2: oy + PH, class: "cot-x", visibility: "hidden" });
    const dots = p.lines.map((l) => sv("circle", { r: 3.2, class: "cot-dot", style: `fill:${l.color}`, visibility: "hidden" }));
    const hit = sv("rect", { x: ml, y: oy, width: pw, height: PH, class: "hit" });
    svg.append(xl, ...dots, hit);
    const pxOf = (cx) => { const r = svg.getBoundingClientRect(); return (cx - r.left) * (W / (r.width || W)); };
    const idxAt = (px) => idxOf(d0 + ((px - ml) / pw) * (last - d0));
    hit.addEventListener("pointermove", (e) => {
      const px = pxOf(e.clientX);
      hit.style.cursor = pickAt(px) ? "pointer" : "crosshair";
      if (e.pointerType !== "touch") show(idxAt(px));
    });
    hit.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") show(null); });
    hit.addEventListener("click", (e) => {          // 手機：點一下＝把直線放在那一週；點在直帶上同時換說明區
      const px = pxOf(e.clientX), b = pickAt(px);
      show(idxAt(px));
      if (b) select(b.m);
    });
    if (first) {
      // 圖上方：事件圓點（開了才畫）一排，下面是危機／修正段的編號（細線連到直帶）
      if (st.events) for (const e of evs) {
        const x = X(e.x), g = sv("g", { class: "cot-mark", tabindex: 0, role: "button", "data-kind": "ev", "data-id": e.m.id, "aria-pressed": "false", "aria-label": `${e.m.date} ${e.m.name}。按 Enter 看說明` });
        g.append(sv("title", {}, `${e.m.date}　${e.m.name}`));
        g.append(sv("rect", { x: x - 6, y: 1, width: 12, height: 12, style: "fill:transparent" }));
        g.append(sv("circle", { cx: x, cy: 7, r: 3.4 }));
        const pick = () => select(e.m);
        g.addEventListener("click", pick);
        g.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
        svg.append(g);
      }
      for (const b of bands) b.cy = EVH + (lanes.length - 1 - b.lane) * LD + LR + 2;
      for (const b of bands) svg.append(sv("line", { x1: b.xc, x2: b.xc, y1: b.cy + LR, y2: oy, class: "cot-mark-line" }));
      for (const b of bands) {
        const g = sv("g", { class: "cot-segmark", tabindex: 0, role: "button", "data-kind": "seg", "data-id": b.m.id, "data-k": b.k, "aria-pressed": "false",
          "aria-label": `第 ${b.k} 段：${b.m.name}（${b.m.crisis.pre_rep}～${b.m.crisis.trough_rep}）。按 Enter 看說明` });
        g.append(sv("title", {}, `${b.k}　${b.m.name}（${b.m.crisis.pre_rep} → ${b.m.crisis.trough_rep}）`));
        g.append(sv("circle", { cx: b.xc, cy: b.cy, r: LR }));
        g.append(sv("text", { x: b.xc, y: b.cy + 3.6, "text-anchor": "middle" }, String(b.k)));
        // 編號右邊直接寫短名（「金融海嘯」，取 crisis[].name 去掉開頭的年份）：放得下才寫——不碰到同一排的其他編號與短名、
        // 不蓋到更高排往下連到直帶的細線、不超出圖的右邊；放不下就只留編號（手機上自然只剩較寬的幾段）
        const t = String(b.m.name || "").replace(/^\d{4}(?:[–-]\d{2,4})?\s*/, "");
        if (t) {
          const tm = cotTextM(t, 10.5, 500), x0 = b.xc + LR + 3, x1 = x0 + tm.w;
          const hitO = bands.some((o) => o !== b && ((o.lane === b.lane && o.xc + LR + 2 > x0 && o.xc - LR - 2 < x1) || (o.lane > b.lane && o.xc >= x0 - 2 && o.xc <= x1 + 2)));
          const hitL = bands.some((o) => o.lane === b.lane && o.lab && o.lab[0] < x1 + 4 && x0 < o.lab[1] + 4);
          if (x1 <= ml + pw && !hitO && !hitL) {
            g.append(sv("text", { x: x0.toFixed(1), y: (b.cy + 3.6).toFixed(1), class: "cot-bandlab" }, t));
            b.lab = [x0, x1];
          }
        }
        const pick = () => select(b.m);
        g.addEventListener("click", pick);
        g.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
        svg.append(g);
      }
    }
    stack.append(h("div", { class: "cot-panel", "data-m": p.id }, split ? mkCell(p.lines[0], true) : null, svg));
    views.push({ p, Y, xl, dots });
  });

  // 十字線：四張圖同一週一條直線，讀數一起換；i＝null 回到最新一週
  let cur = null;
  const when = split ? null : h("span", { class: "cot-when" });
  function show(i) {
    cur = i;
    const k = i == null ? n - 1 : i, txt = i == null ? `最新一週 ${dates[k]}` : `${dates[k]} 那週`;
    if (when) when.textContent = txt;
    for (const c of cells) {
      const v = c.l.values[k];
      if (c.d) c.d.textContent = txt;
      c.v.textContent = cotValText(v, mode);
      if (c.big) c.big.textContent = cotUsdBig(v);
      c.w.textContent = cotWord(v, mode, c.l.first < 0 || k < c.l.first, c.l.id);
      // 「（約 1.31 兆美元）」整段不斷行：放不下就整段換到下一行（不會斷在「兆／美元」中間）
      if (c.x) { const f = c.l.extra[k]; c.x.replaceChildren(`${COT_USD_FF}：${cotUsdAmt(f)}`, h("span", { class: "cot-cell-xbig" }, cotUsdBig(f))); }
    }
    for (const v of views) {
      if (i == null) { v.xl.setAttribute("visibility", "hidden"); v.dots.forEach((c) => c.setAttribute("visibility", "hidden")); continue; }
      const x = X(xs[i]);
      v.xl.setAttribute("x1", x); v.xl.setAttribute("x2", x); v.xl.setAttribute("visibility", "visible");
      v.p.lines.forEach((l, j) => {
        const c = v.dots[j], val = l.values[i];
        if (!fin(val)) { c.setAttribute("visibility", "hidden"); return; }
        c.setAttribute("cx", x); c.setAttribute("cy", v.Y(val)); c.setAttribute("visibility", "visible");
      });
    }
  }
  function select(m) {
    st.sel = { kind: m.kind, id: m.id };
    for (const el of stack.querySelectorAll(".cot-band")) el.classList.toggle("cot-band-on", m.kind === "seg" && el.getAttribute("data-id") === m.id);
    for (const el of stack.querySelectorAll(".cot-segmark, .cot-mark")) el.setAttribute("aria-pressed", String(el.getAttribute("data-kind") === m.kind && el.getAttribute("data-id") === m.id));
    showInfo(m);
  }
  stack.addEventListener("keydown", (e) => {
    if (e.target !== stack) return;
    const keys = { ArrowLeft: -1, ArrowRight: 1, PageUp: -13, PageDown: 13, Home: -1e9, End: 1e9 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    show(Math.max(i0, Math.min(n - 1, (cur ?? n - 1) + keys[e.key])));
  });
  stack.addEventListener("blur", (e) => { if (e.target === stack) show(null); });

  // 圖上方的說明與開關。只看一個市場、重大事件、聯準會色帶三個開關畫在「進階」點開處裡（st.advX；那個點開處不跟著圖重畫，開合狀態才不會跑掉）
  const refocus = (sel) => { const b = (st.advX && st.advX.querySelector(sel)) || host.querySelector(sel); if (b) b.focus(); };
  const kids = [], adv = [];
  if (!split) {
    const btn = (id, label, color) => h("button", { class: "chip", type: "button", "aria-pressed": String((solo || "all") === id), "data-m": id,
      onclick: () => { st.set("solo", id); refocus(`.cot-solo .chip[data-m="${id}"]`); } },
    color ? h("i", { class: "cot-sw", style: `background:${color}`, "aria-hidden": "true" }) : null, label);
    adv.push(h("div", { class: "chips cot-solo", role: "group", "aria-label": "只看一個市場" }, h("span", { class: "lab" }, "只看一個市場"),
      btn("all", "全部"), ...all.map((l) => btn(l.id, l.short, l.color))));
    kids.push(h("div", { class: "cot-read-h" }, when, h("span", { class: "cot-axis-t" }, COT_AXIS[mode]),
      mode === "usd" && !solo ? h("span", { class: "cot-axis-x" }, COT_USD_BIG) : null,
      gapAll ? h("span", { class: "cot-gap-all" }, gapAll) : null));
    kids.push(h("div", { class: `cot-cells${solo ? " cot-cells-one" : ""}` }, live.map((l) => mkCell(l, false))));
  } else if (!own) {
    // 四張小圖＋z／占比：四張共用同一個刻度（金額＋四張小圖每張刻度不同，寫在各圖標題列的「這張最大約 ±N」）
    kids.push(h("div", { class: "cot-read-h" }, h("span", { class: "cot-axis-t" }, `${COT_AXIS[mode]}。四張圖用同一個刻度，可以互相比高低。`)));
  }
  // 空白處的小字沒有畫在圖上的（綜整四條線、或手機上放不下）：寫在那個市場的讀數格
  for (const c of cells) if (c.l.gap && !c.l.gapDrawn && !gapAll) { c.gap.textContent = c.l.gapText; c.el.append(c.gap); }
  const cap = (h("div", { class: "cot-cap" },
    h("span", { class: "cot-cap-t" }, h("span", { class: "cot-cap-i" }, bands.length ? [h("i", { class: "cot-capn" }, "1"),
      bands.length > 1 ? "～" : null, bands.length > 1 ? h("i", { class: "cot-capn" }, String(bands.length)) : null, "＝股市大跌的時期（灰色直帶），點編號或灰帶看是哪一次"] : "這段期間沒有股市大跌的時期"),
    st.events ? h("span", { class: "cot-cap-i" }, h("i", { class: "cot-capdot", "aria-hidden": "true" }), "＝重大事件，點圓點看說明") : null)));   // 圖說放在圖下面（規格 HS1：第一屏要看得到圖）
  adv.push(h("div", { class: "chips cot-adv-tg" },
    h("button", { class: "chip cot-ev-toggle", type: "button", "aria-pressed": String(!!st.events),
      onclick: () => { st.set("events", !st.events); refocus(".cot-ev-toggle"); } }, `顯示重大事件（${evs.length} 個）`),
    h("button", { class: "chip cot-fed-toggle", type: "button", "aria-pressed": String(fedOn),
      onclick: () => { st.set("fed", !st.fed); refocus(".cot-fed-toggle"); } }, "顯示美國央行升息／降息時期")));
  if (st.advX) st.advX.replaceChildren(...adv); else kids.push(...adv);
  host.replaceChildren(h("div", { class: "cot-wrap", "data-view": split ? "split" : "all", "data-mode": mode, "data-basis": bk, "data-solo": solo || "all",
    "data-i0": i0, "data-n": n, "data-fed": String(fedOn) }, ...kids, stack, cap,
  mode === "usd" ? h("p", { class: "plain-keep cot-money-note" }, COT_KEEP_CMP) : null, cotLegend(zeroOut ? COT_ZERO[mode] : null, fedOn, split || !!solo)));
  show(null);
  // 重畫（換模式、口徑、期間、看法、視窗寬度）之後：選的那一段還在畫面上就照新的數字重寫說明區，不在了就回到提示
  if (st.sel) {
    const m = [...bands.map((b) => b.m), ...(st.events ? evs.map((e) => e.m) : [])].find((x) => x.kind === st.sel.kind && x.id === st.sel.id);
    if (m) select(m); else { st.sel = null; info.replaceChildren(h("p", { class: "muted" }, COT_HINT)); }
  }
}

/* 圖正下方的圖例：塗色兩格（0 線上面＝賭漲的多、下面＝賭跌的多）＋灰色直帶；聯準會色帶打開時才多兩格（各市場的顏色在各圖標題列）；
   zero＝「0＝…」在圖上找不到不壓線的位置時改寫在這裡 */
function cotLegend(zero, fed, fills) {
  return h("div", { class: "cot-legend cot-key" },
    zero ? h("span", { class: "cot-key-zero" }, h("i", { class: "cot-sw-zero" }), `粗橫線：${zero}`) : null,
    fills ? h("span", { class: "cot-key-dir" }, h("i", { class: "cot-sw-fup" }), "0 線上面塗色＝賭漲的多（外匯：賭外幣漲、美元跌）") : null,
    fills ? h("span", { class: "cot-key-dir" }, h("i", { class: "cot-sw-fdn" }), "0 線下面塗色＝賭跌的多（外匯：賭外幣跌、美元漲）") : null,
    h("span", {}, h("i", { class: "cot-sw-crisis" }), "灰色＝股市大跌的時期（大跌前一個月 → 最低那週）"),
    fed ? h("span", {}, "美國央行（圖最下面那條色帶）：") : null,
    fed ? h("span", {}, h("i", { class: "cot-sw-up" }), "升息時期") : null,
    fed ? h("span", {}, h("i", { class: "cot-sw-down" }), "降息時期") : null);
}

function cotPctBar(p) {
  if (!fin(p)) return h("span", { class: "muted" }, "—");
  const cls = p >= 90 ? "cot-hot" : p <= 10 ? "cot-cold" : "";
  return h("span", { class: `cot-pct ${cls}` }, h("span", { class: "cot-bar", "aria-hidden": "true" }, h("i", { style: `left:${p}%` })), h("b", {}, fmtNum(p, 0)));
}

/* 標的熱度表。2026-12-07：資料有金額（now[].usd，後端算好的億美元）時多一欄「金額」，排在淨部位後面（手機上不必橫捲就看得到）；
   單一標的的金額是原始方向（多單比空單多為正），表下一行灰字照 usd.rules 裡講這件事的那一句。資料沒有金額鍵（舊資料）就沒有這一欄 */
const COT_HEAT_USD = "金額＝淨口數 × 一口的合約規模 × 部位日的價格（億美元）。";
function cotHeatUsdNote(S) {
  // usd.rules 裡講「標的熱度表上單一標的的金額是原始方向…」的那一句（後端改措辭，這裡跟著變）；找不到就不寫方向，只留算法
  const hit = ((S.usd && S.usd.rules) || []).flatMap((t) => t.split("。")).find((t) => t.includes("標的熱度表") && t.includes("金額"));
  return COT_HEAT_USD + (hit ? `${hit.trim()}。` : "");
}
/* 標的熱度表有沒有「金額」欄（資料有金額鍵、而且 now[] 帶 usd）：表格與它外面那個「看數字：…」摘要（23v-viz.js 的 cvzHeatBlock）用同一個判斷 */
const cotHeatHasUsd = (S) => cotHasUsd(S) && S.now.some((x) => x.usd !== undefined);
/* 「看數字：…」摘要：照表格欄位順序（淨部位 → 金額 → 3 年百分位 → 近 13 週 → 資產管理），白話在前、表頭原名在括號（HS1）；金額欄有才寫（第二輪） */
const cotHeatTableLabel = (S) => `看數字：${S.now.length} 個標的的賭漲減賭跌（淨部位）、${cotHeatHasUsd(S) ? "金額（億美元）、" : ""}和自己 3 年比（百分位）、近 13 週變化、大型基金（資產管理）`;
function cotHeat(S) {
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const usd = cotHeatHasUsd(S), cols = usd ? 6 : 5;
  const rows = [];
  for (const m of S.markets) {
    rows.push(h("tr", { class: "cot-grp" }, h("th", { colspan: cols, scope: "colgroup" }, m.name, h("span", { class: "sub" }, `　${m.dir}`))));
    for (const x of S.now.filter((r) => r.m === m.id)) {
      rows.push(h("tr", { "data-id": x.id },
        h("td", {}, inst[x.id].name, h("span", { class: "sub" }, `${inst[x.id].who}・${x.date}`)),
        h("td", { class: "n" }, fmtSigned(x.npct, 1, "%"), h("span", { class: "sub" }, `${fmtSigned(x.net, 0)} 口`)),
        usd ? h("td", { class: "n cot-heat-usd" }, fin(x.usd) ? cotUsdNum(x.usd) : h("span", { class: "muted" }, "—")) : null,
        h("td", { class: "n" }, cotPctBar(x.pct)),
        h("td", { class: "n" }, fin(x.chg13) ? fmtSigned(x.chg13, 1) : "—"),
        h("td", { class: "n" }, fin(x.am) ? fmtSigned(x.am, 1, "%") : h("span", { class: "muted" }, "—"))));
    }
  }
  const tbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-heat" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "淨部位", h("span", { class: "sub" }, "占未平倉")),
      usd ? h("th", { class: "n cot-heat-usd" }, "金額", h("span", { class: "sub" }, S.usd.unit || "億美元")) : null,
      h("th", { class: "n" }, "3 年百分位"), h("th", { class: "n" }, "近 13 週", h("span", { class: "sub" }, "個百分點")),
      h("th", { class: "n" }, "資產管理", h("span", { class: "sub" }, "占未平倉")))),
    h("tbody", {}, rows)));
  return usd ? h("div", { class: "cot-heat-box" }, tbl, h("p", { class: "cot-heat-usd-note" }, cotHeatUsdNote(S))) : tbl;
}

/* 危機／修正段（2026-11-26，規格 G）：每格「起點 → 終點」＋寫死的標籤（空單回補、多單減碼…），同一窗的價格另列一行，避免把部位變化讀成漲跌 */
const COT_PX = [["spx", "S&P 500", "%", 1], ["us10y", "10 年殖利率", " bp", 0], ["dxy", "美元指數", "%", 1], ["gold", "黃金", "%", 1]];
const cotBasisTag = (b) => (b === "long" ? "大型投機客口徑" : "對沖基金口徑");
function cotPxText(px) {
  return COT_PX.map(([k, n, u, d]) => `${n} ${px && fin(px[k]) ? fmtSigned(px[k], d, u) : "—"}`).join("・");
}
function cotAB(a, b, label) {
  if (!fin(a) || !fin(b)) return [h("span", { class: "muted" }, "—")];
  return [h("span", { class: "cot-ab" }, `${fmtSigned(a, 1)} → ${fmtSigned(b, 1)}`), label ? h("span", { class: "sub cot-lab" }, label) : null];
}
function cotCrisis(S, rows) {
  const body = rows.flatMap((c) => [h("tr", { class: "cot-cr-main" },
    h("td", {}, c.name, h("span", { class: "sub" }, `${cotBasisTag(c.basis)}・起算 ${c.pre_rep} → 低點那週 ${c.trough_rep}（${c.weeks} 週）・S&P 500 高點→低點 −${fmtNum(c.dd, 1)}%`)),
    ...S.markets.map((m) => { const v = c.markets[m.id]; return h("td", { class: "n" }, ...cotAB(v.pos0, v.pos1, v.label)); })),
  h("tr", { class: "cot-cr-text" }, h("td", { colspan: 5 },
    h("div", {}, c.title_dates || ""),
    h("div", {}, h("b", {}, "同一窗的價格："), ...emNums(cotPxText(c.px))),
    c.text ? h("div", { class: "sub" }, ...emNums(c.text)) : null))]);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-crisis-t" },
    h("thead", {}, h("tr", {}, h("th", {}, "段", h("span", { class: "sub" }, "段前 4 週 → 段內低點")),
      ...S.markets.map((m) => h("th", { class: "n" }, m.name, h("span", { class: "sub" }, "淨部位占未平倉 %"))))),
    h("tbody", {}, body)));
}

function cotCrisisDetail(S) {
  const inst = S.insts;
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-crisis-d" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), ...(S.crisis || []).map((c) => h("th", { class: "n" },
      c.name.replace(/^(\d{4}(?:–\d{2})?) /, "$1\n") + (c.basis ? `\n（${c.basis === "long" ? "大型投機客" : "對沖基金"}）` : ""))))),
    h("tbody", {}, inst.map((x) => h("tr", {}, h("td", {}, x.name),
      ...(S.crisis || []).map((c) => { const v = c.insts[x.id]; return h("td", { class: "n" }, v ? h("span", { class: "cot-d" }, fmtSigned(v.d, 1)) : "—"); }))))));
}

/* 危機組三段並排：一律大型投機客口徑（三段都有），2006 起的段在小字附對沖基金口徑 */
function cotCompare(S) {
  const CC = S.crisis_compare;
  if (!CC || !CC.n) return null;
  const segs = CC.segs;
  const row = (label, cells) => h("tr", {}, h("th", { scope: "row" }, label), ...cells.map((x) => h("td", { class: "n" }, ...x)));
  const rows = [row("起算 → 低點", segs.map((s) => [`${s.pre_rep} → ${s.trough_rep}`, h("span", { class: "sub" }, `${s.weeks} 週・S&P 500 高點→低點 −${fmtNum(s.dd, 1)}%`)]))];
  for (const m of S.markets) rows.push(row(`${m.name}（市場合成）`, segs.map((s) => {
    const a = s.long.markets[m.id], t = s.tff && s.tff.markets[m.id];
    return [...cotAB(a.pos0, a.pos1, a.label), t ? h("span", { class: "sub" }, `對沖基金口徑 ${fmtSigned(t.pos0, 1)} → ${fmtSigned(t.pos1, 1)}（${t.label}）`) : null];
  })));
  for (const k of CC.inst_keys) rows.push(row(`${k.name}淨部位`, segs.map((s) => { const v = s.long.insts[k.id]; return v ? cotAB(v.a, v.b, v.label) : ["—"]; })));
  for (const [k, n, u, d] of COT_PX) rows.push(row(`${n}（價格${k === "us10y" ? "，殖利率變化" : ""}）`, segs.map((s) => [fin(s.px[k]) ? fmtSigned(s.px[k], d, u) : "—"])));
  return h("div", { class: "cot-cr-sum" },
    h("h4", {}, `危機組三段並排（S&P 500 跌 ≥ ${S.crisis_rules.crisis_dd}%）`),
    h("ul", { class: "cot-sum-text" }, CC.text.map((x) => h("li", {}, ...emNums(x)))),
    moreBox("看數字：三段並排的完整表（部位、價格）", h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-cmp" },
      h("thead", {}, h("tr", {}, h("th", {}, "大型投機客口徑"), ...segs.map((s) => h("th", { class: "n" }, s.name)))), h("tbody", {}, rows)))));
}

/* 段內分期表（規則：段內事件日切開；每期四市場起點 → 終點與 S&P 同期漲跌） */
function cotPhases(S, c) {
  if (!c.phases || !c.phases.length) return null;
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-phase" },
    h("thead", {}, h("tr", {}, h("th", {}, "期", h("span", { class: "sub" }, "部位日")), ...S.markets.map((m) => h("th", { class: "n" }, m.name)), h("th", { class: "n" }, "S&P 500"))),
    h("tbody", {}, c.phases.map((p) => h("tr", {},
      h("td", {}, p.name, h("span", { class: "sub" }, `${p.a} → ${p.b}（${p.weeks} 週）`)),
      ...S.markets.map((m) => { const v = p.markets[m.id]; return h("td", { class: "n" }, ...cotAB(v.a, v.b, v.label)); }),
      h("td", { class: "n" }, fin(p.px.spx) ? fmtSigned(p.px.spx, 1, "%") : "—"))))));
}

/* 縱軸名稱和刻度單位一致（刻度寫「10%」，軸名就寫「幾 %」；驗收第 2 輪，改前「每 100 份合約裡，賭漲比賭跌多幾份」） */
const COT_YEAR_YNAME = "賭漲比賭跌多幾 %（每 100 份合約）";
/* 平時走向（2026-11-26，規格 G）：不在任何 ≥10% 跌幅段內的週。逐年折線圖：x＝年、y＝年平均淨部位占未平倉 %（大型投機客口徑） */
function cotYearChart(host, S) {
  const Y = S.normal.years, n = Y.length;
  const lines = S.markets.map((m) => ({ id: m.id, name: m.name, color: COT_COLOR[m.id], values: Y.map((y) => y.markets[m.id].avg) }));
  let lo = 0, hi = 0;
  for (const l of lines) for (const v of l.values) if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const t = linTicks(lo, hi, 5);
  const W = Math.max(280, host.clientWidth || 640), narrow = W < 560;
  const mt = 8, PH = narrow ? 200 : 260, mb = 40;      // 下面多留一行給橫軸名稱「年份」，左邊多留一欄給直的縱軸名稱（規格 HS1：兩軸寫在軸上）
  const ml = Math.max(...t.ticks.map((v) => fmtAxis(v).length + 1)) * 6.9 + 12 + 18, mr = 10, pw = W - ml - mr, H = mt + PH + mb;
  const X = (i) => ml + (i / ((n - 1) || 1)) * pw;
  const YY = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-chart cot-year-chart",
    "aria-label": `四大市場熱錢淨部位的年平均（大型投機客口徑）：${Y[0].y}～${Y[n - 1].y}` });
  Y.forEach((y, i) => { if (y.segs.some((g) => g.group === "crisis")) svg.append(sv("rect", { x: X(i) - pw / n / 2, y: mt, width: pw / n, height: PH, class: "cot-crisis" })); });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: YY(v), y2: YY(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: YY(v) + 3.5, "text-anchor": "end" }, fmtAxis(v) + "%"));
  }
  for (const l of lines) {
    let d = "", pen = false;
    l.values.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${YY(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, style: `fill:none;stroke:${l.color};stroke-width:1.8;stroke-linejoin:round` }));
  }
  const step = narrow ? 5 : 2;
  Y.forEach((y, i) => { if (y.y % step === 0) svg.append(xtText(X(i), mt + PH + 16, String(y.y), W)); });
  svg.append(sv("text", { x: ml + pw / 2, y: H - 4, "text-anchor": "middle", class: "cot-xname" }, "年份"));
  svg.append(sv("text", { transform: `translate(13,${(mt + PH / 2).toFixed(1)}) rotate(-90)`, "text-anchor": "middle", class: "cot-yname" }, COT_YEAR_YNAME));
  const cross = sv("line", { y1: mt, y2: mt + PH, style: "stroke:var(--ink-2);stroke-width:1;opacity:.5", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: PH, class: "hit", tabindex: 0, "aria-label": "逐年平均：左右方向鍵逐年查看" });
  svg.append(cross, hit);
  const tip = (i) => `<div class="tip-h">${Y[i].y}${Y[i].partial ? "（未滿一年）" : ""}</div>` + lines.map((l) => tipRow(l.color, l.name, fin(l.values[i]) ? fmtSigned(l.values[i], 1) + "%" : "—")).join("")
    + tipRow("var(--ink-2)", "S&P 500 年報酬", fin(Y[i].px.spx) ? fmtSigned(Y[i].px.spx, 1) + "%" : "—");
  let cur = null;
  const at = (i) => { i = Math.max(0, Math.min(n - 1, i)); cur = i; const x = X(i); cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible"); return { x, html: tip(i) }; };
  const nearest = (cx) => { const b = svg.getBoundingClientRect(), px = (cx - b.left) * (W / b.width); return Math.round(((px - ml) / pw) * (n - 1)); };
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerdown", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => {
    const k = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 };
    if (!(e.key in k)) return;
    e.preventDefault();
    const r = at((cur ?? n - 1) + k[e.key]); const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
}

function cotNormal(S) {
  const NT = S.normal;
  if (!NT) return null;
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  // 規格 HS1：問句標題、一句結論（normal.years 逐年平均的正負號數年數）、常駐「不是同一群人」、主圖；原本的說明、逐年表、6 組環境、現在、輪動全部收進進階
  // 驗收第 1 輪：圖與年數用的 years[].markets[].avg 是「整年所有週」的平均（大跌的週也算），不是只算平常週——標題、副標、那一句都照這個寫
  const yr0 = NT.years, R0 = S.crisis_rules;
  const c = card({ title: `${yr0[0].y} 年以來，大戶通常站哪一邊？`, span: 12,
    sub: `每條線是一個市場：每一年的平均（灰底＝那一年碰上美股大盤跌${R0 ? ` ${R0.crisis_dd}% 以上` : ""}的大跌時期）。線在 0 上面＝那一年平均是賭漲的多，在 0 下面＝賭跌的多。` });
  const cnt = S.markets.map((m) => { const v = yr0.map((y) => y.markets[m.id].avg).filter(fin); return { m, n: v.length, up: v.filter((x) => x > 0).length }; })
    .filter((x) => x.n).sort((a, b) => b.up - a.up);
  const nYears = yr0.length;
  // 驗收第 2 輪：講的是歷史統計，開頭不叫「現在：」而是「這 N 年來：」；最後一年還沒過完（partial）就註明只算到哪一天
  const yLast = yr0[nYears - 1], part = yLast.partial && yLast.end ? `；${yLast.y} 年只算到 ${yLast.end}` : "";
  const take = cnt.length ? plainTakeaway(`（${yr0[0].y}～${yLast.y}${part}）年平均是賭漲的多的年數：${cnt.map((x) => `${x.m.name} ${x.up} 年`).join("、")}。`, S.data_until, `這 ${nYears} 年來：`) : null;
  const plot = h("div", { class: "chart cot-plot" });
  const yr = NT.years;
  const yrows = yr.map((y) => h("tr", {},
    h("td", {}, String(y.y), h("span", { class: "sub" }, y.partial ? `到 ${y.end}` : `平時 ${y.normal}／${y.weeks} 週`)),
    ...S.markets.map((m) => { const v = y.markets[m.id]; return h("td", { class: "n" }, fin(v.avg) ? fmtSigned(v.avg, 1) : "—", h("span", { class: "sub" }, fin(v.chg) ? `全年 ${fmtSigned(v.chg, 1)}` : "")); }),
    ...COT_PX.map(([k, , u, d]) => h("td", { class: "n" }, fin(y.px[k]) ? fmtSigned(y.px[k], d, u) : "—")),
    h("td", {}, y.fed, (y.fed_up || y.fed_down) ? h("span", { class: "sub" }, `升 ${y.fed_up}・降 ${y.fed_down} 個月`) : null),
    h("td", {}, y.segs.length ? y.segs.map((g) => `${g.name}（${g.group === "crisis" ? "危機" : "修正"}）`).join("、") : h("span", { class: "muted" }, "—"))));
  const grows = NT.groups.map((g) => h("tr", {},
    h("td", {}, g.name, g.small ? h("span", { class: "sub" }, "樣本少") : null),
    h("td", { class: "n" }, String(g.weeks)),
    ...S.markets.map((m) => { const v = g.markets[m.id]; return h("td", { class: "n" }, fin(v.median) ? fmtSigned(v.median, 1, "%") : "—", h("span", { class: "sub" }, fin(v.long_share) ? `淨多 ${fmtNum(v.long_share, 0)}% 的週` : "")); })));
  const rrows = NT.rotation.map((x) => h("tr", {},
    h("td", {}, String(x.y), x.partial ? h("span", { class: "sub" }, "未滿一年") : null),
    h("td", {}, x.up.map((t) => `${inst[t.id].name} ${fmtSigned(t.d, 1)}`).join("、")),
    h("td", {}, x.down.map((t) => `${inst[t.id].name} ${fmtSigned(t.d, 1)}`).join("、"))));
  c.body.append(...[take,
    plainKeep(`這張算的是範圍更大的一群人（所有大額的投機交易人，${S.long.first.slice(0, 4)} 起），和最上面那張（對沖基金，${S.first.slice(0, 4)} 起）不是同一群，不要互相比數字。`),
    cotSegLegend(S, true), plot,
    plainAdvanced("進階：「平常」怎麼算、每年的數字、利率和股市不同環境下的分組、現在的環境、每年變化最大的標的",
    h("p", { class: "cot-old-sub" }, `平時＝不在任何 S&P 500 跌 ${S.crisis_rules.corr_dd}% 以上的段（高點→低點）內的週。這一張全部用大型投機客口徑（CFTC 舊口徑「非商業」，${S.long.first} 起），因為只有它涵蓋 2000 年以前；和 2006 起的對沖基金口徑不是同一群人（相關見上方合成線）。`),
    h("p", { class: "note" }, NT.group_text),
    h("p", { class: "cot-lead" }, ...emNums(NT.head)),
    h("h4", { class: "cot-h4" }, "逐年平均（橫軸＝年、縱軸＝淨部位占未平倉 %；灰底＝含危機段的年）"),
    h("p", { class: "cot-seen" }, h("b", {}, "看到什麼："), ...emNums(NT.year_text)),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-years" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), ...S.markets.map((m) => h("th", { class: "n" }, m.name, h("span", { class: "sub" }, "年平均 %"))),
        ...COT_PX.map(([, n, u]) => h("th", { class: "n" }, n, h("span", { class: "sub" }, u.trim() === "bp" ? "年變化" : "年報酬"))),
        h("th", {}, "聯準會"), h("th", {}, "危機／修正段"))),
      h("tbody", {}, yrows))),
    h("h4", { class: "cot-h4" }, "依環境分組（只用平時的週）"),
    h("p", { class: "ces-warn cot-warn" }, NT.basis_trade),
    // 2026-11-28（規格 S）：圖在前；每組一句的文字（含「樣本少」）仍常駐，原表收進「看數字」（23v-viz.js）
    cvzEnvBlock(S, NT, h("ul", { class: "cot-sum-text" }, NT.groups.map((g) => h("li", {}, ...emNums(g.text)))),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-groups" },
        h("thead", {}, h("tr", {}, h("th", {}, "環境"), h("th", { class: "n" }, "週數"), ...S.markets.map((m) => h("th", { class: "n" }, m.name, h("span", { class: "sub" }, "中位數"))))),
        h("tbody", {}, grows)))),
    h("h4", { class: "cot-h4" }, "現在"), h("p", {}, ...emNums(NT.now.text)),
    h("h4", { class: "cot-h4" }, "平時的輪動：每年淨部位增加最多／減少最多的 3 個標的（個百分點）"),
    h("p", { class: "cot-seen" }, h("b", {}, "看到什麼："), ...emNums(NT.rotation_text)),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-rot" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", {}, "增加最多"), h("th", {}, "減少最多"))), h("tbody", {}, rrows))))].filter(Boolean));
  mount(plot, () => cotYearChart(plot, S));
  return c.el;
}

/* 危機段折線圖（2026-11-25，規格 F）：段開始前 12 週 → 低點後 12 週。主圖＝四大市場（淨部位占未平倉比或 3 年 z，與上方合成線同口徑）；
   副圖＝S&P 500 週五收盤相對段前 4 週的累積報酬。三條直線：段前 4 週（起算點）、段開始、低點。 */
const COT_CR_MODES = [["pos", "淨部位占未平倉比"], ["z", "3 年 z 分數"]];
function cotSegChart(host, S, c, mode) {
  const W8 = c.basis === "long" && S.long ? S.long.weekly : S.weekly, dates = W8.dates;
  const ia = dates.indexOf(c.win[0]), ib = dates.indexOf(c.win[1]);
  if (ia < 0 || ib < ia) { host.replaceChildren(h("p", { class: "muted" }, "這段的週資料對不上。")); return; }
  const n = ib - ia + 1, idx = (d) => dates.indexOf(d) - ia;
  const src = mode === "z" ? W8.comp : W8.pos;
  const lines = S.markets.map((m) => ({ id: m.id, name: m.name, color: COT_COLOR[m.id], values: src[m.id].slice(ia, ib + 1) }));
  const spx = c.spx || [];
  let lo = Infinity, hi = -Infinity;
  for (const l of lines) for (const v of l.values) if (fin(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const empty = !isFinite(lo);
  if (empty) { lo = -1; hi = 1; }
  lo = Math.min(lo, 0); hi = Math.max(hi, 0);
  const t = linTicks(lo, hi, 4);
  let slo = 0, shi = 0;
  for (const v of spx) if (fin(v)) { slo = Math.min(slo, v); shi = Math.max(shi, v); }
  const st = linTicks(slo, shi, 2);
  const W = Math.max(280, host.clientWidth || 560), narrow = W < 520;
  const marks = (c.marks || []).filter((m) => dates.indexOf(m.rep) >= ia && dates.indexOf(m.rep) <= ib);
  const LANE = 13, mt = (marks.length ? 4 : 3) * LANE + 6, PH = narrow ? 170 : 210, GAP = 22, SH = narrow ? 64 : 80, mb = 22;
  const ml = Math.max(...[...t.ticks, ...st.ticks].map((v) => fmtAxis(v).length + 1)) * 6.9 + 12, mr = 10, pw = W - ml - mr;
  const sy0 = mt + PH + GAP, H = sy0 + SH + mb;
  const X = (i) => ml + (i / ((n - 1) || 1)) * pw;
  const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * PH;
  const SY = (v) => sy0 + (1 - (v - st.min) / ((st.max - st.min) || 1)) * SH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-seg-chart",
    "aria-label": `${c.name}：${c.win[0]}～${c.win[1]} 四大市場${mode === "z" ? " 3 年 z 分數" : "淨部位占未平倉比"}與 S&P 500 累積報酬` });
  // 段前 4 週 → 低點的灰底（與上方合成線一致）
  svg.append(sv("rect", { x: X(idx(c.pre_rep)), y: mt, width: Math.max(1.5, X(idx(c.trough_rep)) - X(idx(c.pre_rep))), height: PH, class: "cot-crisis" }));
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: Y(v) + 3.5, "text-anchor": "end" }, fmtAxis(v)));
  }
  for (const v of st.ticks) {
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: SY(v), y2: SY(v), style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: ml - 6, y: SY(v) + 3.5, "text-anchor": "end" }, fmtAxis(v) + "%"));
  }
  svg.append(sv("text", { x: ml + 2, y: sy0 - 6, class: "cot-sublab" }, "S&P 500 週五收盤，相對段前 4 週（%）"));
  if (empty) svg.append(sv("text", { x: ml + pw / 2, y: mt + PH / 2, "text-anchor": "middle", class: "cot-sublab" },
    mode === "z" ? "這段沒有 z（3 年歷史還不夠）" : "這段沒有部位資料"));
  for (const l of lines) {
    let d = "", pen = false;
    l.values.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, class: "cot-seg-line", style: `fill:none;stroke:${l.color};stroke-width:1.8;stroke-linejoin:round` }));
  }
  {
    let d = "", pen = false;
    spx.forEach((v, i) => { if (!fin(v)) { pen = false; return; } d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${SY(v).toFixed(1)}`; pen = true; });
    if (d) svg.append(sv("path", { d, class: "cot-seg-spx", style: "fill:none;stroke:var(--ink-2);stroke-width:1.6;stroke-linejoin:round" }));
    if (c.spx_min && fin(c.spx_min.v)) {
      const mx = X(idx(c.spx_min.date)), my = SY(c.spx_min.v);
      svg.append(sv("circle", { cx: mx, cy: my, r: 3.2, style: "fill:var(--ink)" }));
      const right = mx > ml + pw * 0.6;
      svg.append(sv("text", { x: right ? mx - 6 : mx + 6, y: Math.min(my + 4, sy0 + SH + 2), "text-anchor": right ? "end" : "start", class: "cot-minlab" },
        `最低 ${fmtSigned(c.spx_min.v, 1)}%`));
    }
  }
  // 三條直線＋標籤（各佔一列：段前 4 週和段開始只差 4 週、2018 那段段開始和低點只差 1 週，同一列會疊在一起）
  const vls = [[c.pre_rep, "起算（段前 4 週）", "cot-vl-pre", 0, "end"], [c.start_rep, "段開始", "cot-vl-start", 1, "start"], [c.trough_rep, "低點", "cot-vl-trough", 2, "start"]];
  for (const [d, label, cls, lane, anc] of vls) {
    if (!d || idx(d) < 0) continue;
    const x = X(idx(d));
    svg.append(sv("line", { x1: x, x2: x, y1: 4 + lane * LANE, y2: sy0 + SH, class: `cot-vl ${cls}` }));
    let a = anc, tx = anc === "end" ? x - 4 : x + 4;
    if (a === "start" && tx > ml + pw - label.length * 11) { a = "end"; tx = x - 4; }
    if (a === "end" && tx < label.length * 11) { a = "start"; tx = x + 4; }
    svg.append(sv("text", { x: tx, y: 4 + lane * LANE + LANE / 2 + 3, "text-anchor": a, class: "cot-vlab" }, label));
  }
  // 段內事件（分期點與補充事件）：編號直線，名稱列在圖下
  for (const m of marks) {
    const x = X(idx(m.rep));
    svg.append(sv("line", { x1: x, x2: x, y1: 4 + 3 * LANE + LANE / 2 + 5, y2: sy0 + SH, class: "cot-vl cot-vl-ev" }));
    svg.append(sv("text", { x, y: 4 + 3 * LANE + LANE / 2 + 3, "text-anchor": "middle", class: "cot-vlab cot-evlab" }, `事件${m.n}`));
  }
  // x 軸：月份刻度，間距至少 64px
  const months = [];
  for (let i = 0; i < n; i++) { const m = dates[ia + i].slice(0, 7); if (!months.length || months[months.length - 1][1] !== m) months.push([i, m]); }
  const per = pw / Math.max(1, months.length), step = [1, 2, 3, 6, 12].find((s) => per * s >= 64) || 12;
  for (const [i, m] of months.slice(1)) {
    const mo = Number(m.slice(5, 7));
    if ((mo - 1) % step) continue;
    svg.append(xtText(X(i), H - 6, mo === 1 || step >= 12 ? m.slice(0, 4) : m.slice(2).replace("-", "/"), W));
  }
  const cross = sv("line", { y1: mt, y2: sy0 + SH, style: "stroke:var(--ink-2);stroke-width:1;opacity:.5", visibility: "hidden" });
  const hit = sv("rect", { x: ml, y: mt, width: pw, height: sy0 + SH - mt, class: "hit", tabindex: 0, "aria-label": `${c.name}：左右方向鍵逐週查看` });
  svg.append(cross, hit);
  const unit = mode === "z" ? "" : " 個百分點";
  const tipHTML = (i) => `<div class="tip-h">${esc(dates[ia + i])} 那週</div>`
    + lines.map((l) => tipRow(l.color, l.name, fin(l.values[i]) ? fmtSigned(l.values[i], mode === "z" ? 2 : 1) + unit : "—")).join("")
    + tipRow("var(--ink-2)", "S&P 500（相對段前 4 週）", fin(spx[i]) ? fmtSigned(spx[i], 1) + "%" : "—");
  let cur = null;
  const at = (i) => { i = Math.max(0, Math.min(n - 1, i)); cur = i; const x = X(i);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible"); return { x, html: tipHTML(i) }; };
  const nearest = (cx) => { const b = svg.getBoundingClientRect(), px = (cx - b.left) * (W / b.width); return Math.round(((px - ml) / pw) * (n - 1)); };
  hit.addEventListener("pointermove", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  hit.addEventListener("pointerdown", (e) => { const r = at(nearest(e.clientX)); showTip(r.html, e.clientX, e.clientY); });
  const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointerleave", off);
  hit.addEventListener("blur", off);
  hit.addEventListener("keydown", (e) => {
    const k = { ArrowLeft: -1, ArrowRight: 1, Home: -1e9, End: 1e9 };
    if (!(e.key in k)) return;
    e.preventDefault();
    const r = at((cur ?? idx(c.trough_rep)) + k[e.key]);
    const b = svg.getBoundingClientRect();
    showTip(r.html, b.left + r.x * (b.width / W), b.top + mt + 24);
  });
  host.replaceChildren(svg);
}

function cotSegLegend(S, marketsOnly) {
  if (marketsOnly) return h("div", { class: "cot-legend" }, ...S.markets.map((m) => h("span", {}, h("i", { style: `background:${COT_COLOR[m.id]}` }), m.name)));
  return h("div", { class: "cot-legend" },
    ...S.markets.map((m) => h("span", {}, h("i", { style: `background:${COT_COLOR[m.id]}` }), m.name)),
    h("span", {}, h("i", { style: "background:var(--ink-2)" }), "S&P 500（副圖）"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-pre" }), "起算（段前 4 週）"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-start" }), "段開始"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-trough" }), "低點"),
    h("span", {}, h("i", { class: "cot-sw-vl cot-sw-ev" }), "段內事件（編號見圖下）"));
}

/* 跨危機總結：常駐文字＋點狀圖（每個市場一列，每點＝一段的「段前 4 週 → 低點」變化，直線＝中位數） */
function cotCrSumChart(host, S) {
  const CS = S.crisis_summary, name = Object.fromEntries((S.crisis || []).map((c) => [c.id, c.name]));
  let lo = 0, hi = 0;
  for (const m of S.markets) for (const x of CS.markets[m.id].vals) { lo = Math.min(lo, x.v); hi = Math.max(hi, x.v); }
  const t = linTicks(lo, hi, 5);
  const W = Math.max(280, host.clientWidth || 560), RH = 30, mt = 6, ml = 44, mr = 12, pw = W - ml - mr, H = mt + RH * S.markets.length + 26;
  const X = (v) => ml + ((v - t.min) / ((t.max - t.min) || 1)) * pw;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "cot-sum-chart",
    "aria-label": `${CS.n} 段危機的段前 4 週到低點變化，四大市場點狀圖` });
  for (const v of t.ticks) {
    svg.append(sv("line", { x1: X(v), x2: X(v), y1: mt, y2: mt + RH * S.markets.length, style: `stroke:${v === 0 ? "var(--line-strong)" : "var(--grid)"};stroke-width:1` }));
    svg.append(sv("text", { x: X(v), y: H - 8, "text-anchor": "middle" }, fmtAxis(v)));
  }
  S.markets.forEach((m, k) => {
    const y = mt + RH * k + RH / 2, x0 = CS.markets[m.id];
    svg.append(sv("text", { x: ml - 8, y: y + 4, "text-anchor": "end", class: "cot-sumlab" }, m.name));
    if (fin(x0.median)) svg.append(sv("line", { x1: X(x0.median), x2: X(x0.median), y1: y - 10, y2: y + 10, style: "stroke:var(--ink);stroke-width:2" }));
    for (const x of x0.vals) {
      const g = sv("circle", { cx: X(x.v), cy: y, r: 4.5, class: "cot-dot", tabindex: 0, style: `fill:${COT_COLOR[m.id]};stroke:var(--surface);stroke-width:1` });
      const html = `<div class="tip-h">${esc(name[x.id] || x.id)}</div>` + tipRow(COT_COLOR[m.id], m.name, fmtSigned(x.v, 1) + " 個百分點");
      g.addEventListener("pointerenter", (e) => showTip(html, e.clientX, e.clientY));
      g.addEventListener("pointerleave", hideTip);
      g.addEventListener("focus", () => { const b = g.getBoundingClientRect(); showTip(html, b.left, b.top); });
      g.addEventListener("blur", hideTip);
      svg.append(g);
    }
  });
  host.replaceChildren(svg);
}

function cotCrSummary(S) {
  const CS = S.crisis_summary;
  if (!CS || !CS.n) return null;
  const plot = h("div", { class: "chart cot-sum-plot" });
  const el = h("div", { class: "cot-cr-sum" },
    h("h4", {}, `修正組跨段總結（${CS.n} 段，S&P 500 跌 ${S.crisis_rules ? `${S.crisis_rules.corr_dd}～${S.crisis_rules.crisis_dd}%` : ""}）`),
    h("ul", { class: "cot-sum-text" }, CS.text.map((x) => h("li", {}, ...emNums(x)))),
    h("p", { class: "sub" }, "點狀圖：每一點＝一段修正「段前 4 週 → 低點」的變化（個百分點），粗直線＝中位數；滑過點看是哪一段。"), plot);
  mount(plot, () => cotCrSumChart(plot, S));
  return el;
}

function cotCrSegs(S) {
  let mode = store.get("cot:crmode", "pos");
  if (!COT_CR_MODES.some(([k]) => k === mode)) mode = "pos";
  const plots = [];
  const chips = h("div", { class: "chips cot-cr-chips", role: "group", "aria-label": "危機段折線圖顯示" });
  const drawChips = () => chips.replaceChildren(...COT_CR_MODES.map(([k, label]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === mode),
    onclick: () => { mode = k; store.set("cot:crmode", k); drawChips(); plots.forEach((p) => p._render && p._render()); } }, label)));
  drawChips();
  const grid = h("div", { class: "cot-segs" });
  for (const c of S.crisis || []) {
    if (!c.win) continue;
    const plot = h("div", { class: "chart cot-seg-plot" });
    plots.push(plot);
    grid.append(h("section", { class: "cot-seg", "aria-label": c.name },
      h("h4", {}, c.name, h("span", { class: "sub" }, `${c.group === "crisis" ? "危機" : c.group === "correction" ? "修正" : ""}${c.basis ? "・" + cotBasisTag(c.basis) : ""}・${c.win[0]} ～ ${c.win[1]}・S&P 500 最大跌幅 −${fmtNum(c.dd, 1)}%`)),
      c.title_dates ? h("p", { class: "sub cot-seg-dates" }, c.title_dates) : null,
      plot,
      (c.marks || []).length ? h("ul", { class: "cot-marks" }, c.marks.map((m) => h("li", {}, `事件${m.n}：${m.name} ${m.date}（部位日 ${m.rep}）`,
        m.url ? h("a", { href: m.url, target: "_blank", rel: "noopener" }, " 出處") : null))) : null,
      c.phases ? h("h5", { class: "cot-h5" }, "段內分期") : null, cotPhases(S, c),
      c.phase_text && c.phase_text.length ? h("ul", { class: "cot-story cot-phase-text" }, c.phase_text.map((x) => h("li", {}, ...emNums(x)))) : null,
      h("ol", { class: "cot-story" }, (c.story || []).map((x) => h("li", {}, ...emNums(x))))));
    mount(plot, () => cotSegChart(plot, S, c, mode));
  }
  return h("div", { class: "cot-cr-segs" },
    h("div", { class: "cot-cr-head" }, h("h4", {}, "每一段的折線圖與詳細敘述"), chips),
    h("p", { class: "sub" }, "x 軸＝段開始前 12 週 → 低點後 12 週（週資料）；灰底＝段前 4 週 → 低點（上表比的那段）。敘述全部由固定規則從資料產生："
      + `「最先轉向」＝${S.crisis_summary ? S.crisis_summary.turn_def : ""}（從段前 4 週之後找到低點）。`),
    cotSegLegend(S), grid);
}

function cotVerdictPill(c) {
  if (c.verdict === "延續") return h("span", { class: "pill pill-neutral" }, "延續");
  if (c.verdict === "反轉") return h("span", { class: "pill pill-neutral" }, "反轉");
  if (c.verdict === "樣本太少") return h("span", { class: "muted" }, "樣本太少");
  return h("span", { class: "pill pill-meh" }, "看不出來");
}

function cotCell(c) {
  if (!c) return h("td", { class: "n" }, h("span", { class: "muted" }, "—"));
  if (c.p == null) return h("td", { class: "n" }, h("span", { class: "muted" }, `${c.n} 次・樣本太少`));
  const u = c.unit === "bp" ? " bp" : c.unit === "σ" ? "σ" : "%";
  return h("td", { class: "n" },
    h("div", {}, fmtSigned(c.mean, 2, u), " ", cotVerdictPill(c)),
    h("span", { class: "sub" }, `${c.n} 次・延續 ${fmtNum(c.hit, 0)}%`),
    h("span", { class: "sub" }, `隨機 ${fmtSigned(c.null_lo, 2)}～${fmtSigned(c.null_hi, 2)}・p ${fmtNum(c.p, 2)}`));
}

function cotTest(S) {
  const T = S.test;
  const key = (c) => `${c.inst}|${c.side}|${c.h}`;
  const M = Object.fromEntries([...T.cells, ...T.pooled].map((c) => [key(c), c]));
  const inst = Object.fromEntries(S.insts.map((x) => [x.id, x]));
  const ids = ["_pool", ...S.insts.filter((x) => T.cells.some((c) => c.inst === x.id)).map((x) => x.id)];
  const rows = ids.flatMap((id) => ["hi", "lo"].map((side, k) => h("tr", { class: k ? "cot-t-lo" : "cot-t-hi" },
    k ? null : h("td", { rowspan: 2 }, id === "_pool" ? "全部標的合併" : inst[id].name,
      h("span", { class: "sub" }, id === "_pool" ? "每筆先除以該標的報酬標準差" : (inst[id].px || ""))),
    h("td", {}, cotSide[side]),
    cotCell(M[`${id}|${side}|4`]), cotCell(M[`${id}|${side}|13`]))));
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-test" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的", h("span", { class: "sub" }, "檢定用價格")), h("th", {}, "極端"),
      h("th", { class: "n" }, "之後 4 週", h("span", { class: "sub" }, "延續方向平均")), h("th", { class: "n" }, "之後 13 週", h("span", { class: "sub" }, "延續方向平均")))),
    h("tbody", {}, rows)));
}

TABS.cot = lazyTab("cot", (root) => {
  const S = GFD.cot;
  if (!S || !S.weekly || !S.weekly.dates || !S.weekly.dates.length) {
    root.replaceChildren(tabHead("熱錢部位：四大市場的投機資金"),
      h("p", { class: "empty" }, "熱錢部位還沒有資料（先執行 python3 -m gfd.cot --backfill，再 python3 gfd.py analyze）。"));
    if (typeof hfaggCard === "function") root.append(h("div", { class: "grid" }, hfaggCard()));   // 對沖基金業整體（27-hfagg.js）不靠 CFTC 資料
    return;
  }
  const T = S.test;
  root.classList.add("cot-tab");      // 這個分頁自己的方向雙色 --cot-up／--cot-dn（app.css）
  // 頁首（規格 HS1）：問句標題＋一句定義＋一句結論（plainTakeaway）＋兩句常駐限制；原本的說明收進「怎麼算的」
  const head = tabHead("大戶現在在賭哪些市場漲、哪些跌？",
    `CFTC 持倉報告（Commitments of Traders）${S.first} 起每週二的部位：外匯、債券、股價指數期貨看 Leveraged Funds（對沖基金／CTA），商品看 Managed Money（管理資金）。`
    + "百分位＝這週的淨部位占未平倉比在過去 3 年（只用當時以前的資料）排第幾；合成＝市場內各標的 3 年 z 分數的平均。", false, null,
    "熱錢＝對沖基金等短線大戶；這頁看他們在美國期貨市場（約定未來價格買賣的合約）賭漲和賭跌的差額，每週更新。");
  const hb = head.firstElementChild, how0 = hb.querySelector("details.how");
  hb.querySelector(".tab-lead").classList.add("cot-def");
  hb.insertBefore(h("div", { class: "cot-head-x" }, cotHeadTake(S), plainKeep(COT_KEEP_US), plainKeep(COT_KEEP_BASIS)), how0);
  root.replaceChildren(head);
  // 第一張圖單獨一個 grid：「本頁」目錄（10-core.js addToc）放在第一張圖後面，第一屏留給問題、結論與第一張圖（規格 HS1）
  const g1 = h("div", { class: "grid cot-g1" }), g = h("div", { class: "grid" });
  root.append(g1, g);

  // (a) 合成線（規格 Y → 規格 W → 規格 HS1）：預設四張小圖（各自刻度、共用時間軸）＋金額；疊成一張仍可選
  // 縱軸：store 鍵 cot:yaxis（舊的 cot:mode 不再讀）；看法：store 鍵 cot:look（舊的 cot:view 不再讀，擁有者存過「綜整」）；資料沒有金額鍵時沒有金額那顆鈕、退回 z
  const c1 = card({ title: "大戶在四個市場是賭漲還是賭跌？賭多大？", span: 12,
    sub: "線在 0 上面＝賭漲的錢比較多；在 0 下面＝賭跌的錢比較多。離 0 越遠，賭得越大。" });
  c1.el.classList.add("cot-c1");      // 這張卡自己的債券綠 --cot-bond（app.css）
  const hasUsd = cotHasUsd(S), modes = COT_MODES.filter(([k]) => k !== "usd" || hasUsd);
  const COT_KEYS = { mode: "cot:yaxis", yrs: "cot:range", basis: "cot:basis", view: "cot:look", solo: "cot:solo", events: "cot:events", fed: "cot:fed" };
  const st = { mode: store.get("cot:yaxis", modes[0][0]), yrs: store.get("cot:range", "all"), basis: store.get("cot:basis", "tff"),
    view: store.get("cot:look", "split"), solo: store.get("cot:solo", "all"), events: store.get("cot:events", false) === true, fed: store.get("cot:fed", false) === true, sel: null };
  if (!S.long || !["tff", "long"].includes(st.basis)) st.basis = "tff";
  if (!modes.some(([k]) => k === st.mode)) st.mode = modes[0][0];
  if (!COT_RANGES.some(([k]) => k === st.yrs)) st.yrs = "all";
  if (!COT_VIEWS.some(([k]) => k === st.view)) st.view = "split";
  if (!S.markets.some((m) => m.id === st.solo)) st.solo = "all";
  // 控制列：預設只露「期間」「看法」兩組；縱軸、統計哪一群人與三個開關在「進階」（預設關閉，不跟著圖重畫）
  const ctl = h("div", { class: "cot-ctl cot-ctl-main" }), ctlAdv = h("div", { class: "cot-ctl cot-ctl-adv" }), advX = h("div", { class: "cot-adv-x" });
  const advBox = plainAdvanced(COT_ADV, ctlAdv, advX);
  advBox.classList.add("cot-adv");
  st.advX = advX;
  const plot = h("div", { class: "chart cot-plot" });
  const info = h("div", { class: "tw-info", role: "status", "aria-live": "polite" }, h("p", { class: "muted" }, COT_HINT));
  const grp = (label, key, opts) => h("div", { class: "chips", role: "group", "aria-label": label }, h("span", { class: "lab" }, label),
    ...opts.map(([k, text, more, keep]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === st[key]), "data-g": key, "data-k": k,
      onclick: () => { st.set(key, k); const b = c1.body.querySelector(`.chip[data-g="${key}"][data-k="${k}"]`); if (b) b.focus(); } }, text, more ? h("span", { class: `cot-opt${keep ? " cot-opt-keep" : ""}` }, more) : null)));
  const drawCtl = () => {
    ctl.replaceChildren(grp("期間", "yrs", COT_RANGES), grp("看法", "view", COT_VIEWS));
    ctlAdv.replaceChildren(grp("縱軸", "mode", modes), grp("統計哪一群人", "basis", COT_BASES.filter(([k]) => k === "tff" || S.long)));
  };
  st.set = (key, v) => { st[key] = v; store.set(COT_KEYS[key], v); drawCtl(); plot._render(); };
  drawCtl();
  const ov = S.overlap ? h("div", { class: "cot-seen" }, h("b", {}, "兩個口徑：大型投機客（CFTC 舊口徑「非商業」，1995 起）和對沖基金（Leveraged Funds／Managed Money，2006 起）不是同一群人，兩條線並存、沒有接在一起。"),
    ...S.overlap.text.map((t) => h("div", {}, ...emNums(t)))) : null;
  // 金額怎麼算（規格 W）：後端給的規則、限制、債券拆兩條的說明、來源原文照登，加一張 27 個標的「一口＝多少、用哪個價格」的表
  const U = hasUsd ? S.usd : null, mkName = Object.fromEntries(S.markets.map((m) => [m.id, m.name]));
  const usdHow = U ? [
    h("h4", { class: "cot-h4 cot-usd-h" }, `金額怎麼算（${U.unit || "億美元"}）`),
    h("ul", { class: "tw-notes cot-usd-rules" }, (U.rules || []).map((t) => h("li", {}, t))),
    U.bond_split && U.bond_split.note ? h("p", { class: "cot-usd-split" }, U.bond_split.note) : null,
    h("h4", { class: "cot-h4" }, "讀金額之前要知道"),
    h("ul", { class: "tw-notes cot-usd-caveats" }, (U.caveats || []).map((t) => h("li", {}, t))),
    h("h4", { class: "cot-h4" }, "每個標的一口是多少、用哪個價格"),
    h("div", { class: "tbl-wrap cot-usd-tbl" }, h("table", { class: "data cot-usd-sizes" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", {}, "市場"), h("th", {}, "一口是多少"), h("th", {}, "用哪個價格"))),
      h("tbody", {}, (U.sizes || []).map((x) => h("tr", {}, h("td", { class: "cot-usd-nm" }, x.name), h("td", { class: "cot-usd-mk" }, mkName[x.m] || x.m),
        h("td", { class: "cot-usd-sz", "data-th": String(x.size_text || "").startsWith("一口") ? null : "一口是多少" }, x.size_text), h("td", { "data-th": "用哪個價格" }, x.price_text)))))),   // data-th：手機上每個標的一塊直排時當欄名（app.css）；「一口＝…」自己就說了是什麼，不再加欄名
    U.sources ? h("p", { class: "cot-usd-src" }, U.sources) : null,
    h("h4", { class: "cot-h4" }, "z 分數與淨部位占未平倉")] : [];
  const how = moreBox("這張圖怎麼讀", ...[
    U ? h("p", { class: "cot-usd-note" }, COT_USD_NOTE) : null,
    ...usdHow,
    h("p", {}, "每條線＝一個市場內各標的的平均；z 分數 0＝和自己過去 3 年平均一樣，+1＝比平常多做多一個標準差。灰底＝危機段（段前 4 週到段內低點），底下色帶＝聯準會升／降息循環，點上排標記看說明。"),
    h("p", {}, "淨部位占未平倉（%）＝（多單 − 空單）÷ 未平倉量，同樣是市場內各標的的平均；0＝多單和空單一樣多。"),
    h("p", {}, "線往上代表什麼（各市場怎麼算方向）："),
    h("ul", { class: "tw-notes cot-dirs" }, S.markets.map((m) => h("li", {}, h("b", {}, m.name), `：${m.dir}`))),
    h("p", {}, `z 分數要有 3 年歷史才算，所以對沖基金口徑 ${S.z_first} 才開始${S.long ? `、大型投機客口徑 ${S.long.z_first} 才開始` : ""}；各標的加入的時間不同（Ultra Bond 2010 起），平均的組成會變。`),
    ov].filter(Boolean));   // DOM 的 append(null) 會寫出文字「null」
  how.classList.add("cot-how");
  c1.body.classList.add("cot-c1-b");   // 手機上控制列排到圖下面（app.css），第一屏才看得到圖
  c1.body.append(ctl, plot, advBox, info, how);
  if (S.long) c1.body.append(moreBox("大型投機客口徑的合約與接點", h("ul", { class: "tw-notes" }, S.long.notes.map((t) => h("li", {}, t)))));
  g1.append(c1.el);
  mount(plot, () => { plot._fsig = cotFontSig(); cotChart(plot, S, st, info); });
  // 內文字體是網路字型，可能比圖晚到：圖上的字（0＝…、方向字）是照量到的字寬找不壓線的位置的，字寬變了就重畫一次（沒變就不動，十字線與選的段不受影響）
  if (document.fonts && document.fonts.addEventListener) {
    const onFont = () => {
      if (!plot.isConnected) { document.fonts.removeEventListener("loadingdone", onFont); return; }
      if (plot._render && plot._fsig !== undefined && cotFontSig() !== plot._fsig) plot._render();
    };
    document.fonts.addEventListener("loadingdone", onFont);
  }

  // (b) 標的熱度（規格 HS1）：問句標題、一句結論（原則 2：先講實際方向）、常駐「極端不代表接下來會漲跌」；定義與會議看法對照收進進階
  const c2 = card({ title: "和過去 3 年比，大戶現在對哪些東西特別偏向賭漲或賭跌？", span: 12,
    sub: "點的位置＝和自己過去 3 年比的分數（越靠右越偏賭漲，或賭跌比平常少）；點的顏色和名字下的小字＝現在實際賭漲還是賭跌的多。" });
  c2.body.append(...[cotHeatTake(S), plainKeep(cotKeepTest(T)), cvzHeatBlock(S),   // 圖＋「看全部」＋「這張圖怎麼讀」＋「看數字」（原表 cotHeat）：23v-viz.js
    plainAdvanced("進階：名詞定義、和研究會議看法的對照",
      h("p", { class: "cot-old-sub" }, "淨部位＝多單 − 空單（不含價差部位）；3 年百分位（圖上的分數）≥ 90＝3 年來最偏賭漲的位置（圖上加大圈；「看數字」的表裡加實線框）、≤ 10＝3 年來最偏賭跌的位置（圖上加大圈；表裡加虛線框）；圖上點的顏色是現在實際的方向（金＝賭漲的多、青＝賭跌的多）。資產管理（Asset Manager）只有金融期貨有。"),
      h("p", { class: "note" }, "會議看法對照（只引用檢定，不是建議）：", ...emNums(S.meeting)))].filter(Boolean));
  g.append(c2.el);
  if (typeof hfaggCard === "function") g.append(hfaggCard());   // 對沖基金業整體：Form PF 合計（27-hfagg.js，錨點 #hfagg）

  // (c0) 平時走向（規格 G，放在危機段之前）
  const cn = cotNormal(S);
  if (cn) g.append(cn);

  // (c) 危機段與修正段（規格 G：1995 起、≥30% 與 10～30% 分開；規格 HS1：預設只留一句結論、兩句常駐、一張圖，其餘收進進階）
  const R = S.crisis_rules;
  const c3 = card({ title: "股市大跌的時候，大戶是加碼還是撤退？", span: 12,
    sub: "每一列是一次大跌：○＝大跌前一個月，●＝跌到最低那週；○ 到 ● 往右＝往賭漲那邊移、往左＝往賭跌那邊移。" });
  const CS = S.crisis_summary;
  // 驗收第 2 輪：講的是過去幾次的統計，開頭寫「過去 13 次中型下跌：」而不是「現在：」
  const nBig = (S.crisis || []).filter((c) => c.group === "crisis").length;
  const crTake = CS && CS.n && CS.markets ? plainTakeaway(`${R ? `（每次跌 ${R.corr_dd}～${R.crisis_dd}%）` : ""}從大跌前一個月到最低那週，大戶的部位往賭跌那邊移的次數：`
    + COT_ORDER.filter((id) => CS.markets[id]).map((id) => [id, CS.markets[id]]).sort((a, b) => b[1].n_down - a[1].n_down)
      .map(([id, x]) => `${(S.markets.find((m) => m.id === id) || {}).name || id} ${x.n_down} 次${id === "fx" ? "（往賭外幣跌、美元漲那邊移）" : ""}`).join("、") + "。"
      // 驗收第 3 輪：同一句也交代大危機有幾次（S.crisis 裡 group＝crisis 的段數），它們不在這個次數裡
      + (nBig ? `另外 ${nBig} 次大危機${R ? `（跌 ${R.crisis_dd}% 以上）` : ""}不算在這裡，畫在下圖最上面那一組。` : ""), S.data_until, `過去 ${CS.n} 次中型下跌：`) : null;
  c3.body.append(...[crTake, plainKeep("這是大戶期貨部位的變化，不是價格漲跌。"),
    plainKeep(`只有 ${(S.crisis || []).length} 次，不能拿來預測下一次。`),
    // 驗收第 1 輪：圖上「＊」的意思會改變怎麼比，常駐（原本的完整說明仍在「這張圖怎麼讀」裡）
    (S.crisis || []).some((c) => c.basis === "long") ? plainKeep(`＊＝${S.first.slice(0, 4)} 年以前的大跌，算的是另一群人（所有大額的投機交易人），不要和沒有＊的那幾段比大小。`) : null].filter(Boolean));
  if (R) {
    const cr = S.crisis.filter((c) => c.group === "crisis"), co = S.crisis.filter((c) => c.group === "correction");
    // 2026-11-28（規格 S）：先一張圖（16 段四大市場的起點 → 終點），兩張原表（3 段危機、13 段修正）收進圖下面的「看數字」
    const tabs = h("div", {}, h("h4", { class: "cot-h4" }, `全球性危機（S&P 500 跌 ≥ ${R.crisis_dd}%）：${cr.length} 段`), cotCrisis(S, cr),
      h("h4", { class: "cot-h4" }, `修正（跌 ${R.corr_dd}～${R.crisis_dd}%）：${co.length} 段`), cotCrisis(S, co));
    c3.body.append(cvzCrisisBlock(S, R, tabs),
      plainAdvanced(`進階：怎麼分段、怎麼算、三次大危機並排、每一次大跌的詳細圖（${S.crisis.length} 次）`, ...[
        h("p", { class: "cot-old-sub" }, R.groups),
        h("p", { class: "ces-warn cot-warn" }, h("b", {}, R.table_note)),
        h("ul", { class: "tw-notes cot-rules" }, [R.basis, R.labels, R.pre_why].map((t) => h("li", {}, t))),
        (S.missed || []).length ? h("p", { class: "note" }, "事件庫沒收、所以不在段裡的 ≥ 10% 下跌：" + S.missed.map((x) => `${x.peak}→${x.trough}（−${x.dd}%）`).join("、")) : null,
        cotCompare(S), cotCrSummary(S),
        moreBox("各標的明細（淨部位占未平倉比的變化，個百分點，原始方向）", cotCrisisDetail(S)),
        h("p", { class: "sub" }, R.cuts + " " + R.names), cotCrSegs(S),
        h("p", { class: "note" }, "這是同時發生了什麼的描述，不是因果；同一段裡部位變化也可能是避險或基差交易平倉，不一定是看法改變。" + R.px_note)].filter(Boolean)));
  } else {
    c3.body.append(...[cotCrSummary(S), cotCrisis(S, S.crisis || []), moreBox("各標的明細（淨部位占未平倉比的變化，個百分點，原始方向）", cotCrisisDetail(S)), cotCrSegs(S)].filter(Boolean));
  }
  g.append(c3.el);

  // (d) 檢定（規格 HS1：預設只留一句白話結論＋等級，p 值圖、校正方法、判準與登記後的改動全部收進進階）
  const tested = T.cells.filter((c) => c.p != null).map((c) => c.n);
  const nRange = tested.length ? `${Math.min(...tested)}～${Math.max(...tested)}` : "0";
  const c4 = card({ title: "大戶都擠到同一邊之後，價格會照他們賭的方向走，還是反過來？", span: 12,
    sub: "「擠到同一邊」＝和自己過去 3 年比，分數最高（90 以上）或最低（10 以下）的那一週；之後看 1 個月、3 個月的價格。" });
  c4.body.append(...[cotTestTake(S),
    T.n_raw05 != null && T.expect05 != null ? h("p", { class: "cot-answer-sub" }, `不嚴格算的話有 ${T.n_raw05} 種看起來有效，但純靠運氣本來就會出現大約 ${T.expect05} 種。`) : null,
    plainAdvanced("進階：統計細節（p 值圖、校正方法、事前登記的判準與登記後的改動）",
      h("p", { class: "cot-old-sub" }, `判準 ${T.prereg.registered} 先寫進程式並 commit，之後才對真資料跑（登記後的改動見下方）。極端＝3 年百分位 ≥ ${T.prereg.hi} 或 ≤ ${T.prereg.lo} 的第一週；從部位日 7 天後的第一個收盤起算。`
        + "延續方向平均＝高檔用報酬、低檔用 −報酬，正＝延續、負＝反轉；隨機＝同樣次數的隨機週（區塊平移，4 個事前定好的種子共 2000 次）的 90% 範圍。"),
      h("p", { class: "note" }, `一共比了 ${T.m} 組（${T.n_inst} 個有價格的標的 × 高／低檔 × 4／13 週＋4 個合併格），用 Benjamini–Hochberg（q = 0.10）校正；`
        + `未校正 p ≤ 0.05 的 ${T.n_raw05} 組，純運氣預期約 ${T.expect05} 組。每格只有 ${nRange} 次，樣本少。沒有價格的標的（瑞郎、加幣、墨西哥披索、2 年美債、羅素 2000）沒有檢定。`),
      ...[h("p", { class: "ces-warn cot-warn" }, ...emNums(T.verdict)),
        T.post_reg ? h("p", { class: "note" }, "登記後的改動：" + T.post_reg) : null, cvzTestBlock(S),   // 圖＋看到什麼＋「看數字」（原表 cotTest，點開）：23v-viz.js
        moreBox("判準全文", h("ul", { class: "tw-notes" }, ["signal", "entry_rule", "entry", "exit", "ret", "signed", "stats", "null", "p", "pooled", "multiple", "verdict", "exclude"]
          .map((k) => h("li", {}, T.prereg[k]))))].filter(Boolean))].filter(Boolean));
  g.append(c4.el);

  // 限制與檢定結論的全文（橘色框，89-limfold.js 會收成「先看限制」）：最重要的幾句已經在頁首與各卡常駐，這裡放在頁尾
  g.append(h("div", { class: "span-12 cot-limits ces-warn" },
    h("b", {}, "先看限制："), h("ul", {}, S.limits.map((t) => h("li", {}, t))),
    h("p", { class: "cot-verdict" }, h("b", {}, "檢定結論："), ...emNums(T.verdict))));

  // (e) 標的清單、口徑與來源
  const c5 = card({ title: "這頁看了哪些市場、哪些東西？", span: 12, sub: `四個市場共 ${S.insts.length} 樣東西（標的），代碼、資料期間與檢定用的價格在點開處。` });
  c5.body.append(moreBox(`看全部 ${S.insts.length} 個標的的代碼與資料期間（四大市場分類與標的清單）`, h("div", { class: "tbl-wrap" }, h("table", { class: "data cot-list" },
    h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", {}, "CFTC 代碼"), h("th", {}, "有資料"), h("th", {}, "檢定用價格"))),
    h("tbody", {}, S.markets.flatMap((m) => [h("tr", { class: "cot-grp" }, h("th", { colspan: 4, scope: "colgroup" }, m.name)),
      ...S.insts.filter((x) => x.m === m.id).map((x) => h("tr", {},
        h("td", {}, x.name, h("span", { class: "sub" }, x.who)),
        h("td", {}, x.codes.map((c) => c.code + (c.a || c.b ? `（${c.a || "起"}～${c.b || "今"}）` : "")).join(" → ")),
        h("td", {}, `${x.first}～${x.last}`, h("span", { class: "sub" }, `${x.weeks} 週`)),
        h("td", {}, x.px || h("span", { class: "muted" }, "沒有（不做檢定）"))))]))))),
  moreBox("清單的理由、接點與資料來源", h("ul", { class: "tw-notes" }, S.list_notes.map((t) => h("li", {}, t)),
    h("li", {}, "政府停擺期間的部位日不當事件：" + S.shutdowns.map((x) => `${x.name}（${x.a}～${x.b}）`).join("、") + "。"),
    h("li", {}, S.sources.cot), h("li", {}, S.sources.prices))));
  g.append(c5.el);
});
