"use strict";
/* 分頁：時間軸（2026-12-04 規格 U；12-05 規格 V：②以「段」為單位；12-05 規格 X：改成一眼看得懂的版本；12-10 會議待辦 T2～T6；資料 gfd/longview.py）
   擁有者看了上線版說「還是做得太複雜了」，所以這一版的原則是：一張圖只講一件事、數字先、說明後。
   ① 四大市場：四張小圖（股、債、匯、商品），右上「加線」可以疊上同一市場的其他線。股市預設畫 S&P 500 與台灣加權（那斯達克 100 在加線）；
      債市預設畫美國 10 年與 2 年殖利率（3 個月在加線），上方常駐一行灰字說明殖利率和債券價格反向，可切換「看價格方向」（縱軸上下顛倒）。
   ② 重大事件：25 段下跌的排行長條（預設依占全球 GDP＝名次＝每週討論順序；可切換蒸發市值、跌幅）；點一列展開小卡（6 個數字＋最多 3 個事件），其他明細收在小卡底部「更多」。
   ②½ 一段展開：選一段（預設第 1 名，和 ② 的選取雙向同步），11 個標的各一張小圖畫高點前 6 個月～谷底後 12 個月（月資料）。
   ③ 台股：四張小圖（加權指數、外資買賣超、美元兌新台幣、融資餘額），和 ① 同一條時間軸。
   八張小圖共用同一條月份軸（左右邊界一樣寬，上下對齊）；占全球 GDP 前 10 名的段在每一張圖都畫成灰色直帶（高點 → 谷底），
   ①③ 最上面那張圖的直帶上方標名次；點直帶或名次＝選那一段（和點長條一樣）。滑過任何一張圖，八張圖同一個月出現直線、左上角的數字換成那個月的值。
   規則、限制、來源、資料品質、看數字的表全部收在頁面最下面的「資料來源、規則與限制」。
   資料＝GFD.longview（延後載入鍵 longview；公開版 docs/data/longview.json；結構見 README「時間軸分頁」一節）。
   這個檔案的頂層名稱一律用 lng／LNG 前綴，樣式一律 .lng- 前綴（web/app.css 檔尾）。圖是站內一貫的純 SVG 寫法，沒有圖表函式庫。 */

const LNG_RANGES = [["all", "全部"], ["20", "近 20 年"], ["10", "近 10 年"], ["event", "所選這一段"]];   // 最後一顆選了東西才出現（字跟著選的東西換，見 lngRangeLabel）
/* ② 的排法（2026-12-10 會議：預設改成占全球 GDP＝名次＝每週討論順序；另加跌幅）。記在瀏覽器 lng:rank（換新鍵：舊的 lng:sort 多半存著「蒸發市值」，會蓋掉會議改的預設） */
const LNG_SORTS = [["gdp", "占全球 GDP"], ["loss", "蒸發市值"], ["dd", "跌幅（%）"]];
const LNG_SORT_KEY = "lng:rank";
/* 三種排法各自的缺點（常駐一行灰字；只陳述、不推薦哪一個） */
const LNG_SORT_WEAK = "三種排法各有缺點：蒸發市值會被市值本身變大（含借來的錢）灌水、偏向近年；占全球 GDP 修正了經濟規模，但市值裡仍有槓桿；跌幅只看指數跌了幾 %、不管規模。";
const LNG_BANDN = 10;    // 圖上畫成灰色直帶的段：名次（占全球 GDP）前幾名
const LNG_EVN = 3;       // 小卡上最多列幾個段內事件（其他的在「更多」）
/* 顏色：每個市場的主線用熱錢部位分頁的市場代表色（匯 --s1、債 --s3、股 --s2、商品 --s7）。
   同一張圖的其他線（加線）用 dataviz 的檢查程式（validate_palette，--pairs all）在亮、暗兩套顏色都過關的組合（下面每一組都是原本驗過那組的子集合）；
   那斯達克 100、歐元顏色不夠分，另外用虛線分辨。外資買賣超照全站的漲跌色：買超＝--up（紅）、賣超＝--down（綠）。
   2026-12-10 會議：股市只留美股與台股（日經、恆生、全球股市拿掉）、債市改美國 2 年＋10 年（日本 10 年拿掉）。 */
const LNG_COLOR = {
  equity: { spx: "--s2", twii: "--s10", ndx: "--s11" },
  bond: { us10y: "--s3", us2y: "--s9", us3m: "--s1" },
  fx: { dxy: "--s1", usdjpy: "--s2", usdtwd: "--s9", usdeur: "--s12" },
  commodity: { brent: "--s7", gold: "--s9", copper: "--s2" },
  tw: { twii: "--s10", foreign: "--s2", usdtwd: "--s9", margin_cbc: "--s11", margin_twse: "--s6" },
};
const LNG_DASH = { ndx: "6 3", usdeur: "6 3" };
/* 這兩張圖照資料的 on 預設畫兩條線（股市：S&P 500＋台灣加權；債市：美國 10 年＋2 年）；其他兩張圖仍然只畫主線 */
const LNG_MULTI = { equity: true, bond: true };
/* 債市：殖利率和債券價格反向（2026-12-10 會議：大家把殖利率線當成價格，讀出「股債同向」的錯誤結論） */
const LNG_BOND_NOTE = "債市這裡畫的是殖利率，不是價格：殖利率漲＝債券價格跌。股市跌時殖利率常常下降＝大家搶買債券，債券價格漲。";
const LNG_BOND_AXIS = "殖利率（%）— 線往上＝債券價格跌";
const LNG_BOND_AXIS_INV = "殖利率（%），上下顛倒 — 線往上＝殖利率降＝債券價格漲";
const LNG_BINV_KEY = "lng:binv";     // 「看價格方向」（縱軸上下顛倒）記在瀏覽器
/* 畫面狀態：sel＝被選的段；ev＝點開的事件（段內的，或「其他事件」表裡的）；focus＝「所選…」那顆期間鈕跟著段（ep）還是事件（ev）；
   add＝各圖加上去的線（記在瀏覽器 lng:add）；addOpen＝哪幾張圖的「加線」清單打開著；more＝小卡底部的「更多」開著 */
const LNG_ST = { range: null, sort: null, sel: null, ev: null, focus: "ep", add: null, addOpen: {}, more: false, binv: null, zm: null };

/* ── 數字格式（這個分頁的四捨五入規則都在這裡） ──
   後端給的數字已經四捨五入過：百分比小數 2 位、美元＝十億美元小數 1 位、新台幣＝億元小數 1 位。
   排行榜上的數字小數 1 位（一眼看）；小卡與明細照舊 2 位。用 toFixed 進位（和後端 Python 的 f"{x:,.2f}" 相同），不用 toLocaleString。 */
function lngFix(v, d = 2) {
  if (!fin(v)) return "—";
  const t = Math.abs(v).toFixed(d), k = t.indexOf(".");
  const int = (k < 0 ? t : t.slice(0, k)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return (v < 0 && Number(t) !== 0 ? "−" : "") + int + (k < 0 ? "" : t.slice(k));
}
function lngSg(v, d = 0) {
  if (!fin(v)) return "—";
  return (Number(Math.abs(v).toFixed(d)) === 0 ? "±" : v > 0 ? "+" : "−") + lngFix(Math.abs(v), d);
}
const LNG_F = {
  pct: (v) => (fin(v) ? `${lngFix(v, 2)}%` : "—"),
  sys: (bn) => (fin(bn) ? `${lngFix(bn / 1000, 2)} 兆美元` : "—"),            // 系統估計
  usd: (bn) => (!fin(bn) ? "—" : Math.abs(bn) >= 1000 ? `${lngFix(bn / 1000, 2)} 兆美元` : `${lngFix(bn * 10, 0)} 億美元`),   // 外部估計
  twd: (yi) => (!fin(yi) ? "—" : Math.abs(yi) >= 10000 ? `${lngFix(yi / 10000, 2)} 兆元` : `${lngFix(yi, 0)} 億元`),
  move: (v, unit) => (!fin(v) ? "—" : unit === "bp" ? lngYieldTxt(v / 100) : `${lngSg(v, 2)}%`),
};
/* 殖利率的變動（百分點）→「殖利率降 1.67 個百分點（債券價格漲）」：方向一律寫成殖利率升／降，括號寫債券價格（2026-12-10 會議 T4） */
function lngYieldTxt(pp) {
  if (!fin(pp)) return "—";
  if (Number(Math.abs(pp).toFixed(2)) === 0) return "殖利率幾乎沒變（±0.00 個百分點）";
  return `殖利率${pp > 0 ? "升" : "降"} ${lngFix(Math.abs(pp), 2)} 個百分點（債券價格${pp > 0 ? "跌" : "漲"}）`;
}
const lngVar = (c) => `var(${c})`;
/* Y 軸刻度的寫法：同一條軸只用一種——有刻度到一萬就全部寫成 k（5k／10k／20k），否則照原數字（加千分位） */
function lngAxisFmt(ticks) {
  const big = ticks.some((t) => Math.abs(t) >= 10000);
  return (v) => (v === 0 ? "0" : big ? `${lngFix(v / 1000, Number.isInteger(v / 1000) ? 0 : 1)}k` : Math.abs(v) >= 1000 ? lngFix(v, 0) : fmtAxis(v).replace("-", "−"));
}
/* 日期 → 月份軸上的位置（可以有小數：月中的日子落在兩個月之間；早於起點是負數） */
function lngT(S, iso) {
  const y = Number(iso.slice(0, 4)), m = Number(iso.slice(5, 7)), d = Number(iso.slice(8, 10)) || 1;
  const y0 = Number(S.start.slice(0, 4)), m0 = Number(S.start.slice(5, 7));
  return (y - y0) * 12 + (m - m0) + (d - 1) / new Date(Date.UTC(y, m, 0)).getUTCDate();
}
const lngMi = (S, ym) => (Number(ym.slice(0, 4)) - Number(S.start.slice(0, 4))) * 12 + Number(ym.slice(5, 7)) - Number(S.start.slice(5, 7));
/* 兩個日期差幾個日曆天；日曆天 → 「約 5 週／約 16 個月／約 4 年 7 個月」 */
const lngCal = (a, b) => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 864e5);
function lngDur(days) {
  if (!fin(days)) return "";
  if (days < 60) return `約 ${Math.max(1, Math.round(days / 7))} 週`;
  const mo = Math.round(days / 30.44);
  if (mo < 24) return `約 ${mo} 個月`;
  return mo % 12 ? `約 ${Math.floor(mo / 12)} 年 ${mo % 12} 個月` : `約 ${mo / 12} 年`;
}

/* ── 排行榜與小卡共用的寫法（測試照同樣的規則從 site.json 算期望值） ── */
const LNG_EP = {
  /* 年份區間：高點那年–谷底那年（同一年只寫一次） */
  years: (p) => (p.peak_date.slice(0, 4) === p.trough_date.slice(0, 4) ? p.peak_date.slice(0, 4) : `${p.peak_date.slice(0, 4)}–${p.trough_date.slice(0, 4)}`),
  /* 排行榜上的段名：年份已經另外寫了，段名開頭的「2007～2009 」「2012 年 」「2026-08～2026-11 」拿掉；
     進行中的段旁邊另有「進行中」標記，段名結尾的「（進行中）」也拿掉 */
  short: (p) => {
    const t = String(p.name || "").replace(/^\d{4}(?:-\d{2})?(?:～\d{4}(?:-\d{2})?)?(?:\s*年)?\s+/, "").replace(/\s*（進行中）$/, "");
    return t || p.name;
  },
  /* 小卡標題上的段名：標題旁邊已經有「進行中」標籤，段名結尾的「（進行中）」不再寫一次（2026-12-07；年份照留） */
  title: (p) => String(p.name || "").replace(/\s*（進行中）$/, "") || p.name,
  loss: (p) => (fin(p.loss_bn) ? `${lngFix(p.loss_bn / 1000, 1)} 兆美元` : "—"),
  gdp: (p) => (fin(p.gdp_pct) ? `${lngFix(p.gdp_pct, 1)}%` : "—"),
  dd: (p) => (fin(p.dd_pct) ? `−${lngFix(p.dd_pct, 1)}%` : "—"),
  days: (p) => `${lngFix(p.days, 0)} 個交易日`,
  twYi: (yi) => (fin(yi) ? `${yi > 0 ? "+" : ""}${LNG_F.twd(yi)}` : "—"),
  low: (w) => (!w ? "沒有資料" : w.dd_pct === 0 ? "沒有跌破" : `−${LNG_F.pct(w.dd_pct)}${w.partial ? "（還沒滿 60 日）" : ""}`),
  gap: (e) => (!fin(e.gap_pct) ? "—" : e.gap_pct === 0 ? LNG_F.pct(0) : `−${LNG_F.pct(e.gap_pct)}`),     // 當時離高點（後端給正數＝比高點低）
};

/* ── 小倍數時間軸（①③共用） ──
   cfg：{ S, i0, i1（顯示的月份索引，含頭尾）, panels, bands, lane（最上面那張圖標名次）, evline, label, onPick(id), onAdd(key, on), cross }
   panels[]：{ id, label（市場名）, nm（主線名）, note（口徑）, scale, kind（line／bar）, zero, up／down（圖上標的方向）,
              series[]：{ key, name, color, dash, values, main, on, last（最後有值的月份索引）, fmt(v) }, gaps[], annual[], lead（主線開始前的空白說明） }
   bands[]：{ id, rank, name, t, t2（高點、谷底在月份軸上的位置）, on（被選的段） }
   cross：{ at(i), clear() }——十字線同時畫在 ① 與 ③ 兩組圖上（由分頁統一叫各組的 host._show） */
