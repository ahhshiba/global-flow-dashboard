"use strict";
/* 機構檔案：總資產配置（公開看得到的部分）、13F 持股明細、N-PORT 基金明細、波克夏資產負債表、跨機構總表（2026-11-26，規格 J；gfd/inst_alloc.py、gfd/brk_bs.py）
   擁有者會議：不做裝飾、圖表簡單（橫軸時間、縱軸比例），每張圖旁一句規則產生的「看到什麼」。
   每個數字可以滑過或點一下看來源（哪一份申報、哪一天、分母、怎麼算）；對不上的標「對帳差」或「無法對帳」。
   持股明細是每家一個檔（GFD.profiles.holdings_src：公開版 docs/data/holdings_<機構>.json，本機版同頁 JSON 區塊），打開那一家才載入。 */

const MIX_ZH = { equity: "股票", bond: "債券", fx: "外匯", commodity: "商品" };
const mixPct = (v, d = 1) => (fin(v) ? `${(100 * v).toFixed(d)}%` : "—");

/* 來源：滑過看 title，點一下展開文字（給手機） */
function provText(p) {
  if (!p) return "";
  return [`來源：${p.src}`, p.acc ? `受理號 ${p.acc}` : "", p.cik ? `CIK ${p.cik}` : "", p.series ? `series ${p.series}` : "", p.period ? `期間 ${p.period}` : "",
    p.filed ? `申報 ${p.filed}` : "", p.denom ? `分母：${p.denom}` : "", p.how ? `怎麼算：${p.how}` : "", p.source_quality ? `出處等級 ${p.source_quality}` : "",
    p.quote ? `原文：${p.quote}` : "", p.url || ""].filter(Boolean).join("；");
}
function provSpan(text, p) {
  if (!p) return h("span", {}, text);
  const t = provText(p);
  const box = h("span", { class: "mix-prov-t", hidden: true }, t, p.url ? [" ", h("a", { href: p.url, target: "_blank", rel: "noopener" }, "原件")] : null);
  const b = h("span", { class: "mix-prov", tabindex: "0", role: "button", title: t, "aria-label": `${text}（點一下看來源）`,
    onclick: () => { box.hidden = !box.hidden; }, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); box.hidden = !box.hidden; } } }, text);
  return h("span", { class: "mix-prov-w" }, b, box);
}

/* 持股明細檔：每家一個，用到才載入 */
const PROF_HOLD = {}, PROF_HOLD_P = {};
function profHold(P, key) {
  if (PROF_HOLD[key]) return Promise.resolve(PROF_HOLD[key]);
  const src = (P.holdings_src || {})[key];
  if (!src) return Promise.reject(new Error("這個版本沒有持股明細檔（先跑 python3 -m gfd.inst13f --profiles，再 build）"));
  if (!PROF_HOLD_P[key]) {
    const get = src[0] === "#"
      ? new Promise((ok) => setTimeout(ok, 0)).then(() => JSON.parse(document.getElementById(src.slice(1)).textContent))
      : fetch(src).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); });
    PROF_HOLD_P[key] = get.then((v) => (PROF_HOLD[key] = v), (err) => { delete PROF_HOLD_P[key]; throw err; });
  }
  return PROF_HOLD_P[key];
}

function mixPremise(P, short) {
  const A = P.alloc_site || {};
  return h("div", { class: "cs-warn prof-persist mix-premise" }, h("b", {}, "事實前提："),
    short ? "這 10 家對沖基金沒有公開的整體資產配置（Form PF 不公開）；下面每一欄是一塊拼圖，各有各的分母與日期，不能相加當成整體。只有波克夏有完整的資產負債表。"
      : h("ul", {}, (A.premise || []).map((t) => h("li", {}, t))));
}

function mixJump(sel) {
  if (typeof profFoldGo === "function") { profFoldGo(sel); return; }     // 2026-12-03 規格 T：卡片在收合區裡，先打開收合區
  const el = document.querySelector(`#tab-profiles ${sel}`);
  if (el) jumpTo(el);
}

/* 圖（S2 組）：「看得到多少」——每個數字一條排序橫條（長度＝金額，從 0 起）。各列日期與口徑不同，名稱下面小字寫明；具名空單是檔數，不畫長條 */
function mixSeeViz(V) {
  const prov = (p) => (p ? [p.src ? `來源：${p.src}` : "", p.period ? `期間 ${p.period}` : "", p.denom ? `分母：${p.denom}` : ""].filter(Boolean).join("；") : "");
  const rows = V.items.map((i) => {
    const sub = [i.date || "", i.basis || "", i.n_pos != null ? `${i.n_pos} 筆部位` : "", i.n != null ? `${fmtNum(i.n, 0)} 檔` : ""].filter(Boolean).join("・");
    if (!fin(i.usd)) return { label: i.label, sub: [i.date, i.basis || (i.id === "shorts" ? "比例 ≥ 0.5% 的部位，不是金額" : "")].filter(Boolean).join("・"), na: `${fmtNum(i.count, 0)} 檔（不是金額，不畫長條）`,
      tip: () => vizTipHtml(i.label, [{ c: VIZ.one, n: "檔數", v: `${fmtNum(i.count, 0)} 檔` }], prov(i.prov)) };
    return { label: i.label, sub, v: i.usd, text: profUsd(i.usd), tip: () => vizTipHtml(i.label, [{ c: VIZ.one, n: "金額", v: profUsd(i.usd) }, { c: VIZ.one, n: "日期", v: i.date || "—" }].concat(i.basis ? [{ c: VIZ.one, n: "口徑", v: i.basis }] : []), [i.funds ? `基金：${i.funds.join("、")}` : "", prov(i.prov)].filter(Boolean).join("　")) };
  });
  return vizBars(rows, { id: "mix-see", vw: 84, label: "看得到多少：各來源的數字大小（日期與口徑各不同）" });
}

/* 2026-12-07「最新 0% 的細小類別拿掉」（profZero，24-profiles.js）：某個來源的某一類最新一期顯示出來是 0（例：N-PORT 外匯「多 0%／空 0%」）→ 那個來源不列這一類。
   「看不到」（沒有資料）不是 0，照列。顯示格式沿用各自原本的（有多空的來源 0 位小數、其餘 1 位小數） */
