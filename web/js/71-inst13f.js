/* 大型對沖基金公開持股（SEC 13F，2026-11-12，gfd/inst13f.py）：「事件研究」分頁裡的一段。
   資料＝GFD.inst13f（build.py 的延後載入鍵 inst13f；公開版 docs/data/inst13f.json）；畫的時候才載入。
   版面：限制（常駐，不收合）→ 跨機構共同加碼（選年）→ 單一機構（選機構、選年：總市值／檔數／前 10 大／和前一年比）→ 點開：產業粗分、歷年總市值、哪幾年有資料、下載。
   掛點：window.CS_EXTRA_SECTIONS（71-casestudy.js）：scope "page"＝整段（事件清單下面）；scope "event"＝每個事件研究表最後的「事件前後兩年前 10 大」。 */

const I13_KIND = { new: "新增", exit: "出清", add: "加碼", cut: "減碼" };
function i13Usd(v) {
  if (!fin(v)) return "—";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(2)} 兆`;
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(a >= 1e11 ? 0 : 1)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(0)}M`;
  return `${s}$${Math.round(a / 1e3)}K`;
}
const i13Pct = (v, d = 1) => (fin(v) ? `${(100 * v).toFixed(d)}%` : "—");
const i13Signed = (v) => (fin(v) ? (v > 0 ? "+" : "") + i13Usd(v) : "—");

function i13Notes(D) {
  return h("div", { class: "ne-notes i13-notes", role: "note" },
    h("b", {}, "先看這裡："), h("ul", {}, (D.limits || []).map((t) => h("li", {}, t))));
}

function i13Chips(label, items, cur, onPick) {
  return h("div", { class: "chips i13-chips", role: "group", "aria-label": label }, h("span", { class: "lab" }, label),
    items.map(([k, text]) => h("button", { class: "chip", type: "button", "aria-pressed": String(k === cur), onclick: () => onPick(k) }, text)));
}
function i13Select(label, items, cur, onPick) {
  const sel = h("select", { class: "i13-sel", "aria-label": label, onchange: (e) => onPick(Number(e.target.value)) },
    items.map(([k, text]) => h("option", { value: String(k), selected: k === cur ? "" : null }, text)));
  return h("label", { class: "i13-pick" }, h("span", { class: "lab" }, label), sel);
}

function i13Common(D, box) {
  const years = (D.common || []).filter((y) => y.n_inst >= 3);
  if (!years.length) return box.replaceChildren(h("p", { class: "empty" }, "還沒有連續兩年都有資料、而且至少 3 家的年份，算不出共同加碼。"));
  const dflt = (years.filter((y) => !y.not_q4).pop() || years[years.length - 1]).year;   // 預設最近一個「年底比年底」
  let cur = store.get("i13:cy", dflt);
  if (!years.some((y) => y.year === cur)) cur = dflt;
  const draw = () => {
    const Y = years.find((y) => y.year === cur);
    const row = (t) => h("tr", {},
      h("td", {}, t.name, h("span", { class: "sub" }, `${t.sector}・CUSIP ${t.cusip}`),
        h("span", { class: "sub i13-who" }, t.who.map((w) => `${w.inst}${w.kind === "new" ? "（新買）" : ""} ${i13Signed(w.usd)}`).join("、"))),
      h("td", { class: "n" }, `${t.n} 家`),
      h("td", { class: "n" }, i13Signed(t.usd)));
    const tbl = (list) => h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "家數"), h("th", { class: "n" }, "合計加碼"))), h("tbody", {}, list.map(row))));
    const SHOW = 6;
    box.replaceChildren(
      years.length > 1 ? i13Select("年", years.map((y) => [y.year, y.not_q4 ? `${y.year}（${String(y.report).slice(5)} 比 ${y.year - 1} 年底）` : `${y.year}（比 ${y.year - 1}）`]), cur, (k) => { cur = k; store.set("i13:cy", k); draw(); }) : null,
      h("p", { class: "i13-lead" }, h("b", { class: "num" }, `${Y.n_adds} 檔`), `被至少 ${D.rules.common_min} 家同時加碼（${Y.n_inst} 家有資料：${Y.insts.join("、")}）；`,
        h("b", { class: "num" }, `${Y.n_cuts} 檔`), "被同時減碼。"),
      Y.n_unsure != null ? h("p", { class: "cs-warn i13-unsure" }, h("b", {}, "分割不確定："),
        `這一年各家合計 ${Y.n_unsure} 筆逐檔變化標成「分割不確定」，不算買賣，不進上面的共同加碼／減碼：表外的股票不調整倍數，只有多數持有者股數比集中在同一個常見倍數、而且價格與市值像分割時才標；`
        + `已知分割表內的股票照表調整（這一年 ${Y.n_split ?? 0} 筆），表上那年沒有分割但每股市值腰斬的也標不確定。`) : null,
      Y.adds.length ? tbl(Y.adds.slice(0, SHOW)) : null,
      Y.adds.length > SHOW ? moreBox(`再看 ${Y.adds.length - SHOW} 檔（依家數、金額排序）`, tbl(Y.adds.slice(SHOW))) : null,
      h("p", { class: "note" }, `加碼＝新買或股數增加 ≥ ${Math.round(100 * D.rules.add_min)}%，而且每家金額 ≥ ${i13Usd(D.rules.add_usd_min)}；金額＝股數變化 × 年底每股市值。`,
        "這是 13F 上的美股多頭部位變化，不等於這些機構的整體資金流向。"));
  };
  draw();
}

