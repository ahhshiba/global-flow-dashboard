/* 可信度計分板（2026-10-03）：這個分頁每一種「推論」過去回頭對答案的結果，一題一列。
   傳導鏈的部分來自 2005 年起每個月的走步對答案（scenario.reliability.chain，幾百次），不是只看 12 個案例；
   排行來自走步回測（backtest），避險來自日線的置換檢定（hedge.daily）。全部由資料組出來，沒有寫死。 */

/* 圖（2026-11-28，S3）：只畫有「基準」可以比的推論。
   rl-score：每種推論「實際成績 − 基準」的差距（百分點），0＝和基準一樣；細線是 JSON 裡有的 95% 區間，空心點是前半／後半各自的差距。
   rl-calib：機率校準——模型寫的機率範圍（灰條）對這一類預測實際發生的比例（圓點）。
   差距只用 JSON 既有的兩個數相減（realized − base、hits/n − base、dir_hit − 50），不另外估區間；沒有區間資料的就不畫線。
   排行（平均多幾個百分點）與避險（p 值個數）的單位不同、沒有同一種基準，不放進這張圖，仍在下面的文字列。 */
function rlViz(S, hz, rc) {
  const main = "var(--s1)", inkc = "var(--ink)", gray = "color-mix(in srgb, var(--ink-2) 45%, transparent)";
  const out = [];
  const items = [];
  const pc = (v) => `${fmtNum(v, 0)}%`;
  const sg = (v) => `${fmtSigned(v, 0)}`;
  const wordOf = (w) => (w || "沒有參考價值");
  if (rc && rc.more) {
    const m = rc.more, l = rc.less;
    const pushG = (name, g, extra) => items.push({ name, word: wordOf(g.word), real: g.realized, base: g.base, lift: g.lift, ci: g.ci95 || null, n: g.n,
      halves: g.halves ? g.halves.map((x) => ({ real: x.realized, base: x.base, n: x.n })) : null, ...extra });
    pushG("更可能的提示（傳導鏈）", m);
    if (l && l.n >= 20) pushG("更不可能的提示（傳導鏈）", l);
  }
  const wv = (S.case_summary || {}).wave;
  if (wv && wv.n) {
    const real = 100 * wv.hits / wv.n;
    items.push({ name: "下一波可能亮起的訊號", word: scSig(wv.p) ? "有參考價值" : "沒有參考價值", real, base: wv.base, lift: real - wv.base, ci: null, n: wv.n, halves: null, note: `${wv.hits}/${wv.n} 個，p=${wv.p.toFixed(3)}` });
  }
  const E3 = S.backtest[String(hz)].ensemble;
  if (E3 && fin(E3.dir_hit)) items.push({ name: `單一標的漲或跌（${hz} 個月）`, word: E3.dir_hit >= 58 ? "有一點參考價值" : "沒有參考價值", real: E3.dir_hit, base: 50, lift: E3.dir_hit - 50, ci: null, n: E3.dir_n, halves: null, coin: true });
  if (items.length >= 2) {
    const vrows = items.map((it) => {
      const hv = (it.halves || []).filter((x) => fin(x.real) && fin(x.base));
      const nm = `${it.name}`;
      const baseTxt = it.coin ? "擲銅板 50%" : `平常 ${pc(it.base)}`;
      return {
        label: nm, val: it.word,
        bands: it.ci ? [{ lo: it.ci[0], hi: it.ci[1], color: "var(--ink-2)", h: 2 }] : [],
        dots: [...hv.map((x, i) => ({ v: x.real - x.base, shape: "ring", color: inkc, r: 4, z: 1 })), { v: it.lift, shape: "dot", color: main, r: 6, z: 2 }],
        aria: `${nm}：實際 ${pc(it.real)}、${baseTxt}，差 ${sg(it.lift)} 個百分點${it.ci ? `，95% 區間 ${sg(it.ci[0])}～${sg(it.ci[1])}` : "，沒有區間資料"}；${it.word}`,
        tip: () => scvTip(nm, [[main, `實際 vs ${it.coin ? "擲銅板" : "平常"}`, `<b>${esc(pc(it.real))}</b> vs ${esc(pc(it.base))}`], [main, "差距", `<b>${esc(sg(it.lift))} 個百分點</b>`],
          it.ci ? [inkc, "95% 區間", esc(`${sg(it.ci[0])}～${sg(it.ci[1])}`)] : [null, "區間", "沒有資料，不畫線"],
          ...hv.map((x, i) => [inkc, i ? "後半" : "前半", esc(`${pc(x.real)} 對 ${pc(x.base)}（${sg(x.real - x.base)}）`)]),
          [null, "判定", esc(it.word)]], `${it.n} 次${it.note ? `；${it.note}` : ""}${it.coin ? "；擲銅板 50% 是理論參考線，不是資料算出來的基準" : ""}`),
      };
    });
    const lifts = items.map((it) => it.lift), cis = items.filter((it) => it.ci);
    const crossN = cis.filter((it) => it.ci[0] < 0 && it.ci[1] > 0).length;
    const all = [...lifts, ...cis.flatMap((it) => it.ci), ...items.flatMap((it) => (it.halves || []).filter((x) => fin(x.real)).map((x) => x.real - x.base)), 0];
    const see = `${items.length} 種推論和基準的差距落在 ${sg(Math.min(...lifts))}～${sg(Math.max(...lifts))} 個百分點；`
      + (cis.length ? `有 95% 區間的 ${cis.length} 種，${crossN === cis.length ? "區間都跨過 0" : `其中 ${crossN} 種區間跨過 0，其餘 ${cis.length - crossN} 種沒有碰到 0`}（${cis.map((it) => `${it.name.replace(/（傳導鏈）/, "")} ${sg(it.ci[0])}～${sg(it.ci[1])}`).join("、")}）` : "沒有任何一種有區間資料")
      + (items.length > cis.length ? `；另外 ${items.length - cis.length} 種沒有區間資料，不畫線（看不出能不能和運氣分開，p 值在下面各列）。` : "。");
    out.push(scvFrame({ id: "rl-score", sub: "哪些推論贏過基準？",
      read: "每個圓點是一種推論的實際成績比基準多幾個百分點（基準＝「平常」：不看任何訊號時的比例；最下面一列的基準是擲銅板 50%）。豎線 0＝和基準一樣；圓點靠右才算贏。"
        + "灰色細線是 95% 區間（有算才畫，區間碰到 0 就分不出和運氣的差別）；空心圈是前半、後半各自的差距。",
      charts: [scvChart({ rows: vrows, domain: [Math.min(...all), Math.max(...all)], fmt: (v) => (v === 0 ? "0" : fmtSigned(v, 0)), labelW: 168, rightW: 104, stackBelow: 600,
        refs: [{ x: 0, label: "0＝和基準一樣" }], axisTitle: "比基準多幾個百分點（實際 − 基準）", aria: `${items.length} 種推論的實際成績與基準的差距` })],
      legend: [{ name: "和基準的差距（整體）", color: main, shape: "dot" }, { name: "95% 區間", color: "var(--ink-2)", shape: "line" }, { name: "前半／後半各自的差距", color: inkc, shape: "ring" }],
      see,
      num: [h("div", { class: "tbl-wrap" }, h("table", { class: "data rl-num" },
        h("thead", {}, h("tr", {}, ["推論", "實際", "基準", "差距", "95% 區間", "前半", "後半", "次數", "判定"].map((t, i) => h("th", { class: i && i < 8 ? "n" : null }, t)))),
        h("tbody", {}, items.map((it) => h("tr", {},
          h("td", {}, it.name), h("td", { class: "n" }, pc(it.real)), h("td", { class: "n" }, it.coin ? "50%（擲銅板）" : pc(it.base)), h("td", { class: "n" }, sg(it.lift)),
          h("td", { class: "n" }, it.ci ? `${sg(it.ci[0])}～${sg(it.ci[1])}` : "—"),
          h("td", { class: "n" }, it.halves ? `${pc(it.halves[0].real)} 對 ${pc(it.halves[0].base)}` : "—"), h("td", { class: "n" }, it.halves ? `${pc(it.halves[1].real)} 對 ${pc(it.halves[1].base)}` : "—"),
          h("td", { class: "n" }, fmtNum(it.n, 0)), h("td", {}, it.word))))))] }));
  }
  if (rc && rc.bins && rc.bins.length) {
    const bins = rc.bins, inBand = (b) => b.realized >= b.lo && b.realized <= b.hi;
    const vrows = bins.map((b) => ({
      label: `寫 ${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}%`, val: `${fmtNum(b.n, 0)} 次`,
      bands: [{ lo: b.lo, hi: b.hi, color: gray, h: 12 }], dots: [{ v: b.realized, shape: "dot", color: main, r: 6 }],
      aria: `模型寫 ${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}% 的預測，實際發生 ${fmtNum(b.realized, 0)}%（${fmtNum(b.n, 0)} 次）`,
      tip: () => scvTip(`寫 ${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}%`, [[gray, "模型寫的機率", `<b>${esc(`${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}%`)}</b>`], [main, "實際發生", `<b>${esc(`${fmtNum(b.realized, 0)}%`)}</b>`]], `${fmtNum(b.n, 0)} 次預測`),
    }));
    out.push(scvFrame({ id: "rl-calib", sub: "機率數字本身準不準？",
      read: "每一列是模型寫下的一個機率區間（灰條，例如「寫 40～50%」）。圓點是這一類預測後來實際發生的比例：圓點落在灰條裡＝機率寫得準；偏到灰條右邊＝實際比寫的更常發生。",
      charts: [scvChart({ rows: vrows, domain: [0, 100], exact: true, ticks: [0, 20, 40, 60, 80, 100], fmt: (v) => `${v}%`, labelW: 110, rightW: 56, axisTitle: "機率／實際發生的比例（%）", aria: `機率校準：${bins.length} 個機率區間` })],
      legend: [{ name: "模型寫的機率範圍", color: gray, shape: "bar" }, { name: "這一類預測實際發生的比例", color: main, shape: "dot" }],
      see: `${rc.n} 次預測分成 ${bins.length} 箱，圓點落在灰條內的有 ${bins.filter(inBand).length} 箱；最大偏差 ${fmtNum(rc.bins_maxdev, 0)} 個百分點，結論是「${rc.cal_word}」。` + (bins.some((b) => b.n < 30) ? "次數少的箱（右邊標次數）圓點會跳動，不要單看。" : ""),
      num: [h("div", { class: "tbl-wrap" }, h("table", { class: "data rl-num" },
        h("thead", {}, h("tr", {}, ["模型寫的機率", "次數", "實際發生", "圓點在灰條內"].map((t, i) => h("th", { class: i && i < 3 ? "n" : null }, t)))),
        h("tbody", {}, bins.map((b) => h("tr", {}, h("td", {}, `${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}%`), h("td", { class: "n" }, fmtNum(b.n, 0)), h("td", { class: "n" }, `${fmtNum(b.realized, 0)}%`), h("td", {}, inBand(b) ? "是" : "否"))))))] }));
  }
  return out;
}

