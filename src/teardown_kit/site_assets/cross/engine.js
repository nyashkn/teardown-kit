/* The Re-weight engine: the formulas of teardown_kit/cross/analysis.py in the browser, so a ranking can be recomputed live and shared in the URL.
   It is inlined into the Re-weight page and run headless by `teardown-kit cross check` against the same page data, so it cannot drift from the scorer unnoticed.
   It knows no product, no job and no weight value: everything comes from the data blob (window.RWDATA). Every value it returns is OUR READ: a way of weighing
   the evidence, never new evidence. */
(function (root) {
  "use strict";
  var R2 = function (x) { return Number((x + 1e-9).toFixed(2)); };
  var clone = function (o) { return JSON.parse(JSON.stringify(o)); };
  var EFFORTS = ["S", "M", "L"];

  function deepMerge(a, b) {
    var out = clone(a);
    for (var k in b) {
      if (!Object.prototype.hasOwnProperty.call(b, k)) continue;
      out[k] = (b[k] && typeof b[k] === "object" && !Array.isArray(b[k]) && out[k] && typeof out[k] === "object" && !Array.isArray(out[k])) ? deepMerge(out[k], b[k]) : clone(b[k]);
    }
    return out;
  }

  function defaults(data) { return deepMerge(data.defaults, { job_override: {} }); }

  function get(o, path) {
    var p = path.split("."), v = o;
    for (var i = 0; i < p.length; i++) { if (v == null) return undefined; v = v[p[i]]; }
    return v;
  }

  function put(o, path, v) {
    var p = path.split("."), t = o;
    for (var i = 0; i < p.length - 1; i++) { if (!t[p[i]] || typeof t[p[i]] !== "object") t[p[i]] = {}; t = t[p[i]]; }
    t[p[p.length - 1]] = v;
  }

  /* the URL code of every control that has one: path -> code */
  function shorts(data) {
    var out = {};
    data.controls.forEach(function (c) { if (c.short) out[c.path] = c.short; });
    return out;
  }

  /* job id -> importance: a [job_override] value, else ((1 - pain_share) f + pain_share p) x the weight of its relevance; 0 mutes the job */
  function jobJ(w, data) {
    var out = {}, ov = w.job_override || {}, share = Number(w.job.pain_share);
    data.jobs.forEach(function (j) {
      var v = Object.prototype.hasOwnProperty.call(ov, j.id) ? Number(ov[j.id]) : ((1 - share) * j.f + share * j.p) * Number(w.job.r_weight[String(j.r)]);
      out[j.id] = R2(v);
    });
    return out;
  }

  /* J_item = the highest importance among the jobs + a breadth bonus per further job; a muted job counts for neither */
  function itemJ(jobIds, J, w) {
    var vals = jobIds.map(function (j) { return J[j]; }).filter(function (v) { return v > 0; }).sort(function (a, b) { return b - a; });
    if (!vals.length) return { J: 0, max: 0, bonus: 0 };
    var bonus = Math.min(Number(w.item.breadth_cap), Number(w.item.breadth_bonus) * (vals.length - 1));
    return { J: R2(vals[0] + bonus), max: vals[0], bonus: R2(bonus) };
  }

  /* value = J x E ** e_exponent x (1 + convergence_step x (k - 1)); effort divide scales it by M / effort */
  function itemValue(J, E, k, w) {
    return R2(J * Math.pow(E, Number(w.item.e_exponent)) * (1 + Number(w.item.convergence_step) * (k - 1)));
  }

  function withEffort(value, effort, w) {
    var ev = w.priority.effort_value;
    return w.item.effort_mode === "divide" ? R2(value * ev.M / ev[effort]) : value;
  }

  /* priority: 3 if fit total or a fit part is below its minimum; 1 if the value is high enough, fit is enough and (as-is) effort is not L; 2 above the lower threshold; else 3 */
  function priorityOf(fit, score, effort, w, data) {
    var pr = w.priority, below = fit.total < Number(pr.min_fit_p2);
    data.fit.forEach(function (k) { if (fit[k] < Number(pr.fit_min[k] || 0)) below = true; });
    if (below) return 3;
    if (score >= Number(pr.p1_value) && fit.total >= Number(pr.min_fit_p1) && !(w.item.effort_mode === "as-is" && effort === "L")) return 1;
    return score >= Number(pr.p2_value) ? 2 : 3;
  }

  function rowBreakdown(row, J, w, data) {
    var used = row.sources.filter(function (s) { return w.filter.products.indexOf(s.p) >= 0 && !(w.filter.exclude_derived && s.derived); });
    if (!used.length) return null;
    var prods = data.products.filter(function (p) { return used.some(function (s) { return s.p === p; }); });
    var seen = {}, claims = 0;
    used.forEach(function (s) { s.claims.forEach(function (c) { var key = s.p + ":" + c; if (!seen[key]) { seen[key] = 1; claims++; } }); });
    var parts = { any: 1, three_claims: claims >= 3 ? 1 : 0, third_party: used.some(function (s) { return s.tp; }) ? 1 : 0, two_products: prods.length >= 2 ? 1 : 0, observed_ui: used.some(function (s) { return s.obs; }) ? 1 : 0 };
    var E = parts.any + parts.three_claims + parts.third_party + parts.two_products + parts.observed_ui, k = prods.length;
    var it = itemJ(row.jobs, J, w), benefit = itemValue(it.J, E, k, w);
    return { row: row, used: used, prods: prods, claims: claims, parts: parts, E: E, k: k, J: it.J, max: it.max, bonus: it.bonus, benefit: benefit, score: withEffort(benefit, row.effort, w), C: R2(1 + Number(w.item.convergence_step) * (k - 1)) };
  }

  function rowHidden(b, w) {
    var f = w.filter;
    return (f.effort.indexOf(b.row.effort) < 0) || (f.only_third_party && !b.parts.third_party) || (f.only_observed_ui && !b.parts.observed_ui) || (f.lens && b.row.lens.indexOf(f.lens) < 0);
  }

  function rankRows(w, data) {
    var J = jobJ(w, data), order = w.view.order_by, ev = w.priority.effort_value, ignore = w.item.effort_mode === "ignore";
    var rows = [];
    data.rows.forEach(function (r) { var b = rowBreakdown(r, J, w, data); if (!b) return; b.priority = priorityOf(r.fit, b.score, r.effort, w, data); if (!rowHidden(b, w)) rows.push(b); });
    rows.sort(function (a, b) {
      if (order === "priority" && a.priority !== b.priority) return a.priority - b.priority;
      return (b.score - a.score) || (b.J - a.J) || (ignore ? 0 : ev[a.row.effort] - ev[b.row.effort]) || (a.row.id < b.row.id ? -1 : a.row.id > b.row.id ? 1 : 0);
    });
    rows.forEach(function (b, i) { b.rank = i + 1; });
    return rows;
  }

  /* the convergence label of a type: none, single, converged (the modal option is used by converged_k products and converged_share of those that show it), split or mixed */
  function convLabel(counts, seen, k, w) {
    var cv = w.convergence_label, n2 = Object.keys(counts).filter(function (o) { return counts[o] >= 2; }).length;
    return !seen ? "none" : seen === 1 ? "single" : (k >= Number(cv.converged_k) && k / seen >= Number(cv.converged_share)) ? "converged" : n2 >= 2 ? "split" : "mixed";
  }

  function typeRows(w, data) {
    var J = jobJ(w, data);
    return data.types.map(function (t) {
      var cells = t.cells.filter(function (c) { return w.filter.products.indexOf(c.p) >= 0; });
      if (!cells.length) return null;
      var counts = {}, n = 0, tp = 0, obs = 0;
      cells.forEach(function (c) {
        c.opts.filter(function (o, i) { return c.opts.indexOf(o) === i; }).forEach(function (o) { counts[o] = (counts[o] || 0) + 1; });
        n += c.n; tp = tp || c.tp; obs = obs || c.obs;
      });
      var k = Math.max.apply(null, Object.keys(counts).map(function (o) { return counts[o]; }).concat([0]));  /* the modal count: how many products make the same choice */
      var parts = { any: 1, three_decisions: n >= 3 ? 1 : 0, third_party: tp, two_products: cells.length >= 2 ? 1 : 0, observed_ui: obs };
      var E = parts.any + parts.three_decisions + parts.third_party + parts.two_products + parts.observed_ui;
      var it = itemJ(t.jobs, J, w), lens = {};
      cells.forEach(function (c) { c.lens.forEach(function (l) { lens[l] = 1; }); });
      var kk = Math.max(k, 1);
      return { type: t, cells: cells, products: cells.map(function (c) { return c.p; }), parts: parts, E: E, k: k, label: convLabel(counts, cells.length, k, w), J: it.J, max: it.max, bonus: it.bonus, C: R2(1 + Number(w.item.convergence_step) * (kk - 1)), value: itemValue(it.J, E, kk, w), lens: Object.keys(lens) };
    }).filter(function (t) {
      return t && !(w.filter.only_third_party && !t.parts.third_party) && !(w.filter.only_observed_ui && !t.parts.observed_ui) && !(w.filter.lens && t.lens.indexOf(w.filter.lens) < 0);
    });
  }

  function rankTypes(w, data) {
    var rows = typeRows(w, data);
    rows.sort(function (a, b) { return (b.value - a.value) || (a.type.id < b.type.id ? -1 : a.type.id > b.type.id ? 1 : 0); });
    rows.forEach(function (t, i) { t.rank = i + 1; });
    return rows;
  }

  function norm(v) { return Array.isArray(v) ? v.slice().sort() : v; }
  function sameValue(a, b) { return JSON.stringify(norm(a)) === JSON.stringify(norm(b)); }

  /* the controls that differ from the default */
  function changedPaths(w, data) {
    var d = defaults(data), out = [], S = shorts(data);
    Object.keys(S).forEach(function (p) { if (!sameValue(get(w, p), get(d, p))) out.push(p); });
    if (!sameValue(w.filter.products.slice().sort(), d.filter.products.slice().sort())) out.push("filter.products");
    if (!sameValue(w.filter.effort.slice().sort(), d.filter.effort.slice().sort())) out.push("filter.effort");
    if (w.filter.lens !== d.filter.lens) out.push("filter.lens");
    if (!sameValue(w.job_override || {}, d.job_override || {})) out.push("job_override");
    return out;
  }

  function diffGroups(w, data) {
    var changed = changedPaths(w, data);
    return data.groups.map(function (g) {
      var on = g.paths.filter(function (p) { return changed.indexOf(p) >= 0; });
      return { name: g.name, on: on.length > 0 };
    });
  }

  /* what moved a row: the score with one group of controls at its value and everything else at the default */
  function explain(w, data, id) {
    var d = defaults(data), row = data.rows.filter(function (r) { return r.id === id; })[0];
    if (!row) return null;
    var cur = rowBreakdown(row, jobJ(w, data), w, data);
    var groups = diffGroups(w, data).map(function (g) {
      if (!g.on) return { name: g.name, moved: false, value: null, delta: null, priority: null };
      var ww = clone(d);
      data.groups.filter(function (x) { return x.name === g.name; })[0].paths.forEach(function (p) { put(ww, p, clone(get(w, p))); });
      var b = rowBreakdown(row, jobJ(ww, data), ww, data);
      return { name: g.name, moved: true, value: b ? b.score : null, delta: b && cur ? R2(b.score - cur.score) : null, priority: b ? priorityOf(row.fit, b.score, row.effort, ww, data) : null };
    });
    if (cur) cur.priority = priorityOf(row.fit, cur.score, row.effort, w, data);
    return { row: row, now: cur, groups: groups, changed: changedPaths(w, data) };
  }

  /* the portfolio's weights.toml schema plus [job_override]; written so tomllib reads it back to the same values */
  var HEAD = { job: "# J = ((1 - pain_share) * f + pain_share * p) * r_weight   (pain_share 0.5 is the even mix (f + p) / 2)\n# A job's J can be replaced by hand in [job_override] below (0 mutes the job).",
    item: "# value = J_item * E_item ** e_exponent * C_item; C = 1 + convergence_step x (k - 1)\n# effort_mode: \"as-is\" (effort L blocks priority 1), \"divide\" (value x M / effort) or \"ignore\"",
    priority: "# priority: 3 if fit total or a fit part is below its minimum; 1 if value >= p1_value, fit >= min_fit_p1 and (as-is) effort is not L; 2 if value >= p2_value; else 3",
    convergence_label: "# grid rows: converged when the modal option has >= converged_k products and >= converged_share of those that show the row",
    view: "# order_by: \"value\" or \"priority\" (priority 1 first, then 2, then 3, each by value)", filter: "# products and exclude_derived rescore a row on fewer sources; the other filters hide rows" };
  var SECTIONS = ["job", "item", "priority", "convergence_label", "view", "filter"];

  function tomlValue(v) {
    if (typeof v === "boolean") return v ? "true" : "false";
    if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(R2(v));
    if (Array.isArray(v)) return "[" + v.map(tomlValue).join(", ") + "]";
    if (v && typeof v === "object") return "{" + Object.keys(v).map(function (k) { return tomlKey(k) + " = " + tomlValue(v[k]); }).join(", ") + "}";
    return '"' + String(v).replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n") + '"';
  }
  function tomlKey(k) { return /^[A-Za-z0-9_-]+$/.test(k) ? k : '"' + k + '"'; }

  function toTOML(w) {
    var L = ["# Weights from the Re-weight page.", "# Read by: teardown-kit cross score --weights <this file> --print",
      "# The schema is the portfolio's weights.toml plus [job_override] (a job id and the importance that replaces its computed J; 0 mutes it). All scores are OUR READ.", ""];
    SECTIONS.forEach(function (sec) {
      L.push("[" + sec + "]", HEAD[sec]);
      Object.keys(w[sec] || {}).forEach(function (k) { L.push(tomlKey(k) + " = " + tomlValue(w[sec][k])); });
      L.push("");
    });
    L.push("[job_override]", "# a job id and the importance that replaces its computed J (0 to 5; 0 mutes the job)");
    var ov = w.job_override || {};
    Object.keys(ov).sort().forEach(function (k) { L.push(tomlKey(k) + " = " + tomlValue(ov[k])); });
    return L.join("\n") + "\n";
  }

  /* the URL hash: only the values that differ from the default, so a default link stays clean */
  function encode(w, mode, data) {
    var d = defaults(data), parts = [], S = shorts(data);
    if (mode === "types") parts.push("v=types");
    Object.keys(S).forEach(function (p) { var v = get(w, p); if (!sameValue(v, get(d, p))) parts.push(S[p] + "=" + encodeURIComponent(typeof v === "boolean" ? (v ? "1" : "0") : String(v))); });
    if (!sameValue(w.filter.products.slice().sort(), d.filter.products.slice().sort())) parts.push("pr=" + w.filter.products.join(","));
    if (!sameValue(w.filter.effort.slice().sort(), d.filter.effort.slice().sort())) parts.push("ef=" + w.filter.effort.join(","));
    if (w.filter.lens) parts.push("ln=" + encodeURIComponent(w.filter.lens));
    var ov = w.job_override || {}, ks = Object.keys(ov).sort();
    if (ks.length) parts.push("j=" + ks.map(function (k) { return k + ":" + R2(ov[k]); }).join(","));
    return parts.join("&");
  }

  function decode(hash, data) {
    var w = defaults(data), mode = "rows", S = shorts(data);
    (hash || "").replace(/^#/, "").split("&").forEach(function (kv) {
      if (!kv) return;
      var i = kv.indexOf("="), k = i < 0 ? kv : kv.slice(0, i), v = i < 0 ? "" : decodeURIComponent(kv.slice(i + 1));
      if (k === "v") { mode = v === "types" ? "types" : "rows"; return; }
      if (k === "pr") { w.filter.products = v.split(",").filter(function (p) { return data.products.indexOf(p) >= 0; }); return; }
      if (k === "ef") { w.filter.effort = v.split(",").filter(function (p) { return EFFORTS.indexOf(p) >= 0; }); return; }
      if (k === "ln") { w.filter.lens = v; return; }
      if (k === "j") {
        w.job_override = {};
        v.split(",").forEach(function (pair) { var p = pair.split(":"); if (p.length === 2) { var n = Number(p[1]); if (isFinite(n)) w.job_override[p[0]] = Math.max(0, Math.min(5, R2(n))); } });
        return;
      }
      var path = null;
      Object.keys(S).forEach(function (p) { if (S[p] === k) path = p; });
      if (!path) return;
      var cur = get(w, path);
      if (typeof cur === "boolean") put(w, path, v === "1" || v === "true");
      else if (typeof cur === "number") { var n = Number(v); if (isFinite(n)) put(w, path, clamp(path, n, data)); }
      else put(w, path, v);
    });
    return { weights: w, mode: mode };
  }

  function clamp(path, n, data) {
    var spec = data.controls.filter(function (c) { return c.path === path; })[0];
    if (!spec || spec.min === undefined) return n;
    return Math.min(spec.max, Math.max(spec.min, R2(n)));
  }

  /* compare only the keys the controls own, so a preset that lists a subset still matches the state it produces */
  function ownState(w, data) {
    var o = {}, S = shorts(data);
    Object.keys(S).forEach(function (p) { o[p] = get(w, p); });
    o["filter.products"] = norm(w.filter.products);
    o["filter.effort"] = norm(w.filter.effort);
    o["filter.lens"] = w.filter.lens;
    o.job_override = w.job_override || {};
    return o;
  }

  function summary(w, mode, data) {
    var ch = changedPaths(w, data), mine = JSON.stringify(ownState(w, data));
    return { changed: ch, preset: data.presets.filter(function (p) { return p.id !== "default" && ch.length && JSON.stringify(ownState(deepMerge(defaults(data), deepMerge(p.weights, { job_override: p.job_override })), data)) === mine; })[0] || null };
  }

  root.RW = { R2: R2, deepMerge: deepMerge, defaults: defaults, get: get, put: put, clamp: clamp, jobJ: jobJ, itemJ: itemJ, itemValue: itemValue, withEffort: withEffort,
    priorityOf: priorityOf, rowBreakdown: rowBreakdown, rankRows: rankRows, typeRows: typeRows, rankTypes: rankTypes, explain: explain, changedPaths: changedPaths, toTOML: toTOML, encode: encode, decode: decode, summary: summary };
})(typeof window !== "undefined" ? window : globalThis);
