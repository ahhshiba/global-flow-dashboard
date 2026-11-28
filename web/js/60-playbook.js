/* 沙盤推演的「訊號劇本」檢視（事件前兆 × 事件後全資產期望值）；2026-10-02 前是獨立分頁 */

function pbNum(v, unit, d) {
  return fin(v) ? fmtSigned(v, d ?? (unit === "bp" ? 0 : 1), unit === "bp" ? "bp" : "%") : "—";
}
let PB_CONFLICT = {};
const pbConflictOf = (r) => r.conflict || PB_CONFLICT[`${r.trigger || ""}|${r.sid}|${r.horizon}`];
function pbConflictBadge(r) {
  const c = pbConflictOf(r);
  return c ? h("span", { class: "qnote", style: "background:var(--warn-soft);color:var(--warn-ink)", title: c }, "⚠ 與假說相反") : null;
}
function pbWatchText(sid) {
  const w = (A.observe || {})[sid];
  return w && w.kind === "managed" ? "人為管理的價格，不建議操作" : "觀察指標，不能直接買";
}
function pbRows(rows, showFlag) {
  const head = ["資產", "期間", "事件後中位數", "平常", "超額", "上漲比例", "最糟一次", "前半／後半", "p", "n"];
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, head.map((t, i) => h("th", { class: i ? "n" : null }, t)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: r.robust ? "sel" : null },
      h("td", {}, r.name, r.robust && showFlag ? h("span", { class: "qnote" }, "通過檢驗") : null, pbConflictBadge(r),
        !r.investable ? h("span", { class: "sub", title: ((A.observe || {})[r.sid] || {}).text }, pbWatchText(r.sid)) : null),
      h("td", { class: "n" }, `${r.horizon} 個月`),
      h("td", { class: "n" }, h("span", { class: dirClass(r.median) }, pbNum(r.median, r.unit))),
      h("td", { class: "n muted" }, pbNum(r.base, r.unit)),
      h("td", { class: "n" }, h("b", { class: dirClass(r.lift) }, pbNum(r.lift, r.unit))),
      h("td", { class: "n" }, fin(r.hit) ? `${r.hit.toFixed(0)}%` : "—"),
      h("td", { class: "n down" }, pbNum(r.worst, r.unit)),
      h("td", { class: "n muted" }, `${pbNum(r.early, r.unit, 0)}／${pbNum(r.late, r.unit, 0)}`),
      h("td", { class: "n" }, fin(r.p) ? r.p.toFixed(3) : "—"),
      h("td", { class: "n muted" }, r.n))))));
}