const mixCellZero = (col, e) => !!e && (col.ls ? profZero(mixPct(e.long, 0), mixPct(e.short, 0)) : profZero(mixPct(e.long)));
/* 每個來源被拿掉的類別、13F 欄被拿掉的產業（給「看數字」裡的一句交代用） */
function mixZeroList(V) {
  const out = V.cols.map((col) => [col.label.split("（")[0], V.rows.filter((r) => mixCellZero(col, (col.cells || {})[r.id])).map((r) => r.label)]);
  const c13 = V.cols.find((col) => col.id === "13f");
  if (c13) out.push(["13F 的產業", (c13.sectors || []).filter(([, w]) => profZero(mixPct(w))).map(([sec]) => sec)]);
  return out.filter(([, names]) => names.length).map(([src, names]) => `${src}：${names.join("、")}`);
}

/* 圖（S2 組）：「資產類別比例」——每個來源一張小圖，各用自己的分母；沒有資料的類別寫「看不到」，不畫成 0；有多空的來源用以 0 為中線的雙向橫條（右＝多、左＝空，名目可超過 100%） */
function mixClassViz(V) {
  const panels = V.cols.map((col) => {
    const cells = col.cells || {};
    const shown = V.rows.filter((r) => !mixCellZero(col, cells[r.id]));     // 最新一期顯示為 0 的類別不列（刻度上限照舊用全部類別算，其他長條的長度不變）
    let rows;
    if (col.ls) {
      const mx = Math.max(0.01, ...V.rows.flatMap((r) => (cells[r.id] ? [cells[r.id].long, cells[r.id].short] : [])).filter(fin));
      rows = shown.map((r) => {
        const e = cells[r.id];
        const cell = e ? vizDivCell([[{ v: -(e.short || 0), text: `空 ${mixPct(e.short, 0)}`, color: VIZ.dn, side: "neg" }, { v: e.long || 0, text: `多 ${mixPct(e.long, 0)}`, color: VIZ.up }]], mx, { vw: 66 }) : h("div", { class: "viz-plot" }, vizNa("看不到"));
        return vizRow({ label: r.label, cells: [cell], aria: e ? `${r.label}：多 ${mixPct(e.long, 0)}、空 ${mixPct(e.short, 0)}` : `${r.label}：看不到`,
          tip: e ? () => vizTipHtml(r.label, [{ c: VIZ.up, n: "多（名目）", v: mixPct(e.long, 0) }, { c: VIZ.dn, n: "空（名目）", v: mixPct(e.short, 0) }], "分母：" + col.label) : () => vizTipHtml(r.label, [], "看不到：這個來源沒有這一類的資料（不是 0）") });
      });
    } else {
      rows = shown.map((r) => {
        const e = cells[r.id];
        return vizRow({ label: r.label, sub: e && e.sub ? e.sub : null, aria: e ? `${r.label}：${mixPct(e.long)}` : `${r.label}：看不到`,
          cells: [e ? vizBarCell(e.long, 1, mixPct(e.long)) : h("div", { class: "viz-plot" }, vizNa("看不到"))],
          tip: e ? () => vizTipHtml(r.label, [{ c: VIZ.one, n: "占分母", v: mixPct(e.long) }], "分母：" + col.label) : () => vizTipHtml(r.label, [], "看不到：這個來源沒有這一類的資料（不是 0）") });
      });
    }
    return h("div", { class: "viz-panel" }, h("h5", { class: "viz-ph" }, col.label), vizRove(h("div", { class: "viz viz-chart viz-stack viz-cls", role: "group", "aria-label": col.label }, ...rows)));
  });
  return h("div", { class: "viz viz-trio", "data-viz": "mix-class", "data-series": V.cols.some((col) => col.ls) ? 2 : 1 }, ...panels);
}

