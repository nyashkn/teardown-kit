/* Headless parity run of the Re-weight engine, as the page ships it: `teardown-kit cross check` runs this against the built weights.html (node or bun).
   node rw_run.js <weights.html> <cases.json> <out.json>
   cases.json: [{"name": "...", "weights": {...}}]; the weights are merged over the page's defaults and must be in the schema of the portfolio's weights.toml (plus [job_override]).
   out.json: [{"name", "rows": [{rank,id,value,priority,J,E,C,k,effort}], "types": [{rank,id,value,J,E,C,k,label}], "toml": "<the state as a weights file>"}] */
const fs = require("fs");
const vm = require("vm");

const [page, casesPath, outPath] = process.argv.slice(2);
if (!page || !casesPath || !outPath) {
  console.error("usage: node rw_run.js <weights.html> <cases.json> <out.json>");
  process.exit(2);
}
const html = fs.readFileSync(page, "utf8");
const dataM = html.match(/<script>window\.RWDATA=([\s\S]*?);<\/script>/);
const engM = html.match(/<script>(\/\* The Re-weight engine:[\s\S]*?)<\/script>/);
if (!dataM || !engM) {
  console.error("the page does not carry the data blob and the engine");
  process.exit(2);
}
const data = JSON.parse(dataM[1]);
const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(engM[1], sandbox);
const RW = sandbox.window.RW;
if (!RW) {
  console.error("the engine did not define window.RW");
  process.exit(2);
}

const cases = JSON.parse(fs.readFileSync(casesPath, "utf8"));
const out = cases.map(function (c) {
  const w = RW.deepMerge(RW.defaults(data), c.weights || {});
  const rows = RW.rankRows(w, data).map(function (b) {
    return { rank: b.rank, id: b.row.id, value: b.score, priority: b.priority, J: b.J, E: b.E, C: b.C, k: b.k, effort: b.row.effort };
  });
  const types = RW.rankTypes(w, data).map(function (t) {
    return { rank: t.rank, id: t.type.id, value: t.value, J: t.J, E: t.E, C: t.C, k: t.k, label: t.label };
  });
  return { name: c.name, rows: rows, types: types, toml: RW.toTOML(w) };
});
fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
console.log(out.length + " cases: " + out.map(function (o) { return o.name + " " + o.rows.length + " rows, " + o.types.length + " types"; }).join("; "));
