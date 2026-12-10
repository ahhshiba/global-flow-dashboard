"use strict";
/* 推論分頁的圖（2026-11-28，規格 R）：每一條推論一張「看一眼就懂結論」的圖，文字與表格退到圖下面當佐證。
   只把已有的結果畫出來：結論、判準、等級、檢定一個都不改。資料＝GFD.infer（site.json，圖用的新數字在 viz 鍵，Python 算好、附 prov）
   與 GFD.infer_tests（tests.json）。純 SVG，沿用 10-core.js 的 h／sv／mount／showTip／tipRow／linTicks／fmtAxis／moreBox／emNums。
   圖上的滑過數字在這裡進位（infRound，ROUND_HALF_UP，同 28-infer.js）；句子裡的數字都從 JSON 原始值只進位一次。
   顏色：類別色 --s1～--s4（危機 2000＝s1、2008＝s2、2020＝s3、2022＝s4，每張圖一致）；上升／下降＝--div-pos／--div-neg、持平＝--div-mid、沒資料＝斜線底；
   背景、對照用灰（--line-strong）。文字一律用文字色（--ink／--ink-2／--muted），不用系列色。 */

const IVZ_UP = "var(--div-pos)", IVZ_DN = "var(--div-neg)", IVZ_FLAT = "var(--div-mid)", IVZ_GRAY = "var(--line-strong)";
const IVZ_PEAK = { fedcut01: "var(--s1)", lehman: "var(--s2)", covid_early20: "var(--s3)" };      // 危機高點的顏色（推論 3 的兩張圖共用；跌 50% 啞鈴圖改用空心／實心，不用顏色）
const IVZ_PEAK_NAME = { fedcut01: "2000 高點（.com）", lehman: "2007 高點（金融海嘯）", covid_early20: "2020 高點（新冠）" };
const IVZ_REF = { 2000: "var(--s1)", 2008: "var(--s2)", 2020: "var(--s3)", 2022: "var(--s4)" };   // 推論 4 的四個歷史高點前
let IVZ_UID = 0;

/* 一張圖的外框：怎麼讀（上）→ 圖 → 看到什麼（下）→ 看數字（點開的表格替代） */
function ivzFig(id, o) {
  return h("figure", { class: "ivz", "data-viz": id },
    o.title ? h("h4", { class: "inf-h4 ivz-title" }, o.title) : null,
    h("p", { class: "ivz-how" }, h("b", {}, "怎麼讀這張圖："), o.how),
    o.legend || null,
    o.body,
    o.seen ? h("p", { class: "inf-seen ivz-seen" }, h("b", {}, "看到什麼："), ...emNums(o.seen)) : null,
    o.after || null,
    o.table ? moreBox(o.tableLabel || "看數字（這張圖的表格）", o.table) : null);
}
/* 圖例：items＝[{name, color, kind: "rect"|"line"|"dot"|"hollow"|"hatch"|"split"|"tick"}] */
function ivzLegend(items) {
  return h("div", { class: "legend ivz-legend" }, items.filter(Boolean).map((x) => h("span", { class: "ivz-lg" },
    h("i", { class: `ivz-key ivz-key-${x.kind || "rect"}`, style: x.color ? `--c:${x.color}` : null, "aria-hidden": "true" }), x.name)));
}
function ivzBox(draw, cls) {
  const box = h("div", { class: "chart ivz-box" + (cls ? " " + cls : "") });
  queueMicrotask(() => mount(box, () => { try { draw(box); } catch (err) { console.error(err); box.replaceChildren(h("p", { class: "empty" }, `這張圖繪製失敗：${err.message}`)); } }));
  return box;
}
function ivzSvg(W, H, label, cls) {
  return sv("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", class: "ivz-svg" + (cls ? " " + cls : ""), "aria-label": label });
}
/* 每個標記自己的滑過提示（長條、點、格子）：hit 是透明的較大目標；鍵盤 focus 顯示同樣內容 */
function ivzHit(svg, attrs, html, mark) {
  const r = sv("rect", Object.assign({ class: "ivz-hit", tabindex: 0 }, attrs));
  const on = (e) => {
    if (mark) mark.classList.add("ivz-on");
    const b = r.getBoundingClientRect();
    showTip(typeof html === "function" ? html() : html, e && e.clientX != null ? e.clientX : b.left + b.width / 2, e && e.clientY != null ? e.clientY : b.top);
  };
  const off = () => { if (mark) mark.classList.remove("ivz-on"); hideTip(); };
  r.addEventListener("pointermove", on); r.addEventListener("pointerdown", on); r.addEventListener("focus", () => on(null));
  r.addEventListener("pointerleave", off); r.addEventListener("blur", off);
  svg.append(r);
  return r;
}
const ivzNum = (v) => (Number.isInteger(v) ? String(v) : infRound(v, 1));      // 門檻：整數照寫，有小數的進位到一位
const ivzW = (host, min) => Math.max(min || 260, host.clientWidth || 600);
const ivzT = (x, y, txt, attrs) => sv("text", Object.assign({ x, y }, attrs || {}), txt);
const ivzTipH = (t) => `<div class="tip-h">${esc(t)}</div>`;
const ivzTipL = (t) => `<div class="tip-note">${esc(t)}</div>`;
const ivzShort = (name) => String(name || "").replace(/（[^）]*）/g, "").replace(/^投機客/, "").replace(/^聯準會對沖基金資產負債表：/, "聯準會：").trim();
const ivzSegShort = (s) => `${s.name.slice(0, 4)} ${s.name.slice(5).replace(/^(國際炒家)?/, "").slice(0, 4)}`;
function ivzTable(head, rows, cls) {
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data ivz-tab " + (cls || "") },
    h("thead", {}, h("tr", {}, head.map((x) => h("th", {}, x)))), h("tbody", {}, rows.map((r) => h("tr", {}, r.map((x) => h("td", {}, x == null ? "—" : x)))))));
}

/* ═════════ 0. 總覽：實際 vs 純運氣 ═════════ */
function ivzOverviewRows(D, T) {
  const rows = [];
  const M = D && D.moves, CT = M && M.corr_test, L = D && D.lead, V = (D && D.viz) || {};
  if (M) rows.push({ id: "moves_crisis", q: "推論 1 大跌時錢往哪移（危機 3 段）", what: "每段都同向的資金動作", unit: "個", act: M.n_cons, thr: M.expect, m: M.n_comp,
    thrName: "純運氣預期（擲銅板的平均）", cmp: ">", grade: M.grade, note: `比了 ${M.n_comp} 個動作` });
  if (CT) rows.push({ id: "moves_corr", q: "推論 1 大跌時錢往哪移（修正 13 段）", what: "原始 p ≤ 0.10 的資金動作", unit: "個", act: CT.raw_obs, thr: CT.raw_p95, m: CT.m,
    thrName: "隨機對照第 95 百分位", cmp: ">", grade: CT.card_grade, note: `BH 校正後成立 ${CT.n_sig} 個；比了 ${CT.m} 個動作` });
  const A = T && T.A, SM = A && A.summary;
  if (SM) {
    rows.push({ id: "a_chase", q: "檢定 A 熱錢追價（跟在價格後面）", what: "原始 p ≤ 0.10 的組", unit: "組", act: SM.raw10_chase, thr: SM.null_p95_chase, m: A.n_groups,
      thrName: "隨機對照第 95 百分位", cmp: ">", grade: SM.grade_chase, note: `BH 校正後成立 ${SM.n_sig_chase} 組；比了 ${A.n_groups} 組` });
    rows.push({ id: "a_lead", q: "檢定 A 熱錢領先（走在價格前面）", what: "原始 p ≤ 0.10 的組", unit: "組", act: SM.raw10_lead, thr: SM.null_p95_lead, m: A.n_groups,
      thrName: "隨機對照第 95 百分位", cmp: ">", grade: SM.grade_lead, note: `比了 ${A.n_groups} 組` });
    rows.push({ id: "a_avail", q: "檢定 A 公布後外人能不能用", what: "原始 p ≤ 0.10 的組", unit: "組", act: SM.raw10_avail, thr: SM.null_p95_avail, m: A.n_groups,
      thrName: "隨機對照第 95 百分位", cmp: ">", grade: SM.grade_avail, note: `BH 校正後成立 ${SM.n_sig_avail} 組；比了 ${A.n_groups} 組` });
  }
  if (L && V.overview_lead) rows.push({ id: "lead", q: "推論 3 大跌前機構有沒有先動", what: "危機高點前都先撤退、又和隨機分得開的量", unit: "個", act: L.n_good, thr: V.overview_lead.need, m: L.n_comp,
    thrName: "整卡規則：至少一半", cmp: "≥", grade: L.grade, note: `只用高點前已公布的讀數：${L.n_good_pub} 個；比了 ${L.n_comp} 個量` });
  const B = T && T.B;
  if (B) rows.push({ id: "b", q: "檢定 B 主動加碼的產業之後有沒有比較好", what: "原始 p ≤ 0.10 的檢定", unit: "個", act: B.n_raw10, thr: B.null_p95, m: B.m,
    thrName: "隨機對照第 95 百分位", cmp: ">", grade: B.grade, note: `${B.ext ? `11 產業版（登記後）${B.ext.n_raw10} 個；` : ""}比了 ${B.m} 個檢定` });
  return rows;
}
function ivzOverview(D, T) {
  const rows = ivzOverviewRows(D, T);
  const N = D && D.now;
  if (!rows.length) return null;
  const over = rows.filter((r) => (r.cmp === ">" ? r.act > r.thr : r.act >= r.thr));
  const list = h("div", { class: "ivz-ov" });
  for (const r of rows) {
    const box = ivzBox((host) => {
      const W = ivzW(host, 200), H = 44, ml = 4, mr = 30, pw = W - ml - mr, y0 = 14, bh = 12;
      const X = (v) => ml + (Math.max(0, v) / (r.m || 1)) * pw;
      const svg = ivzSvg(W, H, `${r.q}：實際 ${r.act}、門檻 ${ivzNum(r.thr)}、最多 ${r.m}`);
      svg.append(sv("rect", { x: ml, y: y0, width: pw, height: bh, rx: 2, class: "ivz-track" }));
      for (let k = 1; k < r.m; k++) if (r.m <= 40) svg.append(sv("line", { x1: X(k), x2: X(k), y1: y0, y2: y0 + bh, class: "ivz-tick-in" }));
      const bar = sv("rect", { x: ml, y: y0, width: Math.max(0, X(r.act) - ml), height: bh, rx: 2, class: "ivz-ov-bar" });
      svg.append(bar);
      const tx = X(r.thr);
      svg.append(sv("line", { x1: tx, x2: tx, y1: y0 - 6, y2: y0 + bh + 6, class: "ivz-thr" }));
      svg.append(ivzT(Math.min(tx, W - mr - 2), y0 + bh + 17, `${r.cmp === ">" ? "要超過" : "要 ≥"} ${ivzNum(r.thr)}`, { class: "lbl", "text-anchor": tx > W * 0.7 ? "end" : "middle" }));
      svg.append(ivzT(X(r.act) + 4, y0 + bh - 2, String(r.act), { class: "ivz-val" }));
      svg.append(ivzT(ml + pw + 4, y0 + bh - 2, String(r.m), { class: "lbl" }));
      ivzHit(svg, { x: ml, y: 0, width: pw, height: H }, ivzTipH(r.q) + tipRow("var(--s1)", `實際（${r.what}）`, `${r.act} ${r.unit}`)
        + tipRow("var(--ink)", r.thrName, `${ivzNum(r.thr)} ${r.unit}`) + tipRow("var(--line-strong)", "比了幾個", `${r.m} ${r.unit}`), bar);
      host.replaceChildren(svg);
    });
    list.append(h("div", { class: "ivz-ov-row", "data-ov": r.id },
      h("div", { class: "ivz-ov-q" }, h("b", {}, r.q), h("span", { class: "sub" }, `${r.what}：實際 ${r.act} ${r.unit}；${r.thrName} ${ivzNum(r.thr)} ${r.unit}。${r.note}`)),
      box, h("div", { class: "ivz-ov-g" }, infGrade(r.grade))));
  }
  if (N) list.append(h("div", { class: "ivz-ov-row ivz-ov-desc", "data-ov": "now" }, h("div", { class: "ivz-ov-q" }, h("b", {}, "推論 4 現在的位置"),
    h("span", { class: "sub" }, `描述，不評等：${N.rows.length} 個指標裡在自己歷史第 90 百分位以上的 ${N.rows.filter((x) => fin(x.pct) && x.pct >= 90).length} 個、第 10 百分位以下的 ${N.rows.filter((x) => fin(x.pct) && x.pct <= 10).length} 個；百分位高不代表接下來會跌。`)), h("div", { class: "ivz-ov-none" }, "描述，不評等（不畫條）"), h("div", { class: "ivz-ov-g" }, infGrade(N.grade))));
  const table = ivzTable(["問題", "數什麼", "實際", "門檻（是哪一種）", "比了幾個", "等級"],
    rows.map((r) => [r.q, r.what, `${r.act} ${r.unit}`, `${r.cmp} ${ivzNum(r.thr)}（${r.thrName}）`, `${r.m} ${r.unit}`, r.grade]));
  return ivzFig("0", {
    how: "每一列是一個問題。灰色軌道的全長＝那一列一共比了幾個（各列的單位不同：動作、組、量、檢定，所以只看同一列裡藍條有沒有超過黑色刻度，不要拿不同列的長度互比）。"
      + "藍條＝實際「有訊號」的個數，黑色刻度＝那一列的整卡規則要超過的門檻（多半是隨機對照的第 95 百分位；危機組是擲銅板的純運氣預期；推論 3 是「至少一半」）。藍條沒超過刻度＝和運氣分不開。",
    body: list,
    seen: `${rows.length} 列裡，實際個數超過門檻的有 ${over.length} 列（${over.map((r) => r.q.replace(/^(推論 \d|檢定 [AB]) /, "")).join("、") || "沒有"}）；其他 ${rows.length - over.length} 列落在運氣的範圍內。推論 4 是描述，不評等。`,
    table, tableLabel: "看數字（總覽的表格）" });
}