function lngStack(host, cfg) {
  const S = cfg.S, M = S.months;
  const W = Math.max(280, host.clientWidth || 640), narrow = W < 560;
  const PH = narrow ? 90 : 110, PT = 4, AX = 22;
  const ml = narrow ? 42 : 50, mr = narrow ? 6 : 10, pw = W - ml - mr;     // 左邊界固定：① 和 ③ 兩張卡一樣寬，八張圖的月份才會上下對齊
  const n0 = cfg.i0, n1 = cfg.i1, span = n1 - n0 + 1;
  const X = (t) => ml + ((t - n0) / span) * pw;
  const clampX = (t) => X(Math.max(n0, Math.min(n1 + 1, t)));
  const panels = cfg.panels;
  // 各圖的 Y 範圍與刻度（只看畫面上這段期間、開著的線；刻度最多 3～4 個）
  for (const p of panels) {
    p.live = p.series.filter((s) => s.on);
    let lo = Infinity, hi = -Infinity;
    for (const s of p.live) for (let i = n0; i <= n1; i++) { const v = s.values[i]; if (fin(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    for (const a of p.annual || []) if (a.b >= n0 && a.a <= n1) { lo = Math.min(lo, a.v - a.e); hi = Math.max(hi, a.v + a.e); }
    p.empty = !isFinite(lo);
    if (p.empty) { lo = p.scale === "log" ? 50 : 0; hi = p.scale === "log" ? 200 : 1; }
    if (p.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (p.scale === "log" && lo > 0) {
      if (hi / lo < 1.05) { lo /= 1.05; hi *= 1.05; }
      let ticks = logTicks(lo, hi);
      const lead = (v) => Math.round(v / 10 ** Math.floor(Math.log10(v) + 1e-9));
      const thin = (keep) => { const t2 = ticks.filter(keep); if (t2.length >= 2) ticks = t2; };     // 刻度太多就拿掉 2 開頭、再只留 1 開頭（至少留 2 個）
      if (ticks.length > 4) thin((v) => lead(v) !== 2);
      if (ticks.length > 4) thin((v) => lead(v) === 1);
      if (ticks.length > 4) thin((v, j) => j % 2 === 0);
      const pad = (Math.log(hi) - Math.log(lo)) * 0.06;
      p.fy = Math.log; p.y0 = Math.log(lo) - pad; p.y1 = Math.log(hi) + pad; p.ticks = ticks;
    } else {
      let t = linTicks(lo, hi, 3);
      if (t.ticks.length > 5) t = linTicks(lo, hi, 2);          // 小圖只要 3～5 個刻度
      p.fy = (v) => v; p.y0 = t.min; p.y1 = t.max; p.ticks = t.ticks;
    }
    p.fa = lngAxisFmt(p.ticks);
  }
  // p.invert：縱軸上下顛倒（債市「看價格方向」：數字大的在下面，刻度字照舊寫殖利率）
  const Y = (p, v) => { const fr = (p.fy(v) - p.y0) / ((p.y1 - p.y0) || 1); return PT + (p.invert ? fr : 1 - fr) * PH; };
  // X 軸刻度：全期每 5 年一格；期間短就每年
  const yFirst = Number(M[n0].slice(0, 4)), yLast = Number(M[n1].slice(0, 4));
  const pxY = pw / (span / 12);
  let step = [1, 2, 5, 10].find((s) => s * pxY >= (narrow ? 40 : 52)) || 10;
  if (span > 300) step = Math.max(step, 5);
  const xt = [];
  for (let y = yFirst; y <= yLast + 1; y++) {
    const t = lngMi(S, `${y}-01`);
    if (t < n0 || t > n1 + 1) continue;
    xt.push({ t, label: y % step === 0 ? String(y) : null });
  }
  // 直帶：高點 → 谷底（很短的段至少 2.5px）；名次標在直帶正上方，靠得太近的錯開成最多三排
  const BMIN = 2.5;
  const bands = cfg.bands.filter((b) => fin(b.t) && fin(b.t2) && b.t2 >= n0 && b.t < n1 + 1).map((b) => {
    const x0 = clampX(b.t), x1 = Math.max(clampX(b.t2), x0 + BMIN);
    return { ...b, x0, x1, xc: (x0 + x1) / 2 };
  });
  const LR = narrow ? 7 : 8, LD = LR * 2 + 2;
  const labs = cfg.lane ? bands.slice().sort((a, b) => a.xc - b.xc) : [];
  const lanes = [];
  for (const b of labs) {
    let ln = lanes.findIndex((x) => b.xc - x >= LD);
    if (ln < 0 && lanes.length < 3) ln = lanes.length;
    if (ln < 0) ln = lanes.indexOf(Math.min(...lanes));
    lanes[ln] = b.xc; b.lane = ln;
  }
  const laneH = cfg.lane ? Math.max(1, lanes.length) * LD + 6 : 0;
  const evl = cfg.evline && cfg.evline.t >= n0 && cfg.evline.t < n1 + 1 ? cfg.evline : null;
  const pickAt = (px) => {        // 點在哪一條直帶上（左右各放寬 4px，很窄的帶子也點得到）
    let best = null, bd = Infinity;
    for (const b of bands) if (px >= b.x0 - 4 && px <= b.x1 + 4) { const d = Math.abs(px - b.xc); if (d < bd) { bd = d; best = b; } }
    return best;
  };

  const wrap = h("div", { class: "lng-stack", tabindex: "0", role: "group",
    "aria-label": `${cfg.label}：${M[n0]}～${M[n1]}。左右方向鍵逐月查看，每張圖左上角的數字會換成那個月。` });
  const views = [];
  panels.forEach((p, k) => {
    const top = k === 0 ? laneH : 0;
    const H = top + PT + PH + AX;           // 2026-12-10 擁有者「都要加時間在橫軸」：每張小圖都有自己的年份（以前只有每組最下面那張）
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, class: "lng-svg", role: "img", "data-panel": p.id,
      "aria-label": `${p.label}${p.nm ? `：${p.nm}` : ""}${p.live.length > 1 ? `，另加 ${p.live.filter((s) => !s.main).map((s) => s.name).join("、")}` : ""}` });
    const g = sv("g", { transform: top ? `translate(0,${top})` : null });
    svg.append(g);
    // 名次（只有最上面那張圖）：圓圈在直帶正上方，一條細線連到直帶
    if (top) {
      for (const b of labs) {
        const cy = (lanes.length - 1 - b.lane) * LD + LR + 2;
        svg.append(sv("line", { x1: b.xc, x2: b.xc, y1: cy + LR, y2: top + PT, class: `lng-lab-line${b.on ? " lng-on" : ""}` }));
        const lab = sv("g", { class: `lng-lab${b.on ? " lng-lab-on" : ""}`, tabindex: 0, role: "button", "data-id": b.id, "aria-pressed": String(!!b.on),
          "aria-label": `第 ${b.rank} 名：${b.name}（${b.peak}～${b.trough}）。按 Enter 選這一段` });
        lab.append(sv("title", {}, `第 ${b.rank} 名　${b.name}（${b.peak} → ${b.trough}）`));
        lab.append(sv("circle", { cx: b.xc, cy, r: LR }));
        lab.append(sv("text", { x: b.xc, y: cy + 3.6, "text-anchor": "middle", class: b.on ? "lng-on-fill" : null }, String(b.rank)));
        const pick = (kbd) => {
          cfg.onPick(b.id, kbd);                      // 選一段會讓圖整個重畫：焦點回到同一個名次（不捲動，滑鼠點的會捲到 ② 的小卡）
          const x = host.querySelector(`.lng-lab[data-id="${b.id}"]`);
          if (x) x.focus({ preventScroll: true });
        };
        lab.addEventListener("click", () => pick(false));
        lab.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(true); } });
        svg.append(lab);
      }
    }
    for (const t of xt) if (t.label || step === 1) { const x = X(t.t); g.append(sv("line", { x1: x, x2: x, y1: PT, y2: PT + PH, class: "lng-vgrid" })); }
    for (const t of p.ticks) {
      const y = Y(p, t);
      if (y < PT - 0.5 || y > PT + PH + 0.5) continue;
      g.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, class: p.zero && t === 0 ? "lng-zero" : "lng-grid" }));
      g.append(sv("text", { x: ml - 6, y: y + 3.6, "text-anchor": "end", class: "lng-tk" }, p.fa(t)));
    }
    for (const b of bands) {
      const r = sv("rect", { x: b.x0, y: PT, width: b.x1 - b.x0, height: PH, class: `lng-band${b.on ? " lng-band-on" : ""}`, "data-id": b.id });
      g.append(r);
    }
    for (const gp of p.gaps || []) {
      if (gp.b < n0 || gp.a > n1 || gp.shade === false) continue;
      const x0 = clampX(gp.a), x1 = clampX(gp.b + 1);
      g.append(sv("rect", { x: x0, y: PT, width: Math.max(0, x1 - x0), height: PH, class: "lng-gap" }));
    }
    // 年度估計：跨 12 個月的淡色寬長條（高＝全年合計 ÷ 12，和月資料同一個刻度）＋誤差線；正負號不確定的是虛線空心並標「？」
    for (const a of p.annual || []) {
      if (a.b < n0 || a.a > n1) continue;
      const x0 = clampX(a.a) + 0.5, x1 = clampX(a.b + 1) - 0.5, y0 = Y(p, 0), y1 = Y(p, a.v), xc = (x0 + x1) / 2;
      g.append(sv("rect", { x: x0, y: Math.min(y0, y1), width: Math.max(1, x1 - x0), height: Math.max(1, Math.abs(y1 - y0)),
        class: `lng-est ${a.v >= 0 ? "lng-pos" : "lng-neg"}${a.uncertain ? " lng-est-q" : ""}`, "data-y": String(a.y) }));
      if (a.e > 0 && Math.abs(Y(p, a.v + a.e) - Y(p, a.v - a.e)) >= 3) g.append(sv("line", { x1: xc, x2: xc, y1: Y(p, a.v + a.e), y2: Y(p, a.v - a.e), class: "lng-err" }));
      if (a.uncertain && x1 - x0 >= 6) g.append(sv("text", { x: xc, y: Math.min(y0, y1) - 3, "text-anchor": "middle", class: "lng-q" }, "？"));
    }
    // 資料：長條（正負分兩種顏色）或線
    const slot = pw / span;
    for (const s of p.live) {
      if (p.kind === "bar") {
        const bw = Math.max(0.8, slot - (slot > 5 ? 2 : slot > 2.4 ? 0.7 : 0)), y0 = Y(p, 0);
        let dp = "", dn = "";
        for (let i = n0; i <= n1; i++) {
          const v = s.values[i];
          if (!fin(v)) continue;
          const x = X(i) + (slot - bw) / 2, seg = `M${x.toFixed(1)},${y0.toFixed(1)}V${Y(p, v).toFixed(1)}h${bw.toFixed(2)}V${y0.toFixed(1)}Z`;
          if (v >= 0) dp += seg; else dn += seg;
        }
        if (dp) g.append(sv("path", { d: dp, class: "lng-bars lng-pos", "data-k": s.key }));
        if (dn) g.append(sv("path", { d: dn, class: "lng-bars lng-neg", "data-k": s.key }));
      } else {
        let d = "", pen = false;
        for (let i = n0; i <= n1; i++) {
          const v = s.values[i];
          if (!fin(v)) { pen = false; continue; }
          d += `${pen ? "L" : "M"}${X(i + 0.5).toFixed(1)},${Y(p, v).toFixed(1)}`;
          pen = true;
        }
        if (d) g.append(sv("path", { d, class: `lng-line${s.main ? " lng-main" : ""}`, "data-k": s.key, style: `stroke:${s.color}`, "stroke-dasharray": s.dash || null }));
      }
    }
    // 空白區塊裡的原因（放得下哪一句用哪一句）
    for (const gp of [...(p.gaps || []), ...(p.lead ? [p.lead] : [])]) {
      if (gp.b < n0 || gp.a > n1) continue;
      const x0 = clampX(gp.a), x1 = clampX(gp.b + 1), w = x1 - x0;
      const t = gp.labels.find((x) => vzW(x, 11) <= w - 8);
      if (t) g.append(sv("text", { x: x0 + 4, y: PT + PH - 6, class: "lng-gap-t" }, t));
    }
    // 方向（例：往上＝新台幣貶值）寫在圖上
    if (p.up) g.append(sv("text", { x: ml + 5, y: PT + 12, class: "lng-dir" }, `↑ ${p.up}`));
    if (p.down) g.append(sv("text", { x: ml + 5, y: PT + PH - 5, class: "lng-dir" }, `↓ ${p.down}`));
    if (p.empty) g.append(sv("text", { x: ml + 8, y: PT + PH / 2, class: "lng-gap-t" }, "這段期間沒有資料"));
    if (evl) g.append(sv("line", { x1: X(evl.t), x2: X(evl.t), y1: PT, y2: PT + PH, class: "lng-ev-line", "data-id": evl.id }));
    g.append(sv("line", { x1: ml, x2: ml + pw, y1: PT + PH, y2: PT + PH, class: "lng-axis" }));
    for (const t of xt) {
      const x = X(t.t);
      g.append(sv("line", { x1: x, x2: x, y1: PT + PH, y2: PT + PH + 4, class: "lng-axis" }));
      if (t.label && x <= ml + pw - 8) g.append(sv("text", { x, y: PT + PH + 16, "text-anchor": "middle", class: "lng-yr xtime" }, t.label));
    }
    const xl = sv("line", { x1: 0, x2: 0, y1: PT, y2: PT + PH, class: "lng-x", visibility: "hidden" });
    g.append(xl);
    const dots = p.live.map((s) => { const c = sv("circle", { r: 3.2, class: "lng-dot", style: `fill:${s.color}`, visibility: "hidden" }); if (p.kind !== "bar") g.append(c); return c; });
    const hit = sv("rect", { x: ml, y: PT, width: pw, height: PH, class: "hit" });
    g.append(hit);
    const pxOf = (clientX) => { const r = svg.getBoundingClientRect(); return (clientX - r.left) * (W / (r.width || W)); };
    const idxAt = (px) => Math.max(n0, Math.min(n1, n0 + Math.floor(((px - ml) / pw) * span)));
    hit.addEventListener("pointermove", (e) => {
      const px = pxOf(e.clientX);
      hit.style.cursor = pickAt(px) ? "pointer" : "crosshair";
      if (e.pointerType !== "touch") cfg.cross.at(idxAt(px));
    });
    hit.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") cfg.cross.clear(); });
    hit.addEventListener("click", (e) => {
      const px = pxOf(e.clientX), b = pickAt(px);
      if (b) { cfg.onPick(b.id, false); return; }
      cfg.cross.at(idxAt(px));                       // 手機：點一下＝把直線放在那個月
    });
    // 這張圖的標題列（HTML，放在圖上面）：市場名＋主線名＋數字；右上「加線」
    const head = lngPanelHead(p, cfg, host);
    // p.pre：常駐在這張圖上方的一行灰字（債市：畫的是殖利率、和價格反向）
    const box = h("div", { class: "lng-panel", "data-panel": p.id }, p.pre ? h("p", { class: "lng-gray lng-pre" }, p.pre) : null, head.el, svg);
    wrap.append(box);
    views.push({ p, head, xl, dots });
  });
  let cur = null;
  function show(i) {         // i＝null：回到各條線最新的值
    cur = i;
    for (const v of views) {
      v.head.show(i);
      if (i == null) { v.xl.setAttribute("visibility", "hidden"); v.dots.forEach((c) => c.setAttribute("visibility", "hidden")); continue; }
      const x = X(i + 0.5);
      v.xl.setAttribute("x1", x); v.xl.setAttribute("x2", x); v.xl.setAttribute("visibility", i >= n0 && i <= n1 ? "visible" : "hidden");
      v.p.live.forEach((s, j) => {
        const c = v.dots[j], val = s.values[i];
        if (!fin(val) || v.p.kind === "bar" || i < n0 || i > n1) { c.setAttribute("visibility", "hidden"); return; }
        c.setAttribute("cx", x); c.setAttribute("cy", Y(v.p, val)); c.setAttribute("visibility", "visible");
      });
    }
  }
  wrap.addEventListener("keydown", (e) => {
    if (e.target !== wrap) return;
    const keys = { ArrowLeft: -1, ArrowRight: 1, PageUp: -12, PageDown: 12, Home: -1e9, End: 1e9 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    cfg.cross.at(Math.max(n0, Math.min(n1, (cur ?? n1) + keys[e.key])));
  });
  wrap.addEventListener("blur", (e) => { if (e.target === wrap) cfg.cross.clear(); });
  host.replaceChildren(wrap);
  host.dataset.i0 = String(n0); host.dataset.i1 = String(n1);
  host._show = show;
  host._cur = () => cur;
}

