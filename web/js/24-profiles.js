"use strict";
/* 分頁：機構檔案（2026-11-23，gfd/inst13f_profiles.py）
   10 家機構各一頁：(a) 一句話看懂（策略類型、四大市場格子、13F 看得到／看不到）；(b) 13F 美股多頭部位的投資習性（逐年小折線＋固定門檻的白話描述）；
   (c) 常客標的；(d) 最新一季持股與季對季變化（含 PUT／CALL 前 10）；［掛件段落］；(e) 公開大事時間軸。限制常駐在最上面。
   資料＝GFD.profiles（延後載入鍵 profiles；公開版 docs/data/profiles.json）。純 SVG。

   掛點（給別的資料源用，例：具名空單揭露、N-PORT 基金持股）：
     window.PROF_EXTRA_SECTIONS.push({ id, title, order, render(host, ctx) })
     ctx＝{ key（機構 key，和 13F 相同）, label, profile（這家的 profiles.json 資料）, site（整份 GFD.profiles） }
     每家頁面在「最新一季持股」之後、「公開大事」之前依 order（小的在前）各畫成一張卡；render 可以回傳節點或直接畫進 host；
     render 丟例外只影響那一張卡。沒有任何掛件時不顯示。 */
window.PROF_EXTRA_SECTIONS = window.PROF_EXTRA_SECTIONS || [];

const profPct = (v, d = 0) => (fin(v) ? `${(100 * v).toFixed(d)}%` : "—");
const profUsd = (v) => (typeof i13Usd === "function" ? i13Usd(v) : fin(v) ? `$${(v / 1e6).toFixed(0)}M` : "—");

/* 小折線：pts＝[{x 年, v, hollow（非第 4 季）}]；y 軸從 0 起（看得出規模），標最大值與頭尾年份 */
function profMini(host, pts, fmt, label) {
  const ok = pts.filter((p) => fin(p.v));
  if (!ok.length) { host.replaceChildren(h("p", { class: "muted" }, "沒有資料")); return; }
  const W = Math.max(160, host.clientWidth || 240), H = 74, ml = 4, mr = 4, mt = 14, mb = 16, pw = W - ml - mr, ph = H - mt - mb;
  const x0 = ok[0].x, x1 = ok[ok.length - 1].x, hi = Math.max(...ok.map((p) => p.v)) || 1;
  const X = (x) => ml + ((x - x0) / ((x1 - x0) || 1)) * pw, Y = (v) => mt + (1 - v / hi) * ph;
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", class: "prof-mini",
    "aria-label": `${label}：${x0}～${x1}，最高 ${fmt(hi)}，最後 ${fmt(ok[ok.length - 1].v)}` });
  svg.append(sv("line", { x1: ml, x2: ml + pw, y1: Y(0), y2: Y(0), class: "prof-axis" }));
  let d = "", prev = null;
  for (const p of ok) { d += `${prev != null && p.x === prev + 1 ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.v).toFixed(1)}`; prev = p.x; }
  svg.append(sv("path", { d, class: "prof-line" }));
  for (const p of ok) svg.append(sv("circle", { cx: X(p.x), cy: Y(p.v), r: 2.2, class: p.hollow ? "prof-dot hollow" : "prof-dot" }));
  svg.append(sv("text", { x: ml, y: 10, class: "prof-ax" }, `最高 ${fmt(hi)}`),
    sv("text", { x: ml, y: H - 3, class: "prof-ax" }, String(x0)), sv("text", { x: ml + pw, y: H - 3, "text-anchor": "end", class: "prof-ax" }, String(x1)));
  host.replaceChildren(svg);
}
function profMiniBox(title, value, desc, pts, fmt) {
  const plot = h("div", { class: "prof-mini-c" });
  const box = h("div", { class: "prof-mini-b" }, h("div", { class: "prof-mini-h" }, h("span", {}, title), h("b", {}, value)),
    desc ? h("p", { class: "prof-mini-d" }, ...emNums(desc)) : null, plot);
  profMini(plot, pts, fmt, title);            // 先用預設寬度畫一次（卡片還沒放進頁面時量不到寬度），量到寬度後 mount 會重畫
  mount(plot, () => profMini(plot, pts, fmt, title));
  return box;
}

