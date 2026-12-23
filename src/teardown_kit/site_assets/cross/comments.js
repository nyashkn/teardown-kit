// Source (all, app stores, elsewhere) and counting mode (primary topic, any of top 3) rewrite every count on the page.
// The list, tabs and theme are the kit's (money.js, page.js).
const keys = ["a1", "a3", "s1", "s3", "w1", "w3"], app = document.querySelector(".mapp");
// A tree row's curves, one per kind, drawn as on the Feature tree: a comment counts 1 in its month and half as much
// every three months after. The three share the row's scale; a row under data-min dated comments has none.
function draw(tr, i) {
  const cells = [...tr.querySelectorAll("td.trend")];
  if (!cells.length) return;
  const { months, min } = tr.closest("table").dataset, names = months.split(","), end = names.length - 1;
  const series = cells.map(td => {
    const n = new Array(names.length).fill(0);
    for (const point of td.dataset.t.split(" ").filter(Boolean)) {
      const [m, v] = point.split(":");
      n[m] = +v.split("|")[i];
    }
    return n;
  });
  const total = series.flat().reduce((a, b) => a + b, 0);
  const curves = series.map(n => { let v = 0; return n.map(x => (v = v * 2 ** (-1 / 3) + x)); });
  const top = Math.max(1, ...curves.flat());
  const jan = names.map((m, x) => (m.startsWith("Jan") ? `<line class="yr" x1="${x}" y1="0" x2="${x}" y2="1"/>` : "")).join("");
  cells.forEach((td, k) => {
    td.querySelector("svg")?.remove();
    if (total < +min) return;
    const byYear = {};
    series[k].forEach((n, x) => { const y = names[x].slice(-4); byYear[y] = (byYear[y] || 0) + n; });
    const title = `${td.classList[1]} by year: ` + Object.entries(byYear).map(([y, n]) => `${y}: ${n}`).join(", ");
    const path = curves[k].map((v, x) => `L${x} ${(1 - v / top).toFixed(3)}`).join("");
    td.insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 ${end} 1" preserveAspectRatio="none" role="img" aria-label="${title}"><title>${title}</title>${jan}<line x1="0" y1="1" x2="${end}" y2="1"/><path d="M0 1${path}L${end} 1Z"/></svg>`);
  });
}
function apply() {
  const i = keys.indexOf(app.dataset.src + app.dataset.mode);
  for (const el of document.querySelectorAll("[data-v]")) {
    const n = +el.dataset.v.split("|")[i];
    el.querySelector("b").textContent = n || (el.tagName === "SPAN" ? 0 : "");
    if (el.classList.contains("x")) el.style.setProperty("--a", Math.min(n * 2.2, 85) + "%");
  }
  for (const table of document.querySelectorAll("table.counts")) {
    const cells = [...table.querySelectorAll("td.n")];
    const max = Math.max(1, ...cells.map(c => +c.dataset.v.split("|")[i]));
    for (const c of cells) c.querySelector(".bar").style.width = (100 * +c.dataset.v.split("|")[i]) / max + "%";
  }
  for (const tr of document.querySelectorAll("table.tree tr")) draw(tr, i);
  for (const b of document.querySelectorAll(".toggles button"))
    b.setAttribute("aria-pressed", b.dataset.src ? b.dataset.src === app.dataset.src : b.dataset.mode === app.dataset.mode);
}
document.querySelector(".toggles").addEventListener("click", e => {
  if (e.target.tagName !== "BUTTON") return;
  Object.assign(app.dataset, e.target.dataset);
  apply();
});
apply();
