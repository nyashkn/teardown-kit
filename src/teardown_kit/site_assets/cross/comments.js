// Source (all, app stores, elsewhere) and counting mode (primary topic, any of top 3) rewrite every count on the page.
// The list, tabs and theme are the kit's (money.js, page.js).
const keys = ["a1", "a3", "s1", "s3", "w1", "w3"], app = document.querySelector(".mapp");
// A tree row's graph: one 100% column per year, complaints from the bottom; a flat mark under data-min comments.
function draw(td, i) {
  const { years, min } = td.closest("table").dataset, names = years.split(",");
  const bars = td.dataset.t.split(";").map((year, x) => {
    const n = year.split(",").map(v => +v.split("|")[i]), sum = n[0] + n[1] + n[2];
    let top = 24;
    const column = sum < +min ? `<rect class="none" x="${x * 10 + 1}" y="23" width="8" height="1"/>` : ["complaint", "praise", "request"].map((k, j) => {
      const h = (24 * n[j]) / sum;
      top -= h;
      return `<rect class="${k}" x="${x * 10 + 1}" y="${top}" width="8" height="${h}"/>`;
    }).join("");
    return `<g><title>${names[x]}: ${n[0]} complaints, ${n[1]} praise, ${n[2]} requests</title><rect fill="transparent" x="${x * 10}" width="10" height="24"/>${column}</g>`;
  });
  td.innerHTML = `<svg viewBox="0 0 ${names.length * 10} 24" preserveAspectRatio="none" role="img" aria-label="Mix of complaints, praise and requests by year">${bars.join("")}</svg>`;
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
  for (const td of document.querySelectorAll("td.trend")) draw(td, i);
  for (const b of document.querySelectorAll(".toggles button"))
    b.setAttribute("aria-pressed", b.dataset.src ? b.dataset.src === app.dataset.src : b.dataset.mode === app.dataset.mode);
}
document.querySelector(".toggles").addEventListener("click", e => {
  if (e.target.tagName !== "BUTTON") return;
  Object.assign(app.dataset, e.target.dataset);
  apply();
});
apply();