/* 跳到事件研究分頁的 13F 段落並選好這家（原本策略檔案卡上的「看 13F」） */
function profGo13f(key) {
  store.set("i13:inst", key);
  window.scView = "casestudy";
  const sc = document.getElementById("tab-scenario");
  if (sc) sc.replaceChildren();
  const btn = document.getElementById("t-scenario");
  if (btn) btn.click();
  const t0 = Date.now();
  (function wait() {
    const c = Array.prototype.find.call(document.querySelectorAll("#tab-scenario .ces-extra"), (x) => /^大型對沖基金公開持股/.test((x.querySelector("h3") || {}).textContent || ""));
    if (c) return jumpTo(c);
    if (Date.now() - t0 < 15000) setTimeout(wait, 150);
  })();
}
/* 從別的分頁打開某一家（事件研究的連結卡用） */
function profOpen(key) {
  store.set("prof:inst", key);
  const t = document.getElementById("tab-profiles");
  if (t) t.replaceChildren();
  const b = document.getElementById("t-profiles");
  if (b) b.click();
  if (t) jumpTo(t, false);
}

function profSrc(x, label) {
  return typeof ckSrc === "function" ? ckSrc(x, label) : (x && x.url ? [h("a", { href: x.url, target: "_blank", rel: "noopener" }, label || "出處")] : ["UNVERIFIED"]);
}

/* (a) 一句話看懂 */
function profBrief(P, x) {
  const K = x.know;
  const c = card({ title: "一句話看懂", span: 12 });
  const names = x.habits.filter((t) => ["npos", "top10", "turn_n", "hold"].includes(t.id)).map((t) => t.label);
  c.body.append(h("p", { class: "prof-one" }, h("b", {}, x.label), "：", K ? K.kind.text : (x.style || ""), "。",
    h("span", { class: "prof-one-13f" }, `13F 美股多頭部位上看起來：${names.join("、")}。`)));
  if (K) {
    c.body.append(h("p", { class: "ck-kind" }, "策略類型出處：", ...profSrc(K.kind, "官網")),
      h("div", { class: "ck-mk4", role: "list", "aria-label": "四大市場重心" }, (P.markets || []).map((m) => {
        const cell = K.markets[m.id] || { level: "unverified" };
        return h("div", { class: `ck-cell ck-l-${cell.level}`, role: "listitem", title: cell.note || "" },
          h("span", { class: "ck-cl" }, m.label), h("b", {}, (P.levels || {})[cell.level] || cell.level));
      })),
      h("p", { class: "note prof-tight" }, P.know_note || ""),
      h("p", { class: "ck-line" }, h("b", {}, "槓桿與工具："), K.leverage.text, " ", ...profSrc(K.leverage, "來源")));
  } else c.body.append(h("p", { class: "muted" }, "這個版本沒有 institutions.toml 的策略檔案（先跑 python3 gfd.py analyze）。"));
  c.body.append(
    h("div", { class: "prof-see" },
      h("p", {}, h("b", {}, "13F 看得到："), "美國上市股票、ETF、部分可轉債與股票選擇權的多頭部位（季末快照）。"),
      h("p", {}, h("b", {}, "13F 看不到："), "債券、外匯、期貨、交換、空單、槓桿、現金、海外股票。"),
      K ? h("p", {}, h("b", {}, "這一家："), K.thirteenf, " ", h("span", { class: "tag" }, "依 SEC 規則推論")) : null),
    h("p", { class: "note prof-tight" }, "熱錢部位（CFTC 期貨持倉）只分類別（Leveraged Funds、Managed Money），沒有個別機構，不能拿來看這一家；",
      h("button", { class: "linkish", type: "button", onclick: () => { const b = document.getElementById("t-cot"); if (b) b.click(); } }, "看「熱錢部位」分頁"), "。"),
    h("div", { class: "prof-acts" }, h("button", { class: "tool", type: "button", onclick: () => profGo13f(x.key) }, "看 13F 逐年表（事件研究分頁）"),
      h("span", { class: "muted" }, `13F 有資料 ${x.coverage.have} 年（${x.first}～${x.last}）${x.coverage.skipped.length ? `；略過或缺 ${x.coverage.skipped.length} 年` : ""}`)));
  if (x.coverage.skipped.length) c.body.append(moreBox(`略過的年份（${x.coverage.skipped.length}）`, h("ul", { class: "hg-list" }, x.coverage.skipped.map((s) => h("li", {}, `${s.year}：${s.why}`)))));
  return c.el;
}