/* (A) 總資產配置卡 */
function profMix(P, x, browser) {
  const V = x.mix;
  const c = card({ title: "總資產配置（公開看得到的部分）", span: 12,
    sub: "看得到多少、各來源的資產類別比例（各欄分母不同）、隨時間的變化。滑過或點數字看來源。" });
  c.el.classList.add("mix-card");
  c.body.append(mixPremise(P, true));
  if (!V) { c.body.append(h("p", { class: "empty" }, "這個版本沒有資產配置資料。")); return c.el; }
  // 1. 看得到多少
  const mx = Math.max(1, ...V.items.filter((i) => fin(i.usd)).map((i) => i.usd));
  c.body.append(...vizKids(h("h4", { class: "sub-h" }, "看得到多少（各自的日期與口徑；長條只是比大小，不能相加）"),
    profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(V.see))),
    V.ratio && V.ratio.flags && V.ratio.flags.length ? h("p", { class: "cs-warn prof-persist" }, h("b", {}, "倍數的限制："), V.ratio.flags.join("；"), "。") : null,
    vizHow("每條長條從 0 起，長度＝那個數字的大小；各列的日期與口徑不同（名稱下面小字有寫），所以只能比大小、不能相加。具名空單是檔數、不是金額，不畫長條。滑過看來源。"),
    mixSeeViz(V),
    vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-see" },
      h("thead", {}, h("tr", {}, h("th", {}, "項目"), h("th", { class: "n" }, "數字"), h("th", {}, "日期"), h("th", { class: "mix-barh" }, "大小"), h("th", {}, "口徑"))),
      h("tbody", {}, V.items.map((i) => h("tr", { "data-id": i.id },
        h("td", {}, i.label, i.funds ? h("span", { class: "sub" }, i.funds.join("、")) : null),
        h("td", { class: "n" }, provSpan(fin(i.usd) ? profUsd(i.usd) : `${fmtNum(i.count, 0)} 檔`, i.prov), i.n_pos != null ? h("span", { class: "sub" }, `${i.n_pos} 筆部位`) : null,
          i.n != null ? h("span", { class: "sub" }, `${fmtNum(i.n, 0)} 檔`) : null),
        h("td", {}, i.date || "—"),
        h("td", { class: "mix-barc" }, fin(i.usd) ? h("span", { class: "prof-bar" }, h("i", { style: `width:${(100 * i.usd / mx).toFixed(1)}%` })) : null),
        h("td", {}, i.basis || (i.id === "shorts" ? "比例 ≥ 0.5% 的部位，不是金額" : "")))))))),
    V.ratio && fin(V.ratio.value) ? h("p", { class: "note prof-tight" }, "倍數規則（門檻寫死）：", (P.alloc_site.ratio_rules || []).map((r) => `${r.lo != null ? "≥ " + r.lo : ""}${r.lo != null && r.hi != null ? "、" : ""}${r.hi != null ? "< " + r.hi : ""}：${r.text}`).join(" ")) : null,
    h("div", { class: "prof-acts" },
      V.items.some((i) => i.id === "shorts" && i.count) ? h("button", { class: "tool", type: "button", onclick: () => mixJump('.prof-extra[data-extra="shorts"]') }, "看空單明細") : null,
      V.items.some((i) => i.id === "nport") ? h("button", { class: "tool", type: "button", onclick: () => mixJump(".mix-np") }, "看 N-PORT 基金明細") : null,
      h("button", { class: "tool", type: "button", onclick: () => mixJump(".mix-hold") }, "看 13F 持股明細"))));   // 2026-12-04 規格 T2：append 不略過 null（沒有「倍數的限制」時會印出字面 null），包一層 vizKids
  // 2. 資產類別比例
  if (V.cols.length) {
    const zero = mixZeroList(V);
    const head = h("tr", {}, h("th", {}, "資產類別"), V.cols.map((col) => h("th", {}, provSpan(col.label, col.prov))));
    const body = [];
    for (const r of V.rows) {
      // 每個來源不是「看不到」就是最新一期顯示為 0 的類別整列不列（至少一個來源是 0 才算；全部「看不到」的照列）
      const es = V.cols.map((col) => (col.cells || {})[r.id]);
      if (es.some((e, i) => mixCellZero(V.cols[i], e)) && es.every((e, i) => !e || mixCellZero(V.cols[i], e))) continue;
      body.push(h("tr", {}, h("td", {}, r.label), V.cols.map((col) => {
        const e = (col.cells || {})[r.id];
        if (!e) return h("td", { class: "muted" }, "看不到");
        if (col.ls) return h("td", { class: "n" }, `多 ${mixPct(e.long, 0)}`, h("span", { class: "sub" }, `空 ${mixPct(e.short, 0)}`));
        return h("td", { class: "n" }, mixPct(e.long), e.sub ? h("span", { class: "sub" }, e.sub) : null);
      })));
      const c13 = V.cols.find((col) => col.id === "13f");
      if (r.id === "equity" && c13) {
        for (const [sec, w] of c13.sectors) {
          if (profZero(mixPct(w))) continue;                 // 比重顯示為 0.0% 的產業不列
          body.push(h("tr", { class: "mix-subrow" }, h("td", {}, h("button", { class: "linkish mix-sec", type: "button", "data-sec": sec,
            onclick: () => { if (browser && browser.setSector) { browser.setSector(sec); jumpTo(browser.el); } } }, `└ ${sec}`)),
          V.cols.map((col) => h("td", { class: "n" }, col.id === "13f" ? mixPct(w) : ""))));
        }
      }
    }
    c.body.append(h("h4", { class: "sub-h" }, "資產類別比例（每一欄各自的分母；不同欄不加總）"),
      vizHow("每個來源一張小圖，標題寫的是它自己的分母與日期，所以不同圖的比例不能相加。長條從 0 起；「看不到」是這個來源沒有這一類的資料，不是 0。"
        + (V.cols.some((col) => col.ls) ? "有多空的來源（N-PORT）：中線＝0，右邊紅＝多、左邊藍＝空，名目可以超過 100%；沒有多空的來源只有一個藍色長條（占分母的比例）。" : "")),
      ...(V.cols.some((col) => col.ls) ? [vizLegend([{ label: "多（名目）", color: VIZ.up }, { label: "空（名目）", color: VIZ.dn }])] : []),
      mixClassViz(V),
      h("ul", { class: "hg-list mix-notes" }, V.cols.map((col) => h("li", {}, h("b", {}, col.label.split("（")[0] + "："), col.note))),
      vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-cls" }, h("thead", {}, head), h("tbody", {}, body))),
        V.cols.some((col) => col.id === "13f") ? h("p", { class: "note prof-tight" }, "點 13F 欄的產業列，下面的持股明細會只列那個產業。") : null,
        zero.length ? h("p", { class: "note prof-tight mix-zero" }, `最新一期顯示為 0 的不列出（合計與其他比例不變）——${zero.join("；")}。`) : null));
  }
  // 3. 隨時間變化
  c.body.append(h("h4", { class: "sub-h" }, "隨時間變化"),
    h("p", { class: "note prof-tight" }, "13F 產業比重逐年：見下面「產業比重逐年（13F 股票部位）」卡（同一份資料）。",
      h("button", { class: "linkish", type: "button", onclick: () => { if (typeof profFoldOpen === "function") profFoldOpen(); const t = Array.prototype.find.call(document.querySelectorAll("#tab-profiles .prof-page .card h3"), (e) => /^產業比重逐年/.test(e.textContent)); if (t) jumpTo(t.closest(".card")); } }, "跳過去")));
  if (V.nport_series && V.nport_series.length) {
    const cols = { fx: "var(--s7)", bond: "var(--s10)", equity: "var(--s1)", commodity: "var(--s8)" };
    const ser = [];
    for (const k of ["bond", "equity", "fx", "commodity"]) for (const [i, side] of [[0, "多"], [1, "空"]]) {
      ser.push({ key: `${k}${i}`, label: `${MIX_ZH[k]}${side}`, color: cols[k], dash: i ? "5 3" : null, pts: V.nport_series.map((q) => ({ x: q.x, v: q.m[k][i], q: q.q })) });
    }
    c.body.append(profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "N-PORT 公開基金，看到什麼："), ...emNums(V.nport_see || ""))),
      profLines(null, ser, { label: `${x.label} N-PORT 四大市場多空名目占淨資產`, step: 0.25, cap: null }),
      h("p", { class: "note prof-tight" }, "橫軸季、縱軸名目占這幾檔基金淨資產合計（實線＝多、虛線＝空；可以超過 100%）。每季納入的基金檔數不一定相同。"));
  }
  return c.el;
}

