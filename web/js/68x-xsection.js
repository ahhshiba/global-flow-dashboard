/* 排名能力與前向帳本成績（2026-11-10，沙盤推演方法升級第三期，gfd/xsection.py）：接在「方法成績」卡最後面的兩行。
   資料在 scenario.xsection（history＝歷史重播的 IC、ledger_score＝前向帳本到期成績）；沒有就不顯示。
   前向成績以「照歷史頻率猜」（RPSS）為主，舊的「三類各 1/3」放括號裡。 */
function xsLines(S) {
  const X = S && S.xsection;
  if (!X) return null;
  const ic = (v) => (fin(v) ? fmtSigned(v, 2) : "—");
  const out = [];
  const H = X.history;
  if (H && fin(H.ic)) {
    const v = H.verdict || {};
    const tone = v.rank === "有排名能力" ? "pill-ok" : v.rank === "有一點跡象" ? "pill-meh" : "pill-bad";
    out.push(h("p", { class: "xs-line" }, h("b", {}, "排名能力："),
      `IC ${ic(H.ic)}（歷史重播）、動能 ${ic(H.ic_mom)}、只看平常報酬 ${ic(H.ic_base)}`,
      v.rank ? h("span", { class: `pill ${tone} xs-pill` }, v.rank) : null));
  }
  const L = X.ledger_score;
  if (L) {
    out.push(h("p", { class: "xs-line" }, h("b", {}, "實盤帳本："),
      L.n ? `到期 ${L.n} 筆，比照歷史頻率猜 RPSS ${fin(L.rpss) ? fmtSigned(L.rpss, 3) : "—"}（舊算法 Brier ${fin(L.brier) ? fmtNum(L.brier, 3) : "—"}，各 1/3 是 ${fmtNum(L.brier_uniform, 3)}）`
        : `還沒有到期的${L.first_due ? `（最早 ${L.first_due}）` : ""}`));
  }
  if (!out.length) return null;
  return h("div", { class: "xs-lines" }, ...out,
    h("p", { class: "note" }, "IC＝31 個資產的排名和實際漲跌的相關：0＝跟亂排一樣，越大越會排。RPSS > 0 才算比照歷史頻率猜好。"));
}