function reliabilityCard(S, hz) {
  const rc = S.reliability && S.reliability.chain;
  const rows = [];
  const pill = (word, tone) => h("span", { class: `pill pill-${tone}` }, word);
  const WORD = { "有參考價值": ["有參考價值", "ok"], "有一點跡象": ["有一點跡象", "meh"], "沒有參考價值": ["沒有參考價值", "bad"] };
  if (rc && rc.more) {
    const m = rc.more, l = rc.less;
    const ci = (g) => (g.ci95 ? `95% 區間 ${fmtSigned(g.ci95[0], 0)}～${fmtSigned(g.ci95[1], 0)}` : "");
    const hv = (g) => `前半 ${g.halves[0].realized ?? "—"}% 對 ${g.halves[0].base ?? "—"}%、後半 ${g.halves[1].realized ?? "—"}% 對 ${g.halves[1].base ?? "—"}%`;
    rows.push(["哪件事比平常更可能（傳導鏈下一步）",
      `${m.n} 次提示，實際發生 ${fmtNum(m.realized, 0)}%、平常 ${fmtNum(m.base, 0)}%（差 ${fmtSigned(m.lift, 0)} 個百分點，${ci(m)}）；${hv(m)}${m.word === "有一點跡象" ? "——方向偏正，但區間跨 0，統計上分不出和運氣的差別" : ""}`,
      pill(...(WORD[m.word] || WORD["沒有參考價值"]))]);
    if (l && l.n >= 20) rows.push(["哪件事比平常更不可能",
      `${l.n} 次提示，實際發生 ${fmtNum(l.realized, 0)}%、平常 ${fmtNum(l.base, 0)}%；${hv(l)}${l.consistent ? "" : "——前後半方向相反"}`,
      pill(...(WORD[l.word] || WORD["沒有參考價值"]))]);
    if (rc.bins && rc.bins.length) {
      rows.push(["機率數字本身（收縮後）",
        `${rc.n} 次預測分箱：` + rc.bins.map((b) => `寫 ${fmtNum(b.lo, 0)}～${fmtNum(b.hi, 0)}% 的實際 ${fmtNum(b.realized, 0)}%`).join("、")
          + `（最大偏差 ${fmtNum(rc.bins_maxdev, 0)} 個百分點）。誤差（Brier）：原始 ${rc.brier_raw}、直接用平常 ${rc.brier_base}、收縮後 ${rc.brier_adj}——收縮後和平常持平，原始數字比平常還差`,
        pill(rc.cal_word, rc.cal_word === "大致對得上" ? "meh" : "bad")]);
    }
  }
  for (const x of S.horizons) {
    const B = S.backtest[String(x)]; const E = B.ensemble || B.ridge; const hv = B.halves && B.halves.ensemble;
    rows.push([`哪個標的接下來 ${x} 個月漲最多（排行）`,
      `${B.periods} 期走步回測，前 ${S.model.topk} 名平均多 ${fmtSigned(E.mean, 2)} 個百分點（各起點 ${scRange(E.offsets)}）${hv ? `；前半 ${fmtSigned(hv[0].mean, 2)}、後半 ${fmtSigned(hv[1].mean, 2)}` : ""}`,
      pill(E.verdict === "樣本外有效" ? "可以參考" : E.verdict === "時好時壞" ? "時好時壞" : "無效", SC_VERDICT_TONE[E.verdict] || "bad")]);
  }
  const E3 = S.backtest[String(hz)].ensemble;
  if (E3 && fin(E3.dir_hit)) rows.push([`單一標的會漲還是跌（${hz} 個月）`,
    `排行說會比平常多漲（或少漲）的 ${E3.dir_n} 次裡，方向對的只有 ${fmtNum(E3.dir_hit, 0)}%——接近擲銅板（量的是相對自己平常的超額，不是漲跌本身）`,
    pill(E3.dir_hit >= 58 ? "有一點參考價值" : "沒有參考價值", E3.dir_hit >= 58 ? "meh" : "bad")]);
  const HG = S.hedge, D = HG && HG.daily && HG.daily.targets;
  if (D && D.length) {
    const tests = D.flatMap((T) => T.hedges.map((x) => ({ T, x }))).filter(({ x }) => fin(x.p));
    const sig = tests.filter(({ x }) => x.p <= 0.01);
    const names = sig.slice(0, 3).map(({ T, x }) => `${scPlain(T.id, T.label).replace(/下跌$/, "")}跌時的${hgName(x)}`);
    rows.push(["如果跌了，什麼擋得住（避險）",
      `日線 ${tests.length} 次檢定裡 p ≤ 0.01 的有 ${sig.length} 個（純運氣約 ${fmtNum(tests.length * 0.01, 1)} 個）${names.length ? `：${names.join("、")}` : ""}；對台股下跌，美元（對新台幣）2004 年起 24/25 次一起漲`,
      pill(sig.length >= 3 ? "有參考價值" : "沒有參考價值", sig.length >= 3 ? "ok" : "bad")]);
  }
  const wv = (S.case_summary || {}).wave;
  if (wv && wv.n) rows.push(["下一波可能亮起的訊號", `${wv.n} 個提示亮起 ${wv.hits} 個（${fmtNum(100 * wv.hits / wv.n, 0)}%），平常約 ${fmtNum(wv.base, 0)}%（${scP(wv.p)}）`,
    pill(scSig(wv.p) ? "有參考價值" : "沒有參考價值", scSig(wv.p) ? "ok" : "bad")]);
  const c = card({ title: "可信度計分板：這一頁的每種推論，過去對答案的結果", span: 12,
    sub: `每一列是一種推論，右邊是它回頭對答案的成績：傳導鏈的「更可能／更不可能」是 2005 年起每個月都重推一次再對答案（${rc ? rc.n : "—"} 次）；排行是走步回測；避險是日線的置換檢定。大多數推論只有一點跡象或沒有參考價值，照實標示。` });
  c.body.append(...rlViz(S, hz, rc), h("div", { class: "rl-rows" }, rows.map(([q, ev, p]) => h("div", { class: "rl-row" },
      h("div", { class: "rl-q" }, h("b", {}, q), p), h("div", { class: "rl-ev" }, ev)))),
    h("p", { class: "note" }, `「收縮」＝小樣本的機率照段數往平常拉；收縮後${rc ? rc.cal_word : "比較接近實際"}。「有參考價值」要兩半都 ≥ 3 個百分點而且 95% 區間下界 > 0；「有一點跡象」＝方向對但區間跨 0。前後半＝2005～2015 與 2016 起各算一次。全部是歷史統計，不是投資建議。`));
  return c;
}