function pbTriggerCard(t, P) {
  const c = card({ title: t.label, span: 12,
    sub: `${t.why}　｜　來自：${t.source}　｜　歷史 ${t.episodes} 次事件${t.active ? "　｜　目前成立中" : ""}`,
    note: `最近幾次：${t.dates.join("、")}。目前值 ${fin(t.current) ? fmtNum(t.current, 2) : "—"}（${t.current_at || "—"}）。` });

  if (t.precursors.length) {
    c.body.append(h("h4", { class: "sub-h" }, "前兆：這個事件發生前，通常先看到什麼"));
    c.body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, ["前兆訊號", "出現後 6 個月內本事件發生率", "平常發生率", "多出", "涵蓋本事件比例", "領先月數", "n"]
        .map((x, i) => h("th", { class: i ? "n" : null }, x)))),
      h("tbody", {}, t.precursors.map((p) => h("tr", {},
        h("td", {}, p.label, h("span", { class: "sub" }, p.source)),
        h("td", { class: "n" }, `${p.precision}%`),
        h("td", { class: "n muted" }, `${p.base}%`),
        h("td", { class: "n" }, h("b", {}, `+${p.lift}pp`)),
        h("td", { class: "n" }, `${p.recall}%`),
        h("td", { class: "n" }, fin(p.lead) ? `${p.lead} 個月` : "—"),
        h("td", { class: "n muted" }, p.n)))))));
    c.body.append(h("p", { class: "note", style: "margin-top:4px" },
      "「發生率」是前兆出現後事件跟著來的比例（精確率），「涵蓋」是本事件有多少次事前看得到這個前兆（召回率）。兩個都要看：只有精確率高但涵蓋低，代表大多數事件沒有預警。"));
  }
  if (t.pre.length) {
    c.body.append(h("h4", { class: "sub-h" }, "事件當下，各資產自己前 3 個月已經走了多少"),
      h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
        h("thead", {}, h("tr", {}, ["資產", "事件前 3 個月中位數", "平常", "差"].map((x, i) => h("th", { class: i ? "n" : null }, x)))),
        h("tbody", {}, t.pre.map((x) => h("tr", {}, h("td", {}, x.name),
          h("td", { class: "n" }, h("span", { class: dirClass(x.event) }, pbNum(x.event, x.unit))),
          h("td", { class: "n muted" }, pbNum(x.base, x.unit)),
          h("td", { class: "n" }, h("b", { class: dirClass(x.diff) }, pbNum(x.diff, x.unit)))))))));
  }

  let horizon = store.get("pbHorizon", P.horizons[1]);
  let onlyInv = store.get("pbInvestable", true);
  const chips = h("div", { class: "chips", style: "margin-top:12px" });
  const tbl = h("div");
  const drawRows = () => {
    chips.replaceChildren(h("span", { class: "lab" }, "期間"),
      ...P.horizons.map((hh) => h("button", { class: "chip", type: "button", "aria-pressed": String(hh === horizon),
        onclick: () => { horizon = hh; store.set("pbHorizon", hh); drawRows(); } }, `${hh} 個月`)),
      h("span", { class: "lab", style: "margin-left:8px" }, "範圍"),
      h("button", { class: "chip", type: "button", "aria-pressed": String(onlyInv),
        onclick: () => { onlyInv = !onlyInv; store.set("pbInvestable", onlyInv); drawRows(); } }, onlyInv ? "只看可投資標的" : "含觀察指標"));
    const blk = t.assets[String(horizon)];
    const pick = (arr) => arr.filter((r) => !onlyInv || r.investable).map((r) => Object.assign({ trigger: t.id }, r));
    const top = pick(blk.top), bottom = pick(blk.bottom);
    tbl.replaceChildren(
      h("h4", { class: "sub-h" }, `事件後 ${horizon} 個月：超額最高的標的（超額＝事件後中位數 − 該資產自己的平常水準）`),
      top.length ? pbRows(top, true) : h("p", { class: "empty" }, "沒有資料"),
      h("h4", { class: "sub-h" }, "同期最差的標的"),
      bottom.length ? pbRows(bottom, true) : h("p", { class: "empty" }, "沒有資料"));
  };
  drawRows();
  c.body.append(chips, tbl);
  return c.el;
}

/* 開頭結論：現在哪些訊號亮燈、有沒有通過檢驗的資產組合，以及這些數字的可信度 */
function playbookLead(P) {
  const act = P.triggers.filter((t) => t.active);
  const withRobust = act.map((t) => ({ t, n: P.robust.filter((r) => r.trigger === t.id).length })).filter((x) => x.n).sort((a, b) => b.n - a.n || a.t.label.localeCompare(b.t.label, "zh-Hant"));   // 同數時依名稱，順序固定
  let text = act.length
    ? `現在有 ${act.length} 個訊號亮燈` + (withRobust.length
      ? `，其中 ${withRobust.length} 個有通過檢驗的資產組合：${withRobust.slice(0, 3).map((x) => `「${x.t.label}」${x.n} 組`).join("、")}${withRobust.length > 3 ? " 等" : ""}。`
      : "，但都沒有通過檢驗的資產組合。")
    : "現在沒有訊號亮燈。";
  const strict = (P.stats.buckets || []).find((b) => Number(b.p) === Number(P.max_p_strict_label));
  if (strict && fin(strict.fdr)) text += `即使在檢驗門檻內，估計仍約 ${Math.round(strict.fdr)}% 是運氣，只能當研究線索、不是買賣建議。`;
  return text;
}

/* 圖（2026-11-28，S3）：「實際通過幾組」對「只靠運氣就會通過幾組」。橫條從 0 長出來（組數是計數，從 0 畫才不會誤導長短）。
   三個 p 值門檻各三條：實際通過、純靠運氣預期、再加前後半期一致＋幅度門檻；最下面一組是虛無校準（把事件時點隨機位移後在沒有訊號的資料上重跑，空心圈＝各次結果）。
   全部取自 playbook.stats（buckets、robust、null_runs、null_mean），沒有新算的數字。 */
