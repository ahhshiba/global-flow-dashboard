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
    R.risk_shown && fin(r.mult) ? h("p", { class: "rg-mult" }, h("b", {}, `部位大小參考：平常的 ${fmtNum(r.mult, 2)} 倍`),
      `。最近的波動是平常的 ${fmtNum(r.ratio, 2)} 倍；想讓這個部位的起伏維持平常的大小，就照這個比例放大或縮小（最多 1.5 倍）。`,
      h("span", { class: "muted" }, "研究紀錄，不是投資建議。")) : null,
    h("p", { class: "rg-dir" }, h("b", {}, "漲跌判斷（次要）："),
      r.comp ? `四面投票「${r.comp}」` : "這一格沒有帳本判斷",
      r.cp_j ? `、綜合機率「${r.cp_j}」${cp ? `（${cp}）` : ""}` : "",
      r.comp || r.cp_j ? `；${R.batch || "最新一批"}，到期自動對答案。過去重播量不到比歷史頻率更多的資訊。` : "。"));
}

/* 圖（2026-11-28，S3）：每個資產一條橫條，淺色＝十次約八次（lo80～hi80）、深色＝十次約五次（lo50～hi50），豎線＝0。
   只畫 JSON 裡已有的 lo80／hi80／lo50／hi50 與風險分級，沒有中位點就不畫（不自己算）。原本的清單收進「看數字」，每一行的細節照舊。 */
function rgViz(R, rows, hz, list) {
  const band80 = "color-mix(in srgb, var(--s1) 55%, transparent)", main = "var(--s1)";
  const rk = (r) => (R.risk_shown && r.risk && RG_RISK[r.risk] ? RG_RISK[r.risk][0] : "");
  const vrows = rows.map((r) => ({
    label: r.name, val: rk(r),
    bands: [{ lo: r.lo80, hi: r.hi80, color: band80, h: 12 }, { lo: r.lo50, hi: r.hi50, color: main, h: 12 }],
    aria: `${r.name}，十次約八次落在 ${rgSpan(r.lo80, r.hi80)}，十次約五次落在 ${rgSpan(r.lo50, r.hi50)}${rk(r) ? `，${rk(r)}` : ""}`,
    tip: () => scvTip(r.name, [[band80, "十次約八次", `<b>${esc(rgSpan(r.lo80, r.hi80))}</b>`], [main, "十次約五次", `<b>${esc(rgSpan(r.lo50, r.hi50))}</b>`],
      rk(r) ? [null, "風險", esc(rk(r))] : null], `接下來 ${hz} 個月的歷史範圍，不是預測`),
  }));
  const lows = rows.map((r) => r.lo80).filter(fin), highs = rows.map((r) => r.hi80).filter(fin);
  const widest = rows[0], narrow = rows[rows.length - 1];
  const nHi = rows.filter((r) => rk(r) === RG_RISK["高"][0]).length, nLo = rows.filter((r) => rk(r) === RG_RISK["低"][0]).length;
  const see = `範圍最寬的是${widest.name}（${rgSpan(widest.lo80, widest.hi80)}），最窄的是${narrow.name}（${rgSpan(narrow.lo80, narrow.hi80)}）`
    + (R.risk_shown ? `；標「風險比平常高」的 ${nHi} 個、「風險比平常低」的 ${nLo} 個` : "") + "。這是歷史上常見的範圍，不是預測，也不代表會往哪個方向走。";
  return scvFrame({ id: "rg-range",
    read: `每一列是一個資產接下來 ${hz} 個月可能漲跌到哪裡：淺色條＝十次約八次會落在這裡，深色條＝十次約五次；豎線是 0（不漲不跌）。條越長，這個資產越容易大漲大跌。`
      + (R.risk_shown ? "右邊文字是風險比平常高或低（要打折看，見上面的說明）。" : ""),
    charts: [scvChart({ rows: vrows, domain: [Math.min(...lows, 0), Math.max(...highs, 0)], fmt: (v) => (v === 0 ? "0" : fmtSigned(v, 0, "%")), labelW: 150, rightW: R.risk_shown ? 92 : 0,
      refs: [{ x: 0, label: "0＝不漲不跌" }], axisTitle: `接下來 ${hz} 個月的漲跌（%）`, aria: `接下來 ${hz} 個月各資產的可能範圍，共 ${rows.length} 個資產` })],
    legend: [{ name: "十次約八次（80%）", color: band80, shape: "bar" }, { name: "十次約五次（50%）", color: main, shape: "bar" }],
    see, num: [list], numLabel: "看數字與每個資產的細節" });
}

function rangeCard(S, hz) {
  const R = rgData(S);
  if (!R) return null;
  const rows = R.rows.filter((r) => r.h === hz).sort((a, b) => (b.hi80 - b.lo80) - (a.hi80 - a.lo80));
  const c = card({ title: `可能範圍：接下來 ${hz} 個月`, span: 12,
    sub: `每一條＝十次約八次會落在這個範圍（資料截至 ${R.start}，歷史統計，不是保證）。圖看範圍大小；點開「看數字」，再點一行看一半機會的範圍${R.risk_shown ? "、部位大小參考" : ""}與漲跌判斷。` });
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
  c.body.append(rgViz(R, rows, hz, list), h("p", { class: "note" }, `範圍的算法：${R.method_name}（${R.method}；由歷史重播事前定好的準則選出，方法成績卡有數字）。`
    + (R.risk_shown ? "" : "風險高低分級沒有通過事前定好的門檻，不顯示。")));
  return c;
}