/* (b) 投資習性 */
function profHabits(P, x) {
  const M = x.med, Y = x.years;
  const c = card({ title: "投資習性（13F 美股多頭部位）", span: 12,
    sub: `只看年底（第 4 季）申報：${M.n_years} 年；年底比年底 ${M.n_pairs} 組。每一句描述都是下面寫死的門檻套在中位數上，不是人工形容。空心點＝不是第 4 季（當年最後一份），不算進中位數。` });
  if (x.small) c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "樣本少："), `只有 ${M.n_pairs} 組年底比年底（少於 ${P.min_pairs} 組），中位數容易被一兩年左右。`));
  c.body.append(h("ul", { class: "prof-habits" }, x.habits.map((t) => h("li", {}, h("span", { class: "tag sec" }, t.label), " ", ...emNums(t.text)))));
  const pts = (f) => Y.map((r) => ({ x: r.year, v: f(r), hollow: r.not_q4 }));
  const hb = Object.fromEntries(x.habits.map((t) => [t.id, t]));
  const minis = h("div", { class: "prof-minis" },
    profMiniBox("持股檔數", fin(M.npos) ? fmtNum(M.npos, 0) : "—", "逐年持股檔數（不含選擇權）", pts((r) => r.n_pos), (v) => fmtNum(v, 0)),
    profMiniBox("前 10 大集中度", profPct(M.top10), "前 10 大 ÷ 股票部位市值", pts((r) => r.top10), (v) => profPct(v)),
    profMiniBox("檔數換手", profPct(M.turn_n), "（新進＋出清）÷ 前一年檔數；換代碼不算", pts((r) => (r.pq4 ? null : r.turn_n)), (v) => profPct(v)),
    profMiniBox("市值換手", profPct(M.turn_v), `½ × Σ|股數變化×每股市值| ÷ 兩年平均市值；「分割不確定」的 ${fmtNum(Y.reduce((a, r) => a + (r.n_unsure || 0), 0), 0)} 檔次不算`, pts((r) => (r.pq4 ? null : r.turn_v)), (v) => profPct(v)),
    profMiniBox("選擇權名目占比", profPct(M.opt, 1), "選擇權名目 ÷ 申報總市值（名目不是權利金）", pts((r) => r.opt), (v) => profPct(v, 1)));
  c.body.append(minis);
  // 持有年數分布
  const tot = x.runs_dist.reduce((a, b) => a + b.n, 0) || 1, mx = Math.max(...x.runs_dist.map((b) => b.n)) || 1;
  c.body.append(h("h4", { class: "sub-h" }, `連續持有年數：中位數 ${fin(M.hold) ? M.hold : "—"} 年（${fmtNum(M.n_runs, 0)} 段持有）`),
    h("ul", { class: "prof-dist", "aria-label": "連續持有年數分布" }, x.runs_dist.map((b) => h("li", {},
      h("span", { class: "prof-dl" }, b.label), h("span", { class: "prof-bar" }, h("i", { style: `width:${(100 * b.n / mx).toFixed(1)}%` })),
      h("span", { class: "prof-dn" }, `${fmtNum(b.n, 0)}（${profPct(b.n / tot)}）`)))),
    h("p", { class: "note prof-tight" }, ...emNums(`最新一份申報的股票部位裡，以市值計 ${profPct(M.long5)} 已經連續持有 5 年以上。`
      + "每一段＝一檔股票連續出現在年度申報裡的年數；中間有一年沒出現（或那年機構沒有可用的申報）就重新起算；最早一年與最新一年的持有被資料起訖截斷，實際可能更久。")));
  // 產業傾向逐年
  const secAvg = {};
  for (const r of Y.filter((r) => !r.not_q4)) for (const [k, v] of Object.entries(r.sectors)) secAvg[k] = (secAvg[k] || 0) + v;
  const cols = Object.entries(secAvg).filter(([k]) => k !== "未分類").sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k]) => k);
  c.body.append(h("h4", { class: "sub-h" }, `產業傾向逐年（粗分；${hb.sector ? hb.sector.text : ""}）`),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-sec" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), ...cols.map((k) => h("th", { class: "n" }, k)), h("th", { class: "n" }, "未分類"))),
      h("tbody", {}, Y.slice().reverse().map((r) => h("tr", { class: r.not_q4 ? "prof-nq4" : null },
        h("td", {}, String(r.year), r.not_q4 ? h("span", { class: "sub" }, `${r.report}（非第 4 季）`) : null),
        ...cols.map((k) => h("td", { class: "n" }, profPct(r.sectors[k]))), h("td", { class: "n" }, profPct(r.sectors["未分類"]))))))));
  c.body.append(h("div", { class: "prof-rules" }, h("b", {}, "描述規則（門檻固定）："),
    h("ul", {}, P.rules.map((r) => h("li", {}, `${r.label}：${r.text}`)), h("li", {}, `疑似換代碼：${P.recode_rule}`))));
  return c.el;
}