/* ═════════ 1a. 動作 × 事件 熱圖 ═════════ */
const IVZ_KIND = [["price", "價格（背景，不評等）"], ["cftc", "CFTC 期貨部位"], ["13f", "13F（多家機構的多數）"], ["brk", "波克夏"], ["pf", "Form PF（對沖基金合計）"],
  ["fed", "聯準會（對沖基金資產負債表）"], ["nport", "N-PORT（AQR、Man 公開基金）"]];
function ivzHatchDefs(svg) {
  const id = "ivz-hatch-" + (++IVZ_UID);
  const defs = sv("defs");
  const p = sv("pattern", { id, width: 5, height: 5, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" });
  p.append(sv("rect", { width: 5, height: 5, class: "ivz-hatch-bg" }), sv("line", { x1: 0, y1: 0, x2: 0, y2: 5, class: "ivz-hatch-ln" }));
  defs.append(p);
  svg.append(defs);
  return `url(#${id})`;
}
function ivzCellMark(svg, x, y, w, hh, dir, hatch) {
  const g = sv("g", { class: "ivz-cell" });
  if (dir === "↑" || dir === "↓" || dir === "持平") g.append(sv("rect", { x, y, width: w, height: hh, rx: 2, style: `fill:${dir === "↑" ? IVZ_UP : dir === "↓" ? IVZ_DN : IVZ_FLAT}` }));
  else if (dir === "不一致") {
    g.append(sv("path", { d: `M${x},${y}h${w}L${x},${y + hh}z`, style: `fill:${IVZ_UP}` }), sv("path", { d: `M${x + w},${y}v${hh}h${-w}z`, style: `fill:${IVZ_DN}` }));
  } else g.append(sv("rect", { x: x + 0.5, y: y + 0.5, width: w - 1, height: hh - 1, rx: 2, class: "ivz-na", style: `fill:${hatch}` }));
  svg.append(g);
  return g;
}
function ivzHeat(M) {
  const segs = Object.fromEntries(M.segs.map((s) => [s.id, s]));
  const cols = [...M.groups.crisis, ...M.groups.correction];
  const all = [...M.prices, ...M.rows];
  const groups = IVZ_KIND.map(([k, name]) => ({ k, name, rows: all.filter((r) => r.kind === k) })).filter((g) => g.rows.length);
  const shared = (r, g, sid) => ((r.sum[g] || {}).shared || []).includes(sid);
  const box = ivzBox((host) => {
    const cw = 24, ch = 15, gap = 3, lw = 214, top = 96, sep = 14, rw = 118;
    const W = lw + cols.length * cw + sep + rw + 8;
    let y = top;
    const lay = [];
    for (const g of groups) { lay.push({ head: g.name, y }); y += 18; for (const r of g.rows) { lay.push({ r, y }); y += ch + gap; } y += 4; }
    const H = y + 6;
    const svg = ivzSvg(W, H, `動作 × 事件：${all.length} 列 × ${cols.length} 段，格子顏色＝方向`, "ivz-heat");
    const hatch = ivzHatchDefs(svg);
    const cx = (i) => lw + i * cw + (i >= M.groups.crisis.length ? sep : 0);
    svg.append(ivzT(cx(0), 12, "危機組", { class: "lbl ivz-strong" }), ivzT(cx(0), 25, "跌 ≥ 30%", { class: "lbl" }),
      ivzT(cx(M.groups.crisis.length), 12, "修正組（跌 10～30%，依時間由左到右）", { class: "lbl" }));
    cols.forEach((sid, i) => {
      const t = ivzT(0, 0, ivzSegShort(segs[sid]), { class: "lbl ivz-colh", transform: `translate(${cx(i) + cw / 2 + 3},${top - 6}) rotate(-58)` });
      svg.append(t);
    });
    const nc = M.groups.crisis.length;
    svg.append(sv("rect", { x: cx(0) - 2, y: top - 2, width: nc * cw + 2, height: H - top - 4, rx: 3, class: "ivz-crisis-frame" }));
    svg.append(ivzT(lw + cols.length * cw + sep + 6, top - 6, "同向 k/n", { class: "lbl ivz-strong" }));
    for (const it of lay) {
      if (it.head) { svg.append(ivzT(0, it.y + 12, it.head, { class: "lbl ivz-strong" })); continue; }
      const r = it.r;
      svg.append(ivzT(0, it.y + ch - 3, ivzShort(r.name).slice(0, 19), { class: "lbl" }));
      cols.forEach((sid, i) => {
        const c = r.cells[sid];
        const mark = ivzCellMark(svg, cx(i), it.y, cw - 3, ch, c ? c.dir : null, hatch);
        const sh = shared(r, M.groups.crisis.includes(sid) ? "crisis" : "correction", sid);
        if (sh) svg.append(sv("circle", { cx: cx(i) + (cw - 3) / 2, cy: it.y + ch / 2, r: 2.6, class: "ivz-shared" }));
        const s = segs[sid];
        ivzHit(svg, { x: cx(i) - 1, y: it.y - 1, width: cw, height: ch + gap }, () => ivzTipH(`${s.name}（−${infRound(s.dd, 1)}%）`)
          + `<div class="tip-note">${esc(r.name)}</div>`
          + tipRow(c && c.dir === "↑" ? IVZ_UP : c && c.dir === "↓" ? IVZ_DN : IVZ_FLAT, "段前 → 低點附近", esc(r.txt[sid] || "沒資料"))
          + (c && c.da ? ivzTipL(`${c.da} → ${c.db}`) : c && c.ya ? ivzTipL(`${c.ya} 年底 → ${c.yb} 年底`) : "")
          + (r.txt_post && r.txt_post[sid] ? ivzTipL(`段前 → 段後：${r.txt_post[sid]}`) : "")
          + (sh ? ivzTipL("和前一段共用同一筆讀數，不重複計") : ""), mark);
      });
      const bx = lw + cols.length * cw + sep + 6, bw = 40;
      [["crisis", 0], ["correction", 1]].forEach(([g, k]) => {
        const S = r.sum[g];
        const n = S.n || 0, top_ = S.top, kk = n && top_ ? S.cnt[top_] || 0 : 0;
        const yy = it.y + 1 + k * 7;
        svg.append(sv("rect", { x: bx, y: yy, width: bw, height: 5, rx: 1, class: "ivz-track" }));
        if (n) svg.append(sv("rect", { x: bx, y: yy, width: (bw * kk) / n, height: 5, rx: 1, style: `fill:${top_ === "↑" ? IVZ_UP : top_ === "↓" ? IVZ_DN : IVZ_FLAT}` }));
      });
      svg.append(ivzT(bx + bw + 4, it.y + ch - 3, `${r.sum.crisis.kn}｜${r.sum.correction.kn}`, { class: "lbl ivz-num" }));
    }
    host.replaceChildren(svg);
  }, "ivz-scroll");
  const anyShared = all.some((r) => ["crisis", "correction"].some((g) => ((r.sum[g] || {}).shared || []).length));
  return { box: h("div", {}, h("p", { class: "ivz-scrollhint" }, "（螢幕窄時，這張圖可以在框裡左右滑動看全部 16 段）"), box), legend: ivzLegend([{ name: "上升（↑）", color: IVZ_UP }, { name: "下降（↓）", color: IVZ_DN }, { name: "持平（變化小於門檻）", color: IVZ_FLAT },
    { name: "不一致（多家機構意見分歧）", kind: "split" }, { name: "沒資料", kind: "hatch" }, anyShared ? { name: "和前一段共用同一筆（不重複計）", kind: "dot" } : null,
    { name: "右邊小橫條：上＝危機組、下＝修正組最多的那個方向占幾段", kind: "tick" }]) };
}

/* ═════════ 1b. 跌 50%：啞鈴圖（單位不同的分成小圖） ═════════ */
function ivzDumbbell(M) {
  const S = M.dd50.segs;
  if (S.length < 2) return null;
  const [s0, s1] = S;
  const col = ["var(--ink-2)", "var(--ink)"];      // 兩段用形狀分（空心＝第一段、實心＝第二段），不用顏色：這張夾在紅藍方向圖之間，藍色已經代表「下降」
  const panels = [
    { name: "期貨淨部位（個百分點）", rows: M.dd50.rows.filter((r) => r.kind === "cftc"), suf: " 個百分點" },
    { name: "價格（%，背景）", rows: M.dd50.rows.filter((r) => r.kind === "price" && r.unit === "%"), suf: "%" },
    { name: "10 年殖利率（bp，背景）", rows: M.dd50.rows.filter((r) => r.kind === "price" && r.unit === "bp"), suf: "bp" },
  ].filter((p) => p.rows.length);
  const wrap = h("div", { class: "ivz-dd50" });
  for (const P of panels) {
    wrap.append(h("p", { class: "ivz-sub" }, P.name), ivzBox((host) => {
      const W = ivzW(host, 300), lw = Math.min(170, W * 0.36), rw = 54, rh = 20, mt = 6, mb = 22;
      const vals = P.rows.flatMap((r) => S.map((s) => r.vals[s.id]).filter(fin));
      const t = linTicks(Math.min(0, ...vals), Math.max(0, ...vals), 4);
      const pw = W - lw - rw - 8, H = mt + P.rows.length * rh + mb;
      const X = (v) => lw + ((v - t.min) / ((t.max - t.min) || 1)) * pw;
      const svg = ivzSvg(W, H, `跌 50%：${P.name}`);
      for (const v of t.ticks) {
        svg.append(sv("line", { x1: X(v), x2: X(v), y1: mt, y2: H - mb, class: v === 0 ? "ivz-zero" : "ivz-grid" }));
        svg.append(ivzT(X(v), H - 6, fmtAxis(v), { "text-anchor": "middle" }));
      }
      P.rows.forEach((r, i) => {
        const y = mt + i * rh + rh / 2;
        const a = r.vals[s0.id], b = r.vals[s1.id];
        const same = r.same;
        svg.append(ivzT(0, y + 4, ivzShort(r.name).slice(0, 16), { class: "lbl" }));
        if (fin(a) && fin(b)) svg.append(sv("line", { x1: X(a), x2: X(b), y1: y, y2: y, class: same ? "ivz-db-same" : "ivz-db-diff" }));
        [a, b].forEach((v, k) => { if (fin(v)) svg.append(sv("circle", { cx: X(v), cy: y, r: 4.5, class: k ? "ivz-db-b" : "ivz-db-a" })); });
        svg.append(ivzT(W - rw + 4, y + 4, r.n < 2 ? "只有一段" : same ? (r.dirs[0] === "↑" ? "↑↑ 同向" : "↓↓ 同向") : "方向不同", { class: same ? "lbl ivz-strong" : "lbl" }));
        ivzHit(svg, { x: 0, y: y - rh / 2, width: W, height: rh }, ivzTipH(r.name)
          + S.map((s, k) => tipRow(col[k], infSegName(s), fin(r.vals[s.id]) ? infRound(r.vals[s.id], 1) + P.suf + `（${r.dirs[k] || "沒資料"}）` : "沒資料")).join(""));
      });
      host.replaceChildren(svg);
    }));
  }
  const f13 = M.dd50.rows.filter((r) => r.kind === "13f");
  if (f13.length) wrap.append(h("p", { class: "ivz-sub" }, "13F（多家機構；單位是家數，不和上面共用軸，另列）"),
    h("ul", { class: "tw-notes ivz-f13" }, f13.map((r) => h("li", {}, h("b", {}, ivzShort(r.name)), "：", S.map((s) => `${s.name.slice(0, 4)} ${r.cells[s.id] || "沒資料"}`).join("；")))));
  return { wrap, legend: ivzLegend([{ name: infSegName(s0), color: col[0], kind: "hollow" }, { name: infSegName(s1), color: col[1], kind: "dot" },
    { name: "兩段同向（深色連線）", kind: "line", color: "var(--ink-2)" }, { name: "方向不同（淺色連線）", kind: "line", color: "var(--line-strong)" }]) };
}

/* ═════════ 1c. 修正組逐動作：發散長條 ═════════ */
function ivzCorrBars(M, V) {
  const CT = M.corr_test, need = (V && V.bh_need && V.bh_need.rows) || {};
  const rows = CT.rows.filter((x) => x.p != null).slice().sort((a, b) => (b.k / b.n) - (a.k / a.n) || b.n - a.n || (a.p - b.p));
  const box = ivzBox((host) => {
    const W = ivzW(host, 320), wide = W >= 640, lw = Math.min(190, W * 0.34), rw = wide ? 230 : Math.min(118, W * 0.3), rh = 19, mt = 20, mb = 22;
    const nmax = Math.max(...rows.map((x) => x.n));
    const pw = W - lw - rw - 6, cx = lw + pw / 2, U = pw / 2 / nmax;
    const H = mt + rows.length * rh + mb;
    const svg = ivzSvg(W, H, `修正組 ${CT.m} 個動作：往下的段數（左）與往上的段數（右）`);
    svg.append(ivzT(cx - 6, 12, "← 下降的段數", { class: "lbl", "text-anchor": "end" }), ivzT(cx + 6, 12, "上升的段數 →", { class: "lbl" }));
    for (let k = 0; k <= nmax; k += nmax > 8 ? 4 : 2) {
      [cx - k * U, cx + k * U].forEach((x) => svg.append(sv("line", { x1: x, x2: x, y1: mt, y2: H - mb, class: k ? "ivz-grid" : "ivz-zero" })));
      svg.append(ivzT(cx - k * U, H - 6, String(k), { "text-anchor": "middle" }));
      if (k) svg.append(ivzT(cx + k * U, H - 6, String(k), { "text-anchor": "middle" }));
    }
    rows.forEach((x, i) => {
      const y = mt + i * rh + 3, bh = rh - 7;
      const flag = x.p <= 0.10;
      svg.append(ivzT(0, y + bh - 1, (flag ? "★ " : "") + ivzShort(x.name).slice(0, 15), { class: flag ? "lbl ivz-strong" : "lbl" }));
      const g = sv("g");
      if (x.down) g.append(sv("rect", { x: cx - x.down * U, y, width: x.down * U - 1, height: bh, rx: 2, style: `fill:${IVZ_DN}` }));
      if (x.up) g.append(sv("rect", { x: cx + 1, y, width: x.up * U - 1, height: bh, rx: 2, style: `fill:${IVZ_UP}` }));
      svg.append(g);
      const nd = need[x.id];
      const side = x.up > x.down ? 1 : -1;
      if (nd && nd.need != null) {
        const tx = cx + side * nd.need * U;
        svg.append(sv("line", { x1: tx, x2: tx, y1: y - 2, y2: y + bh + 2, class: "ivz-thr" }));
      }
      const needTxt = nd ? (nd.need != null ? `要 ${nd.need}/${x.n}` : "全同向也不夠") : "";
      svg.append(ivzT(W - rw + 6, y + bh - 1, wide ? `${x.kn}${flag ? ` p ${x.p_txt}` : ""}｜${needTxt}` : x.kn, { class: flag ? "lbl ivz-strong ivz-num" : "lbl ivz-num" }));
      ivzHit(svg, { x: 0, y: y - 3, width: W, height: rh }, () => ivzTipH(x.name) + tipRow(IVZ_DN, "下降的段數", String(x.down)) + tipRow(IVZ_UP, "上升的段數", String(x.up))
        + tipRow("var(--ink)", "原始 p（雙尾符號檢定）", x.p_txt) + tipRow("var(--ink)", "BH 校正後", x.bh ? "成立" : "不成立")
        + ivzTipL(nd ? (nd.need != null ? `其他動作不變時，要 ${nd.need}/${x.n} 段同向，BH 才會判它成立` : `就算 ${x.n}/${x.n} 段全部同向（p ${infRound(nd.p_all, 3)}），BH 也不會判它成立`) : ""), g);
    });
    host.replaceChildren(svg);
  });
  const top = rows.filter((x) => x.p <= 0.10);
  const fx = top.map((x) => { const nd = need[x.id]; return `${ivzShort(x.name)} ${x.kn}（要 ${nd && nd.need != null ? nd.need + "/" + x.n : "全部同向也不夠"}）`; });
  return { box, top, fx, legend: ivzLegend([{ name: "下降的段數", color: IVZ_DN }, { name: "上升的段數", color: IVZ_UP },
    { name: "黑色刻度＝其他動作不變時，BH 校正後要成立需要的同向段數（沒有刻度＝全部同向也不夠）", kind: "tick" }, { name: "★＝原始 p ≤ 0.10（沒過校正）", kind: "none" }]) };
}

/* ═════════ 2a. 追價散布圖（格子密度）＋ k=+1 對照 ═════════ */
function ivzScatterPanel(host, P, o) {
  const W = ivzW(host, 260), H = Math.min(300, Math.max(220, W * 0.72)), ml = 44, mr = 10, mt = 26, mb = 34, pw = W - ml - mr, ph = H - mt - mb;
  const tx = linTicks(Math.min(...P.xs), Math.max(...P.xs), 4), ty = linTicks(Math.min(...P.ys), Math.max(...P.ys), 4);
  const X = (v) => ml + ((v - tx.min) / (tx.max - tx.min)) * pw, Y = (v) => mt + (1 - (v - ty.min) / (ty.max - ty.min)) * ph;
  const svg = ivzSvg(W, H, `${o.title}：${P.xs.length} 個點，r = ${itS(P.r, 3)}`);
  for (const v of tx.ticks) { svg.append(sv("line", { x1: X(v), x2: X(v), y1: mt, y2: mt + ph, class: v === 0 ? "ivz-zero" : "ivz-grid" })); svg.append(ivzT(X(v), H - 18, fmtAxis(v), { "text-anchor": "middle" })); }
  for (const v of ty.ticks) { svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "ivz-zero" : "ivz-grid" })); svg.append(ivzT(ml - 5, Y(v) + 3.5, fmtAxis(v), { "text-anchor": "end" })); }
  const NB = W < 400 ? 20 : 28, bw = pw / NB, bh = ph / NB, cnt = new Map();
  P.xs.forEach((x, i) => { const a = Math.min(NB - 1, Math.floor((X(x) - ml) / bw)), b = Math.min(NB - 1, Math.floor((Y(P.ys[i]) - mt) / bh)); const k = a * NB + b; cnt.set(k, (cnt.get(k) || 0) + 1); });
  const mx = Math.max(...cnt.values());
  for (const [k, c] of cnt) {
    const a = Math.floor(k / NB), b = k % NB;
    const cell = sv("rect", { x: ml + a * bw + 0.5, y: mt + b * bh + 0.5, width: bw - 1, height: bh - 1, class: "ivz-dens", style: `fill-opacity:${(0.14 + 0.86 * Math.sqrt(c / mx)).toFixed(3)}` });
    svg.append(cell);
    const x0 = tx.min + (a / NB) * (tx.max - tx.min), x1 = tx.min + ((a + 1) / NB) * (tx.max - tx.min);
    const y1 = ty.max - (b / NB) * (ty.max - ty.min), y0 = ty.max - ((b + 1) / NB) * (ty.max - ty.min);
    ivzHit(svg, { x: ml + a * bw, y: mt + b * bh, width: bw, height: bh }, () => ivzTipH(`${c} 週`) + ivzTipL(`${o.xName} ${infRound(x0, 1)}～${infRound(x1, 1)}；${o.yName} ${infRound(y0, 1)}～${infRound(y1, 1)}`), cell);
  }
  const xa = tx.min, xb = tx.max;
  svg.append(sv("line", { x1: X(xa), x2: X(xb), y1: Y(P.a + P.b * xa), y2: Y(P.a + P.b * xb), class: "ivz-ols" }));
  svg.append(ivzT(ml + 4, mt - 10, `r = ${itS(P.r, 2)}，r² = ${infRound(100 * P.r2, 1)}%（${P.xs.length} 週）`, { class: "lbl ivz-strong" }));
  svg.append(ivzT(ml + pw / 2, H - 3, o.xName, { class: "lbl", "text-anchor": "middle" }));
  host.replaceChildren(svg, h("p", { class: "ivz-axis-y" }, `縱軸：${o.yName}`));
}
function ivzScatter(T, D) {
  const V = D && D.viz && D.viz.tests, S = V && V.scatter;
  const cell = T && T.A && T.A.cells.find((c) => c.id === (S && S.group));
  if (!S || !cell) return null;
  const pair = (k) => {
    const xs = [], ys = [];
    for (let t = 0; t < S.dates.length; t++) {
      const j = t + k;
      if (j < 0 || j >= S.dates.length || !fin(S.dpos[t]) || !fin(S.ret[j])) continue;
      if (k === -1) { xs.push(S.ret[j]); ys.push(S.dpos[t]); } else { xs.push(S.dpos[t]); ys.push(S.ret[j]); }
    }
    const q = k === -1 ? S.k_m1 : S.k_p1;
    return { xs, ys, r: q.r, r2: q.r2, a: q.intercept, b: q.slope };
  };
  const P1 = pair(-1), P2 = pair(1), H1 = cell.hyp.H1, H2 = cell.hyp.H2;
  const grid = h("div", { class: "ivz-pair" },
    h("div", {}, h("p", { class: "ivz-sub" }, `追價（k = −1）：${H1.grade}`), ivzBox((host) => ivzScatterPanel(host, P1, { title: "追價", xName: "上一週 S&P 500 報酬（%）", yName: "這一週淨部位變化（個百分點）" }))),
    h("div", {}, h("p", { class: "ivz-sub" }, `對照：領先（k = +1）：${H2.grade}`), ivzBox((host) => ivzScatterPanel(host, P2, { title: "領先", xName: "這一週淨部位變化（個百分點）", yName: "下一週 S&P 500 報酬（%）" }))));
  const table = ivzTable(["", "週數", "相關 r", "r²", "斜率（只為畫圖）", "檢定 A 的 r（tests.json）", "原始 p", "等級"],
    [["追價 k = −1", String(S.k_m1.n), itS(S.k_m1.r, 3), `${infRound(100 * S.k_m1.r2, 2)}%`, itS(S.k_m1.slope, 3), itS(H1.r, 3), itN(H1.p, 3), H1.grade],
      ["領先 k = +1", String(S.k_p1.n), itS(S.k_p1.r, 3), `${infRound(100 * S.k_p1.r2, 2)}%`, itS(S.k_p1.slope, 3), itS(H2.r, 3), itN(H2.p, 3), H2.grade]]);
  return ivzFig("2a", {
    title: `效果大小：${S.name}（事前指定的組，不是相關最大的那組）`,
    how: "每一格是一堆週，顏色越深＝那一格的週越多；黑線是最小平方線。左圖：橫軸是上一週的報酬、縱軸是這一週部位的變化——線往右上斜＝漲完之後才加碼（追價）。"
      + "右圖是對照：橫軸是這一週部位的變化、縱軸是下一週的報酬——線幾乎是平的＝部位變化看不出下一週。",
    body: grid,
    seen: `追價那張 r = ${itS(S.k_m1.r, 2)}（r² ${infRound(100 * S.k_m1.r2, 1)}%）：檢定「站得住」，但上一週的報酬只解釋這一週部位變化的約 ${infRound(100 * S.k_m1.r2, 1)}%，大部分是雲；`
      + `領先那張 r = ${itS(S.k_p1.r, 2)}（r² ${infRound(100 * S.k_p1.r2, 2)}%），線幾乎水平。`,
    table });
}

