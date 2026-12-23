(function () {
  "use strict";
  var D = window.RWDATA, tb = document.getElementById("tb"), who = "Everyone", depth = 1, open = {};
  var order = Object.keys(D.states), n = D.products.length;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return "&#" + c.charCodeAt(0) + ";"; }); }
  function badge(s) { return '<span class="rs rs-' + s + '">' + esc(D.states[s]) + "</span>"; }
  function seen(x) { return x.kids ? x.kids.some(seen) : who === "Everyone" || x.who.indexOf(who) >= 0; }
  function leaves(x) { return x.kids ? [].concat.apply([], x.kids.map(leaves)) : seen(x) ? [x] : []; }
  /* intensity over the shared months: the sum of the features' curves, scaled to its own peak, from the log's start */
  function spark(fs, state) {
    var from = D.starts[fs[0].p], end = D.months.length - 1;
    var c = D.months.map(function (_, i) { return fs.reduce(function (a, f) { return a + f.c[i]; }, 0); });
    var top = Math.max.apply(null, c.concat(1e-9)), d = "";
    for (var i = from; i <= end; i++) d += "L" + i + " " + (1 - c[i] / top).toFixed(3);
    var years = D.months.map(function (m, i) { return m.slice(0, 3) === "Jan" ? '<line class="yr" x1="' + i + '" y1="0" x2="' + i + '" y2="1"/>' : ""; }).join("");
    return '<svg class="spark rs-' + state + '" viewBox="0 0 ' + Math.max(1, end) + ' 1" preserveAspectRatio="none" role="img" aria-label="intensity over time, now ' + c[end].toFixed(1) + '">' +
      "<title>Intensity " + D.months[from] + " to " + D.months[end] + ": peak " + top.toFixed(1) + ", now " + c[end].toFixed(1) + "</title>" +
      years + '<line x1="0" y1="1" x2="' + end + '" y2="1"/><path d="M' + from + " 1" + d + "L" + end + ' 1Z"/></svg>';
  }
  function cells(ls) {
    var out = "";
    for (var i = 0; i < n; i++) {
      var f = ls.filter(function (l) { return l.p === i; });
      if (!f.length) { out += '<td><span class="ns">–</span></td>'; continue; }
      var best = f.reduce(function (a, l) { return order.indexOf(l.state) < order.indexOf(a) ? l.state : a; }, f[0].state);
      out += "<td>" + spark(f, best) + badge(best) + '<span class="n2">' + f.length + "</span></td>";
    }
    var b = ls.filter(function (l) { return l.p === null; }), p1 = b.filter(function (l) { return l.pr === 1; }).length;
    return out + "<td>" + (b.length ? b.length + (p1 ? '<span class="n2">' + p1 + " P1</span>" : "") : '<span class="ns">–</span>') + "</td>";
  }
  function row(x, level, id) {
    if (!seen(x)) return "";
    if (!x.kids) {
      var tds = "";
      for (var i = 0; i < n; i++) tds += "<td>" + (x.p === i ? spark([x], x.state) + badge(x.state) : "") + "</td>";
      var name = x.p === null ? '<a href="backlog.html#det-' + esc(x.ref) + '"><span class="id">' + esc(x.ref) + "</span> " + esc(x.name) + "</a>" : esc(x.name);
      var tags = x.who.length === D.personas.length ? "Everyone" : x.who.join(", ");
      return '<tr class="l3"><th scope="row">' + name + '<span class="who">' + esc(tags) + "</span></th>" + tds +
        "<td>" + (x.p === null ? '<span class="pr pr' + x.pr + '">P' + x.pr + "</span>" : "") + "</td></tr>";
    }
    var is = id in open ? open[id] : level < depth;
    var html = '<tr class="l' + level + '"><th scope="row"><button type="button" data-id="' + id + '" aria-expanded="' + is + '">' + esc(x.name) + "</button></th>" + cells(leaves(x)) + "</tr>";
    return is ? html + x.kids.map(function (k, i) { return row(k, level + 1, id + "." + i); }).join("") : html;
  }
  function draw() { tb.innerHTML = D.tree.map(function (x, i) { return row(x, 0, String(i)); }).join(""); }
  function bar(el, names, pick, on) {
    el = document.getElementById(el);
    names.forEach(function (name, i) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "btn"; b.textContent = name; b.setAttribute("aria-pressed", i === on);
      b.addEventListener("click", function () {
        el.querySelectorAll("button").forEach(function (o) { o.setAttribute("aria-pressed", o === b); });
        pick(name, i); draw();
      });
      el.appendChild(b);
    });
  }
  document.querySelector(".tree thead").innerHTML = "<tr><th>Branch, area, topic</th>" + D.products.map(function (p) { return "<th>" + esc(p) + "</th>"; }).join("") + "<th>Our backlog</th></tr>";
  bar("who", ["Everyone"].concat(D.personas), function (name) { who = name; }, 0);
  bar("depth", ["Branches", "Areas", "Topics", "Everything"], function (_, i) { depth = i; open = {}; }, 1);
  tb.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-id]"); if (!b) return;
    open[b.dataset.id] = b.getAttribute("aria-expanded") !== "true"; draw();
  });
  draw();
})();