function i13Changes(c) {
  const col = (kind, list) => h("div", { class: "i13-chg" }, h("h4", {}, `${I13_KIND[kind]}`, h("span", { class: "muted" }, `（共 ${c["n_" + kind]} 檔）`)),
    list.length ? h("ol", {}, list.map((t) => h("li", {}, h("span", { class: "i13-nm" }, t.name),
      h("b", { class: "num" }, kind === "new" ? i13Usd(t.value) : kind === "exit" ? i13Usd(t.prev_value) : i13Signed(t.delta)),
      t.split ? h("span", { class: "muted" }, `（已扣 ${t.split >= 1 ? t.split + " 倍分割" : "反分割"}）`) : null)))
      : h("p", { class: "muted" }, "沒有"));
  return h("div", { class: "i13-chgs" }, ["new", "exit", "add", "cut"].map((k) => col(k, c[k] || [])));
}

function i13Inst(D, box) {
  const insts = D.institutions.filter((i) => i.years.length);
  if (!insts.length) return box.replaceChildren(h("p", { class: "empty" }, "還沒有任何一家的申報資料。"));
  let key = store.get("i13:inst", insts[0].key);
  if (!insts.some((i) => i.key === key)) key = insts[0].key;
  let year = null;
  const draw = () => {
    const I = insts.find((i) => i.key === key);
    if (!I.years.some((s) => s.year === year)) year = (I.years.filter((s) => !s.not_q4).pop() || I.years[I.years.length - 1]).year;
    const S = I.years.find((s) => s.year === year);
    const top = S.top10.map((t, k) => h("tr", {}, h("td", { class: "n" }, String(k + 1)), h("td", {}, t.name),
      h("td", { class: "n" }, i13Usd(t.value)), h("td", { class: "n" }, i13Pct(t.weight))));
    const sec = h("div", { class: "i13-bars" }, S.sectors.slice().sort((a, b) => b.value - a.value).map((s) => h("div", { class: "i13-bar" },
      h("span", { class: "i13-bl" }, s.sector), h("span", { class: "i13-bt" }, h("i", { style: `width:${Math.max(0.5, 100 * (s.weight || 0)).toFixed(1)}%` })),
      h("span", { class: "i13-bv" }, i13Pct(s.weight, 0)))));
    const hist = h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "總市值"), h("th", { class: "n" }, "檔數"), h("th", { class: "n" }, "前 10 大占比"))),
      h("tbody", {}, I.years.slice().reverse().map((s) => h("tr", {},
        h("td", {}, String(s.year), h("span", { class: "sub" }, `${s.report}${s.not_q4 ? "（不是第 4 季）" : ""}・${s.filed} 申報・${s.fmt === "xml" ? "XML" : "舊文字格式"}・原始單位${s.unit}`)),
        h("td", { class: "n" }, i13Usd(s.total)), h("td", { class: "n" }, String(s.n_pos)), h("td", { class: "n" }, i13Pct(s.top10_weight, 0)))))));
    box.replaceChildren(
      i13Chips("機構", insts.map((i) => [i.key, i.label]), key, (k) => { key = k; store.set("i13:inst", k); draw(); }),
      h("div", { class: "i13-row" }, i13Select("年", I.years.map((s) => [s.year, `${s.year}${s.not_q4 ? "（" + s.report.slice(5) + "）" : ""}`]), year, (k) => { year = k; draw(); }),
        h("span", { class: "muted i13-style" }, I.style)),
      statTiles([
        { label: `${S.year} 申報總市值`, value: i13Usd(S.total), sub: S.check !== null && fin(S.check) ? `和封面總值差 ${(100 * S.check).toFixed(2)}%` : "封面沒有總值" },
        { label: "持股檔數", value: String(S.n_pos), sub: S.options > 0 ? `另有選擇權名目 ${i13Usd(S.options)}` : "不含選擇權" },
        { label: "前 10 大占比", value: i13Pct(S.top10_weight, 0), sub: "占股票部位市值" },
      ]),
      h("h4", { class: "sub-h" }, "前 10 大持股"),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl" },
        h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, "發行人"), h("th", { class: "n" }, "市值"), h("th", { class: "n" }, "權重"))), h("tbody", {}, top))),
      h("h4", { class: "sub-h" }, S.changes ? `和 ${S.changes.vs} 年底比` : "和前一年比"),
      S.changes ? i13Changes(S.changes) : h("p", { class: "muted" }, "前一年沒有可用的申報，不比較。"),
      h("p", { class: "note i13-basis" }, (D.sector_basis && D.sector_basis.text) || ""),
      moreBox("產業（SEC SIC 代碼；對不到的用公司名稱關鍵字）", sec),
      moreBox("歷年總市值與檔數", hist));
  };
  draw();
}