/* 產業比重顯示出來是 0.0%（profZero，24-profiles.js）：產業長條、產業表、產業按鈕都不列這個產業 */
const holdSecZero = (w) => profZero(mixPct(w, 1));

/* 圖（S2 組）：這一年 13F 股票部位的產業構成——每個產業一條排序橫條（長度＝占 13F 股票部位的比重，從 0 起）；點一條＝只列那個產業的持股（再點取消），和下面的產業按鈕同一個篩選 */
function holdSecViz(Y, api, redraw) {
  const all = Object.entries((Y.recon || {}).sectors || {}).sort((a, b) => b[1] - a[1]);
  const secs = all.filter(([, w]) => !holdSecZero(w)), gone = all.filter(([, w]) => holdSecZero(w)).map(([k]) => k);     // 2026-12-07：比重顯示為 0.0% 的產業不列
  if (!secs.length) return null;
  const rows = secs.map(([k, w]) => ({ label: k, v: w, text: mixPct(w, 1), on: () => { api.sector = api.sector === k ? null : k; redraw(); }, pressed: api.sector === k,
    tip: () => vizTipHtml(k, [{ c: VIZ.one, n: "占 13F 股票部位", v: mixPct(w, 1) }], "點一下只列這個產業的持股") }));
  return h("div", { class: "mix-secviz" },
    vizHow("每條長條從 0 起，長度＝這個產業占這家 13F 股票部位的比重（越長越重）；點一條長條，下面的持股明細就只列那個產業，再點一次取消。"),
    vizBars(rows, { id: "hold-sector", vw: 64, label: `${Y.year} 年 13F 股票部位的產業構成` }),
    vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-sectbl" }, h("thead", {}, h("tr", {}, h("th", {}, "產業"), h("th", { class: "n" }, "占 13F 股票部位"))),
      h("tbody", {}, secs.map(([k, w]) => h("tr", {}, h("td", {}, k), h("td", { class: "n" }, mixPct(w, 1))))))),
    gone.length ? h("p", { class: "note prof-tight mix-zero" }, `比重顯示為 0.0% 的產業不列出（合計不變）：${gone.join("、")}。`) : null));
}