/* (c) 常客標的 */
function profRegulars(P, x) {
  const c = card({ title: "常客標的", span: 12, sub: "前 10 大出現次數以年底申報計（換代碼接續算同一檔）；持有最久＝連續出現在年度申報裡的年數。" });
  c.body.append(h("div", { class: "prof-two" },
    h("div", {}, h("h4", { class: "sub-h" }, "前 10 大出現最多次"), h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-reg" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "次數"), h("th", { class: "n" }, "平均權重"))),
      h("tbody", {}, x.regulars.map((t) => h("tr", {}, h("td", {}, t.name, h("span", { class: "sub" }, `${t.first}～${t.last}`)),
        h("td", { class: "n" }, String(t.n)), h("td", { class: "n" }, profPct(t.avg_w, 1)))))))),
    h("div", {}, h("h4", { class: "sub-h" }, "連續持有最久"), h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-long" },
      h("thead", {}, h("tr", {}, h("th", {}, "標的"), h("th", { class: "n" }, "連續年數"), h("th", { class: "n" }, "最新市值"))),
      h("tbody", {}, x.longest.map((t) => h("tr", {}, h("td", {}, t.name, h("span", { class: "sub" }, `${t.first}～${t.last}${t.ongoing ? "（現在還有）" : ""}${t.left_cens ? "；資料起點就有" : ""}`)),
        h("td", { class: "n" }, String(t.years)), h("td", { class: "n" }, t.value != null ? profUsd(t.value) : "—")))))))));
  const rows = x.years.filter((r) => r.vs != null).slice().reverse();
  c.body.append(h("h4", { class: "sub-h" }, "每年最大的新進與出清（年底比前一年底；疑似換代碼不算）"),
    h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-big" },
      h("thead", {}, h("tr", {}, h("th", {}, "年"), h("th", {}, "最大新進"), h("th", {}, "最大出清"), h("th", { class: "n" }, "換代碼"))),
      h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, String(r.year), r.not_q4 || r.pq4 ? h("span", { class: "sub" }, "含非第 4 季") : null),
        h("td", {}, r.big_new ? [r.big_new.name, h("span", { class: "sub" }, profUsd(r.big_new.value))] : "—"),
        h("td", {}, r.big_exit ? [r.big_exit.name, h("span", { class: "sub" }, `去年 ${profUsd(r.big_exit.value)}`)] : "—"),
        h("td", { class: "n" }, (r.recode || []).length ? String(r.recode.length) : "—")))))));
  return c.el;
}

