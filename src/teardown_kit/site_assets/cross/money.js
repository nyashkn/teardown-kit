/* money.html: one view at a time (the overview or one product) and one section of it, both named by the hash, so Back works.
   The hash is any element's id: a product (m-x), a section (m-x-charge) or a lever (lv-x-y, linked from the playbooks page). */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var overview = $("#overview"), side = $("#mside"), main = $(".mmain"), pick = $("#mpick"), scrim = $("#mscrim"), q = $("#mq");
  if (!overview || !side) return;
  var links = $$("a", side), title = document.title, shown = null;
  document.documentElement.classList.add("mjs");

  function drawer(on) {
    side.classList.toggle("open", on); scrim.classList.toggle("on", on); main.inert = on;
    pick.setAttribute("aria-expanded", on ? "true" : "false");
  }

  function route() {
    var id = decodeURIComponent(location.hash.slice(1)), el = id ? document.getElementById(id) : null;
    var view = el && el.closest(".view");
    if (el && !view && shown) return; /* the skip link: nothing to switch */
    view = view || overview;
    var sec = (el && el.closest(".sec")) || $(".sec", view), name = view.dataset.name, key = sec ? sec.id : view.id;
    if (shown && shown !== view) shown.classList.remove("on");
    view.classList.add("on"); shown = view;
    $$(".sec", view).forEach(function (s) { s.classList.toggle("on", s === sec); });
    if (view.dataset.at && view.dataset.at !== key) view.scrollTop = 0;
    view.dataset.at = key;
    $$(".secnav a", view).forEach(function (a) {
      if (a.getAttribute("href") === "#" + key) { a.setAttribute("aria-current", "true"); a.scrollIntoView({ inline: "nearest", block: "nearest" }); } else a.removeAttribute("aria-current");
    });
    /* picking another product keeps the section being read, so two products compare like with like */
    var part = sec && key.indexOf(view.id) === 0 ? key.slice(view.id.length) : null;
    links.forEach(function (a) {
      var base = a.dataset.base || (a.dataset.base = a.getAttribute("href").slice(1));
      if (part !== null && base !== "overview") a.setAttribute("href", "#" + (part !== "-summary" && document.getElementById(base + part) ? base + part : base));
      if (base === view.id) { a.setAttribute("aria-current", "page"); a.scrollIntoView({ block: "nearest" }); } else a.removeAttribute("aria-current");
    });
    var h3 = $("h3", sec || view);
    $("#mwhere").textContent = name ? name + (h3 ? " \u00b7 " + h3.textContent : "") : overview.dataset.where || "All products";
    document.title = name ? name + " \u00b7 " + title : title;
    if (el && el !== view && el !== sec && view.contains(el)) { if (el.tagName === "DETAILS") el.open = true; el.scrollIntoView({ block: "start" }); }
  }

  /* a pick in the phone drawer closes it and moves to what was picked */
  side.addEventListener("click", function (e) {
    if (!e.target.closest("a") || !side.classList.contains("open")) return;
    drawer(false); setTimeout(function () { shown.focus({ preventScroll: true }); }, 0);
  });
  pick.addEventListener("click", function () { var on = !side.classList.contains("open"); drawer(on); if (on) { var a = $("a[aria-current]", side) || links[0]; a.focus(); } });
  scrim.addEventListener("click", function () { drawer(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && side.classList.contains("open")) { drawer(false); pick.focus(); } });
  window.matchMedia("(max-width: 800px)").addEventListener("change", function () { drawer(false); });

  q.addEventListener("input", function () {
    var term = q.value.trim().toLowerCase(), n = 0;
    $$("li[data-find]", side).forEach(function (li) { li.hidden = !!term && li.dataset.find.indexOf(term) < 0; if (!li.hidden) n++; });
    $("#mnone").hidden = n > 0;
  });

  window.addEventListener("hashchange", route);
  route();
})();