/* (B) 13F 持股明細 */
function profHoldCard(P, x) {
  const c = card({ title: "13F 持股明細（可以點進去看標的）", span: 12,
    sub: "年份（年底申報；最後一個是最新一季）＋產業＋名稱搜尋。比重＝占 13F 股票部位（不含選擇權）；列出的各列加「其他」＝100%。" });
  c.el.classList.add("mix-hold");
  const api = { el: c.el, sector: null, setSector: null };
  const box = h("div", {}, loadingNote("載入持股明細中…"));
  c.body.append(box);
  let F = null, yi = -1, q = "";
  const draw = () => {
    const Y = F.years[yi];
    const eq = Y.recon.equity;
    const secs = Object.entries(Y.recon.sectors || {}).sort((a, b) => b[1] - a[1]).map(([k]) => k);
    if (api.sector && !secs.includes(api.sector)) api.sector = null;
    const needle = q.trim().toUpperCase();
    const rows = Y.rows.filter((r) => (!api.sector || r[3] === api.sector) && (!needle || r[0].toUpperCase().includes(needle) || String(r[7]).toUpperCase().includes(needle)));
    const oth = api.sector ? (Y.other.by[api.sector] || [0, 0]) : [Y.other.n, Y.other.value];
    const secTot = api.sector ? (Y.recon.sectors[api.sector] || 0) : 1;
    const yearSel = h("label", { class: "i13-pick" }, h("span", { class: "lab" }, "年份"), h("select", { class: "i13-sel mix-year", "aria-label": "年份",
      onchange: (e) => { yi = Number(e.target.value); draw(); } }, F.years.map((y, i) => h("option", { value: String(i), selected: i === yi ? "" : null },
      `${y.year}${y.latest ? `（最新一季 ${y.report}）` : y.not_q4 ? `（${y.report}，非第 4 季）` : ""}`))));
    const chips = h("div", { class: "chips mix-secs", role: "group", "aria-label": "產業" }, h("span", { class: "lab" }, "產業"),
      // 2026-12-07：比重顯示為 0.0% 的產業不放按鈕；四捨五入到整數會變「0%」的小產業（例 0.2%）改寫到小數 1 位，和上面的長條一致
      [null, ...secs.filter((s) => !holdSecZero(Y.recon.sectors[s]))].map((s) => h("button", { class: "chip", type: "button", "aria-pressed": String(api.sector === s), onclick: () => { api.sector = s; draw(); } },
        s ? `${s} ${profZero(mixPct(Y.recon.sectors[s], 0)) ? mixPct(Y.recon.sectors[s], 1) : mixPct(Y.recon.sectors[s], 0)}` : "全部")));
    const search = h("input", { class: "mix-q", type: "search", placeholder: "名稱或 CUSIP", "aria-label": "搜尋名稱", value: q,
      oninput: (e) => { q = e.target.value; const pos = e.target.selectionStart; draw(); const n = box.querySelector(".mix-q"); if (n) { n.focus(); n.setSelectionRange(pos, pos); } } });
    const kz = F.kinds || {};
    const tr = rows.map((r, i) => h("tr", {}, h("td", { class: "n" }, String(i + 1)),
      h("td", {}, r[0], r[6] ? h("span", { class: "sub" }, "債券／可轉債（PRN）") : null, h("span", { class: "sub" }, r[7])),
      h("td", { class: "n" }, profUsd(r[1])), h("td", { class: "n" }, eq ? mixPct(r[1] / eq, 2) : "—"), h("td", { class: "n" }, fmtNum(r[2], 0)),
      h("td", {}, r[3]), h("td", {}, Y.vs ? (kz[r[4]] || r[4] || "—") : "—"),
      h("td", { class: "n" }, Y.vs && r[5] ? `${r[5] >= 0 ? "+" : "−"}${profUsd(Math.abs(r[5]))}` : "—")));
    if (!needle && oth[0]) tr.push(h("tr", { class: "mix-oth" }, h("td", {}), h("td", {}, `其他 ${fmtNum(oth[0], 0)} 檔合計`), h("td", { class: "n" }, profUsd(oth[1])),
      h("td", { class: "n" }, eq ? mixPct(oth[1] / eq, 2) : "—"), h("td", {}), h("td", {}, api.sector || "各產業"), h("td", {}), h("td", {})));
    const shown = rows.reduce((a, r) => a + r[1], 0) + (needle ? 0 : oth[1]);
    const R = Y.recon;
    const cover = fin(R.cover_gap) ? (Math.abs(R.cover_gap) > 0.005 ? h("b", { class: "down" }, `對帳差 ${fmtSigned(100 * R.cover_gap, 2, "%")}`) : `相符（${fmtSigned(100 * R.cover_gap, 2, "%")}）`) : `無法對帳（${R.note || "封面沒有總值"}）`;
    const ot = (kind) => {
      const O = Y.opts[kind];
      return h("div", {}, h("h4", { class: "sub-h" }, `${kind}（名目；共 ${fmtNum(O.n, 0)} 檔、${profUsd(O.value)}；列前 ${O.rows.length}）`),
        O.rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-opt" }, h("tbody", {}, O.rows.map((r) => h("tr", {}, h("td", {}, r[0], h("span", { class: "sub" }, r[3])),
          h("td", { class: "n" }, profUsd(r[1]))))))) : h("p", { class: "muted" }, "沒有"));
    };
    box.replaceChildren(...vizKids(
      h("div", { class: "mix-ctl" }, yearSel, search), holdSecViz(Y, api, draw), chips,
      h("p", { class: "note prof-tight" }, ...emNums(`${Y.report} 申報（${Y.filed}）；13F 股票部位 ${profUsd(eq)}、${fmtNum(R.n_pos, 0)} 檔；`
        + (Y.vs ? `和${Y.vs_kind}（${Y.vs}）比。` : "沒有可比的前一期。") + (Y.trimmed ? `這一年檔案太大，只列前 ${Y.rows.length} 大。` : "")), " 來源：", provSpan(Y.prov.acc, Y.prov)),
      h("p", { class: "note prof-tight mix-recon" }, "對帳：", `列出的 ${fmtNum(R.n_rows, 0)} 列 ${mixPct(R.w_rows, 2)}＋其他 ${fmtNum(R.n_other, 0)} 檔 ${mixPct(R.w_other, 2)}＝${mixPct(R.w_sum, 2)}；`,
        `產業合計 ${mixPct(R.sector_sum, 2)}；我們的加總 ${profUsd(R.sum_total)} vs 申報封面總值 ${profUsd(R.declared_total)}：`, cover, `；申報資訊表 ${fmtNum(R.n_filing_rows, 0)} 列（含選擇權 ${profUsd(R.options)}）。`),
      api.sector || needle ? h("p", { class: "prof-see-line" }, h("b", {}, "篩選後："), `${rows.length} 列${needle ? "" : `＋其他 ${oth[0]} 檔`}，合計 ${profUsd(shown)}（占 13F 股票部位 ${eq ? mixPct(shown / eq, 1) : "—"}${api.sector && !needle ? `；這個產業共 ${mixPct(secTot, 1)}` : ""}）。`) : null,
      h("div", { class: "tbl-wrap mix-tw" }, h("table", { class: "data mix-tbl" },
        h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, "名稱"), h("th", { class: "n" }, "市值"), h("th", { class: "n" }, "占 13F"), h("th", { class: "n" }, "股數"),
          h("th", {}, "產業"), h("th", {}, "和前一期比"), h("th", { class: "n" }, "主動買賣"))),
        h("tbody", {}, tr.length ? tr : h("tr", {}, h("td", { colspan: "8", class: "muted" }, "沒有符合的持股。"))))),
      h("p", { class: "note prof-tight" }, "主動買賣＝股數變化 × 本期每股市值（已排除偵測到的分割；疑似換代碼與分割不確定的不算）。", F.note),
      Y.vs ? h("details", { class: "more" }, h("summary", {}, `出清（共 ${fmtNum(Y.n_exit, 0)} 檔、上一期市值 ${profUsd(Y.exit_value)}；列前 ${Y.exits.length}）`),
        h("div", { class: "more-b" }, h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-exit" }, h("tbody", {}, Y.exits.filter((r) => (!api.sector || r[2] === api.sector) && (!needle || r[0].toUpperCase().includes(needle)))
          .map((r) => h("tr", {}, h("td", {}, r[0], h("span", { class: "sub" }, r[2])), h("td", { class: "n" }, profUsd(r[1]))))))))) : null,
      Y.opts.CALL.n || Y.opts.PUT.n ? [h("p", { class: "cs-warn prof-persist" }, h("b", {}, "選擇權另列、不在分母："), "名目是標的股票的價值，不是權利金；PUT 不一定是看空（可能是避險）。"),
        h("div", { class: "prof-two" }, ot("CALL"), ot("PUT"))] : h("p", { class: "note prof-tight" }, "這一期沒有申報選擇權。")));
  };
  api.setSector = (s) => { api.sector = s; if (F) draw(); };
  profHold(P, x.key).then((v) => { F = v; yi = F.years.length - 1; if (!F.years.length) box.replaceChildren(h("p", { class: "empty" }, "沒有 13F 持股。")); else draw(); },
    (err) => box.replaceChildren(loadFailed(err, () => { box.replaceChildren(loadingNote("載入持股明細中…")); profHold(P, x.key).then((v) => { F = v; yi = F.years.length - 1; draw(); }); })));
  return api;
}