function profChgTable(rows, kind) {
  if (!rows.length) return h("p", { class: "muted" }, "沒有");
  const val = (t) => (kind === "new" ? t.value : kind === "exit" ? -t.prev_value : t.delta);
  return h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-q" }, h("tbody", {}, rows.map((t) => h("tr", {},
    h("td", {}, t.name, t.split ? h("span", { class: "sub" }, `已調整 ${t.split >= 1 ? t.split : "1/" + Math.round(1 / t.split)} 倍分割`) : null),
    h("td", { class: "n" }, `${val(t) >= 0 ? "+" : "−"}${profUsd(Math.abs(val(t)))}`))))));
}
/* (d) 最新一季 */
function profQuarter(P, x) {
  const q = x.quarter;
  const c = card({ title: "最新一季持股", span: 12,
    sub: q ? `最新一份 13F：申報期間 ${q.report}（${q.filed} 申報，季末後約 45 天公布）；股票部位 ${profUsd(q.equity)}、${fmtNum(q.n_pos, 0)} 檔；申報總市值（含選擇權名目）${profUsd(q.total)}。` : null });
  if (!q) { c.body.append(h("p", { class: "empty" }, "快取裡沒有可以解析的最新申報。")); return c.el; }
  c.body.append(h("h4", { class: "sub-h" }, "前 20 大（股票與可轉債，不含選擇權）"), h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-top" },
    h("thead", {}, h("tr", {}, h("th", { class: "n" }, "#"), h("th", {}, "標的"), h("th", { class: "n" }, "市值"), h("th", { class: "n" }, "權重"), h("th", {}, "產業（粗分）"))),
    h("tbody", {}, q.top.map((t, i) => h("tr", {}, h("td", { class: "n" }, String(i + 1)), h("td", {}, t.name, t.prn ? h("span", { class: "sub" }, "債券／可轉債（PRN）") : null),
      h("td", { class: "n" }, profUsd(t.value)), h("td", { class: "n" }, profPct(t.weight, 1)), h("td", {}, t.sector)))))));
  // 選擇權
  if (q.opt_n.PUT || q.opt_n.CALL) {
    const ot = (kind) => h("div", {}, h("h4", { class: "sub-h" }, `${kind} 前 10（名目市值；共 ${q.opt_n[kind]} 檔、${profUsd(q.opt_total[kind])}）`),
      q.opts[kind].length ? h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-opt" }, h("tbody", {}, q.opts[kind].map((t) => h("tr", {}, h("td", {}, t.name),
        h("td", { class: "n" }, profUsd(t.value))))))) : h("p", { class: "muted" }, "沒有"));
    c.body.append(h("p", { class: "cs-warn prof-persist" }, h("b", {}, "選擇權："), "PUT 不一定是看空，可能是避險（例如持有股票同時買 PUT 保護）；CALL 也可能是賣出部位的另一邊。",
      "市值是標的股票的名目價值，不是權利金，也看不出買方或賣方。"), h("div", { class: "prof-two" }, ot("PUT"), ot("CALL")));
  } else c.body.append(h("p", { class: "note prof-tight" }, "這一季沒有申報選擇權部位。"));
  // 季對季
  if (q.prev_report) {
    c.body.append(h("h4", { class: "sub-h" }, `和上一份比：${q.prev_report} → ${q.report}${q.gap !== 1 ? `（相隔 ${q.gap} 季，快取裡沒有中間那一季）` : ""}`),
      h("p", { class: "cs-warn prof-persist" }, "季末對季末的快照：中間買賣看不到；量化與多經理人平台換手高，單季變化參考價值有限。金額＝股數變化 × 本季每股市值（已排除偵測到的分割），新進算本季市值、出清算上季市值。"),
      h("div", { class: "prof-four" }, [["add", "加碼"], ["cut", "減碼"], ["new", "新進"], ["exit", "出清"]].map(([k, zh]) =>
        h("div", {}, h("h4", { class: "sub-h" }, `${zh}前 ${q[k].length}（共 ${fmtNum(q.counts[k], 0)} 檔）`), profChgTable(q[k], k)))));
    if ((q.counts.unsure || 0) > 0) {
      c.body.append(h("h4", { class: "sub-h" }, `分割倍數不確定，不算買賣（${q.counts.unsure} 檔）`),
        h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-un" }, h("tbody", {}, (q.unsure || []).map((t) => h("tr", {},
          h("td", {}, t.name, h("span", { class: "sub" }, `股數比 ${fmtNum(t.ratio, 2)}；每股市值變化大到像分割，但股數比對不上分割倍數`)),
          h("td", { class: "n" }, profUsd(t.value))))))));
    }
    if (q.recode.length) {
      const rt = (rows) => h("div", { class: "tbl-wrap" }, h("table", { class: "data prof-rc" }, h("tbody", {}, rows.map((p) => h("tr", {},
        h("td", {}, `${p.old} → ${p.new}`, h("span", { class: "sub" }, `${p.cusip_old} → ${p.cusip_new}；${p.why}；股數比 ${fmtNum(p.ratio, 2)}`)),
        h("td", { class: "n" }, profUsd(p.value)))))));
      c.body.append(h("h4", { class: "sub-h" }, `疑似換代碼，不算買賣（${q.recode.length} 檔）`), rt(q.recode.slice(0, 8)),
        q.recode.length > 8 ? moreBox(`其餘 ${q.recode.length - 8} 檔`, rt(q.recode.slice(8))) : null);
    }
  }
  return c.el;
}