function i13Coverage(D) {
  const years = [...new Set(D.institutions.flatMap((i) => i.coverage.map((c) => c.year)))].sort((a, b) => a - b);
  if (!years.length) return h("p", { class: "muted" }, "EDGAR 上沒有找到申報。");
  const mark = { "有": ["●", "有資料"], "略過": ["×", "略過"], "未抓": ["○", "還沒抓"] };
  const rows = D.institutions.map((i) => {
    const by = Object.fromEntries(i.coverage.map((c) => [c.year, c]));
    return h("tr", {}, h("td", {}, i.label, h("span", { class: "sub" }, i.ciks.map((c) => `CIK ${c.cik}`).join("、"))),
      h("td", { class: "i13-cov" }, years.map((y) => {
        const c = by[y];
        return h("span", { class: `i13-c i13-c-${c ? c.status : "none"}`, title: c ? `${y}：${mark[c.status][1]}${c.why ? "，" + c.why : ""}` : `${y}：EDGAR 沒有這年的申報` }, c ? mark[c.status][0] : "·");
      })));
  });
  return h("div", {},
    h("p", { class: "note" }, `${years[0]}～${years[years.length - 1]}，一格一年（滑過看原因）：● 有資料、× 略過（舊格式對不上封面總值等）、○ 還沒抓、· EDGAR 上沒有這年的申報。`),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl" }, h("tbody", {}, rows))));
}

/* 20 年總表（2026-11-17，gfd/inst13f.py summarize）：每家一列（五個年份的總市值與檔數、前 10 大產業重心、最大集體減碼／加碼年）＋逐年集體加減碼圖 */
function i13Yearly(S) {
  const Y = (S.yearly || []).filter((y) => y.year >= 2005);
  if (Y.length < 2) return null;
  // 2026-12-10：改成依容器寬度畫（以前固定 640 寬再縮放，手機上字只剩一半大）；年份標籤依寬度隔幾年標一個，最後一年離前一個太近就不標
  const plot = h("div", { class: "chart i13-chart" });
  const draw = () => {
    const W = Math.max(280, plot.clientWidth || 640), H = W < 560 ? 200 : 220, ml = 44, mr = 12, mt = 12, mb = 26, pw = W - ml - mr, ph = H - mt - mb;
    const top = Math.max(...Y.map((y) => Math.max(y.n_adds, y.n_cuts)));
    const t = linTicks(0, top, 4);
    const X = (k) => ml + (k / (Y.length - 1)) * pw, V = (v) => mt + (1 - v / (t.max || 1)) * ph;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": "每年至少 3 家同時加碼與同時減碼的檔數" });
    for (const v of t.ticks) {
      svg.append(sv("line", { x1: ml, x2: ml + pw, y1: V(v), y2: V(v), style: "stroke:var(--grid);stroke-width:1" }),
        sv("text", { x: ml - 6, y: V(v) + 3.5, "text-anchor": "end" }, fmtNum(v, 0)));
    }
    const every = [1, 2, 5, 10].find((e) => (pw / (Y.length - 1)) * e >= 44) || 10;
    let lastX = -Infinity;
    Y.forEach((y, k) => {
      if (y.n_cuts > y.n_adds) {        // 底色限制在圖框內（頭尾兩年只畫半格；年份少時整格會超出圖框）
        const hw = pw / (Y.length - 1) / 2, a0 = Math.max(ml, X(k) - hw), a1 = Math.min(ml + pw, X(k) + hw);
        svg.append(sv("rect", { x: a0, y: mt, width: a1 - a0, height: ph, style: "fill:var(--accent-soft)" }));
      }
      const isLast = k === Y.length - 1;
      if (k % every === 0 || (isLast && X(k) - lastX >= 44)) {
        svg.append(xtText(X(k), H - 8, String(y.year) + (y.not_q4 ? "*" : ""), W));
        lastX = X(k);
      }
    });
    for (const [key, color, dash] of [["n_adds", "var(--s1)", null], ["n_cuts", "var(--s2)", "5 3"]]) {
      svg.append(sv("path", { d: Y.map((y, k) => `${k ? "L" : "M"}${X(k).toFixed(1)},${V(y[key]).toFixed(1)}`).join(""),
        style: `fill:none;stroke:${color};stroke-width:2;stroke-linejoin:round${dash ? ";stroke-dasharray:" + dash : ""}` }));
      Y.forEach((y, k) => svg.append(sv("circle", { cx: X(k), cy: V(y[key]), r: 2.6, style: `fill:${color}` }, null)));
    }
    plot.replaceChildren(svg);
  };
  draw();
  mount(plot, draw);
  const turns = Y.filter((y) => y.n_cuts > y.n_adds && !y.not_q4).map((y) => `${y.year}（減 ${y.n_cuts}／加 ${y.n_adds}）`);
  return h("div", { class: "i13-yearly" },
    h("div", { class: "i13-legend" }, h("span", { class: "i13-lg i13-lg-add" }, "≥ 3 家同時加碼（檔）"), h("span", { class: "i13-lg i13-lg-cut" }, "≥ 3 家同時減碼（檔）"),
      h("span", { class: "i13-lg i13-lg-band" }, "減碼多於加碼的年份")),
    plot,
    h("p", { class: "i13-lead" }, turns.length ? ["集體減碼多於加碼的年份：", h("b", {}, turns.join("、")), "。"] : "沒有減碼多於加碼的年份。"),
    h("p", { class: "note" }, "有資料的機構數與持股檔數逐年變多，所以檔數本身會變大；同一年看兩條線誰高。" + (Y.some((y) => y.not_q4) ? "標 * 的年份還沒有年底申報，是最近一季比前一年底。" : "")));
}

/* 2026-11-26：focus 清單（settings/inst_focus.toml）的機構排前面，其餘照原順序 */
function i13FocusFirst(D, rows) {
  const f = D.focus || [];
  const rk = (k) => { const i = f.indexOf(k); return i < 0 ? 99 : i; };
  return rows.map((r, i) => [r, i]).sort((a, b) => rk(a[0].key) - rk(b[0].key) || a[1] - b[1]).map((x) => x[0]);
}

function i13Summary(D) {
  const S = D.summary;
  if (!S || !S.rows || !S.rows.length) return null;
  const yy = (xs) => (xs && xs.length ? xs.map((x) => `${x.year}（${x.n}）`).join("、") : "—");
  const pct = (v) => (fin(v) ? `${Math.round(100 * v)}%` : "—");
  const tbl = h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl i13-sum" },
    h("thead", {}, h("tr", {}, h("th", {}, "機構"), ...S.targets.map((t) => h("th", { class: "n" }, String(t))),
      h("th", {}, "前 10 大產業重心"), h("th", {}, "最大集體減碼年"), h("th", {}, "最大集體加碼年"))),
    h("tbody", {}, i13FocusFirst(D, S.rows).map((r) => h("tr", {}, h("td", {}, r.label),
      ...r.cells.map((c) => h("td", { class: "n" }, c.year ? i13Usd(c.total) : h("span", { class: "muted" }, "—"),
        c.year ? h("span", { class: "sub" }, `${c.n_pos} 檔${c.year !== c.target ? `・${c.year}` : ""}`) : null)),
      h("td", {}, r.first ? [`${r.focus_from} → ${r.focus_to}`, h("span", { class: "sub" }, `${r.first}→${r.last}・未分類 ${pct(r.unc_from)} → ${pct(r.unc_to)}`)] : "—"),
      h("td", {}, yy(r.cut_years)), h("td", {}, yy(r.add_years)))))));
  return h("div", { class: "i13-summary" },
    h("p", { class: "i13-lead" }, "格子＝年底申報總市值，下面是持股檔數（那年沒有就用前後 2 年最接近的，標實際年份）。集體減碼／加碼年＝這家參與「≥ 3 家同時減碼／加碼」最多檔的 3 年（括號是檔數）。",
      h("b", {}, "近年持股檔數多，這兩欄偏向近年，不同年份的檔數不能直接比。"), " ", (D.sector_basis && D.sector_basis.text) || ""),
    tbl, i13Yearly(S),
    moreBox("總表怎麼算", h("ul", { class: "hg-list" }, (S.rules || []).map((t) => h("li", {}, t)))));
}