/* (B3) N-PORT 基金明細 */
function profNpCard(P, x) {
  const c = card({ title: "N-PORT 公開基金明細（每檔最新一季，依資產類別各最大 30 筆多／空）", span: 12,
    sub: "只是這幾檔公開基金，不是整家機構。名目÷該基金淨資產；期貨與交換用名目，可以超過 100%。" });
  c.el.classList.add("mix-np");
  const box = h("div", {}, loadingNote("載入中…"));
  c.body.append(box);
  let fi = 0, mk = null;
  const draw = (N) => {
    const fs = N.funds;
    const f = fs[fi];
    const ms = f.groups ? (N.markets || []).filter((m) => f.groups[m.id]) : [];
    if (!mk || !ms.some((m) => m.id === mk)) mk = ms.length ? ms[0].id : null;
    const g = f.groups && mk ? f.groups[mk] : null;
    const side = (sd, zh) => {
      const G = g && g[sd];
      return h("div", {}, h("h4", { class: "sub-h" }, `${zh}（共 ${G ? fmtNum(G.n, 0) : 0} 筆、名目 ${G ? profUsd(G.usd) : "—"}、占淨資產 ${G ? mixPct(G.pct, 1) : "—"}）`),
        G && G.rows.length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-npt" }, h("tbody", {}, G.rows.map((r) => h("tr", {}, h("td", {}, r[0], h("span", { class: "sub" }, [r[1], r[2], r[3]].filter(Boolean).join("；"))),
          h("td", { class: "n" }, profUsd(r[4])), h("td", { class: "n" }, mixPct(r[5], 2))))))) : h("p", { class: "muted" }, "沒有"));
    };
    const R = f.recon || {};
    box.replaceChildren(...vizKids(
      h("div", { class: "mix-ctl" }, h("label", { class: "i13-pick" }, h("span", { class: "lab" }, "基金"), h("select", { class: "i13-sel mix-fund", "aria-label": "基金",
        onchange: (e) => { fi = Number(e.target.value); draw(N); } }, fs.map((y, i) => h("option", { value: String(i), selected: i === fi ? "" : null }, `${y.name}（${y.q}${y.active === false ? "，已停止申報" : ""}）`))))),
      h("div", { class: "chips mix-mk", role: "group", "aria-label": "資產類別" }, h("span", { class: "lab" }, "資產類別"),
        ms.map((m) => h("button", { class: "chip", type: "button", "aria-pressed": String(m.id === mk), onclick: () => { mk = m.id; draw(N); } }, m.label))),
      h("p", { class: "note prof-tight" }, `${f.report} 申報（${f.filed}）；淨資產 ${profUsd(f.nav)}。來源：`, provSpan(f.prov.acc, f.prov)),
      f.error ? h("p", { class: "empty" }, f.error) : h("p", { class: "note prof-tight mix-recon" }, "對帳：", `持股市值合計 ${profUsd(R.holdings_value)} ÷ 淨資產 ${profUsd(R.nav)}＝${mixPct(R.value_vs_nav, 1)}（衍生品是未實現損益，不是名目）；${fmtNum(R.n_holdings, 0)} 筆；`,
        R.vs_site_ok ? "各類多空名目合計和 N-PORT 段落（site.json）相符" : h("b", { class: "down" }, "各類多空名目合計和 N-PORT 段落不符"), R.unconverted ? `；${R.unconverted} 筆幣別沒有匯率、未換算` : ""),
      g ? h("div", { class: "prof-two" }, side("long", "多"), side("short", "空")) : null));
  };
  profHold(P, x.key).then((F) => (F.nport && F.nport.funds.length ? draw(F.nport) : box.replaceChildren(h("p", { class: "empty" }, "沒有 N-PORT 基金。"))),
    (err) => box.replaceChildren(loadFailed(err, () => profNpCard(P, x))));
  return c.el;
}