function profExtras(P, x) {
  const list = (window.PROF_EXTRA_SECTIONS || []).filter((s) => s && typeof s.render === "function")
    .slice().sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  return list.map((s) => {
    const c = card({ title: s.title || s.id || "其他", span: 12 });
    c.el.classList.add("prof-extra");
    c.el.dataset.extra = s.id || "";
    try {
      const node = s.render(c.body, { key: x.key, label: x.label, profile: x, site: P });
      if (node && node.nodeType) c.body.append(node);
    } catch (err) {
      c.body.replaceChildren(h("p", { class: "empty" }, `這一段繪製失敗：${err.message}`));
      console.warn(err);
    }
    return c.el;
  });
}

/* (e) 公開大事 */
function profEvents(P, x) {
  const K = x.know;
  const c = card({ title: "公開大事時間軸", span: 12, sub: "settings/knowledge/institutions.toml 的公開大事；每條附出處等級（高＝官方／法院／原始文件，中＝主要媒體，低＝轉載），查不到的標 UNVERIFIED。新聞報的年度報酬多半引知情人士，不是基金正式文件。" });
  if (!K || !K.events.length) { c.body.append(h("p", { class: "muted" }, "沒有資料。")); return c.el; }
  c.body.append(h("ol", { class: "prof-ev" }, K.events.map((e) => h("li", {}, h("b", { class: "ck-yr" }, e.year), h("span", {}, e.text),
    h("span", { class: "ck-meta" }, ...profSrc(e, "出處"))))));
  if (K.pending && K.pending.length) c.body.append(moreBox(`待查（UNVERIFIED，${K.pending.length} 條；沒有寫進上面）`, h("ul", { class: "hg-list" }, K.pending.map((p) => h("li", {}, p.text)))));
  return c.el;
}

function profPage(P, x) {
  return [profBrief(P, x), profHabits(P, x), profRegulars(P, x), profQuarter(P, x), ...profExtras(P, x), profEvents(P, x)];
}

TABS.profiles = lazyTab("profiles", (root) => {
  const P = GFD.profiles;
  if (!P || !P.institutions || !P.institutions.length) {
    root.replaceChildren(tabHead("機構檔案：10 家機構的投資習性與標的"),
      h("p", { class: "empty" }, "機構檔案還沒有資料（先跑 python3 -m gfd.inst13f --profiles，再 python3 gfd.py build）。"));
    return;
  }
  let key = store.get("prof:inst", P.institutions[0].key);
  if (!P.institutions.some((x) => x.key === key)) key = P.institutions[0].key;
  root.replaceChildren(tabHead("機構檔案：10 家機構的投資習性與標的",
    "習性數字全部由 SEC 13F 年度申報算出（gfd/inst13f_profiles.py），描述是固定門檻產生的；策略類型、四大市場格子與公開大事來自 settings/knowledge/institutions.toml（附出處等級）。",
    false, null, "選一家機構：先看一句話，再看 13F 美股多頭部位上的習性、常客標的、最新一季持股與公開大事。"));
  root.append(h("div", { class: "cs-warn prof-limits prof-persist" }, h("b", {}, "先看限制（會改變結論）："), h("ul", {}, P.limits.map((t) => h("li", {}, t)))));
  const chips = h("div", { class: "chips prof-inst", role: "group", "aria-label": "機構" });
  const page = h("div", { class: "grid prof-page" });
  const draw = () => {
    chips.replaceChildren(h("span", { class: "lab" }, "機構"), ...P.institutions.map((x) => h("button", { class: "chip", type: "button", "aria-pressed": String(x.key === key),
      onclick: () => { if (x.key === key) return; key = x.key; store.set("prof:inst", key); draw(); addToc(root); } }, x.label)));
    page.replaceChildren(...profPage(P, P.institutions.find((x) => x.key === key)));
  };
  root.append(chips, page);
  draw();
  root.append(h("p", { class: "note" }, `資料版本 ${P.version}、產出 ${P.built}。Markdown 全文：python3 -m gfd.inst13f --profiles --md。`));
});