function pbFdrViz(s, tbl) {
  const main = "var(--s1)", luck = "color-mix(in srgb, var(--ink-2) 55%, var(--surface))", inkc = "var(--ink)";
  const rows = [];
  const bar = (label, v, color, tip, extra) => rows.push(Object.assign({ label, val: String(v), bands: [{ lo: 0, hi: v, color, h: 12, base: true, outline: !!(extra && extra.outline) }],
    aria: `${label} ${v} 組`, tip: () => scvTip(label, [[color, "組數", `<b>${esc(String(v))}</b>`], ...(tip || [])]) }, extra || {}));
  for (const b of s.buckets) {
    const tag = `p ≤ ${b.p}${b.p === s.strict_p ? "（採用）" : ""}`;
    rows.push({ head: tag });
    bar("實際通過", b.observed, main, [[null, "估計偽發現率", esc(`${b.fdr}%`)]]);
    bar("純靠運氣預期", b.expected, luck, [[null, "意思", "沒有任何訊號時，光靠運氣也會通過這麼多組"]]);
    bar("再加前後半期一致＋幅度門檻", b.with_filters, main, null, { outline: true });
  }
  const runs = Array.isArray(s.null_runs) ? s.null_runs.filter(fin) : [];
  if (runs.length && fin(s.null_mean)) {
    rows.push({ head: "虛無校準：全部門檻套用後" });
    bar("實際資料留下", s.robust, main, [[null, "其中可投資", esc(`${s.robust_investable} 組`)]]);
    bar("沒有訊號的資料重跑（平均）", s.null_mean, luck, [[inkc, "各次結果", esc(runs.join("、"))]],
      { dots: runs.map((v) => ({ v, shape: "ring", color: inkc, r: 5, z: 2 })), aria: `沒有訊號的資料重跑 ${runs.length} 次，各次 ${runs.join("、")} 組，平均 ${s.null_mean} 組` });
  }
  const top = s.buckets.find((b) => b.p === s.strict_p) || s.buckets[s.buckets.length - 1];
  const all = [...s.buckets.flatMap((b) => [b.observed, b.expected, b.with_filters]), s.robust, ...runs].filter(fin);
  const see = `最嚴格的一格 p ≤ ${top.p}：實際通過 ${top.observed} 組、純靠運氣預期 ${top.expected} 組（估計偽發現率 ${top.fdr}%）。`
    + (runs.length ? `全部門檻套用後留下 ${s.robust} 組；把事件時點隨機位移、在沒有訊號的資料上重跑 ${runs.length} 次，分別留下 ${runs.join("、")} 組（平均 ${s.null_mean}）${Math.max(...runs) >= s.robust ? `，其中有一次（${Math.max(...runs)} 組）不比實際資料留下的少` : "，每次都比實際資料留下的少"}。` : "")
    + "所以這張清單是候選，不是結論。";
  return scvFrame({ id: "pb-fdr",
    read: "每一組橫條比的是「實際通過」和「光靠運氣就會通過」的組數（都從 0 長出來，越長組數越多）。兩條差得越多，才越不像是運氣。最下面一組把事件時點整體隨機位移後，在確定沒有訊號的資料上用同一套門檻重跑，空心圈是各次的結果。",
    charts: [scvChart({ rows, domain: [0, Math.max(...all)], nopad: true, fmt: (v) => fmtNum(v, 0), labelW: 210, rightW: 52, rowH: 24, stackBelow: 560, axisTitle: "通過的組數（共檢定 " + fmtNum(s.tested, 0) + " 組）", aria: "實際通過的組數與純靠運氣預期的組數" })],
    legend: [{ name: "實際通過", color: main, shape: "bar" }, { name: "再加前後半期一致＋幅度門檻", color: main, shape: "barline" }, { name: "純靠運氣預期／沒有訊號時的重跑平均", color: luck, shape: "bar" }, { name: "沒有訊號時每一次重跑", color: inkc, shape: "ring" }],
    see, num: [tbl] });
}