/* 方法成績（2026-11-10，沙盤推演方法升級第一期）：歷史重播（gfd/replay.py）把過去每個月重新推演一次、到期對答案，
   比較幾種算法和「照歷史頻率猜」（氣候基準）的差距。資料在 scenario.sc_ledger.methods_card；沒有就不顯示。 */
/* 圖（2026-11-28，S3）：每種方法的 RPSS（對「照歷史頻率猜」的分數）兩個期間各一點，豎線 0＝和照歷史頻率猜一樣準。
   點全部取自 methods_card.rows（rpss_select／rpss_confirm）；「可能範圍」那一列沒有 RPSS（區間成績），不畫。原本的表收進「看數字」。 */
function mcViz(M, P, y, rs, tbl) {
  const rows = M.rows.filter((r) => fin(r.rpss_select) || fin(r.rpss_confirm));
  if (!rows.length) return tbl;
  const main = "var(--s1)";
  const sel = y(P.select), con = y(P.confirm);
  const pr = (r) => `${rs(r.rpss_select)}／${rs(r.rpss_confirm)}`;
  const vrows = rows.map((r) => ({
    label: r.name + (r.enabled ? "（使用中）" : ""), val: pr(r),
    dots: [{ v: r.rpss_select, shape: "ring", color: main, r: 5, z: 1 }, { v: r.rpss_confirm, shape: "dot", color: main, r: 5, z: 2 }], stem: true,
    aria: `${r.name}：選方法期間 ${rs(r.rpss_select)}、事後確認期間 ${rs(r.rpss_confirm)}（0＝和照歷史頻率猜一樣）`,
    tip: () => scvTip(r.name, [[main, `事後確認期間${con ? ` ${con}` : ""}`, `<b>${esc(rs(r.rpss_confirm))}</b>`], [main, `選方法期間${sel ? ` ${sel}` : ""}`, `<b>${esc(rs(r.rpss_select))}</b>`]],
      "RPSS 越大越好：0＝和照歷史頻率猜一樣，小於 0＝比它差"),
  }));
  const vals = rows.flatMap((r) => [r.rpss_select, r.rpss_confirm]).filter(fin);
  const rpLo = Math.floor(Math.min(...vals, 0) / 0.01 - 1e-9) * 0.01, rpHi = Math.ceil(Math.max(...vals, 0) / 0.01 + 1e-9) * 0.01;   // 刻度每 0.01 一格（2 位小數不會重複）
  const rpTicks = []; for (let k = Math.round(rpLo / 0.01); k <= Math.round(rpHi / 0.01); k++) rpTicks.push(+(k * 0.01).toFixed(2));
  const pos = vals.filter((v) => v > 0), both = rows.filter((r) => r.rpss_select > 0 && r.rpss_confirm > 0);
  const see = `${rows.length} 種方法、兩個期間共 ${vals.length} 個點：大於 0 的有 ${pos.length} 個${pos.length ? `（最高 ${rs(Math.max(...pos))}）` : ""}，兩個期間都大於 0 的方法有 ${both.length} 種；最低 ${rs(Math.min(...vals))}。`
    + (M.range ? "「可能範圍」那一列用的是區間涵蓋率，不適用 RPSS，不畫在這裡。" : "");
  return scvFrame({ id: "mc-rpss",
    read: "每一列是一種推演方法。豎線 0＝和「照歷史頻率猜」一樣準，圓點在 0 的右邊才算比它準、左邊是比它差。實心圓＝事後確認期間（只看一次，不拿來調參），空心圓＝選方法用的期間；右邊兩個數字＝選方法期間／事後確認期間（和下面的表同一個順序）。",
    charts: [scvChart({ rows: vrows, domain: [rpLo, rpHi], exact: true, ticks: rpTicks, fmt: (v) => (Math.abs(v) < 1e-9 ? "0" : fmtSigned(v, 2)), labelW: 250, rightW: 118, rowH: 28, stackBelow: 760,
      refs: [{ x: 0, label: "0＝和照歷史頻率猜一樣準" }], axisTitle: "← 比照歷史頻率猜差　　RPSS　　比照歷史頻率猜好 →", aria: `${rows.length} 種方法的 RPSS（對照歷史頻率）` })],
    legend: [{ name: `選方法期間${sel ? ` ${sel}` : ""}`, color: main, shape: "ring" }, { name: `事後確認期間${con ? ` ${con}` : ""}`, color: main, shape: "dot" }],
    see, num: [tbl] });
}

