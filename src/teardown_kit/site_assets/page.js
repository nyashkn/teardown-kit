(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var K = window.SK || {};
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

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

  /* open every details around whatever the hash points at */
  function reveal() {
    var h = decodeURIComponent(location.hash.slice(1)); if (!h) return;
    var t = document.getElementById(h); if (!t) return;
    for (var p = t; p && p !== document.body; p = p.parentElement) { if (p.tagName === "DETAILS") p.open = true; }
  }

  /* stamps and chips: hover text is written here, not in every tag */
  $$(".stamp").forEach(function (s) { var d = (K.stamps || {})[s.dataset.kind]; if (d) s.title = d[1]; });
  $$("a.chip[data-ev]").forEach(function (c) { var e = window.EV && window.EV[c.dataset.ev]; c.title = c.dataset.ev + (e ? ", " + ((K.origin || {})[e[2]] || "") : ""); });
  $$("figure.pick").forEach(function (f) { var t = (K.picks || {})[f.dataset.pick]; if (t) f.title = t; });

  /* ---------------------------------------------------------------- enlarge a screen; Previous and Next step through the visible figures of the nearest [data-zoomset] */
  var dlg = $("#zoom"), zset = [], zix = 0;
  function showZ(i) {
    var f = zset[i]; if (!f) return; zix = i;
    var img = $("img", f), wrap = document.createElement("span"), im = document.createElement("img");
    wrap.className = "wrapz"; im.src = img.currentSrc || img.src; im.alt = img.alt; wrap.appendChild(im);
    if (f.dataset.box) { var b = f.dataset.box.split(","); var o = document.createElement("span"); o.className = "bx"; o.style.cssText = "left:" + b[0] + "%;top:" + b[1] + "%;width:" + b[2] + "%;height:" + b[3] + "%"; wrap.appendChild(o); }
    $("#zoomimg").replaceChildren(wrap);
    var st = $(".stamp", f); $("#zstamp").innerHTML = st ? st.outerHTML : "";
    $("#zcap").textContent = f.dataset.zcap || ($(".cap", f) || {}).textContent || "";
    var u = f.dataset.src || "", l = f.dataset.srcl || u.replace(/^https?:\/\//, "");
    var pk = f.dataset.pick;
    $("#zprov").innerHTML = (pk ? esc((K.picks || {})[pk] || "") : 'Source: <a href="' + esc(u) + '" target="_blank" rel="noopener">' + esc(l) + "</a> \u00b7 " + esc((K.note || {})[f.dataset.origin] || "")) + (f.dataset.zwhy ? "<br>" + esc(f.dataset.zwhy) : "");
    var full = $("#zoomfull"); full.href = u || "#"; full.hidden = !u; full.textContent = pk ? "Watch on YouTube" : "Open the source";
    $("#zpos").textContent = zset.length > 1 ? (i + 1) + " of " + zset.length : "";
    $("#zprev").hidden = $("#znext").hidden = zset.length < 2;
  }
  function stepZ(d) { if (zset.length > 1) showZ((zix + d + zset.length) % zset.length); }
  if (dlg && dlg.showModal) {
    document.addEventListener("click", function (e) {
      var z = e.target.closest(".zoom, .ctx");
      if (z) {
        var fg = z.closest("figure"), scope = fg.closest("[data-zoomset]") || fg.parentElement;
        zset = $$("figure.shot", scope).filter(function (f) { return !f.closest("[hidden]") && $(".zoom, .ctx", f); });
        showZ(Math.max(0, zset.indexOf(fg))); dlg.showModal();
      } else if (e.target === dlg || e.target.id === "zclose") dlg.close();
      else if (e.target.id === "zprev") stepZ(-1);
      else if (e.target.id === "znext") stepZ(1);
    });
    document.addEventListener("keydown", function (e) { if (dlg.open) { if (e.key === "ArrowRight") stepZ(1); else if (e.key === "ArrowLeft") stepZ(-1); } });
  }

  /* ---------------------------------------------------------------- a claim chip opens its quote in a side panel (still a plain link to the evidence page) */
  var side = $("#side"), scrim = $("#scrim"), lastTrig = null;
  function openEv(id, trig) {
    var c = window.EV && window.EV[id]; if (!c || !side) return false; var tp = c[2] === "tp";
    var kind = (K.claimKind || {})[c[2]];
    $("#sk").innerHTML = '<span class="stamp s-' + kind + '" data-kind="' + kind + '">' + esc((K.stamps[kind] || [""])[0]) + '</span> <span class="small muted">' + esc((K.origin || {})[c[2]] || "") + "</span>";
    $("#st").textContent = id;
    $("#sbody").innerHTML = '<blockquote class="' + (tp ? "tpq" : "") + '">' + esc(c[0]) + '</blockquote><p class="small"><a href="' + esc(c[1]) + '" target="_blank" rel="noopener">' + esc(c[1]) + '</a></p><p class="small">Stage: <b>' + esc(c[3]) + "</b></p>"
      + (tp ? '<p class="small"><b>Third-party:</b> a document or recording that is not the vendor\'s own. Not always independent: see the Method page.</p>' : "")
      + '<p class="small"><a href="evidence.html#ev-' + esc(id) + '">Open in the evidence page</a></p>';
    side.classList.add("on"); scrim.classList.add("on"); side.setAttribute("aria-hidden", "false"); $("#sbody").scrollTop = 0; lastTrig = trig; $("#sclose").focus(); return true;
  }
  function shut() { if (!side) return; side.classList.remove("on"); scrim.classList.remove("on"); side.setAttribute("aria-hidden", "true"); if (lastTrig) { try { lastTrig.focus({ preventScroll: true }); } catch (e) { /* gone */ } } }
  if (side) {
    document.addEventListener("click", function (e) { var c = e.target.closest("a.chip[data-ev]"); if (c && !$("#evlist") && openEv(c.dataset.ev, c)) e.preventDefault(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !(dlg && dlg.open)) shut(); });
    $("#sclose").addEventListener("click", shut); scrim.addEventListener("click", shut);
  }

  /* ---------------------------------------------------------------- master and detail: a list of rows, one detail shown; the hash names the selection, filters hide rows */
  function masterDetail(root) {
    var rows = $$("a.row", root), dets = $$(".det", root), cur = null;
    var by = {}; dets.forEach(function (d) { by[d.id] = d; });
    function show(id, focus) {
      if (!by[id]) return; cur = id;
      dets.forEach(function (d) { d.classList.toggle("on", d.id === id); });
      rows.forEach(function (r) { var on = r.getAttribute("href") === "#" + id; if (on) r.setAttribute("aria-current", "true"); else r.removeAttribute("aria-current"); });
      var r = rows.filter(function (x) { return x.getAttribute("href") === "#" + id; })[0];
      if (r && focus) r.scrollIntoView({ block: "nearest" });
      if (root.dataset.onselect) document.dispatchEvent(new CustomEvent(root.dataset.onselect, { detail: id }));
    }
    root.classList.add("js");
    rows.forEach(function (r) { r.addEventListener("click", function (e) { e.preventDefault(); var id = r.getAttribute("href").slice(1); history.replaceState(null, "", "#" + id); show(id); }); });
    root.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return; if (!e.target.closest("a.row")) return;
      var vis = rows.filter(function (r) { return !r.hidden; }), i = vis.indexOf(e.target.closest("a.row")); if (i < 0) return;
      var n = vis[i + (e.key === "ArrowDown" ? 1 : -1)]; if (n) { e.preventDefault(); n.focus(); n.click(); }
    });
    var h = decodeURIComponent(location.hash.slice(1));
    var first = by[h] ? h : (rows.filter(function (r) { return !r.hidden; })[0] || rows[0] || { getAttribute: function () { return "#"; } }).getAttribute("href").slice(1);
    show(first);
    root._select = show; root._cur = function () { return cur; };
    window.addEventListener("hashchange", function () { var x = decodeURIComponent(location.hash.slice(1)); if (by[x]) show(x, true); });
  }
  $$("[data-md]").forEach(masterDetail);

  /* ---------------------------------------------------------------- filters: [data-filter="<list id>"] groups of buttons (data-fkey, data-fval) and a search box */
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
      var md = list.closest("[data-md]"); if (md && md._cur) { var c = md._cur(); var cr = rows.filter(function (r) { return r.getAttribute("href") === "#" + c; })[0]; if (cr && cr.hidden) { var v = rows.filter(function (r) { return !r.hidden; })[0]; if (v && md._select) md._select(v.getAttribute("href").slice(1)); } }
    }
    $$(".fb[data-fkey]", bar).forEach(function (b) {
      if (b.getAttribute("aria-pressed") === "true") st[b.dataset.fkey] = b.dataset.fval;
      b.addEventListener("click", function () { st[b.dataset.fkey] = b.dataset.fval; $$('.fb[data-fkey="' + b.dataset.fkey + '"]', bar).forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); apply(); });
    });
    if (q) q.addEventListener("input", apply);
    apply();
  });

  /* ---------------------------------------------------------------- the interaction map: a number selects its panel entry and lights its legs */
  var map = $("#mapsvg");
  if (map) {
    var panel = $("#hopanel"), entries = $$(".ho", panel), strip = $$(".hostrip a", panel);
    var sel = function (n, focus) {
      if (!document.getElementById("ho-" + n)) return;
      entries.forEach(function (e) { e.classList.toggle("on", e.id === "ho-" + n); });
      $$(".map-ln", map).forEach(function (l) { l.classList.toggle("on", l.dataset.e === String(n)); });
      $$(".map-bg", map).forEach(function (b) { b.classList.toggle("on", b.dataset.e === String(n)); b.setAttribute("aria-pressed", b.dataset.e === String(n) ? "true" : "false"); });
      strip.forEach(function (a) { if (a.dataset.e === String(n)) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); });
      map.setAttribute("data-sel", n); panel.classList.add("js");
      if (focus) $("#ho-" + n + " h2", panel).scrollIntoView({ block: "nearest" });
    };
    var pick = function (n) { history.replaceState(null, "", "#ho-" + n); sel(n, true); };
    $$(".map-bg", map).forEach(function (b) {
      b.addEventListener("click", function (e) { e.preventDefault(); pick(b.dataset.e); });
      b.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(b.dataset.e); } });
    });
    $$(".map-hit", map).forEach(function (l) { l.addEventListener("click", function () { pick(l.dataset.e); }); });
    strip.forEach(function (a) { a.addEventListener("click", function (e) { e.preventDefault(); pick(a.dataset.e); }); });
    var m = /^#ho-(\d+)$/.exec(location.hash);
    sel(m ? m[1] : "1");
    window.addEventListener("hashchange", function () { var x = /^#ho-(\d+)$/.exec(location.hash); if (x) sel(x[1], true); });
  }

  /* ---------------------------------------------------------------- evidence page: text and origin filter */
  var evl = $("#evlist");
  if (evl) {
    var items = $$(".ev", evl), q = $("#evq"), ecount = $("#evcount"), org = "all";
    var upd = function () {
      var t = q.value.trim().toLowerCase(), n = 0;
      items.forEach(function (li) { var ok = (!t || li.textContent.toLowerCase().indexOf(t) > -1) && (org === "all" || li.dataset.origin === org); li.hidden = !ok; if (ok) n++; });
      ecount.textContent = n + " of " + items.length;
    };
    q.addEventListener("input", upd);
    $$("[data-ev-origin]").forEach(function (b) { b.addEventListener("click", function () { org = b.dataset.evOrigin; $$("[data-ev-origin]").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); upd(); }); });
    upd();
  }

  /* ---------------------------------------------------------------- gallery: filter by origin and by picked moment */
  var gal = $("#gallery");
  if (gal) {
    var gs = { origin: "all", pick: "all" }, figs = $$("figure.shot", gal), gc = $("#gcount");
    var ag = function () {
      var n = 0; figs.forEach(function (f) { var ok = (gs.origin === "all" || f.dataset.origin === gs.origin) && (gs.pick === "all" || !!f.dataset.pick); f.hidden = !ok; if (ok) n++; });
      $$("details", gal).forEach(function (d) { var any = !!$("figure.shot:not([hidden])", d); d.hidden = !any; });
      gc.textContent = "Showing " + n + " of " + figs.length;
    };
    $$(".fb[data-gkey]").forEach(function (b) { b.addEventListener("click", function () { gs[b.dataset.gkey] = b.dataset.g; $$('.fb[data-gkey="' + b.dataset.gkey + '"]').forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); ag(); }); });
    ag();
  }

  window.addEventListener("hashchange", reveal);
  reveal();
})();
