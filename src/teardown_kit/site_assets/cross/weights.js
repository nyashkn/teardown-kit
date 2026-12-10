/* The Re-weight page: controls in, ranking out. The formulas live in engine.js (window.RW); this file only reads the controls, calls the engine and draws.
   Nothing leaves the page: the data is inlined, the downloads are made in the browser, and the URL hash holds the state. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var RW = window.RW, DATA = window.RWDATA, fmt = function (n) { return RW.R2(n).toFixed(2).replace(/\.?0+$/, "") || "0"; };
  var state, mode = "rows", openId = null, openTrigger = null;
  var rankRows, rankTypes;

  function current() { return (mode === "rows" ? rankRows : rankTypes)(); }

  function chipText(path) {
    var v = RW.get(state, path), c = DATA.controls.filter(function (x) { return x.path === path; })[0];
    if (path === "job_override") {
      var ov = state.job_override || {}, ks = Object.keys(ov).sort();
      if (!ks.length) return "";
      var n = ks.filter(function (k) { return Number(ov[k]) > 0; }).length, muted = ks.length - n;
      return "Job importance: " + n + (n === 1 ? " job" : " jobs") + (muted ? ", " + muted + " muted" : "");
    }
    if (typeof v === "boolean") return (c ? c.label : path) + ": " + (v ? "on" : "off");
    if (Array.isArray(v)) return (c ? c.label : path) + ": " + v.join(", ");
    if (v === "") return "";
    return (c ? c.label : path) + ": " + (typeof v === "number" ? fmt(v) : v);
  }

  function reset(path) {
    if (path === "job_override") { state.job_override = {}; return; }
    RW.put(state, path, JSON.parse(JSON.stringify(RW.get(RW.defaults(DATA), path))));
  }

  function changedChips() {
    var box = $("#changed"), list = RW.changedPaths(state, DATA);
    box.innerHTML = list.length ? list.map(function (p) {
      var label = chipText(p);
      return label ? '<button class="tag xchip" type="button" data-reset="' + p + '" title="Reset this control">' + label + ' &times;</button>' : "";
    }).join("") : '<span class="muted small">Every control is at its default.</span>';

    $$("[data-reset]", box).forEach(function (b) { b.addEventListener("click", function () { reset(b.dataset.reset); render(); }); });
  }

  function renderControls() {
    var d = RW.defaults(DATA), J = RW.jobJ(state, DATA);
    $$("[data-ctl]").forEach(function (el) {
      var p = el.dataset.ctl, v = RW.get(state, p), def = RW.get(d, p);
      if (el.type === "checkbox") el.checked = !!v;
      else if (el.tagName === "SELECT") el.value = String(v);
      else el.value = typeof v === "number" ? fmt(v) : v;
      var lab = el.closest(".ctl"), out = lab && $(".cur", lab);
      if (out && typeof v === "number") out.textContent = fmt(v);
      if (lab) lab.classList.toggle("moved", JSON.stringify(v) !== JSON.stringify(def));
      var rb = lab && $(".rst", lab);
      if (rb) rb.disabled = JSON.stringify(v) === JSON.stringify(def);
    });
    $$("[data-job]").forEach(function (tr) {
      var jid = tr.dataset.job, ov = Object.prototype.hasOwnProperty.call(state.job_override, jid), muted = ov && Number(state.job_override[jid]) === 0;
      var val = ov ? Number(state.job_override[jid]) : J[jid];
      var sl = $("input[type=range]", tr), num = $("input[type=number]", tr), mute = $(".mute input", tr), rb = $(".jrst", tr);
      sl.value = fmt(val); num.value = fmt(val);
      sl.disabled = muted; num.disabled = muted; mute.checked = muted;
      tr.classList.toggle("muted", muted); tr.classList.toggle("over", ov && !muted);
      $(".jval", tr).textContent = fmt(val);
      $(".jdef", tr).textContent = "default " + fmt(DATA.jobs.filter(function (j) { return j.id === jid; })[0].J);
      rb.disabled = !ov;
    });
    var pres = RW.summary(state, mode, DATA).preset;
    $$("[data-preset]").forEach(function (b) { b.setAttribute("aria-pressed", pres && pres.id === b.dataset.preset ? "true" : "false"); });
    $$("[data-mode]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.mode === mode ? "true" : "false"); });
    $("#presetnote").textContent = pres ? pres.name + ": " + pres.blurb : "Edited from a preset or from the default.";
    changedChips();
    document.body.classList.toggle("types", mode === "types");
  }

  function rowHTML(b, max) {
    var r = b.row, was = r.default, dv = RW.R2(b.score - was.value), dRank = was.rank - b.rank;
    var move = dRank > 0 ? '<span class="up">▲ ' + dRank + "</span>" : dRank < 0 ? '<span class="dn">▼ ' + -dRank + "</span>" : '<span class="same">=</span>';
    return '<tr id="x-' + r.id + '" data-row data-id="' + r.id + '" data-order="' + b.rank + '" data-value="' + b.score + '" data-pr="' + b.priority + '">' +
      '<td class="n">' + b.rank + "</td><td class=\"n was\">" + was.rank + '</td><td class="mv">' + move + "</td><td><span class=\"id\">" + r.id + "</span></td>" +
      '<th scope="row"><a class="rowlink" href="#x-' + r.id + '">' + r.title + "</a></th>" +
      '<td class="n"><button class="val" type="button" data-x="' + r.id + '" aria-label="Breakdown of ' + r.id + '">' + fmt(b.score) + "</button>" + (dv ? '<span class="was"> was ' + fmt(was.value) + "</span>" : "") + "</td>" +
      '<td><span class="pr pr' + b.priority + '">P' + b.priority + "</span>" + (was.priority !== b.priority ? '<span class="was"> was P' + was.priority + "</span>" : "") + "</td>" +
      '<td class="jobs">' + r.jobs.join(" ") + '</td><td class="n eff">' + r.effort + "</td></tr>";
  }

  function typeHTML(t) {
    var was = t.type.default, dRank = was.rank - t.rank;
    var move = dRank > 0 ? '<span class="up">▲ ' + dRank + "</span>" : dRank < 0 ? '<span class="dn">▼ ' + -dRank + "</span>" : '<span class="same">=</span>';
    return '<tr id="x-' + t.type.id + '" data-row data-id="' + t.type.id + '" data-order="' + t.rank + '" data-value="' + t.value + '">' +
      '<td class="n">' + t.rank + "</td><td class=\"n was\">" + was.rank + '</td><td class="mv">' + move + "</td><td><span class=\"id\">" + t.type.id + "</span></td>" +
      '<th scope="row"><a class="rowlink" href="#x-' + t.type.id + '">' + t.type.name + "</a></th>" +
      '<td class="n"><button class="val" type="button" data-x="' + t.type.id + '">' + fmt(t.value) + "</button></td>" +
      '<td><span class="cv cv-' + t.label + '">' + t.k + " of " + t.products.length + "</span></td>" +
      '<td class="jobs">' + t.type.jobs.join(" ") + '</td><td class="n eff">' + t.E + "/5</td></tr>";
  }

  function render() {
    var rows = current(), top10 = rows.slice(0, 10);
    $("#tbody").innerHTML = mode === "rows" ? rows.map(function (b) { return rowHTML(b); }).join("") : rows.map(typeHTML).join("");
    var strip = top10.map(function (b, i) {
      var id = mode === "rows" ? b.row.id : b.type.id, was = mode === "rows" ? b.row.default.rank : b.type.default.rank;
      return '<li class="' + (was > 10 ? "entered" : "") + '"><span class="n">' + (i + 1) + '</span> <a class="id" href="#x-' + id + '">' + id + "</a> " + (was > 10 ? '<span class="badge">new</span>' : "") + "</li>";
    }).join("");
    var topIds = top10.map(function (b) { return mode === "rows" ? b.row.id : b.type.id; });
    var left = (mode === "rows" ? DATA.rows : DATA.types).filter(function (x) { return x.default.rank <= 10 && topIds.indexOf(x.id) < 0; });
    $("#strip").innerHTML = strip + (left.length ? '<li class="left"><span class="muted">left the top 10:</span> ' + left.map(function (x) { return x.id + " (now " + (rows.filter(function (b) { return (b.row || b.type).id === x.id; })[0] || { rank: "-" }).rank + ")"; }).join(", ") + "</li>" : "");
    var moved = rows.filter(function (b) { var x = b.row || b.type; return x.default.rank !== b.rank; }).length;
    var up = rows.filter(function (b) { var x = b.row || b.type; return b.rank < x.default.rank; }).length;
    $("#status").textContent = rows.length + (mode === "rows" ? " rows" : " types") + " shown, " + moved + " moved (" + up + " up), " + (left.length ? left.length + " left the top 10" : "top 10 unchanged") + ".";
    var h = RW.encode(state, mode, DATA);
    try { history.replaceState(null, "", location.pathname + location.search + (h ? "#" + h : "")); } catch (e) { /* a file URL may refuse */ }
    renderControls();
    if (openId) { var tr = $('tr[data-id="' + openId + '"]'); if (tr) { openTrigger = $(".val", tr); fill(openId); } else close(); }
    applySearch();
  }

  function fill(id) {
    var e = mode === "rows" ? RW.explain(state, DATA, id) : null, box = $("#xbody");
    if (mode === "types") {
      var t = current().filter(function (x) { return x.type.id === id; })[0];
      if (!t) return close();
      box.innerHTML = '<h3>' + t.type.id + " " + t.type.name + "</h3>" +
        '<p class="formula">value = J x E x C = ' + fmt(t.J) + " x " + t.E + " x " + fmt(t.C) + " = <b>" + fmt(t.value) + "</b></p>" +
        '<p class="small">J = highest job importance ' + fmt(t.max) + " + breadth " + fmt(t.bonus) + ". E = " + Object.keys(t.parts).filter(function (k) { return t.parts[k]; }).join(" + ") + ". C = 1 + " + fmt(state.item.convergence_step) + " x (k - 1), k = " + t.k + " products making the modal choice.</p>" +
        '<p class="small muted">Lens terms: ' + (t.lens.length ? t.lens.join("; ") : "none") + "</p>" + '<p class="small">' + stamp("read") + "</p>";
      return;
    }
    if (!e || !e.now) { box.innerHTML = '<p class="small">This row is not shown under these settings.</p>'; return; }
    var n = e.now, r = e.row, g = e.groups.filter(function (x) { return x.moved; });
    var parts = Object.keys(n.parts).filter(function (k) { return n.parts[k]; }).map(function (k) { return DATA.e_row[k] || k; });
    box.innerHTML = "<h3>" + r.id + " " + r.title + "</h3>" +
      '<p class="formula">value = J x E<sup>' + fmt(state.item.e_exponent) + "</sup> x C = " + fmt(n.J) + " x " + n.E + " x " + fmt(n.C) + " = " + fmt(n.benefit) +
      (state.item.effort_mode === "divide" ? " &rarr; x M / " + r.effort + " = <b>" + fmt(n.score) + "</b>" : " = <b>" + fmt(n.score) + "</b>") + "</p>" +
      '<p class="small">J = highest job importance ' + fmt(n.max) + " + breadth " + fmt(n.bonus) + " (" + r.jobs.length + " jobs). E = " + n.E + " of 5: " + parts.join(", ") + ". C = 1 + " + fmt(state.item.convergence_step) + " x (k - 1), k = " + n.k + " products with a source.</p>" +
      '<p class="small">Priority P' + (e.now ? e.now.priority : r.priority) + " (was P" + r.default.priority + ")" + (DATA.fit_max ? ": fit " + r.fit.total + "/" + DATA.fit_max + ", value " : ": value ") + fmt(n.score) + " against P1 " + fmt(state.priority.p1_value) + " and P2 " + fmt(state.priority.p2_value) + ".</p>" +
      "<h4>What moved it</h4><ul class=\"small\">" + (g.length ? g.map(function (x) { return "<li>" + x.name + ": value " + (x.value === null ? "not shown" : fmt(x.value)) + (x.delta ? " (" + (x.delta > 0 ? "+" : "") + fmt(x.delta) + ")" : "") + (x.priority && x.priority !== n.priority ? ", P" + x.priority : "") + "</li>"; }).join("") : "<li>Nothing: every control is at its default.</li>") + "</ul>" +
      '<p class="small">' + stamp("read") + " The score is a way of weighing the evidence, not a measurement.</p>";
  }

  function stamp(kind) { return '<span class="stamp s-' + kind + '" data-kind="' + kind + '">' + ((window.SK.stamps[kind] || [kind])[0]) + "</span>"; }

  function open(id, trig) {
    openId = id; openTrigger = trig; fill(id);
    var pop = $("#x"), r = trig.getBoundingClientRect();
    pop.hidden = false;
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.min(window.innerWidth - w - 8, Math.max(8, r.right - w));
    var top = r.bottom + 6; if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
    pop.style.left = left + "px"; pop.style.top = top + "px";
    trig.setAttribute("aria-expanded", "true");
  }
  function close() {
    if (openTrigger) openTrigger.setAttribute("aria-expanded", "false");
    openId = null; openTrigger = null; $("#x").hidden = true;
  }

  function applySearch() {
    var q = ($("#search").value || "").trim().toLowerCase(), n = 0;
    $$("#tbody tr[data-row]").forEach(function (tr) { var ok = !q || tr.textContent.toLowerCase().indexOf(q) >= 0; tr.hidden = !ok; if (ok) n++; });
    if (q) $("#status").textContent = n + " of " + $$("#tbody tr[data-row]").length + " rows match '" + q + "'.";
  }

  function init() {
    var dec = RW.decode(location.hash, DATA);
    state = dec.weights; mode = dec.mode;
    rankRows = function () { return RW.rankRows(state, DATA); };
    rankTypes = function () { return RW.rankTypes(state, DATA); };
    /* a number or range control */
    $$("[data-ctl]").forEach(function (el) {
      var p = el.dataset.ctl;
      var set = function (v, rerender) { RW.put(state, p, v); if (rerender) render(); };
      el.addEventListener("input", function () {
        if (el.type === "range") set(RW.clamp(p, Number(el.value), DATA), true);
      });
      el.addEventListener("change", function () {
        if (el.type === "checkbox") set(el.checked, true);
        else if (el.tagName === "SELECT") set(isNaN(Number(el.value)) || el.value === "" ? el.value : Number(el.value), true);
        else if (el.type === "number") set(RW.clamp(p, Number(el.value), DATA), true);
      });
    });
    $$("[data-rst]").forEach(function (b) { b.addEventListener("click", function () { reset(b.dataset.rst); render(); }); });
    /* per job */
    $$("[data-job]").forEach(function (tr) {
      var jid = tr.dataset.job;
      var set = function (v) { state.job_override[jid] = RW.R2(Math.max(0, Math.min(5, v))); render(); };
      var sl = $("input[type=range]", tr), num = $("input[type=number]", tr);
      sl.addEventListener("input", function () { set(Number(sl.value)); });
      num.addEventListener("change", function () { set(Number(num.value)); });
      $(".mute input", tr).addEventListener("change", function (e) {
        if (e.target.checked) state.job_override[jid] = 0;
        else if (Number(state.job_override[jid]) === 0) delete state.job_override[jid];
        render();
      });
      $(".jrst", tr).addEventListener("click", function () { delete state.job_override[jid]; render(); });
    });
    $("#jsearch").addEventListener("input", function () {
      var q = $("#jsearch").value.trim().toLowerCase(), n = 0;
      $$("[data-job]").forEach(function (tr) { var ok = !q || tr.dataset.actor.indexOf(q) >= 0 || tr.dataset.job.toLowerCase().indexOf(q) >= 0 || tr.textContent.toLowerCase().indexOf(q) >= 0; tr.hidden = !ok; if (ok) n++; });
      $("#jcount").textContent = n + " of " + DATA.jobs.length;
    });
    /* products, effort, lens */
    $$('input[data-fp]').forEach(function (el) { el.addEventListener("change", function () {
      state.filter.products = $$('input[data-fp]').filter(function (x) { return x.checked; }).map(function (x) { return x.dataset.fp; });
      render();
    }); });
    $$('input[data-fe]').forEach(function (el) { el.addEventListener("change", function () {
      state.filter.effort = $$('input[data-fe]').filter(function (x) { return x.checked; }).map(function (x) { return x.dataset.fe; });
      render();
    }); });
    $("#lens").addEventListener("change", function () { state.filter.lens = $("#lens").value; render(); });
    /* presets and mode */
    $$("[data-preset]").forEach(function (b) { b.addEventListener("click", function () {
      var p = DATA.presets.filter(function (x) { return x.id === b.dataset.preset; })[0];
      state = RW.deepMerge(p.weights, { job_override: p.job_override });
      render();
    }); });
    $$("[data-mode]").forEach(function (b) { b.addEventListener("click", function () { mode = b.dataset.mode; close(); render(); }); });
    $("#search").addEventListener("input", applySearch);
    /* downloads, link, reset */
    function download(name, text, type) {
      var a = document.createElement("a"), url = URL.createObjectURL(new Blob([text], { type: type || "text/plain" }));
      a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }
    $("#dl-toml").addEventListener("click", function () { download("weights.toml", RW.toTOML(state), "application/toml"); });
    $("#dl-json").addEventListener("click", function () {
      var rows = RW.rankRows(state, DATA).map(function (b) { return { rank: b.rank, id: b.row.id, value: b.score, priority: b.priority, default_rank: b.row.default.rank, J: b.J, E: b.E, C: b.C, k: b.k, effort: b.row.effort, fit: b.row.fit.total }; });
      var types = RW.rankTypes(state, DATA).map(function (t) { return { rank: t.rank, id: t.type.id, value: t.value, J: t.J, E: t.E, C: t.C, k: t.k, default_rank: t.type.default.rank }; });
      download("ranking.json", JSON.stringify({ note: "A ranking under chosen weights, not a measurement: OUR READ. No external demand data was used.", weights: state, weights_toml: RW.toTOML(state), mode: mode, ranking: rows, types: types }, null, 1), "application/json");
    });
    $("#copy").addEventListener("click", function () {
      var h = RW.encode(state, mode, DATA), url = location.href.split("#")[0] + (h ? "#" + h : "");
      var done = function () { $("#copy").textContent = "Copied"; setTimeout(function () { $("#copy").textContent = "Copy link"; }, 1400); };
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, function () { window.prompt("Copy this link", url); });
      else window.prompt("Copy this link", url);
    });
    $("#reset").addEventListener("click", function () { state = RW.defaults(DATA); mode = "rows"; close(); render(); });
    $("#ctlbtn").addEventListener("click", function () { var on = document.body.classList.toggle("showctl"); $("#ctlbtn").setAttribute("aria-expanded", on ? "true" : "false"); });
    /* the breakdown popover */
    $("#tbody").addEventListener("click", function (e) {
      var b = e.target.closest(".val"); if (!b) return;
      e.preventDefault();
      if (openId === b.dataset.x) return close();
      open(b.dataset.x, b);
    });
    document.addEventListener("click", function (e) {
      if (openId && !e.target.closest("#x") && !e.target.closest(".val")) close();
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && openId) close(); });
    window.addEventListener("resize", function () { if (openId && openTrigger) open(openId, openTrigger); });
    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