/* 一張小圖的標題列：左邊「股市　S&P 500　最新 2026-11 …　1990-01＝100，對數軸」；右邊「加線」（同一張圖有其他線才有） */
function lngPanelHead(p, cfg, host) {
  const main = p.series.find((s) => s.main) || p.series[0];
  const extras = p.series.filter((s) => !s.main);
  const mon = h("span", { class: "lng-p-m" }), val = h("b", { class: "lng-p-n" });
  const vbox = h("span", { class: "lng-p-v", "data-k": main.key }, mon, " ", val);
  const t = h("div", { class: "lng-p-t" },
    h("span", { class: "lng-p-mk" }, p.label), p.nm ? h("span", { class: "lng-p-nm" }, p.nm) : null, vbox,
    p.note ? h("span", { class: "lng-p-note" }, p.note) : null, p.hint ? h("span", { class: "lng-p-hint" }, p.hint) : null);
  const on = extras.filter((s) => s.on);
  const open = !!LNG_ST.addOpen[p.id];
  let addBtn = null, list = null;
  if (extras.length) {
    addBtn = h("button", { class: "tool lng-add", type: "button", "aria-expanded": String(open), "data-panel": p.id,
      onclick: () => {
        LNG_ST.addOpen[p.id] = !LNG_ST.addOpen[p.id];
        host._render();
        const b = host.querySelector(`.lng-add[data-panel="${p.id}"]`);
        if (b) b.focus();
      } }, on.length ? `加線（${on.length}）` : "加線", h("span", { class: "lng-caret", "aria-hidden": "true" }, open ? "▴" : "▾"));
    list = open ? h("div", { class: "lng-add-l", role: "group", "aria-label": `${p.label}：加上其他線` }, extras.map((s) => h("button", {
      class: "chip lng-add-c", type: "button", "aria-pressed": String(!!s.on), "data-k": s.key,
      onclick: () => {
        cfg.onAdd(s.key, !s.on);
        host._render();
        const b = host.querySelector(`.lng-add-c[data-k="${s.key}"]`);
        if (b) b.focus();
      } }, h("i", { class: `lng-sw${s.dash ? " lng-sw-dash" : ""}`, style: `--c:${s.color}`, "aria-hidden": "true" }), s.name))) : null;
  }
  const xs = on.map((s) => {
    const n = h("b", {});
    return { s, n, el: h("span", { class: "lng-p-xi", "data-k": s.key }, h("i", { class: `lng-sw${s.dash ? " lng-sw-dash" : ""}`, style: `--c:${s.color}`, "aria-hidden": "true" }), s.name, " ", n) };
  });
  const xrow = xs.length ? h("div", { class: "lng-p-x" }, xs.map((x) => x.el)) : null;
  const M = cfg.S.months;
  function show(i) {
    const k = i == null ? main.last : i;
    mon.textContent = i == null ? `最新 ${M[k] || "—"}` : M[i];
    val.textContent = lngPanelVal(p, main, k);
    // 加上去的線：最新值是它自己最後有值的月份（和主線不同月時寫出月份）
    for (const x of xs) x.n.textContent = i == null ? `${x.s.fmt(x.s.values[x.s.last])}${x.s.last !== main.last ? `（${M[x.s.last] || "—"}）` : ""}` : x.s.fmt(x.s.values[i]);
  }
  show(null);
  const tools = p.tools ? p.tools(host) : null;
  return { el: h("div", { class: "lng-p-h" }, h("div", { class: "lng-p-row" }, t, addBtn), tools ? h("div", { class: "lng-p-tl" }, tools) : null, list, xrow), show };
}
/* 主線在第 k 個月要顯示的字：有值＝格式化的值；外資在年度估計的年份＝那一年的推估；其他沒有值的月份寫原因 */
function lngPanelVal(p, s, k) {
  const v = s.values[k];
  if (fin(v)) return s.fmt(v);
  const a = (p.annual || []).find((x) => k >= x.a && k <= x.b);
  if (a) return a.text;
  const g = [...(p.gaps || []), ...(p.lead ? [p.lead] : [])].find((x) => k >= x.a && k <= x.b);
  return g ? `—（${g.tip}）` : "—";
}

/* ── 資料 → 小圖 ── */
/* 一條線開不開：使用者在「加線」動過的照使用者（記在 lng:add，true／false）；沒動過的照預設（dflt） */
function lngAdd(key, dflt) { const a = LNG_ST.add || {}; return key in a ? !!a[key] : !!dflt; }
function lngMarketPanels(S) {
  return S.markets.map((mk) => {
    const main = mk.series[0], bond = mk.id === "bond", inv = bond && !!LNG_ST.binv;
    const up = (String(mk.title || "").match(/往上＝([^，。]+)/) || [])[1] || null;
    const p = {
      id: mk.id, label: mk.name, nm: main.name, note: bond ? (inv ? LNG_BOND_AXIS_INV : LNG_BOND_AXIS) : String(mk.title || "").replace(/^[^：]*：/, ""), scale: mk.scale, kind: "line",
      up: inv ? "殖利率降＝債券價格漲" : up, invert: inv,
      series: mk.series.map((s) => {
        const key = `${mk.id}.${s.id}`, own = mk.mode === "index" && s.base_month && s.base_month !== main.base_month;
        return { key, name: own ? `${s.name}（${s.base_month}＝100）` : bond ? `${s.name}殖利率` : s.name, main: s === main, color: lngVar((LNG_COLOR[mk.id] || {})[s.id] || "--s12"), dash: LNG_DASH[s.id] || null,
          values: mk.mode === "index" ? s.index : s.values, on: s === main || lngAdd(key, LNG_MULTI[mk.id] && s.on), last: s.last ? lngMi(S, s.last) : S.months.length - 1,
          fmt: (v) => (!fin(v) ? "—" : mk.mode === "index" ? lngFix(v, 1) : `${lngFix(v, 2)}${s.unit === "%" ? "%" : ` ${s.unit}`}`) };
      }),
    };
    if (bond) {
      p.nm = `${main.name}殖利率`;
      p.pre = LNG_BOND_NOTE;
      // 切換：看殖利率（預設）／看價格方向（縱軸上下顛倒，不是換算成價格）
      p.tools = (host) => h("div", { class: "chips lng-binv", role: "group", "aria-label": "債市：看殖利率或看債券價格的方向" },
        [["y", "看殖利率"], ["p", "看價格方向"]].map(([v, lab]) => h("button", { class: "chip", type: "button", "data-v": v, "aria-pressed": String((v === "p") === inv),
          title: v === "p" ? "把縱軸上下顛倒：線往上＝殖利率降＝債券價格漲（刻度字仍是殖利率）" : "線往上＝殖利率升＝債券價格跌",
          onclick: () => {
            LNG_ST.binv = v === "p"; store.set(LNG_BINV_KEY, LNG_ST.binv);
            host._render();
            const b = host.querySelector(`.lng-binv .chip[data-v="${v}"]`);
            if (b) b.focus();
          } }, lab)));
    }
    return p;
  });
}
function lngTwPanels(S) {
  return S.tw.rows.map((row) => {
    const main = row.id === "margin" ? (row.series.find((s) => s.id === "margin_twse") || row.series[0]) : row.series[0];
    const nm = main.name.includes(row.name) ? null : main.name;
    const p = { id: `tw-${row.id}`, label: row.name, nm, scale: row.scale, kind: row.kind, zero: row.kind === "bar",
      note: [main.basis, row.unit, row.scale === "log" ? "對數軸" : null, row.kind === "bar" ? "紅＝買超、綠＝賣超" : null].filter(Boolean).join("・"),
      up: row.id === "fx" ? "新台幣貶值" : null, down: row.id === "fx" ? "新台幣升值" : null };
    const fmt = row.kind === "bar" ? (v) => (fin(v) ? lngSg(v, 0) : "—") : row.id === "fx" ? (v) => lngFix(v, 2) : (v) => lngFix(v, 0);
    p.series = row.series.map((s) => {
      const key = `tw.${s.id}`;
      return { key, name: s.name, main: s === main, color: lngVar(LNG_COLOR.tw[s.id] || "--s12"), dash: null, values: s.values,
        on: s === main || lngAdd(key), last: s.last ? lngMi(S, s.last) : S.months.length - 1, fmt };
    });
    const ann = row.annual || [];
    if (ann.length) {
      // 年度估計畫成「全年合計 ÷ 12」：和月資料同一個刻度（面積＝全年合計），不另外開一張圖
      p.annual = ann.map((a) => ({ y: a.y, a: lngMi(S, `${a.y}-01`), b: lngMi(S, `${a.y}-12`), v: a.net / 12, e: a.err / 12, uncertain: !!a.sign_uncertain,
        text: `${a.y} 年推估：平均每月 ${lngSg(a.net / 12, 0)}（全年 ${lngSg(a.net, 0)}，誤差上限 ±${lngFix(a.err, 0)}${a.sign_uncertain ? "；正負號不確定" : ""}）` }));
      p.note += `・${ann[0].y}～${ann[ann.length - 1].y} 淡色寬條＝年度推估換成每月平均${ann.some((a) => a.sign_uncertain) ? "（「？」＝正負號不確定）" : ""}`;
      p.hint = `${ann[0].y}～${ann[ann.length - 1].y} 只有年度推估、金額小，滑過（手機：點）看數字`;     // 全期圖上那幾年幾乎是平的
    }
    p.gaps = (row.gaps || []).map((g) => {
      const a = lngMi(S, g.from), b = lngMi(S, g.to);
      const hasAnn = (p.annual || []).some((x) => x.b >= a && x.a <= b);
      const labels = /還沒有開放/.test(g.why) ? [`${g.from.slice(0, 4)} 年尚未開放`, "尚未開放"] : hasAnn ? [] : [g.why.split(/[：。]/)[0], "沒有資料"];
      // 年度估計蓋不到的月份（例：年度估計之後、月資料開始之前）寫沒有資料，邊界由資料決定
      const lastAnn = Math.max(...(p.annual || []).map((x) => x.y)), nextM = S.months[b + 1];
      const tip = hasAnn ? `沒有資料：${nextM ? `月資料從 ${nextM} 起，` : ""}年度估計到 ${lastAnn} 年` : /還沒有開放/.test(g.why) ? "尚未開放" : "沒有資料";
      return { a, b, why: g.why, labels, tip, shade: !hasAnn };     // 年度估計蓋得到的期間不塗底色（那裡有淡色寬條）
    });
    // 主線開始之前（例：證交所融資 2000-12 起）：寫出從哪個月開始、更早的在「加線」
    const f = main.first ? lngMi(S, main.first) : 0;
    if (f > 0 && !p.gaps.length) {
      const more = row.series.some((s) => s !== main && s.first && s.first < main.first);
      const short = main.name.replace(/（[^）]*）$/, "");
      p.lead = { a: 0, b: f - 1, tip: `${short}從 ${main.first} 起`,
        labels: [`${short}從 ${main.first} 起${more ? "；更早的在「加線」" : ""}`, `${main.first} 起`] };
    }
    return p;
  });
}
/* 灰色直帶：名次（占全球 GDP）前 LNG_BANDN 名的段（高點早於月份軸起點的段由 lngStack 濾掉）；被選的段不在前 10 名也畫，並換成強調色 */
function lngBands(S, selId) {
  const out = S.events.episodes.filter((p) => p.rank <= LNG_BANDN || p.id === selId);
  return out.map((p) => ({ id: p.id, rank: p.rank, name: p.name, peak: p.peak_date, trough: p.trough_date, t: lngT(S, p.peak_date), t2: lngT(S, p.trough_date), on: p.id === selId }));
}
/* 目前的期間 → 月份索引（含頭尾）。「所選…」＝起點那個月往前 12 個月～終點那個月往後 24 個月：
   段的起點是高點、終點是谷底；事件的起點和終點都是事件日。f＝{ t, t2 }（月份軸上的位置）或 null */
function lngRange(S, f) {
  const n = S.months.length;
  if (LNG_ST.range === "event" && f && f.t >= 0 && f.t < n) return [Math.max(0, Math.floor(f.t) - 12), Math.min(n - 1, Math.floor(Math.min(n - 1, f.t2)) + 24)];
  if (LNG_ST.range === "20" || LNG_ST.range === "10") return [Math.max(0, n - Number(LNG_ST.range) * 12), n - 1];
  return [0, n - 1];
}
const lngRangeLabel = (f) => (!f || f.kind === "ep" ? "所選這一段" : "所選事件前後");

/* ── ② 明細共用的小塊 ── */
/* 四大市場同期變動（段與事件共用欄位定義 E.moves；mv＝那一段或那個事件的 moves） */
/* 殖利率（單位 bp）寫「升／降 x 個百分點（債券價格跌／漲）」（名稱已經是「…殖利率」，不再重複），紅綠跟著債券價格（紅綠只用在價格漲跌），不畫箭頭 */
function lngMoves(E, mv) {
  mv = mv || {};
  return h("div", { class: "lng-moves" }, E.moves.map((m) => {
    const v = mv[m.id], bp = m.unit === "bp";
    return h("div", { class: "lng-move", "data-m": m.id, title: (mv.why || {})[m.id] || null },
      h("span", {}, m.name), !fin(v) ? h("b", { class: "flat" }, "—")
        : bp ? h("b", { class: `${dirClass(-v)} lng-mv-y`, "data-f": "mv" }, LNG_F.move(v, m.unit).replace(/^殖利率/, ""))
          : h("b", { class: dirClass(v), "data-f": "mv" }, `${arrow(v)} ${LNG_F.move(v, m.unit)}`.trim()),
      !fin(v) && (mv.why || {})[m.id] ? h("span", { class: "sub" }, mv.why[m.id]) : null);
  }));
}
/* 外部估計清單：金額一定和範圍、出處等級放在一起；byEv 有給時（段的清單）每筆多寫它原本是哪個事件的估計 */
function lngExtList(list, byEv) {
  return h("ul", { class: "lng-ext" }, list.map((x) => h("li", {},
    h("b", {}, fin(x.usd_bn) ? LNG_F.usd(x.usd_bn) : "沒有金額"),
    x.range_bn ? h("span", { class: "sub" }, `（${LNG_F.usd(x.range_bn[0])}～${LNG_F.usd(x.range_bn[1])}）`) : null,
    h("span", { class: "tag" }, `範圍：${x.scope_label || "見說明"}`),
    h("span", { class: "tag" }, `出處等級：${x.quality_label || x.source_quality || "—"}`),
    byEv && byEv[x.event] ? h("span", { class: "tag" }, `原本是「${byEv[x.event].name}」的估計`) : null,
    h("p", {}, x.what),
    h("p", { class: "lng-ext-s" }, x.period ? `統計期間：${x.period}。` : x.as_of ? `資料日期：${x.as_of}。` : "", "出處：",
      x.url ? h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.source) : x.source),
    x.quote ? h("q", {}, x.quote) : null)));
}
const lngCalcList = (calc, lab) => {
  const keys = Object.keys(lab).filter((k) => (calc || {})[k]);
  return keys.length ? [h("h5", { class: "sub-h" }, "這些數字怎麼來的（來源與算式）"), h("ul", { class: "lng-calc" }, keys.map((k) => h("li", {}, h("b", {}, `${lab[k]}：`), calc[k])))] : [];
};