/* (C) 波克夏資產負債表 */
function profBsCard(P, x) {
  const B = x.bs;
  const c = card({ title: "波克夏完整資產負債表（10-K 年報）", span: 12,
    sub: "唯一有完整公開資產負債表的一家。橫軸年、縱軸占總資產。資料：每年 10-K 的資產負債表頁（SEC R 頁），兩大塊（保險及其他、鐵路公用能源）同名科目相加。" });
  c.el.classList.add("mix-bs");
  if (!B) { c.body.append(h("p", { class: "empty" }, "沒有資料。")); return c.el; }
  c.body.append(h("div", { class: "cs-warn prof-persist" }, h("b", {}, "先看限制："), h("ul", {}, B.limits.map((t) => h("li", {}, t)))));
  const Y = B.years;
  if (!Y.length) {
    c.body.append(h("p", { class: "empty mix-bs-none" }, `還沒抓資產負債表頁（${B.missing.length} 份 10-K）：主對話執行 python3 -m gfd.brk_bs --plan 看請求數、python3 -m gfd.brk_bs --refresh 抓取，再重算機構檔案。`));
  } else {
    const cols = { cashtb: "var(--s4)", fixed: "var(--s10)", equity: "var(--s1)", eqm: "var(--s2)", rest: "var(--muted)" };
    const ser = B.parts.map((p) => ({ key: p.id, label: p.label, color: cols[p.id], dash: p.id === "rest" ? "4 3" : null, pts: Y.map((b) => ({ x: b.year, v: b.pct[p.id] })) }));
    c.body.append(profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(B.see))), profLines(null, ser, { label: "波克夏資產負債表組成" }));
    const bad = Y.filter((b) => b.check_bad || (fin(b.recon.le_gap) && Math.abs(b.recon.le_gap) > 0.005));
    if (bad.length) c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "對帳差："), bad.map((b) => `${b.year} 年${b.check_bad ? ` 總資產和 companyfacts 差 ${fmtSigned(100 * b.check, 2, "%")}` : ""}${fin(b.recon.le_gap) && Math.abs(b.recon.le_gap) > 0.005 ? ` 負債＋權益和總資產差 ${fmtSigned(100 * b.recon.le_gap, 2, "%")}` : ""}`).join("；")));
    c.body.append(h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-bst" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "總資產"), ...B.parts.map((p) => h("th", { class: "n" }, p.label)), h("th", {}, "對帳"))),
      h("tbody", {}, Y.slice().reverse().map((b) => h("tr", {}, h("td", {}, String(b.year)),
        h("td", { class: "n" }, provSpan(profUsd(b.assets), { src: "10-K R 頁", acc: b.acc, url: b.url, period: `${b.year}-12-31`, how: `Total assets（${b.unit || ""}）` })),
        ...B.parts.map((p) => h("td", { class: "n" }, mixPct(b.pct[p.id]), h("span", { class: "sub" }, profUsd(b.parts[p.id])))),
        h("td", {}, fin(b.check) ? (b.check_bad ? h("b", { class: "down" }, `對帳差 ${fmtSigned(100 * b.check, 2, "%")}`) : "總資產＝companyfacts") : "companyfacts 無此年，無法對帳",
          h("span", { class: "sub" }, fin(b.recon.le_gap) ? `負債＋權益 ${fmtSigned(100 * b.recon.le_gap, 2, "%")}` : (b.recon.le_note || "")),
          moreBox("逐科目比對", h("ul", { class: "hg-list" }, b.facts_cmp.map((f) => h("li", {}, `${f.item}：R 頁 ${profUsd(f.ours)}；companyfacts ${f.concept ? `${f.concept} ${profUsd(f.facts)}（${fmtSigned(100 * (f.gap || 0), 2, "%")}）` : "—"}；${f.note}`))),
            h("ul", { class: "hg-list" }, b.rows.map((r) => h("li", {}, `[${(B.cat_zh || {})[r.cat] || r.cat}] ${r.section ? r.section + "｜" : ""}${r.label}：${profUsd(r.value)}`)))))))))));
  }
  if (B.missing.length && Y.length) c.body.append(h("p", { class: "note prof-tight" }, `缺：${B.missing.map((m) => `${m.year}（${m.why}）`).join("；")}`));
  // 現金水位（金額）：早年股東信／年報＋資產負債表
  const early = (B.early || []).filter((e) => !Y.some((b) => b.year === e.year));
  const ser2 = [{ key: "early", label: "年底現金（股東信／年報，口徑各年不同）", color: "var(--s9)", dash: "5 3", pts: (B.early || []).map((e) => ({ x: e.year, v: e.usd / 1e9 })) }];
  if (Y.length) ser2.push({ key: "bs", label: "現金＋國庫券（資產負債表）", color: "var(--s4)", pts: Y.map((b) => ({ x: b.year, v: (b.cash + b.tbills) / 1e9 })) });
  c.body.append(h("h4", { class: "sub-h" }, "現金水位（十億美元；兩條線來源不同）"),
    profSeeFold(h("p", { class: "prof-see-line" }, h("b", {}, "看到什麼："), ...emNums(early.length ? `沒有資產負債表的年份只有股東信／年報的年底現金：${early[0].year} 年約 ${fmtNum(Math.round(early[0].usd / 1e8), 0)} 億 → ${early[early.length - 1].year} 年約 ${fmtNum(Math.round(early[early.length - 1].usd / 1e8), 0)} 億美元（虛線，口徑各年不同）。` : "現金水位見實線。"))),
    profLines(null, ser2, { label: "波克夏現金水位", cap: null, yfmt: (v) => `${Math.round(v)}B` }),
    h("p", { class: "note prof-tight" }, B.early_note));
  if ((B.cash_check || []).length) c.body.append(h("h4", { class: "sub-h" }, "年報現金 vs 資產負債表（同一年都有的）"), h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-cc" },
    h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", { class: "n" }, "年報"), h("th", {}, "R 頁最接近的口徑"), h("th", { class: "n" }, "差"), h("th", {}, "說明"))),
    h("tbody", {}, B.cash_check.map((r) => h("tr", {}, h("td", {}, String(r.year)), h("td", { class: "n" }, profUsd(r.profile)), h("td", {}, r.nearest), h("td", { class: "n" }, mixPct(r.gap, 1)), h("td", {}, r.note)))))));
  c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "13F 只涵蓋美國上市的部分："), B.gap_text));
  return c.el;
}

function profMixCards(P, x) {
  if (!P.alloc_site || !x.mix) return [];
  const out = [];
  const hold = profHoldCard(P, x);
  out.push(profMix(P, x, hold));
  if (x.key === "berkshire" && x.bs) out.push(profBsCard(P, x));
  out.push(hold.el);
  if ((x.holdings_meta || {}).nport_funds) out.push(profNpCard(P, x));
  return out;
}

/* 圖（S2 組）：跨機構總表的三張排序橫條。①13F 股票多頭：11 家都是 13F 股票部位，同口徑，可以直接比；②管理資產規模：口徑與時點各家不同，每列名稱下面標明，
   實心＝基金淨資產／客戶資產、空心＝其他口徑（集團總額、出處沒講口徑）；波克夏的「規模」是公司股東權益、不是管理資產，不畫；③倍數：分母口徑各家不同，
   空心＝日期或口徑有疑慮（只能當量級參考）。三張圖各用自己的刻度，不放在同一條軸上。 */