/* ═════════ 2b. 16 組的領先落後小圖陣列 ═════════ */
function ivzLLGrid(T) {
  const A = T && T.A;
  if (!A) return null;
  const cells = A.cells.filter((c) => c.hyp && c.leadlag && c.leadlag.length);
  const m = Math.max(0.15, ...cells.flatMap((c) => c.leadlag.map((v) => (fin(v.r) ? Math.abs(v.r) : 0)))) * 1.08;
  const grid = h("div", { class: "ivz-sm" });
  for (const c of cells) {
    const pass = [c.hyp.H1.sig ? "追價" : null, c.hyp.H2.sig ? "領先" : null].filter(Boolean);
    grid.append(h("div", { class: "ivz-sm-cell" + (pass.length ? " ivz-pass" : ""), "data-g": c.id },
      h("p", { class: "ivz-sm-h" }, c.name.replace(/ × .*$/, ""), h("span", { class: "sub" }, `${IT_FREQ[c.freq]}資料${pass.length ? `；${pass.join("、")}過校正` : ""}`)),
      ivzBox((host) => {
        const W = ivzW(host, 140), H = 92, ml = 26, mr = 4, mt = 6, mb = 16, pw = W - ml - mr, ph = H - mt - mb;
        const n = c.leadlag.length, bw = Math.max(2, (pw / n) * 0.66);
        const X = (i) => ml + ((i + 0.5) / n) * pw, Y = (v) => mt + (1 - (v + m) / (2 * m)) * ph;
        const svg = ivzSvg(W, H, `${c.name} 領先落後相關`);
        [-m * 0.8, 0, m * 0.8].forEach((v) => { const tv = Number(v.toPrecision(1)); svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(tv), y2: Y(tv), class: tv === 0 ? "ivz-zero" : "ivz-grid" }));
          svg.append(ivzT(ml - 3, Y(tv) + 3.5, tv === 0 ? "0" : tv.toFixed(1), { "text-anchor": "end" })); });
        c.leadlag.forEach((v, i) => {
          if (!fin(v.r)) return;
          const col = v.k === -1 ? "var(--s1)" : v.k === 1 ? "var(--s2)" : IVZ_GRAY;
          const b = sv("rect", { x: X(i) - bw / 2, y: Y(Math.max(0, v.r)), width: bw, height: Math.max(1, Math.abs(Y(v.r) - Y(0))), rx: 1, style: `fill:${col}`, class: "ivz-llbar" });
          svg.append(b);
          ivzHit(svg, { x: X(i) - pw / n / 2, y: mt, width: pw / n, height: ph }, `<div class="tip-h">${esc(c.name)}</div>` + tipRow(col, `k = ${v.k}`, `${itS(v.r, 3)}（n = ${v.n}）`)
            + (v.k === -1 ? ivzTipL(`追價檢定：${c.hyp.H1.grade}（原始 p ${itN(c.hyp.H1.p, 3)}）`) : v.k === 1 ? ivzTipL(`領先檢定：${c.hyp.H2.grade}（原始 p ${itN(c.hyp.H2.p, 3)}）`) : ivzTipL("只畫圖，沒有檢定")), b);
        });
        svg.append(ivzT(ml, H - 3, `−${n >> 1}`, { class: "lbl" }), ivzT(ml + pw, H - 3, `+${n >> 1}`, { class: "lbl", "text-anchor": "end" }), ivzT(X(n >> 1), H - 3, "0", { class: "lbl", "text-anchor": "middle" }));
        host.replaceChildren(svg);
      })));
  }
  const nPass = cells.filter((c) => c.hyp.H1.sig || c.hyp.H2.sig).length;
  const nH1 = cells.filter((c) => c.hyp.H1.sig).length, nH2 = cells.filter((c) => c.hyp.H2.sig).length;
  return ivzFig("2b", {
    title: `${cells.length} 組一次看：每組的領先落後相關`,
    how: `每一格是一組：橫軸 k（負＝部位跟在價格後面、正＝部位走在價格前面；單位是那一組的週／季／年），縱軸是相關。只有藍色（k = −1，追價）與橘色（k = +1，領先）兩根有做檢定，灰色的只畫圖。`
      + `粗框＝那一組有檢定在校正後成立。${cells.length} 張小圖的縱軸都一樣（±${infRound(m, 2)}），可以直接比高低；`
      + `週資料在 k = ±1 的相關絕對值最大只有 ${infRound(Math.max(...cells.filter((c) => c.freq === "w").flatMap((c) => [c.hyp.H1.r, c.hyp.H2.r]).filter(fin).map(Math.abs)), 2)}，所以長條很矮——這就是效果很小的樣子。`,
    legend: ivzLegend([{ name: "k = −1 追價（有檢定）", color: "var(--s1)" }, { name: "k = +1 領先（有檢定）", color: "var(--s2)" }, { name: "其他 k（只畫圖）", color: IVZ_GRAY },
      { name: "粗框＝校正後成立", kind: "frame" }]),
    body: h("div", { class: "ivz-scroll-y" }, grid),
    seen: `${cells.length} 組裡有 ${nPass} 組框起來：藍色那根（追價）過校正的 ${nH1} 組、橘色那根（領先）過校正的 ${nH2} 組。`,
    table: ivzTable(["組別", "頻率", "k = −1 相關（追價）", "追價等級", "k = +1 相關（領先）", "領先等級"],
      cells.map((c) => [c.name, IT_FREQ[c.freq], itS(c.hyp.H1.r, 3), c.hyp.H1.grade, itS(c.hyp.H2.r, 3), c.hyp.H2.grade])) });
}

