/* 可能範圍＋風險高低（2026-11-10，沙盤推演方法升級第五期；gfd/rangerisk.py）。
   主要輸出：每個資產接下來 h 個月「十次約八次落在這裡」的範圍；風險分級（比平常高／正常／低）只有通過歷史重播的事前門檻才顯示。
   原本的漲／持平／跌判斷降到點開後的細節。資料在 scenario.sc_ledger.range（[range].method ≠ off 才有；沒有就不顯示，頁面和原本一樣）。 */
const RG_RISK = { "高": ["風險比平常高", "pill-up"], "正常": ["風險正常", "pill-neutral"], "低": ["風險比平常低", "pill-down"] };
const RG_QUESTION = "這頁現在回答：接下來 3／6／12 個月，各資產可能漲跌到哪裡（範圍），以及風險是不是比平常大。漲或跌的判斷量不到比歷史頻率更多的資訊，放在點開後的細節。";
const rgData = (S) => { const R = S && S.sc_ledger && S.sc_ledger.range; return R && Array.isArray(R.rows) && R.rows.length ? R : null; };
const rgDig = (lo, hi) => (Math.max(Math.abs(lo), Math.abs(hi)) >= 10 ? 0 : 1);
const rgSpan = (lo, hi) => (fin(lo) && fin(hi) ? `${fmtSigned(lo, rgDig(lo, hi), "%")}～${fmtSigned(hi, rgDig(lo, hi), "%")}` : "—");

function rgDetail(R, r) {
  const cp = Array.isArray(r.cp) && r.cp.every(fin) ? `P漲 ${fmtNum(r.cp[0], 0)}%・P持平 ${fmtNum(r.cp[1], 0)}%・P跌 ${fmtNum(r.cp[2], 0)}%` : null;
  return h("div", { class: "rg-detail" },
    h("p", {}, h("b", {}, "一半的機會："), `落在 ${rgSpan(r.lo50, r.hi50)}。`),
    R.risk_shown && fin(r.mult) ? h("p", { class: "rg-mult" }, h("b", {}, `波動目標倍數 ${fmtNum(r.mult, 2)}`),
      `：想讓這個部位的波動維持平常的大小，約要放平常的 ${fmtNum(r.mult, 2)} 倍（最多 1.5 倍；風險比 ${fmtNum(r.ratio, 2)}）。`,
      h("span", { class: "muted" }, "研究紀錄，不是投資建議。")) : null,
    fin(r.p_crash) && R.risk_shown ? h("p", {}, `跌破歷史上最差一成的機率約 ${fmtNum(r.p_crash, 0)}%（平常 10%）。`) : null,
    h("p", { class: "rg-dir" }, h("b", {}, "漲跌判斷（次要）："),
      r.comp ? `四面投票「${r.comp}」` : "這一格沒有帳本判斷",
      r.cp_j ? `、綜合機率「${r.cp_j}」${cp ? `（${cp}）` : ""}` : "",
      r.comp || r.cp_j ? `；${R.batch || "最新一批"}，到期自動對答案。過去重播量不到比歷史頻率更多的資訊。` : "。"));
}

function rangeCard(S, hz) {
  const R = rgData(S);
  if (!R) return null;
  const rows = R.rows.filter((r) => r.h === hz).sort((a, b) => (b.hi80 - b.lo80) - (a.hi80 - a.lo80));
  const c = card({ title: `可能範圍：接下來 ${hz} 個月`, span: 12,
    sub: `每一行＝十次約八次會落在這個範圍（資料截至 ${R.start}，歷史統計，不是保證）。點一行看一半機會的範圍${R.risk_shown ? "、部位大小參考" : ""}與漲跌判斷。` });
  c.el.classList.add("rg-card");
  if (R.note) c.body.append(h("p", { class: "sc-banner t-meh rg-note" }, R.note));
  const list = h("div", { class: "rg-list" }, rows.map((r) => {
    const rk = R.risk_shown && r.risk ? RG_RISK[r.risk] : null;
    const det = h("details", { class: "rg-row", "data-sid": r.sid },
      h("summary", { class: "rg-sum" }, h("span", { class: "rg-name" }, r.name),
        h("span", { class: "rg-span" }, h("b", {}, rgSpan(r.lo80, r.hi80)), h("span", { class: "muted" }, " 十次約八次")),
        rk ? h("span", { class: `pill ${rk[1]} rg-risk` }, rk[0]) : null));
    det.addEventListener("toggle", () => { if (det.open && det.childElementCount < 2) det.append(rgDetail(R, r)); });
    return det;
  }));
  c.body.append(list, h("p", { class: "note" }, `範圍的算法：${R.method_name}（${R.method}；由歷史重播事前定好的準則選出，方法成績卡有數字）。`
    + (R.risk_shown ? "" : "風險高低分級沒有通過事前定好的門檻，不顯示。")));
  return c;
}