function profCrossViz(A, pick) {
  const T = A.table, NET = "基金淨資產／客戶資產";
  const go = (r) => () => pick(r.key);
  const mk = (r, extra) => Object.assign({ label: r.label, tag: r.focus ? "focus" : null, go: go(r) }, extra);
  const rank = (rows) => rows.map((r, i) => Object.assign(r, { rank: i + 1 }));
  // ① 13F 股票多頭
  const a13 = rank(T.filter((r) => r.eq13f && fin(r.eq13f.usd)).sort((a, b) => b.eq13f.usd - a.eq13f.usd).map((r) => mk(r, { sub: `13F ${r.dates.eq13f || r.eq13f.date || ""}`, v: r.eq13f.usd, text: profUsd(r.eq13f.usd),
    tip: () => vizTipHtml(r.label, [{ c: VIZ.one, n: "13F 股票多頭", v: profUsd(r.eq13f.usd) }, { c: VIZ.one, n: "日期", v: r.dates.eq13f || r.eq13f.date || "—" }], "13F 股票部位（不含選擇權）") })));
  // ② 管理資產規模（波克夏不畫）
  const isAum = (r) => r.aum && fin(r.aum.usd) && r.aum.label === "管理資產規模";
  const aAum = rank(T.filter(isAum).sort((a, b) => b.aum.usd - a.aum.usd).map((r) => mk(r, { sub: `${r.aum.basis}・${r.dates.aum || r.aum.date || ""}`, v: r.aum.usd, text: profUsd(r.aum.usd), hollow: r.aum.basis !== NET,
    tip: () => vizTipHtml(r.label, [{ c: VIZ.one, n: "管理資產規模", v: profUsd(r.aum.usd) }, { c: VIZ.one, n: "口徑", v: r.aum.basis }, { c: VIZ.one, n: "時點", v: r.dates.aum || r.aum.date || "—" }], "口徑與時點各家不同，只能當量級參考") })));
  const skipAum = T.filter((r) => r.aum && !isAum(r)).map((r) => ({ label: r.label, tag: r.focus ? "focus" : null, go: go(r), sub: `${r.aum.basis}（${profUsd(r.aum.usd)}）`, na: "不畫：不是管理資產" }));
  // ③ 倍數
  const rr = T.filter((r) => fin(r.ratio));
  const aRat = rank(rr.slice().sort((a, b) => b.ratio - a.ratio).map((r) => {
    const flagged = r.ratio_flags.length > 0, tot = r.ratio_denom && /總資產/.test(r.ratio_denom);
    return mk(r, { sub: [flagged ? "＊日期或口徑不同" : "", tot ? "分母＝總資產" : `分母：${r.aum.basis}`].filter(Boolean).join("・"), v: r.ratio, text: `${r.ratio.toFixed(2)} 倍`, hollow: flagged,
      tip: () => vizTipHtml(r.label, [{ c: VIZ.one, n: "倍數（13F 股票多頭 ÷ 規模）", v: `${r.ratio.toFixed(2)} 倍` }, { c: VIZ.one, n: "13F 股票多頭", v: profUsd(r.eq13f.usd) }, { c: VIZ.one, n: tot ? "分母（總資產）" : "分母（規模）", v: profUsd((tot ? (r.assets || r.aum) : r.aum).usd) }],
        r.ratio_flags.join("；") || null) });
  }));
  const panel = (id, title, how, rows, opts, leg) => h("div", { class: "viz-panel" }, h("h5", { class: "viz-ph" }, title), vizHow(how), leg || null,
    vizBars(rows, Object.assign({ id, vw: 84, stack: true, label: title, series: leg ? 2 : 1 }, opts)));
  const r3 = Math.max(1, ...aRat.map((r) => r.v));
  return h("div", { class: "viz viz-trio viz-cross", "data-viz": "cross" },
    panel("cross-13f", "① 13F 美股多頭市值", "11 家都是 13F 股票部位，同口徑，長條可以直接比長短。", a13, {}),
    panel("cross-aum", "② 管理資產規模", "口徑與時點各家不同（名稱下面小字有寫），只能當量級參考。", aAum.concat(skipAum), {},
      vizLegend([{ label: "基金淨資產／客戶資產", color: VIZ.one }, { label: "其他口徑（集團總額、出處沒講口徑）", kind: "ring", color: VIZ.one }])),
    panel("cross-ratio", "③ 倍數（13F 多頭 ÷ 規模）", "分母口徑各家不同；空心＝日期或口徑有疑慮，細線＝1 倍（13F 多頭等於規模）。", aRat, { max: r3, ref: 1 },
      vizLegend([{ label: "日期與口徑沒有疑慮", color: VIZ.one }, { label: "＊日期或口徑不同", kind: "ring", color: VIZ.one }])));
}

/* (D) 跨機構總表 */
function profCross(P, pick) {
  const A = P.alloc_site;
  const c = card({ title: "跨機構總表：每家公開看得到多少", span: 12,
    sub: "11 家各一列；focus 的排前面。每一格的日期與口徑不同（滑過或點數字看來源），不能相加或直接比大小。點機構名稱打開那一家。" });
  c.el.classList.add("mix-cross");
  c.body.append(mixPremise(P, false));
  const it = (o) => (o ? provSpan(fin(o.usd) ? profUsd(o.usd) : `${fmtNum(o.count, 0)}`, o.prov) : "—");
  c.body.append(profCrossViz(A, pick), vizNumbers(h("div", { class: "tbl-wrap" }, h("table", { class: "data mix-xt" },
    h("thead", {}, h("tr", {}, ["機構", "管理資產規模", "13F 股票多頭", "倍數", "選擇權名目", "公開基金淨資產", "具名空單（檔）", "看得到的資產類別", "日期"].map((t, i) => h("th", { class: i && i < 7 ? "n" : null }, t)))),
    h("tbody", {}, A.table.map((r) => h("tr", { "data-key": r.key },
      h("td", {}, h("button", { class: "linkish", type: "button", onclick: () => pick(r.key) }, r.label), r.focus ? h("span", { class: "tag" }, "focus") : null),
      h("td", { class: "n" }, it(r.aum), r.aum ? h("span", { class: "sub" }, r.aum.basis) : null),
      h("td", { class: "n" }, it(r.eq13f)),
      h("td", { class: "n" }, fin(r.ratio) ? `${r.ratio.toFixed(2)} 倍` : "—", r.ratio_flags.length ? h("span", { class: "sub" }, "＊日期或口徑不同") : null, r.ratio_denom && fin(r.ratio) && /總資產/.test(r.ratio_denom) ? h("span", { class: "sub" }, "分母＝總資產") : null),
      h("td", { class: "n" }, fin(r.opt) && r.opt ? profUsd(r.opt) : "—"),
      h("td", { class: "n" }, it(r.nport)),
      h("td", { class: "n" }, r.shorts ? it(r.shorts) : "—"),
      h("td", {}, h("span", { class: "mix-vis" }, Object.entries(r.visible).map(([k, s]) => h("span", { class: s.length ? "tag sec" : "tag mix-off", title: s.length ? `來源：${s.join("、")}` : "看不到" }, `${MIX_ZH[k]}${s.length ? "" : "✕"}`)))),
      h("td", {}, h("span", { class: "sub mix-dates" }, Object.entries(r.dates).map(([k, v]) => `${{ aum: "規模", eq13f: "13F", nport: "N-PORT", shorts: "空單", assets: "總資產" }[k]} ${v}`).join("；"))))))))),
    h("p", { class: "note prof-tight" }, "倍數＝13F 股票多頭 ÷ 管理資產規模（波克夏用總資產）；＊＝兩個數字日期差超過 6 個月或規模口徑不明，只能當量級參考。資產類別小標：有顏色＝至少一個公開來源看得到（滑過看是哪個），✕＝公開資料看不到。"));
  return c.el;
}
