// Source (all, app stores, elsewhere) and counting mode (primary topic, any of top 3) rewrite every count on the page.
// The list, tabs and theme are the kit's (money.js, page.js).
const keys = ["a1", "a3", "s1", "s3", "w1", "w3"], app = document.querySelector(".mapp");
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
  for (const b of document.querySelectorAll(".toggles button"))
    b.setAttribute("aria-pressed", b.dataset.src ? b.dataset.src === app.dataset.src : b.dataset.mode === app.dataset.mode);
}
document.querySelector(".toggles").addEventListener("click", e => {
  if (e.target.tagName !== "BUTTON") return;
  Object.assign(app.dataset, e.target.dataset);
  apply();
});
apply();