/* ═════════ 2c. 實際 vs 隨機（原始 p ≤ 0.10 的組數） ═════════ */
function ivzNullHist(T) {
  const SM = T && T.A && T.A.summary;
  if (!SM) return null;
  const items = [["chase", "追價（k = −1）", SM.null_dist_chase, SM.raw10_chase, SM.null_p95_chase, SM.grade_chase],
    ["lead", "領先（k = +1）", SM.null_dist_lead, SM.raw10_lead, SM.null_p95_lead, SM.grade_lead],
    ["avail", "公布後才用", SM.null_dist_avail, SM.raw10_avail, SM.null_p95_avail, SM.grade_avail]].filter((x) => x[2]);
  const kmax = Math.max(...items.flatMap((x) => [x[3], ...Object.keys(x[2]).map(Number)]));
  const wrap = h("div", { class: "ivz-pair ivz-tri" });
  for (const [id, name, dist, act, p95, grade] of items) {
    const tot = Object.values(dist).reduce((a, b) => a + b, 0);
    wrap.append(h("div", { "data-h": id }, h("p", { class: "ivz-sub" }, `${name}：${grade}`), ivzBox((host) => {
      const W = ivzW(host, 180), H = 150, ml = 30, mr = 8, mt = 20, mb = 30, pw = W - ml - mr, ph = H - mt - mb;
      const n = kmax + 1, bw = Math.min(24, (pw / n) * 0.78);
      const X = (k) => ml + ((k + 0.5) / n) * pw;
      const fmax = Math.max(...Object.values(dist)) / tot;
      const Y = (f) => mt + (1 - f / (fmax * 1.1)) * ph;
      const svg = ivzSvg(W, H, `${name}：隨機對照下原始 p ≤ 0.10 的組數分布，實際 ${act}`);
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(0), y2: Y(0), class: "ivz-zero" }));
      for (let k = 0; k <= kmax; k++) {
        const f = (dist[String(k)] || 0) / tot;
        const b = sv("rect", { x: X(k) - bw / 2, y: Y(f), width: bw, height: Math.max(0, Y(0) - Y(f)), rx: 2, class: "ivz-nullbar" });
        svg.append(b);
        svg.append(ivzT(X(k), H - mb + 13, String(k), { "text-anchor": "middle" }));
        ivzHit(svg, { x: X(k) - pw / n / 2, y: mt, width: pw / n, height: ph }, ivzTipH(`隨機對照：${k} 組`) + tipRow(IVZ_GRAY, "出現的比例", `${infRound(100 * f, 1)}%（${dist[String(k)] || 0}／${tot} 次）`), b);
      }
      const ax = X(act);
      svg.append(sv("line", { x1: ax, x2: ax, y1: mt - 6, y2: Y(0), class: "ivz-actual" }));
      svg.append(ivzT(Math.min(ax + 4, W - 4), mt - 8, `實際 ${act}`, { class: "lbl ivz-strong", "text-anchor": ax > W - 60 ? "end" : "start" }));
      svg.append(ivzT(ml + pw / 2, H - 3, `隨機第 95 百分位 ${p95}`, { class: "lbl", "text-anchor": "middle" }));
      host.replaceChildren(svg);
    })));
  }
  const table = ivzTable(["", "實際", "隨機第 95 百分位", "等級", ...Array.from({ length: kmax + 1 }, (_, k) => `${k} 組`)],
    items.map(([, name, dist, act, p95, grade]) => [name, String(act), String(p95), grade, ...Array.from({ length: kmax + 1 }, (_, k) => String(dist[String(k)] || 0))]));
  return ivzFig("2c", {
    title: "實際 vs 隨機：原始 p ≤ 0.10 的組數",
    how: `灰色長條＝把部位換成 ${T.prereg.A.random_control.n} 條同樣自相關的隨機序列時，「原始 p ≤ 0.10 的組數」出現的比例；黑色直線＝實際的組數。黑線落在灰色那一團裡＝和運氣分不開；遠在右邊＝比運氣多。`,
    body: wrap,
    seen: items.map(([, name, , act, p95]) => `${name}實際 ${act} 組、隨機第 95 百分位 ${p95} 組（${act > p95 ? "超過" : "沒有超過"}）`).join("；") + "。",
    table });
}