/* ── ② 事件明細（事件自己從事件日起算的兩個窗；算法沒有動） ── */
function lngWinTable(e, tw) {
  const src = tw ? e.tw : e, w = src.w60, t = src.trough;
  if (!w || !t) return null;
  const amt = (o) => (tw ? LNG_F.twd(o.loss_yi) : LNG_F.sys(o.loss_bn));
  const day = (d, n) => (d ? [h("span", { class: "lng-nw" }, d), h("span", { class: "sub" }, `第 ${n} 個交易日`)] : "沒有跌破");
  const back = t.dd_pct === 0 ? "沒有跌破事件前收盤" : t.recovered ? ["已收回", h("span", { class: "sub" }, `${t.recover_date}・第 ${t.recover_day} 個交易日`)]
    : t.capped ? "看滿 3 年（756 個交易日）都沒有收回" : t.open ? "尚未收回，數字之後還會變" : "—";
  const p = tw ? "tw-" : "";
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-win" },
    h("thead", {}, h("tr", {}, h("th", {}, tw ? "台股（加權指數）" : `全球股市（${e.index_name}）`), h("th", { class: "n" }, "60 日內"), h("th", { class: "n" }, "到谷底"))),
    h("tbody", {},
      h("tr", {}, h("td", {}, "跌幅"), h("td", { class: "n", "data-f": `${p}w-dd` }, LNG_F.pct(w.dd_pct)), h("td", { class: "n", "data-f": `${p}t-dd` }, LNG_F.pct(t.dd_pct))),
      h("tr", {}, h("td", {}, "影響市值"), h("td", { class: "n", "data-f": `${p}w-loss` }, amt(w)), h("td", { class: "n", "data-f": `${p}t-loss` }, amt(t))),
      tw ? null : h("tr", {}, h("td", {}, "占全球 GDP"), h("td", { class: "n", "data-f": "w-gdp" }, LNG_F.pct(w.gdp_pct)), h("td", { class: "n", "data-f": "t-gdp" }, LNG_F.pct(t.gdp_pct))),
      h("tr", {}, h("td", {}, "最低收盤日"), h("td", { class: "n" }, day(w.low_date, w.day)), h("td", { class: "n" }, day(t.date, t.day))),
      h("tr", {}, h("td", {}, "有沒有收回"), h("td", { class: "n lng-wrap" }, w.partial ? "事件後還沒滿 60 個交易日" : h("span", { class: "sub" }, "只看 60 個交易日")), h("td", { class: "n lng-wrap" }, back)))));
}
/* act：{ ep（所在的段，沒有就是 null）, close(), goAxisEv(id) } */
function lngDetail(S, e, act) {
  const E = S.events, t = e.trough || {}, w = e.w60 || {};
  const t0 = lngT(S, e.date), inAxis = t0 >= 0 && t0 < S.months.length;
  const box = h("div", { class: "lng-detail lng-evd", "data-id": e.id });
  box.append(h("div", { class: "lng-d-h" },
    h("h4", {}, e.name),
    h("span", { class: "sub" }, `${e.date}${e.approx ? "（概略日）" : ""}・${e.cat_name}・用的指數：${e.index_name}`)));
  box.append(h("p", { class: "lng-d-note lng-evd-lead" }, act.ep
    ? `下面是這個事件自己的數字，一律從事件日起算；和「${act.ep.name}」這一段從高點起算的數字不是同一件事，排名不用它們。${inAxis ? "時間軸上的虛線＝這個事件的日期。" : ""}`
    : `這個事件的事件日不在任何一段的「高點前 ${E.params.ep_lead_days} 天～谷底」之內，所以不排名。${!fin(e.gap_pct) ? "" : e.gap_pct === 0 ? "事件前一個收盤就是當時的最高點。" : `事件前一個收盤比先前的最高點低 ${LNG_F.pct(e.gap_pct)}。`}下面的數字一律從事件日起算。`));
  if (e.note) box.append(h("p", { class: "lng-d-note" }, e.note));
  if (e.src === "extra" && e.url) box.append(h("p", { class: "lng-d-src" }, "事件出處（補充事件）：", h("a", { href: e.url, target: "_blank", rel: "noopener" }, "原文"),
    `　等級 ${E.quality_label[e.source_quality] || e.source_quality || "—"}`, e.quote ? h("q", {}, e.quote) : null));
  box.append(h("div", { class: "lng-d-act" },
    act.ep ? null : inAxis ? h("button", { class: "tool lng-go lng-go-ev", type: "button", onclick: () => act.goAxisEv(e.id) }, "在時間軸上看（事件前 1 年～後 2 年）")
      : h("span", { class: "lng-d-na" }, `這個事件早於 ${S.start}，時間軸從 ${S.start.slice(0, 4)} 年開始，標不出來。`),
    e.has_table ? h("button", { class: "tool lng-open", type: "button",
      onclick: () => { window.cesSel = e.id; window.gotoTab("scenario", () => { window.scView = "casestudy"; }); } }, "打開研究表（事件研究）") : null,
    h("button", { class: "tool lng-close", type: "button", onclick: () => act.close() }, "收起這個事件")));
  if (!e.ok) { box.append(h("p", { class: "lng-d-na" }, `全球股市的數字算不出來：${e.why || ""}`)); return box; }
  box.append(statTiles([
    { label: "事件前全球股市市值", value: h("span", { "data-f": "cap" }, LNG_F.sys(e.cap_pre_bn)), sub: `事件前收盤 ${e.pre_date}` },
    { label: "影響市值（事件日起，到谷底）", value: LNG_F.sys(t.loss_bn), sub: `跌 ${LNG_F.pct(t.dd_pct)}・占全球 GDP ${LNG_F.pct(t.gdp_pct)}`, tone: "ok" },
    { label: "影響市值（事件日起 60 日內）", value: LNG_F.sys(w.loss_bn), sub: `跌 ${LNG_F.pct(w.dd_pct)}・占全球 GDP ${LNG_F.pct(w.gdp_pct)}` },
    { label: "台股影響市值（事件日起，到谷底）", value: e.tw && e.tw.ok ? LNG_F.twd(e.tw.trough.loss_yi) : "—", sub: e.tw && e.tw.ok ? `加權指數跌 ${LNG_F.pct(e.tw.trough.dd_pct)}` : (e.tw || {}).why || "" },
  ]));
  if (e.why) box.append(h("p", { class: "lng-d-na" }, e.why));
  if (t.open) box.append(h("p", { class: "lng-d-note lng-open-note" }, h("span", { class: "pill pill-warn" }, "還會變"), " 這個事件還沒收回到事件前的水準，也還沒看滿 3 年：到谷底的數字之後還會變。"));
  const two = h("div", { class: "lng-two" }, lngWinTable(e, false));
  if (e.tw && e.tw.ok) two.append(h("div", {}, lngWinTable(e, true), h("p", { class: "note" }, `事件前台股市值 ${LNG_F.twd(e.tw.cap_pre_yi)}（事件前收盤 ${e.tw.pre_date}）。`)));
  else two.append(h("p", { class: "lng-d-na" }, `台股：${(e.tw || {}).why || "算不出來"}`));
  box.append(two);
  box.append(h("h5", { class: "sub-h" }, `四大市場同期變動（事件後第 ${E.params.win} 個交易日的收盤，相對事件前收盤）`), lngMoves(E, e.moves));
  if ((e.ext || []).length) box.append(h("h5", { class: "sub-h" }, `外部估計 ${e.ext.length} 筆（統計期間與範圍各不相同，只能並列參考，不能和系統估計直接比）`), lngExtList(e.ext, null));
  else box.append(h("p", { class: "lng-d-na" }, "外部估計：沒有查到。"));
  box.append(...lngCalcList(e.calc, { cap: "事件前全球市值", w60: "60 日內", trough: "到谷底", gdp: "占全球 GDP", tw: "台股" }));
  if ((E.rules_event || []).length) box.append(moreBox(`事件明細怎麼算的（${E.rules_event.length} 條規則）`, h("ul", { class: "lng-notes" }, E.rules_event.map((x) => h("li", {}, x)))));
  return box;
}
/* 事件表（段內事件表與「其他事件」表共用同一種列）：cols＝後幾欄 [{ k, label, sub, cell(e, x) }]；rows＝[{ e, x }]（x＝段內事件的 before／after，其他事件沒有）
   點一列在下面展開事件明細（openId＝目前點開的事件） */
function lngEvTable(S, kind, cols, rows, openId, act) {
  const body = h("tbody", {});
  for (const { e, x } of rows) {
    const on = e.id === openId;
    body.append(h("tr", { class: `lng-evt-r${on ? " lng-on" : ""}`, "data-id": e.id, onclick: (ev) => { if (!ev.target.closest("a")) act.openEvent(e.id); } },
      h("td", { class: "lng-e-dt" }, e.date, e.approx ? h("span", { class: "sub" }, "概略日") : null),
      h("td", { class: "lng-e-nm" }, h("button", { class: "rowbtn", type: "button", "aria-expanded": String(on) }, e.name)),
      h("td", { class: "lng-e-cat" }, e.cat_name),
      cols.map((c) => h("td", { class: `n lng-e-v lng-e-${c.k}`, "data-l": c.label, "data-f": c.k }, c.cell(e, x)))));
    if (on) body.append(h("tr", { class: "lng-evdet" }, h("td", { colspan: 3 + cols.length }, lngDetail(S, e, act.detail(e)))));
  }
  return h("div", { class: "tbl-wrap" }, h("table", { class: `data lng-evt lng-${kind}` },
    h("thead", {}, h("tr", {}, h("th", {}, "日期"), h("th", {}, "事件"), h("th", {}, "類別"),
      cols.map((c) => h("th", { class: "n" }, c.label, c.sub ? h("span", { class: "sub" }, c.sub) : null)))), body));
}

/* ── ② 一段的小卡：6 個數字＋最多 3 個事件＋兩顆鈕；其他明細收在底部「更多」 ──
   act：{ byEv, inAxis（高點在不在月份軸上）, goAxis(id), select(id), openEvent(id), detail(e), evOpen, onMore(open) } */
function lngEpCard(S, p, act) {
  const E = S.events, byEv = act.byEv, tw = p.tw || {};
  const box = h("div", { class: "lng-epc lng-detail lng-epd", "data-id": p.id, role: "region", "aria-label": `第 ${p.rank} 名 ${p.name}` });
  box.append(h("div", { class: "lng-d-h" },
    h("h4", {}, `第 ${p.rank} 名　${LNG_EP.title(p)}`),
    p.depth ? h("span", { class: "tag sec lng-nest", title: (p.calc || {}).nest || null }, "前一段回升途中") : null,
    p.open ? h("span", { class: "pill pill-warn" }, "進行中") : null));
  if (p.open) box.append(h("p", { class: "lng-d-note lng-open-note" }, "這一段還在進行中：全球股市還沒回到高點，谷底只是到目前為止的最低點，跌幅、蒸發市值、名次與名稱之後都還會變。"));
  box.append(statTiles([
    { label: "高點 → 谷底", value: h("span", { "data-p": "period" }, `${p.peak_date} → ${p.trough_date}`), sub: `用的指數：${p.index_name}` },
    { label: "跌幅", value: h("span", { "data-p": "dd" }, `−${LNG_F.pct(p.dd_pct)}`), sub: "全球股市，高點 → 谷底" },
    { label: "蒸發市值", value: h("span", { "data-p": "loss" }, LNG_F.sys(p.loss_bn)), sub: `高點那天的全球股市市值 ${LNG_F.sys(p.cap_peak_bn)} × 跌幅`, tone: "ok" },
    { label: "占全球 GDP", value: h("span", { "data-p": "gdp" }, LNG_F.pct(p.gdp_pct)), sub: fin(p.gdp_year) ? `${p.gdp_year} 年全球 GDP` : "" },
    { label: "跌了多久", value: h("span", { "data-p": "days" }, LNG_EP.days(p)), sub: `${lngDur(p.cal_days)}${p.recovered ? `・${p.recover_date} 收回高點` : "・還沒收回"}` },
    { label: "台股同期（加權指數）", value: h("span", { "data-p": "tw-chg" }, tw.ok && fin(tw.chg_pct) ? `${lngSg(tw.chg_pct, 2)}%` : "—"),
      sub: tw.ok ? `${tw.peak_date} → ${tw.trough_date}` : (tw.why || "沒有資料") },
  ]));
  if (p.why) box.append(h("p", { class: "lng-d-na" }, p.why));
  // 段內事件：最多 LNG_EVN 個（日期＋名稱），其他的在「更多」
  const evs = p.events.map((x) => ({ x, e: byEv[x.id] })).filter((r) => r.e);
  box.append(h("h5", { class: "sub-h lng-epc-evh" }, evs.length ? `這一段裡的事件（${evs.length} 個）` : "這一段裡的事件"),
    evs.length ? h("ul", { class: "lng-epc-ev" }, evs.slice(0, LNG_EVN).map(({ x, e }) => h("li", { "data-id": e.id },
      h("span", { class: "lng-epc-dt" }, e.date), h("span", {}, e.name), x.lead_in ? h("span", { class: "pill pill-neutral" }, "高點之前") : null)))
      : h("p", { class: "lng-d-na lng-noev" }, `事件庫裡沒有事件的日期落在這一段（高點前 ${E.params.ep_lead_days} 天～谷底日）。`),
    evs.length > LNG_EVN ? h("p", { class: "lng-d-note lng-epc-more" }, `另外 ${evs.length - LNG_EVN} 個在下面「更多」的事件表裡。`) : "");
  box.append(h("div", { class: "lng-d-act" },
    act.inAxis ? h("button", { class: "tool lng-go", type: "button", onclick: () => act.goAxis(p.id) }, "在時間軸上看")
      : h("span", { class: "lng-d-na" }, `這一段的高點早於 ${S.start}，時間軸從 ${S.start.slice(0, 4)} 年開始，標不出來。`),
    h("button", { class: "tool lng-unsel", type: "button", onclick: () => act.select(null) }, "收起")));
  const more = moreBox("更多：四大市場同期、完整的段內事件、外部估計、怎麼算的", ...lngEpMore(S, p, act));
  more.classList.add("lng-epc-x");
  more.open = !!act.moreOpen;
  more.addEventListener("toggle", () => act.onMore(more.open));
  box.append(more);
  return box;
}
function lngEpMore(S, p, act) {
  const E = S.events, byEv = act.byEv, tw = p.tw || {}, out = [];
  if ((p.calc || {}).nest) out.push(h("p", { class: "lng-d-note lng-nest-note" }, h("span", { class: "tag sec" }, "前一段回升途中"), " ", p.calc.nest));
  if (!p.named) out.push(h("p", { class: "lng-d-note" }, "這一段還沒有人工命名，名稱由系統依日期與跌幅自動產生。"));
  const recCal = p.recovered ? lngCal(p.peak_date, p.recover_date) : null;
  const raw = (v) => lngFix(v, 2);
  out.push(h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-pts" },
    h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "日期"), h("th", { class: "n" }, `${p.index_name} 收盤`), h("th", { class: "lng-wrap" }, "從高點起算"))),
    h("tbody", {},
      h("tr", {}, h("td", {}, "高點"), h("td", { "data-p": "peak" }, p.peak_date), h("td", { class: "n", "data-p": "peak-c", "data-l": `${p.index_name} 收盤` }, raw(p.peak_raw)), h("td", { class: "lng-wrap" }, "到那天為止的最高收盤")),
      h("tr", {}, h("td", {}, "谷底"), h("td", { "data-p": "trough" }, p.trough_date), h("td", { class: "n", "data-p": "trough-c", "data-l": `${p.index_name} 收盤` }, raw(p.trough_raw)),
        h("td", { class: "lng-wrap" }, `第 ${lngFix(p.days, 0)} 個交易日（${lngFix(p.cal_days, 0)} 個日曆天），跌 ${LNG_F.pct(p.dd_pct)}`)),
      p.recovered
        ? h("tr", {}, h("td", {}, "收回"), h("td", { "data-p": "recover" }, p.recover_date), h("td", { class: "n" }, `回到 ${raw(p.peak_raw)} 以上`),
          h("td", { class: "lng-wrap" }, `第 ${lngFix(p.recover_days, 0)} 個交易日（${lngFix(recCal, 0)} 個日曆天）`))
        : h("tr", {}, h("td", {}, "收回"), h("td", { colspan: 3, class: "lng-wrap", "data-p": "recover" }, "還沒收回（進行中）"))))));
  if (p.peak_raw !== p.peak_close) out.push(h("p", { class: "note" },
    `${E.params.splice.date} 以前用 ${p.index_name}。為了和之後的 MSCI ACWI 接成一條線，整條乘上 ${E.params.splice.k}：接軌後高點 ${raw(p.peak_close)}、谷底 ${raw(p.trough_close)}。跌幅不受影響。`));
  const two = h("div", { class: "lng-two" });
  if (tw.ok) {
    two.append(h("div", {}, h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-win lng-twp" },
      h("thead", {}, h("tr", {}, h("th", {}, "台股同期（加權指數）"), h("th", { class: "n" }, "全球高點日 → 全球谷底日"))),
      h("tbody", {},
        h("tr", {}, h("td", {}, "收盤"), h("td", { class: "n lng-wrap" }, `${raw(tw.peak_close)} → ${raw(tw.trough_close)}`, h("span", { class: "sub" }, `${tw.peak_date} → ${tw.trough_date}`))),
        h("tr", {}, h("td", {}, "漲跌"), h("td", { class: "n", "data-p": "tw-pct" }, `${lngSg(tw.chg_pct, 2)}%`)),
        h("tr", {}, h("td", {}, "高點那天的台股市值"), h("td", { class: "n", "data-p": "tw-cap" }, LNG_F.twd(tw.cap_peak_yi))),
        h("tr", {}, h("td", {}, "台股市值變動"), h("td", { class: "n", "data-p": "tw-yi" }, LNG_EP.twYi(tw.chg_yi)))))),
    tw.why ? h("p", { class: "note" }, tw.why) : null));
  } else two.append(h("p", { class: "lng-d-na" }, `台股同期：${tw.why || "算不出來"}`));
  two.append(h("div", {}, h("h5", { class: "sub-h lng-mv-h" }, "四大市場同期變動（全球高點日的收盤 → 全球谷底日的收盤）"), lngMoves(E, p.moves)));
  out.push(two);
  const lead = E.params.ep_lead_days;
  if (p.events.length) {
    out.push(h("h5", { class: "sub-h" }, `這一段裡的事件（${p.events.length} 個：事件日落在高點前 ${lead} 天～谷底日）`),
      h("p", { class: "lng-d-note" }, "列在這裡只表示日期落在這一段裡，不代表下跌由它造成。點一列看這個事件自己的明細。"),
      lngEvTable(S, "in", [
        { k: "before", label: "事件前已跌", sub: "高點 → 事件前收盤", cell: (e, x) => (x.lead_in ? h("span", { class: "pill pill-neutral" }, "高點之前") : LNG_F.pct(x.before_pct)) },
        { k: "after", label: "事件後到谷底再跌", sub: "事件前收盤 → 谷底", cell: (e, x) => LNG_F.pct(x.after_pct) },
      ], p.events.map((x) => ({ e: byEv[x.id], x })).filter((r) => r.e), act.evOpen, act),
      h("p", { class: "lng-d-note lng-pctnote" }, "兩個百分比的基準不同（一個從高點算、一個從事件前收盤算），不能相加。"));
  }
  if ((p.ext || []).length) out.push(h("h5", { class: "sub-h" }, `外部估計 ${p.ext.length} 筆（都是針對段內個別事件、各自的期間與範圍估的，不是這一整段的估計；只能並列參考，不能和系統估計直接比）`), lngExtList(p.ext, byEv));
  else out.push(h("p", { class: "lng-d-na" }, "外部估計：沒有查到。"));
  out.push(...lngCalcList(p.calc, { index: "用的指數", dd: "跌幅", recover: "收回", cap: "高點全球市值", loss: "蒸發市值", gdp: "占全球 GDP", nest: "為什麼另算一段", tw: "台股同期", moves: "四大市場同期" }));
  return out;
}