function methodsCard(S) {
  const M = S && S.sc_ledger && S.sc_ledger.methods_card;
  if (!M || !Array.isArray(M.rows) || !M.rows.length) return null;
  const P = M.period || {};
  const y = (p) => (p && p[0] ? `${String(p[0]).slice(0, 4)}–${String(p[1] || "").slice(0, 4)}` : "");
  const pair = (a, b, f) => `${f(a)}／${f(b)}`;
  const rs = (v) => (fin(v) ? fmtSigned(v, 3) : "—");
  const pc = (v) => (fin(v) ? `${fmtNum(v, 0)}%` : "—");
  const c = card({ title: M.title || "方法成績", span: 12, sub: M.lead || "" });
  c.el.classList.add("mc-card");
  const head = h("tr", {}, h("th", {}, "方法"), h("th", {}, `RPSS 對氣候（${y(P.select)}／${y(P.confirm)}）`),
    h("th", {}, "80% 區間涵蓋率"), h("th", {}, "有效樣本"));
  const body = M.rows.map((r) => h("tr", { class: r.enabled ? "mc-on" : "" },
    h("td", {}, r.name, r.enabled ? h("span", { class: "pill pill-ok mc-pill" }, "使用中") : null),
    h("td", { class: "num" }, pair(r.rpss_select, r.rpss_confirm, rs)),
    h("td", { class: "num" }, pair(r.cov_select, r.cov_confirm, pc)),
    h("td", { class: "num" }, fin(r.n_eff) ? fmtNum(r.n_eff, 0) : "—")));
  const RG = M.range;                                     // 第五期：可能範圍的區間成績（RPSS 不適用；涵蓋率＋對無條件區間的改善）
  if (RG) body.push(h("tr", { class: "mc-on mc-range-row" },
    h("td", {}, RG.name, h("span", { class: "pill pill-ok mc-pill" }, "使用中"),
      h("span", { class: "sub" }, `區間分數比「歷史上常見的範圍」${RG.method === "B" ? "（就是它本身）" : `好 ${fmtNum(RG.rel_select, 1)}%／${fmtNum(RG.rel_confirm, 1)}%`}`)),
    h("td", { class: "num" }, "—"),
    h("td", { class: "num" }, pair(RG.cov_select, RG.cov_confirm, pc)),
    h("td", { class: "num" }, fin(RG.n_eff) ? fmtNum(RG.n_eff, 0) : "—")));
  const mcTable = h("div", { class: "tbl-wrap" }, h("table", { class: "data mc-table" }, h("thead", {}, head), h("tbody", {}, body)));
  c.body.append(
    h("p", { class: "mc-tag" }, h("span", { class: "pill pill-meh" }, "歷史重播，非實盤")),
    ...(RG && RG.text ? [h("p", { class: "mc-range" }, RG.text)] : []),
    ...(M.shrink && M.shrink.text ? [h("p", { class: "mc-shrink" }, M.shrink.text)] : []),
    ...(M.indep && M.indep.text ? [h("p", { class: "mc-indep" }, M.indep.text)] : []),
    mcViz(M, P, y, rs, mcTable),
    h("p", { class: "note" }, "RPSS > 0＝比「照歷史頻率猜」好，0＝一樣，< 0＝更差；80% 區間理想上涵蓋約 80%。斜線前後＝選方法用的期間／事後確認的期間（確認期只看一次，不拿來調參）。"
      + (M.note ? ` ${M.note}` : "")));
  return c;
}
