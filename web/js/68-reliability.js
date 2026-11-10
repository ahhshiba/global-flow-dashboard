/* 可信度計分板（2026-10-03）：這個分頁每一種「推論」過去回頭對答案的結果，一題一列。
   傳導鏈的部分來自 2005 年起每個月的走步對答案（scenario.reliability.chain，幾百次），不是只看 12 個案例；
   排行來自走步回測（backtest），避險來自日線的置換檢定（hedge.daily）。全部由資料組出來，沒有寫死。 */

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
  c.body.append(h("div", { class: "rl-rows" }, rows.map(([q, ev, p]) => h("div", { class: "rl-row" },
      h("div", { class: "rl-q" }, h("b", {}, q), p), h("div", { class: "rl-ev" }, ev)))),
    h("p", { class: "note" }, `「收縮」＝小樣本的機率照段數往平常拉；收縮後${rc ? rc.cal_word : "比較接近實際"}。「有參考價值」要兩半都 ≥ 3 個百分點而且 95% 區間下界 > 0；「有一點跡象」＝方向對但區間跨 0。前後半＝2005～2015 與 2016 起各算一次。全部是歷史統計，不是投資建議。`));
  return c;
}

/* 方法成績（2026-11-10，沙盤推演方法升級第一期）：歷史重播（gfd/replay.py）把過去每個月重新推演一次、到期對答案，
   比較幾種算法和「照歷史頻率猜」（氣候基準）的差距。資料在 scenario.sc_ledger.methods_card；沒有就不顯示。 */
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
  c.body.append(
    h("p", { class: "mc-tag" }, h("span", { class: "pill pill-meh" }, "歷史重播，非實盤")),
    ...(RG && RG.text ? [h("p", { class: "mc-range" }, RG.text)] : []),
    ...(M.shrink && M.shrink.text ? [h("p", { class: "mc-shrink" }, M.shrink.text)] : []),
    ...(M.indep && M.indep.text ? [h("p", { class: "mc-indep" }, M.indep.text)] : []),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data mc-table" }, h("thead", {}, head), h("tbody", {}, body))),
    h("p", { class: "note" }, "RPSS > 0＝比「照歷史頻率猜」好，0＝一樣，< 0＝更差；80% 區間理想上涵蓋約 80%。斜線前後＝選方法用的期間／事後確認的期間（確認期只看一次，不拿來調參）。"
      + (M.note ? ` ${M.note}` : "")));
  return c;
}