/* ③ 外資年度估計：每年的數字與出處（放在最下面的「資料來源、規則與限制」裡） */
function lngAnnTable(row) {
  const ann = row.annual || [];
  if (!ann.length) return null;
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-ann-tbl" },
    h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "買賣超", h("span", { class: "sub" }, "億元")), h("th", { class: "n" }, "誤差上限"),
      h("th", { class: "n" }, "買進"), h("th", { class: "n" }, "賣出"), h("th", { class: "n" }, "成交金額", h("span", { class: "sub" }, "億元，單邊")), h("th", {}, "出處"))),
    h("tbody", {}, ann.map((a) => h("tr", {}, h("td", {}, String(a.y), a.sign_uncertain ? h("span", { class: "sub" }, `正負號不確定：${a.sign_why || ""}`) : null),
      h("td", { class: "n" }, lngSg(a.net, 0)), h("td", { class: "n" }, `±${lngFix(a.err, 0)}`), h("td", { class: "n" }, lngFix(a.buy, 0)), h("td", { class: "n" }, lngFix(a.sell, 0)),
      h("td", { class: "n" }, lngFix(a.turnover_yi, 0)),
      h("td", { class: "lng-wrap" }, a.url ? h("a", { href: a.url, target: "_blank", rel: "noopener" }, `${a.edition} 年版年報`) : `${a.edition} 年版年報`,
        a.url_turnover ? [" × ", h("a", { href: a.url_turnover, target: "_blank", rel: "noopener" }, "成交金額")] : null))))));
}

/* 看數字：每年 12 月與最新一個月（點開才建表） */
function lngNums(S, panels, label) {
  const box = moreBox(label);
  box.classList.add("lng-nums");
  box.addEventListener("toggle", () => {
    const body = box.querySelector(".more-b");
    if (!box.open || body.childElementCount) return;
    const n = S.months.length, idx = [];
    for (let i = n - 1; i >= 0; i--) if (i === n - 1 || S.months[i].endsWith("-12")) idx.push(i);
    const cols = panels.flatMap((p) => p.series.map((s) => ({ p, s })));
    body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-nums-t" },
      h("thead", {}, h("tr", {}, h("th", {}, "月份"), cols.map((c) => h("th", { class: "n" }, c.s.name, h("span", { class: "sub" }, c.p.label))))),
      h("tbody", {}, idx.map((i) => h("tr", {}, h("td", { class: "n" }, S.months[i]), cols.map((c) => h("td", { class: "n" }, c.s.fmt(c.s.values[i])))))))));
  });
  return box;
}

/* ── ②½ 一段展開：這一段下跌期間，各標的怎麼動（2026-12-10 會議 T5；12-12 驗收退件後改） ──
   圖＝高點那個月往前 6 個月～谷底那個月往後 12 個月的月資料（site.json 只有月資料）。
   每張圖上方的一句：② 有日線同期變動的標的（S&P 500、美國 2 年／10 年殖利率、美元指數、原油 WTI、黃金；台灣加權用 ② 的「台股同期」）
   一律直接用 ② 的那個數字（高點日 → 谷底日的收盤，同一個數字、同一種寫法）；沒有的才用月資料（高點前一個月 → 谷底那個月）。
   最上面那句結論用同一批數字組出，不加因果。 */
const LNG_ZM_PRE = 6, LNG_ZM_POST = 12;
/* 11 個標的：src＝[markets 的市場 id, 序列 id] 或 [tw, 列 id]；kind：pct（漲跌 %）／yield（殖利率，百分點）／flow（外資買賣超，月合計）；
   mv＝② 同期變動（events.moves）的鍵；twMv＝用 ② 的「台股同期」；dname＝用日線時的名稱（來源和圖不同時要寫清楚，例：原油 ② 是 WTI、圖是布蘭特）；
   dir＝[數字變大的意思, 數字變小的意思]（匯率：美元兌新台幣變大＝新台幣貶）。顏色避開紅綠（紅綠只用在價格漲跌） */
