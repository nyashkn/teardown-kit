(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var K = window.SK || {};

  /* theme: the saved choice wins, else the system setting (the head script sets it before paint) */
  var tb = $("#theme");
  function paintTheme() { var d = document.documentElement.getAttribute("data-theme") === "dark"; if (tb) { tb.setAttribute("aria-pressed", d ? "true" : "false"); tb.textContent = d ? "Light" : "Dark"; } }
  if (tb) {
    tb.addEventListener("click", function () {
      var d = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", d);
      try { localStorage.setItem("tk-theme", d); } catch (e) { /* private mode */ }
      paintTheme();
    });
    paintTheme();
  }

  /* the tab bar wraps when it does not fit: everything stuck under it follows its height */
  var top_ = $(".top"), high_ = 40; // written only on a change: WebKit leaves the panes too tall after a no-op write
  if (top_ && window.ResizeObserver) new ResizeObserver(function () { var h = top_.offsetHeight; if (h !== high_) document.documentElement.style.setProperty("--top", (high_ = h) + "px"); }).observe(top_);

  /* a phone shows few tabs at once: keep the current one in view */
  var cur_ = $(".tabs a[aria-current]"); if (cur_ && cur_.scrollIntoView) { try { cur_.scrollIntoView({ inline: "center", block: "nearest" }); } catch (e) { /* old browser */ } }

  /* stamp hover text is written here, not in every tag */
  $$(".stamp").forEach(function (s) { var d = (K.stamps || {})[s.dataset.kind]; if (d) s.title = d[1]; });

  /* ---------------------------------------------------------------- drawer: [data-open="det-X"] shows the hidden section #det-X; the hash names it */
  var side = $("#side"), scrim = $("#scrim"), last = null, cur = null;
  function open(id, trig) {
    var d = document.getElementById(id); if (!d || !side || !d.classList.contains("det")) return false;
    $("#st").textContent = d.dataset.title || id; $("#sbody").innerHTML = d.innerHTML; $("#sbody").scrollTop = 0;
    $$(".stamp", side).forEach(function (s) { var x = (K.stamps || {})[s.dataset.kind]; if (x) s.title = x[1]; });
    side.classList.add("on"); scrim.classList.add("on"); side.setAttribute("aria-hidden", "false");
    $$("tr[data-open]").forEach(function (r) { if (r.dataset.open === id) r.setAttribute("aria-current", "true"); else r.removeAttribute("aria-current"); });
    cur = id; if (trig) last = trig; return true;
  }
  function shut() {
    if (!side) return; side.classList.remove("on"); scrim.classList.remove("on"); side.setAttribute("aria-hidden", "true"); cur = null;
    $$("tr[aria-current]").forEach(function (r) { r.removeAttribute("aria-current"); });
    if (location.hash) history.replaceState(null, "", location.pathname + location.search);
    if (last) { try { last.focus({ preventScroll: true }); } catch (e) { /* gone */ } }
  }
  if (side) {
    document.documentElement.classList.add("js");
    document.addEventListener("click", function (e) {
      var a = e.target.closest("[data-open]"); if (!a) return;
      var inner = e.target.closest("a, button");
      if (inner && !inner.hasAttribute("data-open")) return; /* a real link inside a row keeps its own behaviour */
      e.preventDefault(); var id = a.dataset.open;
      if (open(id, a.matches("tr") ? a.querySelector("a.rowlink") : a)) history.replaceState(null, "", "#" + id);
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && cur) shut(); });
    $("#sclose").addEventListener("click", shut); scrim.addEventListener("click", shut);
    var go = function () { var h = decodeURIComponent(location.hash.slice(1)); if (h && document.getElementById(h) && document.getElementById(h).classList.contains("det")) open(h); };
    window.addEventListener("hashchange", go); go();
  }

  /* ---------------------------------------------------------------- filters: [data-filterbar="<tbody id>"], buttons .fb[data-fkey][data-fval], select[data-fkey], a search box; rows carry data-row and space-separated tokens */
  $$("[data-filterbar]").forEach(function (bar) {
    var list = document.getElementById(bar.dataset.filterbar); if (!list) return;
    var rows = $$("[data-row]", list), cnt = $("[data-fcount]", bar), q = $("input[type=search]", bar), st = {};
    function apply() {
      var n = 0, term = q ? q.value.trim().toLowerCase() : "";
      rows.forEach(function (r) {
        var ok = Object.keys(st).every(function (k) { return st[k] === "all" || (r.dataset[k] || "").split(" ").indexOf(st[k]) > -1; }) && (!term || r.textContent.toLowerCase().indexOf(term) > -1);
        r.hidden = !ok; if (ok) n++;
      });
      if (cnt) cnt.textContent = n + " of " + rows.length;
    }
    $$(".fb[data-fkey]", bar).forEach(function (b) {
      if (b.getAttribute("aria-pressed") === "true") st[b.dataset.fkey] = b.dataset.fval;
      b.addEventListener("click", function () { st[b.dataset.fkey] = b.dataset.fval; $$('.fb[data-fkey="' + b.dataset.fkey + '"]', bar).forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); apply(); });
    });
    $$("select[data-fkey]", bar).forEach(function (s) { st[s.dataset.fkey] = s.value; s.addEventListener("change", function () { st[s.dataset.fkey] = s.value; apply(); }); });
    if (q) q.addEventListener("input", apply);
    apply();
  });

  /* ---------------------------------------------------------------- sorting: th[data-skey] buttons and a select[data-sortfor] (value "key:asc|desc") reorder the rows by their data-<key> */
  $$("table[data-sortable]").forEach(function (t) {
    var body = $("tbody", t), ths = $$("th[data-skey]", t), sel = $('select[data-sortfor="' + t.id + '"]');
    function sort(key, dir) {
      var rows = $$("tr[data-row]", body), num = ths.filter(function (h) { return h.dataset.skey === key; })[0];
      var isNum = !num || num.dataset.stype !== "text";
      rows.sort(function (a, b) {
        var x = a.dataset[key] || "", y = b.dataset[key] || "";
        var c = isNum ? parseFloat(x) - parseFloat(y) : x.localeCompare(y);
        return (dir === "asc" ? c : -c) || a.dataset.order - b.dataset.order;
      });
      rows.forEach(function (r) { body.appendChild(r); });
      ths.forEach(function (h) { if (h.dataset.skey === key) h.setAttribute("aria-sort", dir === "asc" ? "ascending" : "descending"); else h.removeAttribute("aria-sort"); });
      if (sel) sel.value = key + ":" + dir;
    }
    ths.forEach(function (h) {
      var b = $("button", h); if (!b) return;
      b.addEventListener("click", function () { var asc = h.getAttribute("aria-sort") === "descending"; sort(h.dataset.skey, asc ? "asc" : "desc"); });
    });
    if (sel) sel.addEventListener("change", function () { var p = sel.value.split(":"); sort(p[0], p[1]); });
  });
})();
