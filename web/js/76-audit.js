/* 數字稽核橫條（2026-11-26，規格 K；資料在延後載入鍵 audit＝data/audit/site.json，gfd/audit.py 產生）。
   機構檔案、熱錢部位、推論（2026-11-28 加）三個分頁最上面各一條常駐橫條：這一頁多少數字由獨立程式從原始申報重算、通過／不符／無法驗證各幾筆；
   點開看不符與無法驗證的明細（每次 100 筆，可篩類別與結果）、下載 CSV。不符 > 0 時橫條用警示色。
   每家機構的頁面另有一段「數字稽核（這家機構）」（PROF_EXTRA_SECTIONS）。 */
(function () {
  if (typeof TAB_NEEDS === "undefined" || typeof TABS === "undefined") return;
  for (const k of ["profiles", "cot"]) if (TAB_NEEDS[k] && !TAB_NEEDS[k].includes("audit")) TAB_NEEDS[k].push("audit");
  const RES = { fail: "不符", review: "待人工核對", unverifiable: "無法驗證", disclosed: "已揭露的差異" };
  const csvHref = () => (GFD.public ? "data/audit_checks_public.csv" : "data/audit/audit_checks.csv");
  const num = (v) => (fin(v) ? v.toLocaleString("en-US") : "—");

  function rowsOf(A, pred) {
    const ix = Object.fromEntries(A.cols.map((c, i) => [c, i]));
    return A.detail.filter((r) => pred(r, ix)).map((r) => Object.fromEntries(A.cols.map((c) => [c, r[ix[c]]])));
  }

  // 明細表：每次畫 100 筆，按鈕再多畫 100 筆；可篩類別與結果
  function detailTable(A, rows) {
    const host = h("div", { class: "aud-detail" });
    if (!rows.length) { host.append(h("p", { class: "muted" }, "沒有不符或無法驗證的數字。")); return host; }
    const cats = [...new Set(rows.map((r) => r.cat))];
    let cat = "", res = "", shown = 100;
    const body = h("div");
    const sel = (label, opts, on) => h("label", { class: "aud-f" }, label,
      h("select", { onchange: (e) => { on(e.target.value); shown = 100; draw(); } }, opts.map(([v, t]) => h("option", { value: v }, t))));
    const draw = () => {
      const R = rows.filter((r) => (!cat || r.cat === cat) && (!res || r.result === res));
      const cell = (v) => (v === null || v === undefined ? "—" : typeof v === "number" ? String(v) : String(v));
      body.replaceChildren(...[h("p", { class: "aud-count" }, `符合條件 ${num(R.length)} 筆，顯示前 ${num(Math.min(shown, R.length))} 筆。完整清單在 CSV。`),
        h("div", { class: "tbl-wrap" }, h("table", { class: "data aud-tbl" },
          h("thead", {}, h("tr", {}, ["結果", "機構／標的", "期間", "項目", "頁面上的值", "重算值", "說明與來源"].map((t) => h("th", {}, t)))),
          h("tbody", {}, R.slice(0, shown).map((r) => h("tr", { class: "aud-" + r.result },
            h("td", {}, RES[r.result] || r.result), h("td", {}, r.subject), h("td", {}, r.period || ""), h("td", {}, r.item),
            h("td", { class: "n" }, cell(r.page)), h("td", { class: "n" }, cell(r.calc)),
            h("td", { class: "aud-note" }, [r.note, r.source].filter(Boolean).join("｜"))))))),
        R.length > shown ? h("button", { class: "tool", type: "button", onclick: () => { shown += 100; draw(); } }, `再顯示 100 筆（還有 ${num(R.length - shown)} 筆）`) : null].filter(Boolean));   // replaceChildren 不像 h() 會略過 null：沒有「再顯示」按鈕時會畫出字面上的 null
    };
    host.append(h("div", { class: "aud-filters" },
      sel("類別", [["", "全部"], ...cats.map((c) => [c, A.cat_zh[c] || c])], (v) => { cat = v; }),
      sel("結果", [["", "全部"], ["fail", "不符"], ["review", "待人工核對"], ["unverifiable", "無法驗證"], ["disclosed", "已揭露的差異"]], (v) => { res = v; })), body);
    draw();
    return host;
  }

  // 規則產生的一句「看到什麼」：不符最多的項目、無法驗證最多的原因
  function seen(A, rows) {
    const cnt = (key) => { const m = new Map(); rows.forEach((r) => { const k = key(r); m.set(k, (m.get(k) || 0) + 1); }); return [...m.entries()].sort((a, b) => b[1] - a[1]); };
    const f = cnt((r) => (r.result === "fail" ? `${A.cat_zh[r.cat] || r.cat}：${String(r.item).replace(/\d+/g, "#").replace(/[：:].*$/, "")}` : null)).filter(([k]) => k);
    const u = cnt((r) => (r.result === "unverifiable" || r.result === "review" ? `${A.cat_zh[r.cat] || r.cat}：${String(r.note || "").slice(0, 30)}` : null)).filter(([k]) => k);
    const parts = [];
    if (f.length) parts.push(`不符最多的是「${f[0][0]}」（${num(f[0][1])} 筆）` + (f.length > 1 ? `，其次「${f[1][0]}」（${num(f[1][1])} 筆）` : ""));
    else parts.push("沒有不符");
    if (u.length) parts.push(`待人工核對或無法驗證最多的原因是「${u[0][0]}…」（${num(u[0][1])} 筆）`);
    return "看到什麼：" + parts.join("；") + "。";
  }

  // 有不符時橫條是橘色，會被 89-limfold.js 收進預設關閉的點開處（2026-12-05）；收起後的摘要直接寫出筆數，不必點開就知道有幾個不符
  function limLabel(el, c) {
    if (c.fail > 0) el.dataset.limLabel = `數字稽核：${num(c.n)} 個數字裡有 ${num(c.fail)} 個不符`;
    else delete el.dataset.limLabel;
  }

  function bar(tab) {
    const A = GFD.audit;
    const el = h("section", { class: "aud-bar", "data-tab": tab, role: "region", "aria-label": "數字稽核" });
    if (!A || !A.by_tab) {
      el.append(h("b", {}, "數字稽核："), " 還沒有稽核結果（python3 -m gfd.audit）。");
      return el;
    }
    const c = A.by_tab[tab] || { n: 0, pass_: 0, fail: 0, review: 0, unverifiable: 0, disclosed: 0 };
    el.classList.toggle("aud-warn", c.fail > 0);
    limLabel(el, c);
    const rows = rowsOf(A, (r, ix) => r[ix.tab] === tab);
    const cats = Object.entries(A.by_cat).filter(([k]) => (A.cat_tab ? (A.cat_tab[k] || "profiles") === tab : (k === "cot") === (tab === "cot")));
    el.append(h("p", { class: "aud-line" }, h("b", {}, "數字稽核："),
      ` 這一頁 ${num(c.n)} 個數字由獨立程式從原始申報重算：通過 ${num(c.pass_)}、`, h("b", { class: c.fail ? "aud-bad" : "" }, `不符 ${num(c.fail)}`),
      `、待人工核對 ${num(c.review || 0)}、無法驗證 ${num(c.unverifiable)}（稽核日期 ${A.built}）。` + (c.disclosed ? `通過裡有 ${c.disclosed} 筆是已揭露的差異（封面總值對帳超過 ±0.5%，網站已註明）。` : "")),
      h("p", { class: "aud-seen" }, seen(A, rows)));
    const more = moreBox("看不符、待人工核對與無法驗證的明細、做法與容許誤差",
      h("div", { class: "tbl-wrap" }, h("table", { class: "data aud-cats" },
        h("thead", {}, h("tr", {}, ["類別", "檢查", "通過", "不符", "待人工核對", "無法驗證"].map((t) => h("th", {}, t)))),
        h("tbody", {}, cats.map(([k, v]) => h("tr", {}, h("td", {}, A.cat_zh[k] || k), h("td", { class: "n" }, num(v.n)), h("td", { class: "n" }, num(v.pass_)),
          h("td", { class: "n" }, num(v.fail)), h("td", { class: "n" }, num(v.review || 0)), h("td", { class: "n" }, num(v.unverifiable))))))),
      h("ul", { class: "aud-method" }, A.method.map((t) => h("li", {}, t))),
      h("p", {}, h("a", { href: csvHref(), download: "" }, GFD.public ? "下載不符、待人工核對、無法驗證的明細與各類通過筆數（CSV）" : "下載全部檢查（CSV，每一筆一列）")),
      detailTable(A, rows));
    el.append(more);
    return el;
  }

  /* 2026-12-03 規格 T：機構檔案分頁頂端只留一行（筆數與稽核日期）；完整的橫條（看到什麼、類別表、做法、CSV、明細）收進分頁最下面的收合區 */
  function oneLine(tab) {
    const A = GFD.audit;
    const el = h("section", { class: "aud-bar aud-one", "data-tab": tab, role: "region", "aria-label": "數字稽核" });
    if (!A || !A.by_tab) { el.append(h("p", { class: "aud-line" }, h("b", {}, "數字稽核："), " 還沒有稽核結果（python3 -m gfd.audit）。")); return el; }
    const c = A.by_tab[tab] || { n: 0, pass_: 0, fail: 0, review: 0, unverifiable: 0, disclosed: 0 };
    el.classList.toggle("aud-warn", c.fail > 0);
    limLabel(el, c);
    el.append(h("p", { class: "aud-line" }, h("b", {}, "數字稽核："),
      ` 這一頁 ${num(c.n)} 個數字由獨立程式從原始申報重算：通過 ${num(c.pass_)}、`, h("b", { class: c.fail ? "aud-bad" : "" }, `不符 ${num(c.fail)}`),
      `、待人工核對 ${num(c.review || 0)}、無法驗證 ${num(c.unverifiable)}（稽核日期 ${A.built}）。` + (c.disclosed ? `通過裡有 ${c.disclosed} 筆是已揭露的差異（封面總值對帳超過 ±0.5%，網站已註明）。` : ""),
      // 2026-12-04 規格 T2（B7）：除了打開收合區、捲到完整稽核列，也把裡面的明細（moreBox）打開
      h("button", { class: "linkish aud-go", type: "button", onclick: () => {
        if (typeof profFoldGo !== "function") return;
        profFoldGo(".aud-full");
        const d = document.querySelector("#tab-profiles .aud-full > details.more");
        if (d) d.open = true;
      } }, "看明細")));
    return el;
  }
  window.profAuditFull = () => { const b = bar("profiles"); b.classList.add("aud-full"); return b; };

  // 分頁自己還在「載入中」（推論分頁自己載入資料、畫完才換掉整個內容）時先等一下再插，不然橫條會被換掉
  function place(root, id, tries) {
    if (root.querySelector(":scope > .aud-bar, :scope > details.lim-fold > .aud-bar")) return;   // 有不符時橫條被收進 lim-fold
    if (root.querySelector(".loading") && tries < 300) { setTimeout(() => place(root, id, tries + 1), 100); return; }
    const head = id === "profiles" ? (root.querySelector(":scope > .prof-inst") || root.firstElementChild) : root.firstElementChild;   // 機構檔案：插在機構選擇列後面
    const b = id === "profiles" ? oneLine(id) : bar(id);
    // 2026-12-07 規格 HS1（高中生看得懂）：熱錢部位分頁的稽核橫條移到分頁最下面，第一屏留給問題、結論與第一張圖。改前：一律插在頁首後面
    if (id === "cot") { root.append(b); return; }
    if (head && head.nextSibling) root.insertBefore(b, head.nextSibling); else root.prepend(b);
  }
  function attach(id) {
    const orig = TABS[id];
    if (!orig) return;
    TABS[id] = (root, redo) => {
      const r = orig(root, redo);
      const needs = [...new Set([...(TAB_NEEDS[id] || []), "audit"])];
      Promise.all(needs.map(needData)).then(() => place(root, id, 0)).catch(() => {});
      return r;
    };
  }
  attach("profiles");
  attach("cot");
  attach("infer");             // 推論分頁（2026-11-28）：類別 infer、infertest

  window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];
  window.PROF_EXTRA_SECTIONS.push({ id: "audit", title: "數字稽核（這家機構）", order: -10, render(host, ctx) {
    const A = GFD.audit;
    if (!A || !A.by_inst) { host.append(h("p", { class: "muted" }, "還沒有稽核結果。")); return; }
    const c = A.by_inst[ctx.key];
    if (!c) { host.append(h("p", { class: "muted" }, "這家機構沒有逐筆的稽核紀錄。")); return; }
    const rows = rowsOf(A, (r, ix) => r[ix.inst] === ctx.key);
    host.append(h("p", { class: "aud-line" + (c.fail ? " aud-warn-t" : "") }, `${ctx.label}：${num(c.n)} 個數字（13F、N-PORT、具名空單、五大市場、設定表）由獨立程式重算：通過 ${num(c.pass_)}、`,
      h("b", { class: c.fail ? "aud-bad" : "" }, `不符 ${num(c.fail)}`), `、待人工核對 ${num(c.review || 0)}、無法驗證 ${num(c.unverifiable)}。`),
      h("p", { class: "aud-seen" }, seen(A, rows)),
      moreBox(`這家機構的不符與無法驗證（${num(rows.length)} 筆）`, detailTable(A, rows)));
  } });
})();
