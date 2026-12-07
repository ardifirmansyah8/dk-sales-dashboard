// Renders /api/report. All numbers come from the Python side; this file only draws them.
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = { region: "", lang: "en", data: null };

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December"];
  // One blue ramp, light → dark: earlier months lighter, the latest month strongest.
  const LIGHT = ["#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96"];
  const DARK = ["#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#6aabf1", "#84b9f3", "#9dc8f7"];
  const darkMode = window.matchMedia("(prefers-color-scheme: dark)");

  // ---- helpers -------------------------------------------------------------
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;   // always textContent: names come from the CSV
    return n;
  }
  const minus = (v) => (v < 0 ? "−" : "");
  const rp = (v) => {
    const a = Math.abs(v);
    return a >= 1e9 ? `${minus(v)}Rp ${(a / 1e9).toFixed(2)} bn` : `${minus(v)}Rp ${(a / 1e6).toFixed(1)} mn`;
  };
  const rpFull = (v) => `${minus(v)}Rp ${Math.abs(v).toLocaleString("en-US")}`;
  const int = (v) => v.toLocaleString("en-US");
  const monthName = (ym) => MONTHS[Number(ym.slice(5, 7)) - 1];
  const monthShort = (ym) => monthName(ym).slice(0, 3);
  const periodLabel = (months) => {
    const a = months[0], b = months[months.length - 1];
    if (a === b) return `${monthName(a)} ${a.slice(0, 4)}`;
    if (a.slice(0, 4) === b.slice(0, 4)) return `${monthShort(a)}–${monthShort(b)} ${b.slice(0, 4)}`;
    return `${monthShort(a)} ${a.slice(0, 4)}–${monthShort(b)} ${b.slice(0, 4)}`;
  };

  function monthColors(n) {
    const ramp = darkMode.matches ? DARK : LIGHT;
    if (n === 1) return [ramp[4]];
    const [from, to] = n === 2 ? (darkMode.matches ? [1, 6] : [0, 4]) : [0, 8];
    return Array.from({ length: n }, (_, i) => ramp[Math.round(from + ((to - from) * i) / (n - 1))]);
  }

  function delta(pct) {
    const span = el("span", "delta");
    if (pct == null) {
      span.classList.add("flat");
      span.textContent = "no prior month";
      return span;
    }
    const up = pct >= 0;
    span.classList.add(up ? "up" : "down");
    span.textContent = `${up ? "▲" : "▼"} ${Math.abs(pct).toFixed(1)}%`;
    return span;
  }

  function niceTicks(max, count = 3) {
    const raw = max / count;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const top = Math.ceil(max / step) * step;
    const ticks = [];
    for (let v = 0; v <= top + step / 2; v += step) ticks.push(v);
    return ticks;
  }
  const tickLabel = (v) => {
    if (v === 0) return "0";
    const [n, unit] = v >= 1e9 ? [v / 1e9, "bn"] : [v / 1e6, "mn"];
    return `${Number(n.toFixed(1))} ${unit}`;
  };

  // ---- tooltip ---------------------------------------------------------------
  const tip = $("tip");
  function bindTip(node, value, label) {
    const show = (x, y) => {
      tip.replaceChildren(el("strong", null, value), el("span", null, label));
      tip.hidden = false;
      const w = tip.offsetWidth, h = tip.offsetHeight;
      let left = x + 14, top = y - h - 10;
      if (left + w > window.innerWidth - 8) left = x - w - 14;
      if (top < 8) top = y + 18;
      tip.style.left = `${left}px`;
      tip.style.top = `${top}px`;
    };
    const hide = () => { tip.hidden = true; };
    node.addEventListener("pointermove", (e) => show(e.clientX, e.clientY));
    node.addEventListener("pointerleave", hide);
    node.addEventListener("focus", () => {
      const r = node.getBoundingClientRect();
      const bar = node.firstChild.getBoundingClientRect();
      show(Math.max(bar.right, r.left + 20), r.top + r.height / 2);
    });
    node.addEventListener("blur", hide);
  }

  // ---- renderers -------------------------------------------------------------
  function renderHeader(d) {
    $("sub").textContent =
      `${periodLabel(d.months)} · ${int(d.rows_clean)} invoice lines from ${d.source} ` +
      `(${int(d.rows_raw)} before cleaning)`;
  }

  function renderRegions(d) {
    const sel = $("region");
    if (sel.options.length === 1) d.regions.forEach((r) => sel.append(new Option(r, r)));
    sel.value = d.region || "";
  }

  function tile(label, value, small, hero) {
    const t = el("div", hero ? "tile hero" : "tile");
    t.append(el("p", "label", label));
    const v = el("p", "value");
    if (value instanceof Node) v.append(value); else v.textContent = value;
    t.append(v);
    if (small) t.append(el("p", "small", small));
    return t;
  }

  function renderTiles(d) {
    const k = d.kpis, months = d.months;
    const last = months[months.length - 1], prev = months[months.length - 2];
    const tiles = [tile(`Net sales, ${periodLabel(months)}`, rp(k.net), rpFull(k.net), true)];
    if (prev) {
      tiles.push(tile(`${monthName(last)} vs ${monthName(prev)}`, delta(k.change_pct),
                      `${rp(k.by_month[last])} in ${monthName(last)}`));
    }
    tiles.push(tile("Invoices", int(k.invoices), `${int(k.cartons)} cartons`));
    tiles.push(tile("Outlets ordering", int(k.outlets_active), "at least one invoice"));
    tiles.push(tile("Returns", int(k.returns_count),
                    k.returns_count ? `${rp(k.returns_net)}, included in net sales` : "none"));
    $("tiles").replaceChildren(...tiles);
  }

  function renderLegends(d) {
    const colors = monthColors(d.months.length);
    document.querySelectorAll("[data-legend]").forEach((host) => {
      const items = d.months.map((m, i) => {
        const s = el("span");
        const sw = el("i");
        sw.style.background = colors[i];
        s.append(sw, document.createTextNode(`${monthName(m)}`));
        return s;
      });
      host.replaceChildren(...items);
    });
  }

  function barChart(host, rows, months, dimLabel) {
    const colors = monthColors(months.length);
    const max = Math.max(1, ...rows.flatMap((r) => months.map((m) => r.by_month[m])));
    const ticks = niceTicks(max);
    const top = ticks[ticks.length - 1];
    const changeLabel = months.length > 1 ? "Total · change" : "Total";

    const grid = el("div", "bars");
    grid.style.setProperty("--n", ticks.length - 1);
    grid.append(el("div", "bhead", dimLabel), el("div", "bhead"), el("div", "bhead num", changeLabel));

    rows.forEach((r) => {
      const name = el("div", "bname", r.name);
      name.title = r.name;
      const plot = el("div", "bplot");
      months.forEach((m, i) => {
        const v = r.by_month[m];
        const band = el("div", "band");
        band.tabIndex = 0;
        band.setAttribute("aria-label", `${r.name}, ${monthName(m)}: ${rpFull(v)}`);
        const bar = el("div", "bar");
        bar.style.width = `${(Math.max(0, v) / top) * 100}%`;
        bar.style.background = colors[i];
        band.append(bar);
        bindTip(band, rpFull(v), `${r.name} · ${monthName(m)} ${m.slice(0, 4)}`);
        plot.append(band);
      });
      const val = el("div", "bval");
      val.append(el("strong", null, rp(r.total)), delta(r.change_pct));
      grid.append(name, plot, val);
    });

    const axis = el("div", "baxis");
    ticks.forEach((t, i) => {
      const s = el("span", null, tickLabel(t));
      s.style.left = `${(i / (ticks.length - 1)) * 100}%`;
      axis.append(s);
    });
    grid.append(el("div"), axis, el("div"));
    host.replaceChildren(grid);
  }

  function dataTable(host, rows, months, dimLabel) {
    const table = el("table");
    const head = el("tr");
    [dimLabel, ...months.map(monthName), "Total", "Change"].forEach((h, i) => {
      const th = el("th", i ? "num" : null, h);
      th.scope = "col";
      head.append(th);
    });
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    rows.forEach((r) => {
      const tr = el("tr");
      tr.append(el("td", null, r.name));
      months.forEach((m) => tr.append(el("td", "num", rpFull(r.by_month[m]))));
      tr.append(el("td", "num", rpFull(r.total)));
      const c = el("td", "num");
      c.append(delta(r.change_pct));
      tr.append(c);
      tbody.append(tr);
    });
    table.append(thead, tbody);
    host.replaceChildren(table);
  }

  function renderCharts(d) {
    const area = d.by_area.dimension === "region" ? "Region" : "Branch";
    $("area-title").textContent = d.region ? `Net sales by branch, ${d.region}` : "Net sales by region";
    renderLegends(d);
    barChart($("area-chart"), d.by_area.rows, d.months, area);
    dataTable($("area-table"), d.by_area.rows, d.months, area);
    barChart($("brand-chart"), d.by_brand.rows, d.months, "Brand");
    dataTable($("brand-table"), d.by_brand.rows, d.months, "Brand");
  }

  function renderWeakest(d) {
    const n = d.weakest.length;
    $("weak-title").textContent = `${n} weakest outlet${n === 1 ? "" : "s"}${d.region ? ` in ${d.region}` : ""}`;
    $("weak-rule").textContent = d.weakest_rule;

    const table = $("weak");
    const head = el("tr");
    const cols = ["#", "Outlet", "Branch", "Net sales", ...d.months.map(monthShort), "vs type median", "Invoices", "Notes"];
    const numeric = new Set(["Net sales", ...d.months.map(monthShort), "vs type median", "Invoices"]);
    cols.forEach((c) => {
      const th = el("th", numeric.has(c) ? "num" : null, c);
      th.scope = "col";
      head.append(th);
    });
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    d.weakest.forEach((w) => {
      const tr = el("tr");
      tr.append(el("td", null, String(w.rank)));
      const name = el("td");
      name.append(el("span", "oname", w.name), el("span", "osub", `${w.outlet_id} · ${w.type}`));
      tr.append(name, el("td", null, w.branch), el("td", "num", rpFull(w.total)));
      d.months.forEach((m) => tr.append(el("td", "num", rpFull(w.by_month[m]))));
      tr.append(el("td", "num", w.vs_type_median_pct == null ? "–" : `${w.vs_type_median_pct}%`));
      tr.append(el("td", "num", int(w.invoices)));
      const notes = el("td");
      if (w.flags.length) {
        const ul = el("ul");
        w.flags.forEach((f) => ul.append(el("li", null, f.text)));
        notes.append(ul);
      } else {
        notes.textContent = "–";
      }
      tr.append(notes);
      tbody.append(tr);
    });
    table.replaceChildren(thead, tbody);
  }

  function renderSummary() {
    const text = state.data.summary[state.lang];
    $("summary").textContent = text;
    $("summary").lang = state.lang;
    $("count").textContent = `${int(text.length)} characters`;
    $("copy-status").textContent = "";
    document.querySelectorAll(".seg button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  }

  const KIND = { fixed: "Fixed", kept: "Kept", flagged: "Check", checked: "OK" };
  function renderQuality(d) {
    const items = d.quality.map((q) => {
      const li = el("li");
      li.append(el("span", `badge ${q.kind}`, KIND[q.kind] || q.kind));
      if (q.details.length) {
        const det = el("details");
        det.append(el("summary", null, q.title));
        const ul = el("ul");
        q.details.forEach((x) => ul.append(el("li", null, x)));
        det.append(ul);
        li.append(det);
      } else {
        li.append(el("span", null, q.title));
      }
      return li;
    });
    $("quality").replaceChildren(...items);
  }

  function render() {
    const d = state.data;
    renderHeader(d);
    renderRegions(d);
    renderTiles(d);
    renderCharts(d);
    renderWeakest(d);
    renderSummary();
    renderQuality(d);
  }

  // ---- data ------------------------------------------------------------------
  async function load() {
    $("main").setAttribute("aria-busy", "true");
    try {
      const q = state.region ? `?region=${encodeURIComponent(state.region)}` : "";
      const res = await fetch(`/api/report${q}`);
      const body = await res.json();
      if (!res.ok) throw new Error(body.error || res.statusText);
      state.data = body;
      $("error").hidden = true;
      render();
    } catch (err) {
      $("error").textContent = `Couldn’t load the report: ${err.message}. Is app.py still running?`;
      $("error").hidden = false;
    } finally {
      $("main").setAttribute("aria-busy", "false");
    }
  }

  // The region lives in the URL (#region=Jawa%20Barat), so a filtered view can be shared.
  const regionFromUrl = () => new URLSearchParams(location.hash.slice(1)).get("region") || "";
  $("region").addEventListener("change", (e) => {
    state.region = e.target.value;
    const hash = state.region ? `#region=${encodeURIComponent(state.region)}` : "";
    history.replaceState(null, "", `${location.pathname}${hash}`);
    load();
  });
  window.addEventListener("hashchange", () => { state.region = regionFromUrl(); load(); });
  document.querySelectorAll(".seg button").forEach((b) =>
    b.addEventListener("click", () => { state.lang = b.dataset.lang; renderSummary(); }));
  $("copy").addEventListener("click", async () => {
    const text = state.data ? state.data.summary[state.lang] : "";
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) { ok = false; }
    if (!ok) {
      const range = document.createRange();
      range.selectNodeContents($("summary"));
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    $("copy-status").textContent = ok ? "Copied. Paste it into Telegram." : "Text selected. Press Ctrl+C (Cmd+C on a Mac).";
  });
  darkMode.addEventListener("change", () => { if (state.data) renderCharts(state.data); });

  state.region = regionFromUrl();
  load();
})();