function i13Draw(D, body) {
  const nYears = D.institutions.reduce((n, i) => n + i.years.length, 0);
  const F = D.fetch;
  const head = [i13Notes(D)];
  if (F && F.ok === false) head.push(h("p", { class: "i13-warn" }, h("b", {}, "資料沒有抓完："), `最近一次更新（${String(F.at || "").slice(0, 10)}）被 SEC 擋下：${F.refused || "原因不明"}`));
  if (!nYears) {
    const avail = D.institutions.map((i) => `${i.label} ${i.coverage.length ? `${i.coverage[0].year}～${i.coverage[i.coverage.length - 1].year}` : "無"}`).join("、");
    body.replaceChildren(...head, h("p", { class: "empty" }, "還沒有任何申報的持股資料，所以下面的整理是空的。EDGAR 上找得到的年份：", avail, "。"),
      moreBox("哪幾年有資料", i13Coverage(D)));
    return;
  }
  const common = h("div", { class: "i13-common" }), inst = h("div", { class: "i13-inst" });
  const dl = GFD.public ? h("p", { class: "note" }, "下載：", ["years", "top10", "changes", "common", "coverage"].map((n, k) =>
    [k ? "、" : "", h("a", { href: `data/inst13f_${n}.csv`, download: "" }, `inst13f_${n}.csv`)]).flat()) : h("p", { class: "note" }, "CSV 在公開版可以下載（本機版在 data/inst13f/）。");
  const sum = i13Summary(D);
  body.replaceChildren(...head,
    ...(sum ? [h("h4", { class: "sub-h" }, "20 年總表：一眼看完（10 家對沖基金＋波克夏對照）"), sum] : []),
    h("h4", { class: "sub-h" }, "多家同時加碼的標的（每年第 4 季比前一年）"), common,
    h("h4", { class: "sub-h" }, "單一機構"), inst,
    moreBox("哪幾年有資料", i13Coverage(D)), dl);
  i13Common(D, common);
  i13Inst(D, inst);
}