TABS.playbook = lazyTab("playbook", (root) => {
  const P = A.playbook;
  root.replaceChildren(tabHead("訊號劇本：事件的前兆與之後該看哪些資產",
    "每個事件先找前兆（哪些訊號常在它之前出現，含誤報率），再把 37 個資產在事件後 3／6／12 個月的表現全部排名。排名看的是「超額」＝事件後表現減掉該資產自己的平常水準，否則長期上漲的資產會一路排在前面。這些是歷史統計，不是建議，也沒有計入交易成本。", false, null, P && P.triggers.length ? playbookLead(P) : null));
  if (!P || !P.triggers.length) { root.append(h("p", { class: "empty" }, "尚未產生訊號劇本，請執行 python3 gfd.py analyze")); return; }
  const g = h("div", { class: "grid" });
  root.append(g);

  // 可信度：多重檢定的誠實交代
  const s = P.stats;
  const mc = card({ title: "先看這個：這些數字有多可信", span: 12,
    sub: "一次檢定這麼多組合，光靠運氣就會撈到一批「有效」的結果。下面是實際通過數與運氣預期值的對照。",
    note: `位移檢定的 p 值下限約 ${s.p_floor}（只有 ${A.months.length} 種位移），所以不用 Benjamini-Hochberg（會因精度不足把全部判成無效），改用運氣預期值估偽發現率。資產彼此相關，實際偽發現率可能更高。` });
  mc.body.append(pbFdrViz(s, h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, ["p 值門檻", "實際通過", "純靠運氣預期", "估計偽發現率", "再加前後半期一致＋幅度門檻"]
      .map((x, i) => h("th", { class: i ? "n" : null }, x)))),
    h("tbody", {}, s.buckets.map((b) => h("tr", { class: b.p === s.strict_p ? "sel" : null },
      h("td", {}, `p ≤ ${b.p}${b.p === s.strict_p ? "（採用）" : ""}`),
      h("td", { class: "n" }, b.observed), h("td", { class: "n muted" }, b.expected),
      h("td", { class: "n" }, `${b.fdr}%`),
      h("td", { class: "n" }, b.with_filters))))))));
  mc.body.append(h("h4", { class: "sub-h" }, "虛無校準：把事件時點整體隨機位移後，用同一套門檻重跑"),
    h("p", { class: "note", style: "margin:0" },
      `在「確定沒有訊號」的資料上重跑 ${s.null_runs.length} 次，通過全部門檻的組數分別是 ${s.null_runs.join("、")}（平均 ${s.null_mean}）。`
      + `實際資料留下 ${s.robust} 組（可投資 ${s.robust_investable} 組），所以估計約 ${s.fdr_estimate}% 是運氣。`
      + "這個比例是直接量出來的，不是假設出來的。這張清單是「候選」，不是「結論」。"));
  if (s.conflicts) {
    mc.body.append(h("p", { class: "note" },
      `另有 ${s.conflicts} 組的方向與當初的假說相反（清單中以 ⚠ 標示）。這種結果要嘛是統計假象，要嘛代表該訊號反映的其實是別的機制，不要直接照用。`));
  }
  g.append(mc.el);

  // 目前成立中的訊號（2026-10-02 由一段段敘述改成表）：有資產通過三道檢驗的排前面，沒有的併成一列
  const act = P.triggers.filter((t) => t.active).map((t) => ({ t, best: P.horizons.flatMap((x) => (t.assets[String(x)] || {}).robust || [])
    .slice().sort((a, b) => Math.abs(b.lift) - Math.abs(a.lift)) }));      // 依幅度排：大幅為負的也要看得到
  if (act.length) {
    const fc = card({ title: "目前成立中的訊號", span: 12,
      sub: "每個成立中的訊號，事件後有哪些資產通過三道檢驗（事件數、前後半期一致、位移檢定）；數字是事件後中位數比平常多多少。" });
    const withB = act.filter((x) => x.best.length).sort((a, b) => b.best.length - a.best.length);
    const none = act.filter((x) => !x.best.length);
    fc.body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, h("th", {}, "訊號"), h("th", { class: "n" }, "歷史次數"), h("th", {}, "通過三道檢驗的資產（期間・超額，依幅度取前 3）"))),
      h("tbody", {}, ...withB.map(({ t, best }) => h("tr", {},
        h("td", {}, t.label, h("span", { class: "sub" }, t.source)),
        h("td", { class: "n" }, String(t.episodes)),
        h("td", {}, h("span", { class: "pb-best" }, ...best.slice(0, 3).map((r) => h("span", { class: "pb-chip" }, `${r.name} ${r.horizon} 個月 `, chg(r.lift, 1, r.unit === "bp" ? "bp" : "%"))),
          best.length > 3 ? h("span", { class: "muted" }, `等 ${best.length} 組`) : null)))),
        none.length ? h("tr", { class: "pb-none" }, h("td", { colspan: 3 },
          h("b", {}, `沒有任何資產通過的 ${none.length} 個：`), none.map((x) => `${x.t.label}（${x.t.episodes} 次）`).join("、"))) : null))));
    g.append(fc.el);
  }

  // 全域通過檢驗清單
  const up = P.robust.filter((r) => r.lift > 0).slice(0, 15);
  const down = P.robust.filter((r) => r.lift < 0).slice(0, 10);
  PB_CONFLICT = {};
  for (const r of P.robust.concat(P.robust_observe || [])) {
    if (r.conflict) PB_CONFLICT[`${r.trigger}|${r.sid}|${r.horizon}`] = r.conflict;
  }
  const rc = card({ title: "通過檢驗的組合（可投資標的）", span: 12,
    sub: "事件數 ≥ 8、2012 年前後兩段同方向、超額幅度夠大、位移檢定 p ≤ " + P.max_p_strict_label,
    note: "「前半／後半」是 2012 年前後各自的事件後中位數；兩邊同號才列入。最糟一次是該事件後最差的一次結果，決定停損要放多寬。" });
  const mkList = (rows) => h("div", { class: "tbl-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, ["訊號", "資產", "期間", "超額", "事件後", "上漲比例", "最糟", "前半／後半", "p", "n"]
      .map((x, i) => h("th", { class: i ? "n" : null }, x)))),
    h("tbody", {}, rows.map((r) => h("tr", {},
      h("td", {}, r.trigger_label),
      h("td", {}, r.name, pbConflictBadge(r)),
      h("td", { class: "n" }, `${r.horizon} 個月`),
      h("td", { class: "n" }, h("b", { class: dirClass(r.lift) }, pbNum(r.lift, r.unit))),
      h("td", { class: "n" }, pbNum(r.median, r.unit)),
      h("td", { class: "n" }, fin(r.hit) ? `${r.hit.toFixed(0)}%` : "—"),
      h("td", { class: "n down" }, pbNum(r.worst, r.unit)),
      h("td", { class: "n muted" }, `${pbNum(r.early, r.unit, 0)}／${pbNum(r.late, r.unit, 0)}`),
      h("td", { class: "n" }, fin(r.p) ? r.p.toFixed(3) : "—"),
      h("td", { class: "n muted" }, r.n))))));
  rc.body.append(h("h4", { class: "sub-h" }, "事件後表現優於自己平常（超額為正）"), mkList(up),
    h("h4", { class: "sub-h" }, "事件後表現劣於自己平常（超額為負，通常是該避開或反手的方向）"), mkList(down));
  if (P.robust_observe && P.robust_observe.length) {
    // 只列這份清單裡真的出現的觀察指標種類
    const present = P.robust_observe.map((r) => (A.observe || {})[r.sid]).filter(Boolean);
    const kinds = [...new Set(present.map((w) => w.short))].join("、");
    const managed = present.some((w) => w.kind === "managed");
    rc.body.append(h("details", { style: "margin-top:10px" }, h("summary", {}, `另有 ${P.robust_observe.length} 組落在觀察指標（${kinds}）——VIX、殖利率、利差的反應多半是機械性的${managed ? "，人民幣的方向受政策引導" : ""}；都不能直接當部位`),
      mkList(P.robust_observe.slice(0, 10))));
  }
  g.append(rc.el);

  // 逐訊號檢視
  const actives = P.triggers.filter((t) => t.active);
  let sel = store.get("pbSel", (actives[0] || P.triggers[0]).id);
  const chips = h("div", { class: "chips" });
  const body = h("div", { class: "grid", style: "margin-top:16px" });
  const draw = () => {
    if (!P.triggers.some((t) => t.id === sel)) sel = P.triggers[0].id;
    chips.replaceChildren(h("span", { class: "lab" }, "選訊號"),
      ...P.triggers.slice().sort((a, b) => (b.active - a.active) || (b.robust_count - a.robust_count)).map((t) =>
        h("button", { class: "chip", type: "button", "aria-pressed": String(t.id === sel),
          onclick: () => { sel = t.id; store.set("pbSel", sel); draw(); } },
        `${t.active ? "● " : ""}${t.label.length > 18 ? t.label.slice(0, 18) + "…" : t.label}`)));
    body.replaceChildren(pbTriggerCard(P.triggers.find((t) => t.id === sel), P));
    addToc(root);              // 換了訊號，卡片標題跟著變：本頁目錄重建
  };
  const holder = card({ title: "逐訊號檢視", span: 12, sub: "「●」代表目前成立中。清單依成立中、通過檢驗的組合數排序。" });
  holder.tools.append(chips);
  g.append(holder.el);
  root.append(body);
  draw();
});