const LNG_ZM_T = [
  { id: "spx", src: ["equity", "spx"], kind: "pct", color: "--s2", mv: "spx" },
  { id: "twii", src: ["equity", "twii"], kind: "pct", color: "--s10", twMv: true },
  { id: "us2y", src: ["bond", "us2y"], kind: "yield", color: "--s9", mv: "us2y" },
  { id: "us10y", src: ["bond", "us10y"], kind: "yield", color: "--s3", mv: "tnx" },
  { id: "dxy", src: ["fx", "dxy"], kind: "pct", color: "--s1", dir: ["美元走強", "美元走弱"], mv: "dxy" },
  { id: "usdtwd", src: ["fx", "usdtwd"], kind: "pct", color: "--s9", dir: ["新台幣貶", "新台幣升"] },
  { id: "brent", src: ["commodity", "brent"], kind: "pct", color: "--s7", mv: "oil", head: "原油", dname: "原油（WTI）", dnote: "圖是布蘭特原油的月平均，數字是 WTI 原油的日線；兩種原油走勢相近，但漲跌幅不完全一樣。" },
  { id: "gold", src: ["commodity", "gold"], kind: "pct", color: "--s9", mv: "gold" },
  { id: "copper", src: ["commodity", "copper"], kind: "pct", color: "--s2" },
  { id: "foreign", src: ["tw", "foreign"], kind: "flow" },
  { id: "margin", src: ["tw", "margin"], kind: "pct", color: "--s12" },
];
const LNG_ZM_DAILY = "高點日→谷底日（日線）";
const LNG_ZM_MEND = "高點前一個月底→谷底那個月底（月資料）";
const LNG_ZM_MAVG = "高點前一個月→谷底那個月（月平均）";
const LNG_ZM_FLOW = "高點那個月～谷底那個月合計（月資料）";
const LNG_ZM_HOW = "怎麼算：② 有日線同期變動的標的（S&P 500、台灣加權、美國 2 年與 10 年殖利率、美元指數、原油 WTI、黃金）用 ② 的同一個數字＝高點日→谷底日的收盤；其他標的（美元兌新台幣、銅、外資、融資）只有月資料：月底資料用高點前一個月底→谷底那個月底，月平均資料用高點前一個月→谷底那個月。小圖一律畫月資料。";
const lngFirstYm = (s) => (s.first ? (s.first.endsWith("-01") ? s.first.slice(0, 4) : s.first) : "—");
/* 這一段的期間（月份索引；可以超出月份軸，畫的時候再截） */
function lngZmWin(S, p) {
  const pk = lngMi(S, p.peak_date.slice(0, 7)), tr = lngMi(S, p.trough_date.slice(0, 7)), n = S.months.length;
  return { pk, tr, a: pk - 1, b: tr, w0: pk - LNG_ZM_PRE, w1: tr + LNG_ZM_POST, i0: Math.max(0, pk - LNG_ZM_PRE), i1: Math.min(n - 1, tr + LNG_ZM_POST) };
}
function lngZmHas(s, w) {
  for (let i = w.i0; i <= w.i1; i++) if (fin(s.values[i])) return true;
  return false;
}
/* 月資料的變化（高點前一個月 → 谷底那個月）：算不出來回 null */
function lngZmMonthly(S, kind, s, w) {
  const n = S.months.length, v = s.values;
  const va = w.a >= 0 && w.a < n ? v[w.a] : null, vb = w.b >= 0 && w.b < n ? v[w.b] : null;
  if (!fin(va) || !fin(vb) || (kind !== "yield" && !(va > 0))) return null;
  return kind === "yield" ? vb - va : (vb / va - 1) * 100;
}
/* 一個標的在這一段的資料：{ t, head, name, unit, basis, values, color, first, i0, i1, has, chg, how（d 日線／m 月資料）, lab, txt, dirTxt, note } */
function lngZmTarget(S, t, p) {
  const w = lngZmWin(S, p), n = S.months.length;
  let s = null, row = null;
  if (t.src[0] === "tw") {
    row = (S.tw.rows || []).find((r) => r.id === t.src[1]);
    if (row && row.id === "margin") {
      // 融資：先用證交所上市那條（和 ③ 的主線相同）；它算不出這一段的變化、央行那條算得出來，才改用央行那條（名稱寫清楚是哪一條）
      const cand = ["margin_twse", "margin_cbc"].map((id) => row.series.find((x) => x.id === id)).filter(Boolean);
      s = cand.find((x) => lngZmMonthly(S, t.kind, x, w) != null) || cand.find((x) => lngZmHas(x, w)) || cand[0];
    } else if (row) s = row.series[0];
  } else {
    const mk = S.markets.find((m) => m.id === t.src[0]);
    s = mk ? mk.series.find((x) => x.id === t.src[1]) : null;
  }
  if (!s) return null;
  const name = t.kind === "yield" ? `${s.name}殖利率` : t.id === "margin" ? `融資餘額（${s.name.replace(/（[^）]*）$/, "")}）` : t.id === "foreign" ? "外資買賣超" : s.name;
  const o = { t, head: t.head || name, name, unit: row ? row.unit : s.unit, basis: s.basis, values: s.values, first: lngFirstYm(s), ...w, has: lngZmHas(s, w), chg: null, how: null, note: null };
  if (t.head) o.unit = `圖：${s.name.replace(/^.*（(.*)）$/, "$1")}・${o.unit}`;
  const v = s.values;
  if (t.kind === "flow") {
    let sum = 0, ok = w.pk >= 0 && w.tr < n;
    for (let i = w.pk; ok && i <= w.tr; i++) { if (!fin(v[i])) ok = false; else sum += v[i]; }
    if (ok) { o.chg = sum; o.how = "m"; o.lab = LNG_ZM_FLOW; o.txt = `${LNG_ZM_FLOW}：外資${sum >= 0 ? "買超" : "賣超"} ${LNG_F.twd(Math.abs(sum))}`; }
    const ann = (row && row.annual) || [], y0 = Number(S.months[Math.max(0, w.i0)].slice(0, 4)), y1 = Number((S.months[Math.min(n - 1, Math.max(0, w.i1))] || "").slice(0, 4));
    const inAnn = ann.filter((a) => a.y >= y0 && a.y <= y1);
    if (!ok && inAnn.length && w.i1 >= 0) o.note = `這段期間${o.has ? "沒有完整的" : "沒有"}月資料（月資料從 ${s.first} 起）；${ann[0].y}～${ann[ann.length - 1].y} 年只有年度推估，在下面 ③ 外資那張圖（淡色寬條，滑過看數字）。`;
    if (!ok && !o.note) o.why = w.tr >= n ? `外資合計算不出來：谷底那個月（${p.trough_date.slice(0, 7)}）還沒有月資料` : "外資合計算不出來：這段期間有月份沒有資料";
    return o;
  }
  const mv = t.mv ? (p.moves || {})[t.mv] : t.twMv && p.tw && p.tw.ok ? p.tw.chg_pct : null;
  if (fin(mv)) { o.how = "d"; o.chg = t.kind === "yield" ? mv / 100 : mv; o.lab = LNG_ZM_DAILY; o.sname = t.dname || name; o.dnote = t.dnote || null; }
  else {
    const c = lngZmMonthly(S, t.kind, s, w);
    if (c != null) { o.how = "m"; o.chg = c; o.lab = s.basis === "月均" ? LNG_ZM_MAVG : LNG_ZM_MEND; o.sname = name; }
  }
  if (!o.how) o.why = w.a < 0 ? `這一段的變化算不出來：高點前一個月早於月資料的第一個月（${S.start}）` : `這一段的變化算不出來（資料從 ${o.first} 起）`;
  if (o.how) {
    const d = o.how === "d" ? 2 : 1;
    if (t.kind === "yield") o.txt = `${o.lab}：${o.sname}${lngYieldTxt(o.chg).replace(/^殖利率/, "")}`;
    else {
      o.dirTxt = t.dir && Number(Math.abs(o.chg).toFixed(d)) !== 0 ? t.dir[o.chg > 0 ? 0 : 1] : null;
      o.txt = `${o.lab}：${o.sname} ${lngSg(o.chg, d)}%${o.dirTxt ? `（${o.dirTxt}）` : ""}`;
    }
  }
  return o;
}
/* 一句的顏色：紅綠只用在價格漲跌（股、商品、融資）；殖利率跟著債券價格（殖利率降＝債券價格漲＝紅）；匯率與外資不上色 */
const lngZmTone = (o) => (!fin(o.chg) || o.t.kind === "flow" || o.t.dir ? "" : o.t.kind === "yield" ? dirClass(-o.chg) : dirClass(o.chg));
/* 結論一句的數字寫法（和各圖那一句同一個數字、同樣的小數位數） */
const lngZmOne = (o) => `${o.sname} ${lngSg(o.chg, o.how === "d" ? 2 : 1)}%${o.dirTxt ? `（${o.dirTxt}）` : ""}`;
/* 一句結論：漲最多的三個、跌最多的三個（只比漲跌 % 的標的）；殖利率另外一句。數字就是各圖那一句的數字。不寫因果 */
function lngZmLead(S, p, items) {
  const pc = items.filter((o) => o && o.t.kind === "pct" && fin(o.chg));
  const d = (o) => (o.how === "d" ? 2 : 1);
  const up = pc.filter((o) => Number(o.chg.toFixed(d(o))) > 0).sort((x, y) => y.chg - x.chg).slice(0, 3);
  const dn = pc.filter((o) => Number(o.chg.toFixed(d(o))) < 0).sort((x, y) => x.chg - y.chg).slice(0, 3);
  const yl = items.filter((o) => o && o.t.kind === "yield" && fin(o.chg));
  if (!pc.length && !yl.length) return "這一段算不出任何一個標的的變化。";
  let out = `高點→谷底：${up.length ? `漲最多的是 ${up.map(lngZmOne).join("、")}` : "沒有一個上漲"}；${dn.length ? `跌最多的是 ${dn.map(lngZmOne).join("、")}` : "沒有一個下跌"}。`;
  if (yl.length) out += `殖利率：${yl.map((o) => `${o.sname.replace(/殖利率$/, "")}${lngYieldTxt(o.chg)}`).join("；")}。`;
  return out;
}
/* 橫軸時間標籤的位置（和 xtText 同一套靠邊規則）；靠邊被往內移的頭尾標籤優先，太近的鄰居拿掉 */
function lngZmXLabels(cands, W, lo, px) {
  const box = (c) => {
    const half = vzW(c.label, px + 1) / 2;
    const anchor = c.x + half > W - 1 ? "end" : c.x - half < lo ? "start" : "middle";
    const x = Math.max(1, Math.min(W - 1, c.x));
    return anchor === "end" ? [x - 2 * half, x, anchor] : anchor === "start" ? [x, x + 2 * half, anchor] : [x - half, x + half, anchor];
  };
  const keep = [];
  for (const c of cands) {
    const b = box(c), it = { ...c, x0: b[0], x1: b[1], edge: b[2] !== "middle" };
    const prev = keep[keep.length - 1];
    if (prev && it.x0 < prev.x1 + 6) {
      if (it.edge && keep.length > 1 && !prev.edge) { keep.pop(); const p2 = keep[keep.length - 1]; if (!p2 || it.x0 >= p2.x1 + 6) keep.push(it); }
      continue;
    }
    keep.push(it);
  }
  return keep;
}
/* 一張小圖（月資料）：高點、谷底各一條細直線＋短字，兩條線之間淡色底；橫軸標年月（class xtime） */
function lngZmChart(S, o, p, W) {
  const M = S.months, narrow = W < 300;
  const i0 = o.i0, i1 = o.i1, span = i1 - i0 + 1, v = o.values, bar = o.t.kind === "flow";
  let lo = Infinity, hi = -Infinity;
  for (let i = i0; i <= i1; i++) if (fin(v[i])) { lo = Math.min(lo, v[i]); hi = Math.max(hi, v[i]); }
  if (bar) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  let tk = linTicks(lo, hi, 3);
  if (tk.ticks.length > 5) tk = linTicks(lo, hi, 2);
  const fa = lngAxisFmt(tk.ticks);
  // 左邊留給縱軸數字的寬度跟著最長的那個數字（−2,000 這種會超出固定寬度）
  const ml = Math.max(34, Math.ceil(Math.max(...tk.ticks.map((t) => vzW(fa(t), 11.5))) + 12));
  const PT = 24, PH = narrow ? 86 : 96, AX = 22, mr = 10, pw = W - ml - mr, H = PT + PH + AX;
  const X = (t) => ml + ((t - i0) / span) * pw;
  const Y = (val) => PT + (1 - (val - tk.min) / ((tk.max - tk.min) || 1)) * PH;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "lng-zm-svg", role: "img", "data-t": o.t.id,
    "aria-label": `${o.head}：${M[i0]}～${M[i1]}，月資料。${o.txt || ""}` });
  const tp = lngT(S, p.peak_date), tt = lngT(S, p.trough_date);
  const cx = (t) => Math.max(ml, Math.min(ml + pw, X(t)));
  svg.append(sv("rect", { x: cx(tp), y: PT, width: Math.max(1.5, cx(tt) - cx(tp)), height: PH, class: "lng-zm-band" }));
  for (const t of tk.ticks) {
    const y = Y(t);
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: y, y2: y, class: bar && t === 0 ? "lng-zero" : "lng-grid" }));
    svg.append(sv("text", { x: ml - 6, y: y + 3.6, "text-anchor": "end", class: "lng-zm-tk" }, fa(t)));
  }
  // 橫軸：每 1／2／3／6／12／24 個月一格，挑字不會擠在一起的最小間隔；不到 12 個月一格時寫年月
  const pxM = pw / span;
  // 間隔要一致：從最小的間隔往上試，第一個「一個標籤都不用拿掉」且至少兩個標籤的就用它（拿掉標籤會變成半年接一年）
  const STEPS = [1, 2, 3, 6, 12, 24, 60, 120];
  const candsFor = (step) => {
    const out = [];
    for (let i = i0; i <= i1 + 1; i++) {
      const ym = M[i] || null, mm = ym ? Number(ym.slice(5, 7)) : null;
      if (!ym) continue;
      if (step >= 12 ? mm === 1 && Number(ym.slice(0, 4)) % (step / 12) === 0 : (mm - 1) % step === 0) out.push({ i, x: X(i), label: step >= 12 ? ym.slice(0, 4) : ym });
    }
    return out;
  };
  let xl = null;
  const minStep = STEPS.find((s) => s * pxM >= (s >= 12 ? 40 : 58)) || 24;
  for (const s of STEPS.filter((s) => s >= minStep)) {
    const c = candsFor(s), k = lngZmXLabels(c, W, ml - 4, 10.5);
    if (k.length === c.length && k.length >= 2) { xl = k; break; }
  }
  if (!xl) xl = lngZmXLabels(candsFor(minStep), W, ml - 4, 10.5);   // 退路：沿用舊規則
  for (const t of xl) {
    svg.append(sv("line", { x1: t.x, x2: t.x, y1: PT + PH, y2: PT + PH + 4, class: "lng-axis" }));
    svg.append(xtText(t.x, PT + PH + 16, t.label, W, { class: "lng-zm-yr", lo: ml - 4 }, 10.5));
  }
  if (bar) {
    const bw = Math.max(1, pxM - (pxM > 6 ? 2 : 0.6)), y0 = Y(0);
    let dp = "", dn = "";
    for (let i = i0; i <= i1; i++) {
      if (!fin(v[i])) continue;
      const seg = `M${(X(i) + (pxM - bw) / 2).toFixed(1)},${y0.toFixed(1)}V${Y(v[i]).toFixed(1)}h${bw.toFixed(2)}V${y0.toFixed(1)}Z`;
      if (v[i] >= 0) dp += seg; else dn += seg;
    }
    if (dp) svg.append(sv("path", { d: dp, class: "lng-bars lng-pos lng-zm-bars" }));
    if (dn) svg.append(sv("path", { d: dn, class: "lng-bars lng-neg lng-zm-bars" }));
  } else {
    let d = "", pen = false;
    for (let i = i0; i <= i1; i++) {
      if (!fin(v[i])) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${X(i + 0.5).toFixed(1)},${Y(v[i]).toFixed(1)}`;
      pen = true;
    }
    if (d) svg.append(sv("path", { d, class: "lng-zm-line", style: `stroke:${lngVar(o.t.color || "--s12")}` }));
  }
  // 高點／谷底：細直線＋短字，字放在繪圖區上面那一條（不和縱軸最上面的數字同一排）；
  // 高點的字在線左邊、谷底的字在線右邊；谷底的字會超出右邊就改放在線左邊，不被裁掉
  const MW = vzW("高點", 11.5);
  for (const [t, lab, right] of [[tp, "高點", false], [tt, "低點", true]]) {
    if (t < i0 || t > i1 + 1) continue;
    const x = X(t);
    svg.append(sv("line", { x1: x, x2: x, y1: PT - 4, y2: PT + PH, class: "lng-zm-mark" }));
    const rr = right && x + 3 + MW <= W - 1, ll = !right && x - 3 - MW >= ml;   // 高點的字不跑進縱軸數字那一欄
    const anchor = right ? (rr ? "start" : "end") : ll ? "end" : "start";
    const tx = right ? (rr ? x + 3 : x - 3) : ll ? x - 3 : x + 3;
    svg.append(sv("text", { x: tx, y: PT - 10, "text-anchor": anchor, class: "lng-zm-mt" }, lab));
  }
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: PT + PH, y2: PT + PH, class: "lng-axis" }));
  return svg;
}

/* ── 分頁 ── */
TABS.long = lazyTab("long", (root) => {
  const S = GFD.longview;
  const title = "時間軸：四大市場、重大事件、台股";
  if (!S || !S.months || !S.months.length || !S.events || !S.events.episodes || !S.tw) {
    root.replaceChildren(tabHead(title), h("p", { class: "empty" }, "時間軸還沒有資料。"));
    return;
  }
  const E = S.events, byEv = {}, byEp = {};
  for (const e of E.list) byEv[e.id] = e;
  for (const p of E.episodes) byEp[p.id] = p;
  const nM = S.months.length, pctMin = lngFix(E.params.ep_min * 100, 0), leadDays = E.params.ep_lead_days;
  if (LNG_ST.range == null) LNG_ST.range = store.get("lng:range", "all");
  const rankBy = E.rank_by && E.orders[E.rank_by] ? E.rank_by : "gdp";      // 名次用的排法（＝每週討論順序）
  if (LNG_ST.sort == null) LNG_ST.sort = store.get(LNG_SORT_KEY, rankBy);
  if (!LNG_SORTS.some(([k]) => k === LNG_ST.sort) || !E.orders[LNG_ST.sort]) LNG_ST.sort = rankBy;
  if (LNG_ST.binv == null) LNG_ST.binv = !!store.get(LNG_BINV_KEY, false);
  if (LNG_ST.add == null) LNG_ST.add = store.get("lng:add", {}) || {};
  if (LNG_ST.sel && !byEp[LNG_ST.sel]) LNG_ST.sel = null;
  if (LNG_ST.ev && (!byEv[LNG_ST.ev] || (byEv[LNG_ST.ev].episode && byEv[LNG_ST.ev].episode !== LNG_ST.sel))) LNG_ST.ev = null;
  const selEp = () => (LNG_ST.sel ? byEp[LNG_ST.sel] : null);
  const openEv = () => (LNG_ST.ev ? byEv[LNG_ST.ev] : null);
  const onAxis = (iso) => { const t = lngT(S, iso); return t >= 0 && t < nM; };
  /* 「所選…」那顆期間鈕跟著誰：被選的段，或點開的「其他事件」（不在任何一段裡的）；兩個都有時跟最近動的那一個 */
  function focus() {
    const p = selEp(), e = openEv() && !openEv().episode ? openEv() : null;
    const pick = LNG_ST.focus === "ev" ? (e || p) : (p || e);
    if (!pick) return null;
    return pick === p ? { kind: "ep", t: lngT(S, p.peak_date), t2: lngT(S, p.trough_date) } : { kind: "ev", t: lngT(S, e.date), t2: lngT(S, e.date) };
  }
  const focusOk = () => { const f = focus(); return !!f && f.t >= 0 && f.t < nM; };
  if (!LNG_RANGES.some(([k]) => k === LNG_ST.range) || (LNG_ST.range === "event" && !focusOk())) LNG_ST.range = "all";
  const onAdd = (key, on) => { LNG_ST.add[key] = on; store.set("lng:add", LNG_ST.add); };

  root.replaceChildren(tabHead(title,
    `${S.start.slice(0, 4)} 年到現在，全球四大市場與台股放在同一條時間軸上；灰色直帶＝全球股市跌最兇的 ${LNG_BANDN} 段，編號＝占全球 GDP 排名，也是每週討論的順序。`));
  const g = h("div", { class: "grid" });
  root.append(g);

  // 十字線：① 與 ③ 兩組圖同時換到同一個月
  const plots = [];
  const cross = {
    at(i) { for (const p of plots) if (p._show) p._show(i); },
    clear() { for (const p of plots) if (p._show) p._show(null); },
  };
  const charts = [];
  function makeChart(id, label, panelsOf, lane) {
    const note = h("p", { class: "lng-selnote", role: "status" });
    const plot = h("div", { class: "chart lng-plot", "data-chart": id });
    plots.push(plot);
    const drawNote = () => {
      const p = selEp(), e = openEv();
      if (!p && !e) { note.replaceChildren(); note.hidden = true; return; }
      note.hidden = false;
      const [i0, i1] = lngRange(S, focus());
      const out = "不在目前的期間裡（換成「全部」就看得到）";
      const kids = [];
      if (p) {
        const t = lngT(S, p.peak_date), t2 = lngT(S, p.trough_date);
        const where = t < 0 ? `高點早於 ${S.start}，時間軸上標不出來` : t2 < i0 || t >= i1 + 1 ? out : "藍色直帶＝這一段";
        kids.push(h("span", { class: "lng-sn" }, h("i", { class: "lng-selsw", "aria-hidden": "true" }), h("b", {}, `已選：第 ${p.rank} 名　${p.name}（${p.peak_date.slice(0, 7)} → ${p.trough_date.slice(0, 7)}）`), `　${where}`));
        // 這一段的數字在 ② 的小卡裡：① 在 ② 上面（往下）、③ 在 ② 下面（往上）
        kids.push(h("button", { class: "tool lng-see", type: "button", "data-id": p.id, onclick: () => seeCard(p.id, true) }, `看這一段的數字 ${id === "markets" ? "↓" : "↑"}`));
        // 一鍵縮放到這一段（①③ 一起換；和 ① 右上的「所選這一段」同一件事，放在這裡比較明顯）
        if (t >= 0 && t < nM && (LNG_ST.focus === "ep" || !e)) kids.push(LNG_ST.range === "event"
          ? h("button", { class: "tool lng-zoom", type: "button", "data-r": "all", onclick: () => setRange(store.get("lng:range", "all") === "event" ? "all" : store.get("lng:range", "all")) }, "回到原本的期間")
          : h("button", { class: "tool lng-zoom", type: "button", "data-r": "event", onclick: () => { LNG_ST.focus = "ep"; setRange("event"); } }, "只看這一段（高點前 1 年～谷底後 2 年）"));
      }
      if (e) {
        const t = lngT(S, e.date);
        const where = t < 0 ? `早於 ${S.start}，時間軸上標不出來` : t < i0 || t >= i1 + 1 ? out : "虛線＝事件日";
        kids.push(h("span", { class: "lng-sn" }, h("i", { class: "lng-selsw lng-selsw-ev", "aria-hidden": "true" }), h("b", {}, `點開的事件：${e.name}（${e.date}）`), `　${where}`));
      }
      kids.push(h("button", { class: "tool lng-clear", type: "button", onclick: (ev) => clearAll(ev.detail === 0) }, "取消選取"));
      note.replaceChildren(...kids);
    };
    const render = () => {
      const e = openEv(), [i0, i1] = lngRange(S, focus());
      const keep = plot._cur ? plot._cur() : null;
      lngStack(plot, { S, i0, i1, panels: panelsOf(), bands: lngBands(S, LNG_ST.sel), lane, label, onPick: (pid, kbd) => pickFromChart(pid, kbd), onAdd, cross,
        evline: e ? { id: e.id, t: lngT(S, e.date), name: e.name, date: e.date } : null });
      if (keep != null) plot._show(keep);
    };
    const c = { id, note, plot, drawNote, render };
    charts.push(c);
    drawNote();
    return c;
  }
  const rangeChips = h("div", { class: "chips lng-range", role: "group", "aria-label": "期間（八張圖一起換）" });
  function drawChips() {
    const ok = focusOk();
    rangeChips.replaceChildren(h("span", { class: "lab" }, "期間"), ...LNG_RANGES.filter(([k]) => k !== "event" || ok).map(([k, lab]) => h("button", {
      class: "chip", type: "button", "aria-pressed": String(k === LNG_ST.range), "data-r": k,
      onclick: () => { setRange(k); const b = rangeChips.querySelector(`[data-r="${k}"]`); if (b) b.focus(); } }, k === "event" ? lngRangeLabel(focus()) : lab)));
  }
  function refreshCharts() { drawChips(); for (const c of charts) { c.drawNote(); if (c.plot._render) c.plot._render(); } }
  /* 排行榜整個重畫：用鍵盤點的話把焦點放回同一列（按的是小卡裡的鈕，就放回那張小卡所屬的那一列） */
  function redraw() {
    const a = document.activeElement, inC2 = !!a && c2.el.contains(a);
    const rk = inC2 ? a.closest(".lng-rk-r") : null, tr = inC2 && !rk ? a.closest("tr.lng-evt-r[data-id]") : null;
    const card2 = inC2 && !rk && !tr ? a.closest(".lng-epc[data-id], .lng-evd[data-id]") : null;
    const back = rk ? `.lng-rk-r[data-id="${rk.dataset.id}"] .lng-rk-b`
      : tr ? `tr.lng-evt-r[data-id="${tr.dataset.id}"] .rowbtn`
        : card2 ? (card2.classList.contains("lng-evd") ? `tr.lng-evt-r[data-id="${card2.dataset.id}"] .rowbtn` : `.lng-rk-r[data-id="${card2.dataset.id}"] .lng-rk-b`) : null;
    if (LNG_ST.range === "event" && !focusOk()) LNG_ST.range = store.get("lng:range", "all");
    if (LNG_ST.range === "event" && !focusOk()) LNG_ST.range = "all";
    drawRank(); drawOthers(); drawZm();
    if (back) { const b = c2.el.querySelector(back); if (b) b.focus(); }
    refreshCharts();
  }
  function setRange(k) {
    LNG_ST.range = k;
    if (k !== "event") store.set("lng:range", k);
    refreshCharts();
  }
  function select(id) {                 // 選一段；再點一次同一段＝收起
    const prev = LNG_ST.sel;
    LNG_ST.sel = id && id !== LNG_ST.sel ? id : null;
    if (LNG_ST.sel) LNG_ST.zm = LNG_ST.sel;         // ②½ 跟著換（收起時留在原本那一段）
    if (LNG_ST.sel !== prev) LNG_ST.more = false;
    if (LNG_ST.ev && byEv[LNG_ST.ev].episode) LNG_ST.ev = null;      // 原本點開的段內事件跟著收起
    if (LNG_ST.sel) LNG_ST.focus = "ep";
    redraw();
  }
  /* 捲到 ② 裡那一段的小卡（尊重 prefers-reduced-motion：jumpTo 會改成直接跳）；focus＝把焦點移到那一列（按鈕用） */
  function seeCard(id, focus) {
    const row = c2.el.querySelector(`.lng-rk-r[data-id="${id}"]`);
    if (!row) return;
    jumpTo(row, false);
    if (focus) { const b = row.querySelector(".lng-rk-b"); if (b) b.focus({ preventScroll: true }); }
  }
  /* 在 ①③ 點直帶或名次選段：小卡在 ② 裡，那一列的開頭不在畫面內就捲過去（鍵盤在名次上按 Enter 不捲，焦點留在原處；提示列有「看這一段的數字」鈕） */
  function pickFromChart(id, kbd) {
    select(id);
    if (kbd || LNG_ST.sel !== id) return;
    const row = c2.el.querySelector(`.lng-rk-r[data-id="${id}"]`);
    if (!row) return;
    const r = row.getBoundingClientRect(), bar = document.querySelector(".tabs");
    const top = bar ? bar.getBoundingClientRect().bottom : 0;
    if (r.top < top || r.top >= window.innerHeight - 80) seeCard(id, false);       // 那一列的開頭（名次與段名）不在畫面內就捲
  }
  function openEvent(id) {              // 點開一個事件（段內的，或「其他事件」表裡的）；再點一次＝收起
    LNG_ST.ev = id && id !== LNG_ST.ev ? id : null;
    if (LNG_ST.ev) LNG_ST.focus = byEv[id].episode ? "ep" : "ev";
    if (LNG_ST.ev && byEv[id].episode) LNG_ST.more = true;            // 段內事件在小卡的「更多」裡
    redraw();
  }
  function clearAll(kbd) {
    const p = LNG_ST.sel, e = LNG_ST.ev;
    LNG_ST.sel = null; LNG_ST.ev = null; LNG_ST.more = false; redraw();
    // 「取消選取」鈕會跟著提示列一起消失：焦點移到原本被選的那一列（選的是「其他事件」就是那個事件的列）。
    // 鍵盤操作時讓畫面跟著捲到那一列；滑鼠點的話只移焦點、不捲動，免得一按取消頁面就跳到下面
    const row = p ? `.lng-rk-r[data-id="${p}"] .lng-rk-b` : e ? `tr.lng-evt-r[data-id="${e}"] .rowbtn` : null;
    const b = row && c2.el.querySelector(row);
    if (b) b.focus({ preventScroll: !kbd });
  }
  function goAxis(id) {
    LNG_ST.sel = id; LNG_ST.zm = id; LNG_ST.focus = "ep"; LNG_ST.range = "event";
    redraw();
    jumpTo(c1.el);
  }
  function goAxisEv(id) {
    LNG_ST.ev = id; LNG_ST.focus = "ev"; LNG_ST.range = "event";
    redraw();
    jumpTo(c1.el);
  }
  const act = { byEv, goAxis, goAxisEv, select, openEvent,
    detail: (e) => ({ ep: e.episode ? byEp[e.episode] : null, close: () => openEvent(e.id), goAxisEv }) };

  // ① 四大市場
  const c1 = card({ title: "① 四大市場：股市、債市、匯市、商品", span: 12,
    sub: "股市畫美股（S&P 500）與台股（台灣加權），債市畫美國 10 年與 2 年殖利率；右上「加線」可以疊上同一個市場的其他線。滑過（手機：點）任何一張圖，八張圖的數字一起換成那個月。" });
  c1.el.classList.add("lng-card"); c1.el.id = "lng-markets";
  const ch1 = makeChart("markets", "四大市場", () => lngMarketPanels(S), true);
  c1.tools.append(rangeChips);
  c1.body.append(ch1.note, ch1.plot);

  // ② 重大事件排行
  const c2 = card({ title: `② 近 50 年全球股市最大的 ${E.n_ep} 次下跌（依占全球 GDP 排名＝每週討論順序）`, span: 12,
    sub: `一段＝全球股市收盤從高點跌 ${pctMin}% 以上、算到最低點。蒸發市值＝高點那天的全球股市市值 × 跌幅；占全球 GDP＝蒸發市值 ÷ 前一年的全球 GDP。${E.names_note || "段名是人工命名，數字由規則算出。"}點一列看重點。` });
  c2.el.classList.add("lng-card"); c2.el.id = "lng-events";
  const sortChips = h("div", { class: "chips lng-sort", role: "group", "aria-label": "長條與排序" });
  const rankHost = h("div", { class: "lng-rank-host" });
  const today = new Date(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const isThisWeek = (p) => { if (!p.week_start) return false; const a = new Date(`${p.week_start}T00:00:00`), b = new Date(a); b.setDate(b.getDate() + 7); return iso(today) >= iso(a) && iso(today) < iso(b); };
  const sched = E.schedule || {};
  /* 名次旁邊要不要另外寫週次：有設定開始日（才有日期）、或有已討論的段（週次和名次不同）才寫；否則週次＝名次，標題已經說了 */
  const hasWk = !!sched.start || E.episodes.some((p) => p.done || p.week !== p.rank);
  /* 每種排法：長條與數字欄用什麼；最右欄平常是跌幅，依跌幅排時改放占全球 GDP（不重複） */
  const SORT_V = {
    gdp: { val: (p) => p.gdp_pct, txt: LNG_EP.gdp, hd: "占全球 GDP", name: "占全球 GDP" },
    loss: { val: (p) => p.loss_bn, txt: LNG_EP.loss, hd: "蒸發市值", name: "蒸發市值" },
    dd: { val: (p) => p.dd_pct, txt: LNG_EP.dd, hd: "跌幅", name: "跌幅" },
  };
  function drawRank() {
    const key = LNG_ST.sort, order = E.orders[key] || [], sv_ = SORT_V[key], tail = key === "dd" ? SORT_V.gdp : SORT_V.dd;
    sortChips.replaceChildren(h("span", { class: "lab" }, "排法"), ...LNG_SORTS.map(([k, lab]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === key), "data-s": k,
      onclick: () => { LNG_ST.sort = k; store.set(LNG_SORT_KEY, k); drawRank(); const b = sortChips.querySelector(`[data-s="${k}"]`); if (b) b.focus(); } }, lab)));   // 整排重畫：焦點留在同一顆
    const max = Math.max(1e-9, ...order.map((id) => sv_.val(byEp[id]) || 0));
    const list = h("div", { class: `lng-rank${hasWk ? " lng-has-wk" : ""}`, "data-sort": key, role: "list" });
    /* 不是依名次的排法排時，最左欄仍是名次（占全球 GDP；和圖上直帶的編號、每週討論順序一致），所以不連號：表頭寫「GDP 名次」，上面加一句說明 */
    if (key !== rankBy) list.append(h("p", { class: "lng-rk-cap" }, `依${sv_.name}由大到小排。最左欄仍是占全球 GDP 的名次（和圖上直帶的編號、每週討論順序相同），所以不連號。`));
    list.append(h("div", { class: "lng-rk-hd", "aria-hidden": "true" }, h("span", { class: "lng-rk-hn" }, key === rankBy ? "名次" : "GDP 名次"), h("span", {}, "這一段"),
      h("span", { class: "lng-rk-hv" }, sv_.hd), h("span", { class: "lng-rk-hd-dd" }, key === "dd" ? "占 GDP" : tail.hd)));
    for (const id of order) {
      const p = byEp[id], on = id === LNG_ST.sel;
      const wk = p.done ? h("span", { class: "pill pill-neutral lng-done" }, "已討論")
        : hasWk && p.week ? h("span", { class: "lng-wk" }, `第 ${p.week} 週`, p.week_start ? `・${p.week_start.slice(5)} 起` : "", isThisWeek(p) ? h("span", { class: "pill pill-warn lng-now" }, "本週") : null) : null;
      const w = (100 * (sv_.val(p) || 0)) / max;
      const btn = h("button", { class: "lng-rk-b", type: "button", "aria-expanded": String(on), "data-id": id,
        "aria-label": `第 ${p.rank} 名，${p.name}，蒸發市值 ${LNG_EP.loss(p)}，占全球 GDP ${LNG_EP.gdp(p)}，跌幅 ${LNG_EP.dd(p)}${p.open ? "，進行中" : ""}`,
        onclick: () => select(id) },
        h("span", { class: "lng-rk-n" }, String(p.rank)),
        h("span", { class: "lng-rk-t" },
          h("span", { class: "lng-rk-y" }, LNG_EP.years(p)),
          h("span", { class: "lng-rk-nm" }, LNG_EP.short(p)),
          p.open ? h("span", { class: "pill pill-warn lng-open-pill" }, "進行中") : null, wk),
        h("span", { class: "lng-rk-bar", "data-k": key, "aria-hidden": "true" }, h("i", { style: `width:${w.toFixed(1)}%` })),
        h("span", { class: "lng-rk-v", "data-f": key }, sv_.txt(p)),
        h("span", { class: "lng-rk-dd", "data-f": key === "dd" ? "gdp" : "dd" }, tail.txt(p)));
      list.append(h("div", { class: `lng-rk-r${on ? " lng-on" : ""}`, role: "listitem", "data-id": id }, btn,
        on ? lngEpCard(S, p, { ...act, inAxis: onAxis(p.peak_date), evOpen: LNG_ST.ev, moreOpen: LNG_ST.more, onMore: (o) => { LNG_ST.more = o; } }) : null));
    }
    rankHost.replaceChildren(list);
  }
  // 不在任何一段裡的事件（預設收起來；不排名、沒有週次；依日期新到舊）
  const others = (E.others || []).slice().reverse().map((id) => byEv[id]).filter(Boolean);
  const othersBody = h("div", { class: "more-b" });
  const othersBox = h("details", { class: "more lng-others", "data-n": String(others.length) },
    h("summary", {}, `另外 ${others.length} 個事件不在這 ${E.n_ep} 段裡（點開看）`), othersBody);
  function drawOthers() {
    if (openEv() && !openEv().episode) othersBox.open = true;
    othersBody.replaceChildren(
      h("p", { class: "lng-oth-why" }, `這些事件的事件日不在上面任何一段的「高點前 ${leadDays} 天～谷底」之內，所以只列出來、不排名、不排進每週討論。有些發生時全球股市離高點不到 ${pctMin}%；有些發生在某一段的谷底之後、股市正在回升的途中，當時離先前的高點可能還很遠（見「當時離高點」一欄）。`),
      h("p", { class: "lng-oth-cols" }, `依日期由新到舊。「當時離高點」是事件前一個收盤比先前的最高收盤低多少；後兩欄是事件日起 ${E.params.win} 個交易日內的最低收盤相對事件前收盤。點一列看這個事件的明細（金額在明細裡）。`),
      lngEvTable(S, "ot", [
        { k: "gap", label: "當時離高點", sub: "事件前收盤比先前最高低多少", cell: (e) => LNG_EP.gap(e) },
        { k: "g60", label: `${E.params.win} 日內最低點`, sub: "全球股市", cell: (e) => (e.ok ? LNG_EP.low(e.w60) : LNG_EP.low(null)) },
        { k: "tw60", label: `台股 ${E.params.win} 日內`, sub: "加權指數", cell: (e) => (e.tw && e.tw.ok ? LNG_EP.low(e.tw.w60) : LNG_EP.low(null)) },
      ], others.map((e) => ({ e })), LNG_ST.ev, act));
  }
  c2.body.append(...[sortChips,
    h("p", { class: "lng-gray lng-sort-weak" }, LNG_SORT_WEAK),
    h("p", { class: "lng-gray lng-rank-scope" }, "排名用全球股市（MSCI World／ACWI 算的全球市值）；上面 ① 與下面的圖只畫美股與台股。"),
    rankHost,
    sched.start || (sched.done || []).length ? h("p", { class: "lng-sched" }, sched.start ? `第 1 週從 ${sched.start} 開始，還要 ${sched.weeks} 週。` : "",
      (sched.done || []).length ? `已討論 ${sched.done.length} 段。` : "") : null,
    othersBox].filter(Boolean));
  drawRank(); drawOthers();

  // ②½ 一段展開：選一段（預設第 1 名；和 ② 的選取雙向同步），11 個標的各一張小圖
  const cz = card({ title: "這一段下跌期間，股、債、匯、商品和台股各自怎麼動？", span: 12,
    sub: `選一段（和 ② 點的那一段同步），每張小圖畫高點前 ${LNG_ZM_PRE} 個月～谷底後 ${LNG_ZM_POST} 個月。月資料（每月一個點）：股市、殖利率、美元指數、融資是月底，匯率與商品是月平均，外資是月合計。` });
  cz.el.classList.add("lng-card"); cz.el.id = "lng-zoom";
  const zmSel = h("select", { class: "lng-zm-sel", "aria-label": "選一段下跌（依名次）" });
  const zmTop = h("div", { class: "lng-zm-top" });
  const zmGrid = h("div", { class: "lng-zm-grid" });
  const zmId = () => (LNG_ST.sel && byEp[LNG_ST.sel] ? LNG_ST.sel : LNG_ST.zm && byEp[LNG_ST.zm] ? LNG_ST.zm : (E.orders[rankBy] || [])[0]);
  zmSel.addEventListener("change", () => {
    const id = zmSel.value;
    LNG_ST.zm = id;
    if (LNG_ST.sel !== id) select(id); else drawZm();
    zmSel.focus({ preventScroll: true });
  });
  function drawZm() {
    const p = byEp[zmId()];
    if (!p) { zmTop.replaceChildren(); zmGrid.replaceChildren(); return; }
    zmSel.replaceChildren(...(E.orders[rankBy] || []).map((id) => { const q = byEp[id]; return h("option", { value: id, selected: id === p.id ? "" : null }, `第 ${q.rank} 名　${LNG_EP.years(q)}　${LNG_EP.short(q)}${q.open ? "（進行中）" : ""}`); }));
    zmSel.value = p.id;
    const items = LNG_ZM_T.map((t) => lngZmTarget(S, t, p));
    const w = lngZmWin(S, p), inAx = onAxis(p.peak_date);
    zmTop.replaceChildren(...[
      h("p", { class: "lng-zm-lead", "data-id": p.id }, h("b", {}, `第 ${p.rank} 名　${LNG_EP.title(p)}`), h("span", { class: "lng-zm-per" }, `高點 ${p.peak_date} → 谷底 ${p.trough_date}`), h("br"), h("span", { class: "lng-zm-sum" }, lngZmLead(S, p, items))),
      h("p", { class: "lng-gray lng-zm-why" }, "這裡只列各自漲跌多少，不代表彼此有因果關係。殖利率往上＝債券價格跌；美元兌新台幣數字變大＝新台幣貶值。"),
      h("p", { class: "lng-gray lng-zm-how" }, LNG_ZM_HOW),
      w.w1 > S.months.length - 1 && inAx ? h("p", { class: "lng-gray lng-zm-end" }, `資料到 ${S.months[S.months.length - 1]}${p.open ? "（這一段還在進行中）" : ""}：谷底後 ${LNG_ZM_POST} 個月還沒走完。`) : null,
      h("div", { class: "lng-zm-act" },
        inAx ? h("button", { class: "tool lng-zm-go", type: "button", onclick: () => goAxis(p.id) }, "在 ① ③ 的時間軸上看這一段 ↑↓") : h("span", { class: "lng-d-na" }, `高點早於 ${S.start}，① ③ 的時間軸標不出來。`),
        h("button", { class: "tool lng-zm-card", type: "button", onclick: () => { if (LNG_ST.sel !== p.id) select(p.id); seeCard(p.id, true); } }, "看 ② 這一段的數字 ↑"))].filter(Boolean));
    zmGrid._items = items; zmGrid._p = p;
    if (zmGrid._render) zmGrid._render();
  }
  function drawZmCharts() {
    const items = zmGrid._items || [], p = zmGrid._p;
    if (!p) return;
    const W = Math.max(260, zmGrid.clientWidth || 640), gap = 14;
    const cols = Math.max(1, Math.min(3, Math.floor((W + gap) / (300 + gap))));
    const cw = Math.floor((W - gap * (cols - 1)) / cols);
    zmGrid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    const live = items.filter(Boolean);
    // 整段都在月資料開始之前（1990 年以前的那幾段）：一句話，不擺一排空框
    if (!live.some((o) => o.has)) {
      zmGrid.style.gridTemplateColumns = "";
      zmGrid.replaceChildren(h("p", { class: "lng-zm-s lng-zm-none" }, `這一段（${p.peak_date.slice(0, 7)}～${p.trough_date.slice(0, 7)}）在月資料開始（${S.start}）之前，小圖畫不出來；上面那句是 ② 的日線數字。`));
      return;
    }
    zmGrid.replaceChildren(...live.map((o) => {
      const sw = o.t.color ? h("i", { class: "lng-zm-sw", style: `background:${lngVar(o.t.color)}`, "aria-hidden": "true" }) : null;
      const head = h("h5", { class: "lng-zm-h" }, sw, o.head, h("span", { class: "lng-zm-u" }, [o.unit, o.basis, o.t.kind === "yield" ? "往上＝債券價格跌" : null].filter(Boolean).join("・")));
      const val = o.txt ? h("span", { class: `lng-zm-v ${lngZmTone(o)}`.trim(), "data-how": o.how }, o.txt) : null;
      if (!o.has) return h("div", { class: "lng-zm-c lng-zm-na", "data-t": o.t.id }, head,
        val ? h("p", { class: "lng-zm-s" }, val) : null,
        h("p", { class: "lng-zm-s lng-zm-empty" }, o.note || `這段期間沒有月資料可畫（月資料從 ${o.first} 起）`));
      const part = o.i0 > o.w0 || !fin(o.values[o.i0]) ? (o.first !== "—" && lngMi(S, o.first.length === 4 ? `${o.first}-01` : o.first) > o.w0 ? `（圖的資料從 ${o.first} 起）` : "") : "";
      return h("div", { class: "lng-zm-c", "data-t": o.t.id }, head,
        h("p", { class: "lng-zm-s" }, val || (o.note ? h("span", { class: "lng-zm-note" }, o.note) : o.why || `這一段的變化算不出來（資料從 ${o.first} 起）`), part && val ? h("span", { class: "lng-zm-part" }, part) : null, o.dnote && val ? h("span", { class: "lng-zm-part lng-zm-dnote" }, o.dnote) : null),
        lngZmChart(S, o, p, cw));
    }));
  }
  cz.tools.append(zmSel);
  cz.body.append(zmTop, zmGrid);
  drawZm();

  // ③ 台股
  const c3 = card({ title: `③ 台股 ${S.start.slice(0, 4)} 年至今：加權指數、外資、新台幣、融資`, span: 12,
    sub: "和 ① 同一條時間軸、同樣的灰色直帶；期間跟著 ① 右上的選擇。" });
  c3.el.classList.add("lng-card"); c3.el.id = "lng-tw";
  const ch3 = makeChart("tw", "台股", () => lngTwPanels(S), true);
  const fRow = S.tw.rows.find((r) => r.id === "foreign") || {};
  c3.body.append(...[ch3.note, ch3.plot,
    (fRow.annual || []).length && fRow.annual_note ? h("p", { class: "note lng-ann-note" }, fRow.annual_note) : null,
    h("p", { class: "lng-link" }, h("button", { class: "tool", type: "button", onclick: () => window.gotoTab("twmarket") }, "到「台股」分頁看 2016 年起的逐日資料 →"))].filter(Boolean));
  g.append(c1.el, c2.el, cz.el, c3.el);

  // 最下面：資料來源、規則與限制（預設關閉）
  const q = S.quality || {}, qt = q.tw || {};
  const recon = q.recon || [], over = recon.filter((x) => x.n_over > 0), noted = recon.filter((x) => x.note);
  const rname = (x) => x.name || "某一條序列";       // 畫面上只用中文名；內部代碼（id）不印
  const gapWhy = (fRow.gaps || []).map((x) => h("li", { class: "lng-gap-why" }, `外資買賣超 ${x.from}～${x.to}：${x.why}`));
  const foot = moreBox("資料來源、規則與限制",
    h("h4", { class: "lng-f-h" }, "這些數字要這樣讀（限制）"),
    h("ul", { class: "lng-notes lng-f-lim" }, (E.limits || []).map((t) => h("li", {}, t))),
    h("h4", { class: "lng-f-h" }, `每一段怎麼算的（${(E.rules || []).length} 條規則）`),
    h("ul", { class: "lng-notes lng-f-rules" }, (E.rules || []).map((t) => h("li", {}, t))),
    h("h4", { class: "lng-f-h" }, "① 四大市場的口徑"),
    h("ul", { class: "lng-notes lng-f-mk" }, h("li", { class: "lng-basis" }, S.basis_note), S.markets.map((m) => (m.caption ? h("li", {}, m.caption) : null)),
      h("li", {}, "股市與商品用對數軸：同樣的垂直距離＝同樣的漲跌倍數。")),
    h("h4", { class: "lng-f-h" }, "③ 台股的口徑"),
    h("ul", { class: "lng-notes lng-tw-notes" }, gapWhy, (S.tw.notes || []).map((t) => h("li", {}, t))),
    (fRow.annual || []).length ? h("h5", { class: "sub-h" }, `外資買賣超 ${fRow.annual[0].y}～${fRow.annual[fRow.annual.length - 1].y} 年度推估（${fRow.annual_unit || "新台幣億元"}／年）`) : null,
    fRow.annual_detail ? h("p", { class: "lng-ann-detail" }, fRow.annual_detail) : null,
    (fRow.annual_method || []).length ? h("ul", { class: "lng-notes lng-ann-method" }, fRow.annual_method.map((t) => h("li", {}, t))) : null,
    lngAnnTable(fRow),
    h("h4", { class: "lng-f-h" }, "來源與資料品質"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data lng-src" },
      h("thead", {}, h("tr", {}, h("th", {}, "來源"), h("th", {}, "用在哪裡"), h("th", {}, "抓取日"))),
      h("tbody", {}, (S.sources || []).map((s) => h("tr", {}, h("td", { class: "lng-wrap" }, s.url ? h("a", { href: s.url, target: "_blank", rel: "noopener" }, s.name) : s.name, s.note ? h("span", { class: "sub" }, s.note) : null),
        h("td", { class: "lng-wrap" }, s.used), h("td", {}, s.fetched || "—")))))),
    h("ul", { class: "lng-notes" },
      h("li", { class: "lng-recon" }, `和系統既有的月資料對帳（${q.recon_from || ""} 起、同一個月）：${recon.length} 條序列裡，差超過 ${q.recon_thr}% 的有 ${over.length} 條`
        + (over.length ? `（${over.map((x) => `${rname(x)} ${x.n_over} 個月`).join("、")}）。` : "。")),
      noted.map((x) => h("li", { class: "lng-recon-n", "data-s": x.id }, `${rname(x)}：${x.note}`)),
      h("li", {}, `外資月報表 ${qt.bfi_month_cached ?? "—"}／${qt.bfi_month_expected ?? "—"} 份；證交所融資 ${qt.margin_months ?? "—"} 個月（${qt.margin_first || "—"}～${qt.margin_last || "—"}）；外資年度估計 ${(qt.annual || {}).n ?? 0} 年。`),
      (q.xcheck || []).map((x) => h("li", { class: "lng-xcheck", "data-s": x.id }, `${x.name}：${x.a} 和 ${x.b} 每月核對 ${lngFix(x.n, 0)} 個月（${x.first}～${x.last}），最大差 ${lngFix(x.max_abs, 3)} 個百分點；差超過 ${x.thr} 個百分點的 ${lngFix(x.n_over, 0)} 個月${x.n_over ? `（${x.over.slice(0, 6).map((o) => o.m).join("、")}${x.over.length > 6 ? "…" : ""}）` : ""}。`)),
      (q.warnings || []).map((t) => h("li", {}, t))),
    h("h4", { class: "lng-f-h" }, "看數字"),
    lngNums(S, lngMarketPanels(S).map((p) => ({ ...p, series: p.series.map((s) => ({ ...s, on: true })) })), "① 四大市場：每年 12 月與最新一個月"),
    lngNums(S, lngTwPanels(S), "③ 台股：每年 12 月與最新一個月"));
  foot.classList.add("lng-foot");
  g.append(h("div", { class: "span-12" }, foot));

  drawChips();
  mount(ch1.plot, ch1.render);
  mount(ch3.plot, ch3.render);
  mount(zmGrid, drawZmCharts);
});