/* 等資料載入後在 body 裡畫（host＝事件研究給的卡片內容區）。 */
function i13Load(body, draw) {
  body.classList.add("i13");
  const go = () => {
    if (!dataReady("inst13f")) body.replaceChildren(loadingNote("載入 13F 資料中…"));
    needData("inst13f").then(() => {
      const D = GFD.inst13f;
      if (!D) return body.replaceChildren(h("p", { class: "empty" }, "這個版本還沒有 13F 資料（先跑 python3 -m gfd.inst13f --refresh）。"));
      try { draw(D, body); } catch (err) {
        console.error(err);
        body.replaceChildren(h("p", { class: "empty" }, `這一段繪製失敗：${err.message}`));
      }
    }, (err) => body.replaceChildren(loadFailed(err, go)));
  };
  go();
}

/* 事件研究表的最後一段：事件前最後一個年底 vs 事件後第一個年底，各機構前 10 大的進出。 */
function i13Event(D, body, ev) {
  const y1 = Number(String(ev.date || "").slice(0, 4)), y0 = y1 - 1;
  const rows = [];
  for (const I of D.institutions) {
    const a = I.years.find((s) => s.year === y0), b = I.years.find((s) => s.year === y1);
    if (!a || !b || a.not_q4 || b.not_q4) continue;
    const na = new Set(a.top10.map((t) => t.cusip)), nb = new Set(b.top10.map((t) => t.cusip));
    const inn = b.top10.filter((t) => !na.has(t.cusip)).map((t) => t.name), out = a.top10.filter((t) => !nb.has(t.cusip)).map((t) => t.name);
    rows.push(h("tr", {}, h("td", {}, I.label),
      h("td", { class: "n" }, i13Usd(a.total), h("span", { class: "sub" }, `→ ${i13Usd(b.total)}`)),
      h("td", {}, inn.length ? inn.join("、") : "—", out.length ? h("span", { class: "sub" }, `掉出：${out.join("、")}`) : null)));
  }
  body.replaceChildren(
    h("p", { class: "i13-lead" }, `${y0} 年底（事件前最後一份）→ ${y1} 年底（事件後第一份）的 13F：`, h("b", { class: "num" }, `${rows.length} 家`), "兩年都有資料。"),
    rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data i13-tbl i13-ev" },
      h("thead", {}, h("tr", {}, h("th", {}, "機構"), h("th", { class: "n" }, "申報總市值"), h("th", {}, "新進前 10 大"))), h("tbody", {}, rows)))
      : h("p", { class: "muted" }, "這兩年沒有機構兩份都有。"),
    h("p", { class: "note" }, "只是 13F 上的美股多頭部位（年底快照，季末後 45 天公布），不含債券、匯率、期貨、空單與槓桿；總市值變化大多是股價漲跌，不等於資金流入流出。完整說明在事件清單下面的 13F 段落。"));
}

window.CS_EXTRA_SECTIONS = window.CS_EXTRA_SECTIONS || [];
window.CS_EXTRA_SECTIONS.push(
  { id: "inst13f", title: "大型對沖基金公開持股（13F）", scope: "page", render: (host) => i13Load(host, i13Draw) },
  { id: "inst13f-event", title: "事件前後那兩年：大型對沖基金的前 10 大（13F）", scope: "event",
    render: (host, ctx) => i13Load(host, (D, body) => i13Event(D, body, (ctx && ctx.event) || {})) });