/* ═════════ 3a. 事件研究：高點前後 ═════════ */
function ivzEvent(D) {
  const V = D && D.viz, L = D && D.lead;
  if (!V || !V.event || !L) return null;
  const peaks = L.peaks;
  const crisis = peaks.filter((p) => p.group === "crisis");
  const FU = { w: "週", q: "季", y: "年" };
  const grid = h("div", { class: "ivz-sm ivz-sm-ev" });
  for (const E of V.event) {
    if (!E.ok) { grid.append(h("div", { class: "ivz-sm-cell" }, h("p", { class: "ivz-sm-h" }, E.name), h("p", { class: "muted" }, "沒有資料"))); continue; }
    const have = crisis.filter((p) => E.per[p.id]);
    grid.append(h("div", { class: "ivz-sm-cell", "data-ev": E.id }, h("p", { class: "ivz-sm-h" }, E.name,
      h("span", { class: "sub" }, `${FU[E.freq]}資料；危機高點有資料的 ${have.length}／${crisis.length} 個${E.id === "f13_tech_w" ? "；這是合計比重的水準，推論 3 的檢定用的是每家主動變化" : ""}`)),
      ivzBox((host) => {
        const W = ivzW(host, 200), H = 170, ml = 38, mr = 8, mt = 14, mb = 22, pw = W - ml - mr, ph = H - mt - mb;
        const all = Object.values(E.per).filter(Boolean).flatMap((x) => x.pts.map((p) => p[3]));
        const t = linTicks(Math.min(0, ...all), Math.max(0, ...all), 4);
        const X = (k) => ml + ((k + E.back) / (E.back + E.fwd)) * pw, Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph;
        const svg = ivzSvg(W, H, `${E.name}：高點前後的變化`);
        for (const v of t.ticks) { svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "ivz-zero" : "ivz-grid" })); svg.append(ivzT(ml - 4, Y(v) + 3.5, fmtAxis(v), { "text-anchor": "end" })); }
        svg.append(sv("line", { x1: X(0), x2: X(0), y1: mt, y2: mt + ph, class: "ivz-peak" }), ivzT(X(0) + 3, mt + 9, "高點", { class: "lbl" }));
        svg.append(ivzT(ml, H - 5, `−${E.back}`, { class: "lbl xtime" }), ivzT(ml + pw, H - 5, `+${E.fwd} ${FU[E.freq]}`, { class: "lbl xtime", "text-anchor": "end" }));
        const path = (pts) => pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[3]).toFixed(1)}`).join("");
        for (const p of peaks) { const x = E.per[p.id]; if (x && p.group !== "crisis") svg.append(sv("path", { d: path(x.pts), class: "ivz-bgline" })); }
        for (const p of crisis) {
          const x = E.per[p.id];
          if (!x) continue;
          svg.append(sv("path", { d: path(x.pts), class: "ivz-fgline", style: `stroke:${IVZ_PEAK[p.id]}` }));
          for (const pt of x.pts) {
            if (E.freq === "w" && (pt[4] || pt[0] > 0)) continue;           // 週資料只標出「高點時尚未公布」的高點前讀數，其他太密不畫點
            svg.append(sv("circle", { cx: X(pt[0]), cy: Y(pt[3]), r: 3.5, class: pt[4] ? "ivz-pt" : "ivz-pt ivz-hollow", style: `--c:${IVZ_PEAK[p.id]}` }));
          }
        }
        const hit = sv("rect", { x: ml, y: mt, width: pw, height: ph, class: "ivz-hit", tabindex: 0 });
        const cross = sv("line", { y1: mt, y2: mt + ph, class: "hf-cross", visibility: "hidden" });
        svg.append(cross, hit);
        let cur = 0;
        const at = (k, cx_, cy_) => {
          cur = Math.max(-E.back, Math.min(E.fwd, k));
          cross.setAttribute("x1", X(cur)); cross.setAttribute("x2", X(cur)); cross.setAttribute("visibility", "visible");
          const rows = crisis.map((p) => { const x = E.per[p.id]; const pt = x && x.pts.find((q) => q[0] === cur);
            return tipRow(IVZ_PEAK[p.id], IVZ_PEAK_NAME[p.id], pt ? `${itS(pt[3], 1)}（${pt[1]}${pt[4] ? "" : "，高點時尚未公布"}）` : "沒資料"); }).join("");
          const nb = peaks.filter((p) => p.group !== "crisis" && E.per[p.id] && E.per[p.id].pts.some((q) => q[0] === cur)).length;
          const b = svg.getBoundingClientRect();
          showTip(ivzTipH(`${cur > 0 ? "+" : ""}${cur} ${FU[E.freq]}（相對高點前最後一筆的變化）`) + rows + ivzTipL(`灰線：修正組 ${nb} 段有這一期`), cx_ ?? b.left + (X(cur) / W) * b.width, cy_ ?? b.top + 20);
        };
        const near = (cx_) => { const b = svg.getBoundingClientRect(); const px = ((cx_ - b.left) / b.width) * W; return Math.round(((px - ml) / pw) * (E.back + E.fwd) - E.back); };
        hit.addEventListener("pointermove", (e) => at(near(e.clientX), e.clientX, e.clientY));
        hit.addEventListener("pointerdown", (e) => at(near(e.clientX), e.clientX, e.clientY));
        const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
        hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
        hit.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!d) return; e.preventDefault(); at(cur + d); });
        host.replaceChildren(svg);
      })));
  }
  const rows = [];
  for (const E of V.event) for (const p of crisis) {
    const x = E.ok && E.per[p.id];
    const pre = x && x.pts.filter((q) => q[0] < 0);
    const first = pre && pre.length ? pre[0] : null;
    rows.push([E.name, IVZ_PEAK_NAME[p.id], x ? x.base_date : "沒資料", x ? itN(x.base, 1) : "—", first ? `${first[1]}：${itS(first[3], 1)}` : "—",
      x ? `${x.pts.filter((q) => q[0] <= 0 && !q[4]).length} 筆` : "—"]);
  }
  return ivzFig("3a", {
    title: "高點前後：機構的讀數怎麼走（0＝高點前最後一筆）",
    how: "每一張小圖是一個量。橫軸是相對 S&P 500 高點的時間（左邊是高點前），縱軸是「相對高點前最後一筆的變化」，所以每條線都在高點那一期通過 0。"
      + "三條有色線是三個危機高點、灰線是 13 個修正的高點。如果機構會「先離開」，有色線在高點左邊應該一致地往撤退方向走（股票部位往下、現金往上），而且和灰線分得開。"
      + "空心點＝那一筆在高點時還沒公布（外人當時看不到）。",
    legend: ivzLegend([...Object.keys(IVZ_PEAK).filter((k) => crisis.some((p) => p.id === k)).map((k) => ({ name: IVZ_PEAK_NAME[k], color: IVZ_PEAK[k], kind: "line" })),
      { name: "修正組 13 個高點", color: IVZ_GRAY, kind: "line" }, { name: "實心＝高點前已公布", kind: "dot", color: "var(--ink-2)" }, { name: "空心＝高點時尚未公布", kind: "hollow", color: "var(--ink-2)" }]),
    body: grid,
    seen: `推論 3 的檢定：${L.n_comp} 個可比的量裡，${L.n_good} 個在危機高點前都往撤退方向動、又和隨機日期分得開（等級 ${L.grade}）；${L.pub_count_txt}`,
    table: ivzTable(["量", "危機高點", "0 期（高點前最後一筆）", "0 期讀數", "最左邊一筆（日期：變化）", "高點前還沒公布的筆數"], rows) });
}

/* ═════════ 3b. 隨機對照帶狀圖 ═════════ */
function ivzLeadStrip(D) {
  const V = D && D.viz, L = D && D.lead;
  if (!V || !V.lead_null || !L) return null;
  const crisis = L.peaks.filter((p) => p.group === "crisis");
  const ms = L.measures.filter((m) => V.lead_null[m.id] && V.lead_null[m.id].n);
  const wrap = h("div", { class: "ivz-strips" });
  for (const m of ms) {
    const Q = V.lead_null[m.id];
    const rows = m.rows.filter((r) => fin(r.stat));
    const cr = crisis.map((p) => rows.find((r) => r.id === p.id)).filter(Boolean);
    wrap.append(h("div", { class: "ivz-strip", "data-lead": m.id },
      h("p", { class: "ivz-sm-h" }, m.name, h("span", { class: "sub" }, `先離開＝${m.want === "↓" ? "往左（減少）" : "往右（增加）"}；`
        + (cr.length ? cr.map((r) => `${r.peak.slice(0, 4)} ${r.dir || "—"} 第 ${infRound(r.pct, 0)}`).join("、") + " 百分位" : "危機高點都沒資料")
        + `；等級 ${m.grade}（${m.n_crisis < 2 ? `只有 ${m.n_crisis} 個危機高點有資料` : !m.consistent ? "危機高點的方向不一致" : !m.separable ? "和隨機分不開" : !m.leave ? "方向不是先離開" : "方向一致、分得開，但只有 3 個高點"}）`
        + (m.n_pool < 30 ? `；隨機池只有 ${m.n_pool} 個讀數（灰帶很粗）` : ""))),
      ivzBox((host) => {
        const W = ivzW(host, 240), H = 44, ml = 6, mr = 6, pw = W - ml - mr, cy = 20;
        const vals = [Q.lo, Q.hi, ...rows.map((r) => r.stat)];
        const t = linTicks(Math.min(...vals), Math.max(...vals), 4);
        const X = (v) => ml + ((v - t.min) / ((t.max - t.min) || 1)) * pw;
        const svg = ivzSvg(W, H, `${m.name}：隨機 90% 範圍與高點前讀數`);
        svg.append(sv("line", { x1: ml, x2: ml + pw, y1: cy, y2: cy, class: "ivz-grid" }));
        const band = sv("rect", { x: X(Q.q05), y: cy - 8, width: Math.max(1, X(Q.q95) - X(Q.q05)), height: 16, rx: 3, class: "ivz-band" });
        svg.append(band, sv("line", { x1: X(Q.q50), x2: X(Q.q50), y1: cy - 8, y2: cy + 8, class: "ivz-med" }));
        if (t.min < 0 && t.max > 0) svg.append(sv("line", { x1: X(0), x2: X(0), y1: cy - 11, y2: cy + 11, class: "ivz-zero" }));
        ivzHit(svg, { x: X(Q.q05), y: cy - 9, width: Math.max(6, X(Q.q95) - X(Q.q05)), height: 18 }, ivzTipH("隨機日期的讀數") + tipRow(IVZ_GRAY, "第 5～95 百分位", `${itS(Q.q05, 2)}～${itS(Q.q95, 2)}`)
          + tipRow(IVZ_GRAY, "中位數", itS(Q.q50, 2)) + ivzTipL(`${Q.n} 次抽樣（從 ${m.n_pool} 個非高點讀數裡抽）`), band);
        for (const r of rows.filter((r) => r.group !== "crisis")) svg.append(sv("circle", { cx: X(r.stat), cy, r: 2.6, class: "ivz-corrdot" }));
        cr.forEach((r, k) => {
          const c = sv("circle", { cx: X(r.stat), cy: cy + (k - 1) * 4, r: 5, class: "ivz-dot", style: `fill:${IVZ_PEAK[r.id]}` });
          svg.append(c);
          ivzHit(svg, { x: X(r.stat) - 9, y: cy - 12, width: 18, height: 24 }, ivzTipH(`${IVZ_PEAK_NAME[r.id]}（${r.peak}）`) + tipRow(IVZ_PEAK[r.id], "高點前讀數", r.txt || itS(r.stat, 2))
            + tipRow(IVZ_PEAK[r.id], "在隨機分布的", `第 ${infRound(r.pct, 0)} 百分位`) + (r.pub_txt ? ivzTipL(r.pub_txt) : ""), c);
        });
        for (const v of [t.min, t.max]) svg.append(ivzT(X(v), H - 3, fmtAxis(v), { "text-anchor": v === t.min ? "start" : "end" }));
        host.replaceChildren(svg);
      })));
  }
  const inBand = (m) => { const Q = V.lead_null[m.id]; const cr = m.rows.filter((r) => r.group === "crisis" && fin(r.stat)); return cr.length > 0 && cr.every((r) => r.stat >= Q.q05 && r.stat <= Q.q95); };
  const nIn = ms.filter(inBand).length, nHave = ms.filter((m) => m.rows.some((r) => r.group === "crisis" && fin(r.stat))).length;
  return ivzFig("3b", {
    title: "高點前的讀數 vs 隨機日期",
    how: "每一列是一個量、各自一條軸（單位不同）。灰色帶＝同一個量在隨機挑的非高點日期上算出來的第 5～95 百分位（中間的豎線是中位數）；三個有色點＝三個危機高點前的實際讀數，小灰點＝修正組的高點。"
      + "有色點都落在灰帶裡＝高點前的讀數和平常的日子分不開。等級還要看方向：危機高點的多數方向要一致、而且是「先離開」的方向，所以點落在灰帶外不等於站得住（每列的括號寫了等級的原因）。",
    legend: ivzLegend([...Object.keys(IVZ_PEAK).map((k) => ({ name: IVZ_PEAK_NAME[k], color: IVZ_PEAK[k], kind: "dot" })), { name: "修正組的高點", color: IVZ_GRAY, kind: "dot" },
      { name: "隨機日期第 5～95 百分位", kind: "band" }]),
    body: wrap,
    seen: `${nHave} 個危機高點有讀數的量裡，危機高點前的讀數全部落在隨機第 5～95 百分位裡面的有 ${nIn} 個。`,
    table: ivzTable(["量", "先離開", "隨機第 5", "中位數", "第 95", ...crisis.map((p) => `${p.peak.slice(0, 4)} 高點前（百分位）`), "等級"],
      ms.map((m) => { const Q = V.lead_null[m.id]; return [m.name, m.want, itS(Q.q05, 2), itS(Q.q50, 2), itS(Q.q95, 2),
        ...crisis.map((p) => { const r = m.rows.find((x) => x.id === p.id); return r && fin(r.stat) ? `${itS(r.stat, 2)}（第 ${infRound(r.pct, 0)}）` : "沒資料"; }), m.grade]; })) });
}

/* ═════════ 4a／4b. 推論 4：百分位量表清單＋迷你走勢 ═════════ */
function ivzNowMeters(D) {
  const N = D && D.now, V = (D && D.viz && D.viz.now) || {};
  if (!N) return null;
  const list = h("div", { class: "ivz-meters" });
  for (const r of N.rows) {
    const S = V[r.id];
    const row = h("div", { class: "ivz-meter", "data-now": r.id },
      h("div", { class: "ivz-meter-h" }, h("b", {}, r.name), r.cur == null ? h("span", { class: "sub" }, "沒資料")
        : h("span", { class: "sub" }, `現在 ${r.cur_txt}（${r.date}）・自己歷史的${r.pct_txt} 百分位・${r.hist}`)),
      r.cur == null ? h("p", { class: "muted" }, "沒資料") : h("div", { class: "ivz-meter-b" },
        ivzBox((host) => {
          const W = ivzW(host, 200), H = 36, ml = 6, mr = 10, pw = W - ml - mr, cy = 14;
          const X = (p) => ml + (p / 100) * pw;
          const svg = ivzSvg(W, H, `${r.name}：現在在自己歷史的第 ${infRound(r.pct, 0)} 百分位`);
          svg.append(sv("rect", { x: ml, y: cy - 4, width: pw, height: 8, rx: 4, class: "ivz-track" }));
          [10, 90].forEach((p) => svg.append(sv("line", { x1: X(p), x2: X(p), y1: cy - 7, y2: cy + 7, class: "ivz-grid-strong" })));
          (W < 420 ? [0, 50, 100] : [0, 10, 50, 90, 100]).forEach((p) => svg.append(ivzT(X(p), H - 2, String(p), { "text-anchor": p === 0 ? "start" : p === 100 ? "end" : "middle" })));
          for (const ref of N.refs) {
            const p = S && S.ref_pct ? S.ref_pct[ref.id] : null;
            if (!fin(p)) continue;
            const tk = sv("line", { x1: X(p), x2: X(p), y1: cy - 9, y2: cy + 9, class: "ivz-reftick", style: `stroke:${IVZ_REF[ref.id]}` });
            svg.append(tk);
            ivzHit(svg, { x: X(p) - 6, y: 0, width: 12, height: H - 10 }, ivzTipH(`${ref.name}（${ref.date}）`) + tipRow(IVZ_REF[ref.id], "那時的讀數", esc((r.refs[ref.id] || {}).txt || "—"))
              + tipRow(IVZ_REF[ref.id], "在到今天為止的整段歷史裡", `第 ${infRound(p, 0)} 百分位`), tk);
          }
          const dot = sv("circle", { cx: X(r.pct), cy, r: 5.5, class: "ivz-now" });
          svg.append(dot);
          ivzHit(svg, { x: X(r.pct) - 10, y: 0, width: 20, height: H - 10 }, ivzTipH(`現在（${r.date}）`) + tipRow("var(--ink)", r.name, `${esc(r.cur_txt)}，${esc(r.pct_txt)} 百分位`), dot);
          host.replaceChildren(svg);
        }),
        S ? ivzBox((host) => {
          // 2026-12-10「都要加時間在橫軸」：折線下面標頭尾年份（同一年就標到月）；折線本身仍是 30px 高
          const W = Math.max(90, host.clientWidth || 120), LH = 30, H = LH + 16, m = 3;
          const vs = S.vals, n = vs.length, lo = Math.min(...vs), hi = Math.max(...vs);
          const X = (i) => m + (i / Math.max(1, n - 1)) * (W - 2 * m), Y = (v) => m + (1 - (v - lo) / ((hi - lo) || 1)) * (LH - 2 * m);
          const svg = ivzSvg(W, H, `${r.name} 的整段走勢（${S.dates[0]}～${S.dates[n - 1]}）`, "ivz-spark");
          svg.append(sv("path", { d: vs.map((v, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(""), class: "ivz-sparkline" }));
          svg.append(sv("circle", { cx: X(n - 1), cy: Y(vs[n - 1]), r: 3, class: "ivz-now" }));
          const same = S.dates[0].slice(0, 4) === S.dates[n - 1].slice(0, 4), cut = same ? 7 : 4;
          svg.append(ivzT(m, H - 4, S.dates[0].slice(0, cut), { class: "lbl xtime" }), ivzT(W - m, H - 4, S.dates[n - 1].slice(0, cut), { class: "lbl xtime", "text-anchor": "end" }));
          ivzHit(svg, { x: 0, y: 0, width: W, height: H }, ivzTipH(`${S.dates[0].slice(0, 4)}～${S.dates[n - 1]}`) + tipRow("var(--muted)", "最低～最高", `${itN(S.lo, 1)}～${itN(S.hi, 1)}`)
            + tipRow("var(--ink)", "現在", esc(r.cur_txt)) + (S.freq === "w" ? ivzTipL(`週資料每 4 週畫一點（百分位用全部 ${S.n_full} 週）`) : ""));
          host.replaceChildren(svg);
        }, "ivz-sparkbox") : null),
      r.trend ? h("span", { class: "inf-trend" }, r.trend) : null);
    list.append(row);
  }
  const hi = N.rows.filter((r) => fin(r.pct) && r.pct >= 90), lo = N.rows.filter((r) => fin(r.pct) && r.pct <= 10);
  return ivzFig("4a", {
    title: "現在在自己歷史的哪裡（0＝歷史最低、100＝歷史最高）",
    how: "每一列是一個指標：軌道是 0～100 百分位，黑點＝現在，有色小刻度＝那個指標在歷次高點前的讀數放進同一段歷史裡的位置（到今天為止的整段歷史，不是當時的百分位；有資料才畫）。"
      + "右邊的小折線是整段歷史的走勢，最後一點是現在。高百分位常常只是長期趨勢的最新一點（看小折線與下面的走向說明）。",
    legend: ivzLegend([{ name: "現在", kind: "dot", color: "var(--ink)" }, ...N.refs.map((x) => ({ name: x.name, color: IVZ_REF[x.id], kind: "tick" }))]),
    body: list,
    seen: `${N.rows.length} 個指標裡，現在在第 90 百分位以上的 ${hi.length} 個、第 10 百分位以下的 ${lo.length} 個；這是描述，不是預測。`,
    table: ivzTable(["指標", "現在（日期）", "自己歷史的百分位", ...N.refs.map((x) => `${x.name}（在整段歷史的百分位）`)],
      N.rows.map((r) => [r.name, r.cur == null ? "沒資料" : `${r.cur_txt}（${r.date}）`, r.cur == null ? "—" : r.pct_txt,
        ...N.refs.map((x) => { const p = V[r.id] && V[r.id].ref_pct ? V[r.id].ref_pct[x.id] : null; return fin(p) ? `第 ${infRound(p, 0)}` : "沒資料"; })])) });
}

/* ═════════ 5a 補：主要檢定的平均 IC vs 隨機 ═════════ */
function ivzMeanStrip(Mt, label) {
  return ivzBox((host) => {
    const W = ivzW(host, 240), H = 62, ml = 8, mr = 8, pw = W - ml - mr, cy = 24;
    const vals = [Mt.null_lo, Mt.null_hi, Mt.mean, 0];
    const m = Math.max(0.2, ...vals.map(Math.abs)) * 1.15;
    const X = (v) => ml + ((v + m) / (2 * m)) * pw;
    const svg = ivzSvg(W, H, `${label}：平均 IC ${itS(Mt.mean, 3)}，隨機 90% 範圍 ${itS(Mt.null_lo, 3)}～${itS(Mt.null_hi, 3)}`);
    svg.append(sv("line", { x1: ml, x2: ml + pw, y1: cy, y2: cy, class: "ivz-grid" }), sv("line", { x1: X(0), x2: X(0), y1: cy - 12, y2: cy + 12, class: "ivz-zero" }));
    const band = sv("rect", { x: X(Mt.null_lo), y: cy - 8, width: X(Mt.null_hi) - X(Mt.null_lo), height: 16, rx: 3, class: "ivz-band" });
    svg.append(band, sv("line", { x1: X(Mt.null_med), x2: X(Mt.null_med), y1: cy - 8, y2: cy + 8, class: "ivz-med" }));
    const dot = sv("circle", { cx: X(Mt.mean), cy, r: 5.5, class: "ivz-now" });
    svg.append(dot, ivzT(X(Mt.mean), cy - 11, `實際平均 ${itS(Mt.mean, 3)}`, { class: "lbl ivz-strong ivz-halo", "text-anchor": "middle" }),
      ivzT(X(Mt.null_hi) - 2, cy + 20, `隨機 90% 範圍 ${itS(Mt.null_lo, 3)}～${itS(Mt.null_hi, 3)}`, { class: "lbl", "text-anchor": "end" }));
    ivzHit(svg, { x: 0, y: 0, width: W, height: H }, ivzTipH(label) + tipRow("var(--ink)", "實際平均 IC", itS(Mt.mean, 3)) + tipRow(IVZ_GRAY, "隨機打亂第 5～95 百分位", `${itS(Mt.null_lo, 3)}～${itS(Mt.null_hi, 3)}`), dot);
    [-m, 0, m].forEach((v) => svg.append(ivzT(X(v), H - 3, v === 0 ? "0" : itS(v, 2), { "text-anchor": v < 0 ? "start" : v > 0 ? "end" : "middle" })));
    host.replaceChildren(svg);
  });
}

/* ═════════ 5b. 前三／中間／後三 ═════════ */
function ivzBGroups(G) {
  if (!G || !G.years || !G.years.length) return null;
  const keys = [["top_rel", "主動加碼前三名", G.top], ["mid_rel", "中間兩名", G.mid], ["bot_rel", "後三名", G.bot]];
  const box = ivzBox((host) => {
    const W = ivzW(host, 280), H = 240, ml = 40, mr = 10, mt = 14, mb = 30, pw = W - ml - mr, ph = H - mt - mb;
    const all = G.years.flatMap((y) => keys.map(([k]) => y[k]).filter(fin));
    const t = linTicks(Math.min(0, ...all), Math.max(0, ...all), 5);
    const Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph, cw = pw / keys.length, X = (i) => ml + (i + 0.5) * cw;
    const svg = ivzSvg(W, H, "每年依主動加碼分成前三／中間／後三，之後 12 個月相對 S&P 500 的報酬");
    for (const v of t.ticks) { svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "ivz-zero" : "ivz-grid" })); svg.append(ivzT(ml - 5, Y(v) + 3.5, fmtAxis(v), { "text-anchor": "end" })); }
    keys.forEach(([k, name, avg], i) => {
      G.years.forEach((y, j) => {
        if (!fin(y[k])) return;
        const jx = X(i) + (((j * 37) % 23) / 22 - 0.5) * cw * 0.5;             // 固定的抖動（不用亂數，每次畫一樣）
        const c = sv("circle", { cx: jx, cy: Y(y[k]), r: 3.4, class: "ivz-corrdot ivz-yrdot" });
        svg.append(c);
        ivzHit(svg, { x: jx - 6, y: Y(y[k]) - 6, width: 12, height: 12 }, ivzTipH(`${y.year} 年的 13F（之後 ${y.win[0]}～${y.win[1]}）`) + tipRow(IVZ_GRAY, name, `${itS(y[k], 1)} 個百分點`)
          + ivzTipL(k === "top_rel" ? `前三：${y.top.join("、")}` : k === "bot_rel" ? `後三：${y.bot.join("、")}` : "") + (y.ties ? ivzTipL("這一年有同值，依產業原本順序排") : ""), c);
      });
      const mk = sv("line", { x1: X(i) - cw * 0.32, x2: X(i) + cw * 0.32, y1: Y(avg), y2: Y(avg), class: "ivz-meanline" });
      svg.append(mk, ivzT(X(i) + cw * 0.34, Y(avg) + 4, itS(avg, 1), { class: "lbl ivz-strong" }), ivzT(X(i), H - 10, name, { class: "lbl", "text-anchor": "middle" }));
    });
    host.replaceChildren(svg, h("p", { class: "ivz-axis-y" }, "縱軸：之後 12 個月「產業 − S&P 500」報酬（個百分點；組內平均）"));
  });
  return ivzFig("5b", {
    title: "主動加碼前三名之後有沒有比較好？",
    how: `每年把 8 個產業依 11 家的主動加碼排名，分成前三名、中間兩名、後三名；每個灰點是一年那一組的平均相對報酬（${G.n} 年），黑色橫線＝${G.n} 年的平均。前三名的橫線如果明顯高於後三名，才表示加碼有用。`,
    body: box,
    seen: `前三名平均 ${itS(G.top, 1)}、中間 ${itS(G.mid, 1)}、後三名 ${itS(G.bot, 1)} 個百分點；${G.n} 年裡前三名勝過後三名的有 ${G.top_gt_bot} 年。這只是把檢定 B 的明細分組畫出來，檢定仍是 rank IC。`,
    table: ivzTable(["13F 年份", "之後的窗口", "前三名", "前三平均", "中間平均", "後三名", "後三平均"],
      G.years.map((y) => [String(y.year), `${y.win[0]}～${y.win[1]}`, y.top.join("、"), itS(y.top_rel, 1), itS(y.mid_rel, 1), y.bot.join("、"), itS(y.bot_rel, 1)])) });
}

/* ═════════ 5c. 三個會議案例：累積相對報酬 ═════════ */
function ivzCases(C) {
  if (!C || !C.cases) return null;
  const wrap = h("div", { class: "ivz-sm ivz-sm-cases" });
  const cols = ["var(--s1)", "var(--s2)", "var(--s3)"];
  for (const cs of C.cases) {
    if (!cs.lines.length) { wrap.append(h("div", { class: "ivz-sm-cell" }, h("p", { class: "ivz-sm-h" }, cs.title), h("p", { class: "muted" }, "這個案例沒有可畫的相對報酬。"))); continue; }
    wrap.append(h("div", { class: "ivz-sm-cell", "data-case": cs.id }, h("p", { class: "ivz-sm-h" }, cs.title),
      cs.lines.length > 1 ? ivzLegend(cs.lines.map((l, k) => ({ name: `${l.sector}（${l.px}）`, color: cols[k], kind: "line" }))) : h("p", { class: "ivz-sub" }, `${cs.lines[0].sector}（${cs.lines[0].px}）`),
      ivzBox((host) => {
        const W = ivzW(host, 220), H = 180, ml = 36, mr = 44, mt = 22, mb = 22, pw = W - ml - mr, ph = H - mt - mb;
        const xs = cs.lines.flatMap((l) => l.pts.map((p) => infX(p[0]))), vs = cs.lines.flatMap((l) => l.pts.map((p) => p[1]));
        const xa = Math.min(...xs), xb = Math.max(...xs), t = linTicks(Math.min(0, ...vs), Math.max(0, ...vs), 4);
        const X = (x) => ml + ((x - xa) / ((xb - xa) || 1)) * pw, Y = (v) => mt + (1 - (v - t.min) / ((t.max - t.min) || 1)) * ph;
        const svg = ivzSvg(W, H, `${cs.title}：相對 S&P 500 的累積報酬`);
        const L0 = cs.lines[0];
        const ax0 = X(infX(L0.add[0])), ax1 = X(infX(L0.add[1])), wx0 = X(infX(L0.win[0])), wx1 = X(infX(L0.win[1]));
        svg.append(sv("rect", { x: ax0, y: mt, width: Math.max(0, ax1 - ax0), height: ph, class: "ivz-addband" }), ivzT(ax0 + 2, mt - 6, `加碼（${L0.add[0].slice(0, 4)}～${L0.add[1].slice(0, 4)} 年底）`, { class: "lbl" }));
        svg.append(sv("rect", { x: wx0, y: mt, width: Math.max(0, wx1 - wx0), height: ph, class: "ivz-winband" }), ivzT(wx1, mt - 6, "之後 12 個月", { class: "lbl", "text-anchor": "end" }));
        for (const v of t.ticks) { svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(v), y2: Y(v), class: v === 0 ? "ivz-zero" : "ivz-grid" })); svg.append(ivzT(ml - 4, Y(v) + 3.5, fmtAxis(v), { "text-anchor": "end" })); }
        for (let y = Math.ceil(xa); y <= xb; y++) svg.append(xtText(X(y), H - 6, String(y), W, { lo: ml - 2 }));
        cs.lines.forEach((l, k) => {
          svg.append(sv("path", { d: l.pts.map((p, i) => `${i ? "L" : "M"}${X(infX(p[0])).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(""), class: "ivz-fgline", style: `stroke:${cols[k]}` }));
          const e = l.pts[l.pts.length - 1];
          svg.append(ivzT(X(infX(e[0])) + 4, Y(e[1]) + 4 + (k - 1) * 0, itS(l.rel, 1), { class: "lbl ivz-strong" }));
        });
        const hit = sv("rect", { x: ml, y: mt, width: pw, height: ph, class: "ivz-hit", tabindex: 0 });
        const cross = sv("line", { y1: mt, y2: mt + ph, class: "hf-cross", visibility: "hidden" });
        svg.append(cross, hit);
        const ref = L0.pts;
        let cur = ref.length - 1;
        const at = (i, cx_, cy_) => {
          cur = Math.max(0, Math.min(ref.length - 1, i));
          const d = ref[cur][0], x = X(infX(d));
          cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
          const b = svg.getBoundingClientRect();
          showTip(ivzTipH(d) + cs.lines.map((l, k) => { const p = l.pts.find((q) => q[0] === d); return tipRow(cols[k], `${l.sector} − S&P 500`, p ? `${itS(p[1], 1)} 個百分點` : "—"); }).join("")
            + ivzTipL("以窗口起點為 0"), cx_ ?? b.left + (x / W) * b.width, cy_ ?? b.top + 20);
        };
        const near = (cx_) => { const b = svg.getBoundingClientRect(); const px = ((cx_ - b.left) / b.width) * W; let best = 0;
          ref.forEach((p, i) => { if (Math.abs(X(infX(p[0])) - px) < Math.abs(X(infX(ref[best][0])) - px)) best = i; }); return best; };
        hit.addEventListener("pointermove", (e) => at(near(e.clientX), e.clientX, e.clientY));
        hit.addEventListener("pointerdown", (e) => at(near(e.clientX), e.clientX, e.clientY));
        const off = () => { cross.setAttribute("visibility", "hidden"); hideTip(); };
        hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
        hit.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!d) return; e.preventDefault(); at(cur + d); });
        host.replaceChildren(svg);
      })));
  }
  const lines = C.cases.flatMap((cs) => cs.lines);
  return ivzFig("5c", {
    title: "會議提到的三個例子：加碼之後相對大盤怎麼走",
    how: "縱軸是「產業 − S&P 500」的累積報酬差（個百分點），以 13F 公布後的窗口起點為 0；淺色底＝機構加碼的那段（13F 年底對年底），灰底＝之後 12 個月（檢定用的窗口）。窗口終點的數字＝下面例子文字裡的相對報酬。淺色底那一段發生在 13F 公布之前，外人當時看不到、也跟不到；能跟的只有灰底那一段。只是例子，不是檢定。",
    body: wrap,
    seen: `${lines.length} 條線裡，之後 12 個月贏過 S&P 500 的 ${lines.filter((l) => l.rel > 0).length} 條、輸的 ${lines.filter((l) => l.rel < 0).length} 條：` + lines.map((l) => `${l.sector} ${itS(l.rel, 1)}`).join("、") + " 個百分點。",
    table: ivzTable(["案例", "產業（價格序列）", "加碼的期間", "之後 12 個月", "相對 S&P 500（個百分點）"],
      C.cases.flatMap((cs) => cs.lines.map((l) => [cs.title, `${l.sector}（${l.px}）`, `${l.add[0]}～${l.add[1]}`, `${l.win[0]}～${l.win[1]}`, itS(l.rel, 1)]))) });
}
