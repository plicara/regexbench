// Print recheck's verdict on each pattern. Usage: node label.mjs PATTERNS.json > labels.json
// PATTERNS.json is a JSON array of strings. Needs `npm install recheck` in this folder.
import { checkSync } from "recheck";
import { readFileSync } from "fs";
const patterns = JSON.parse(readFileSync(process.argv[2], "utf8"));
const out = [];
for (let src of patterns) {
  let flags = "";
  let js = src;
  const m = js.match(/^\(\?([aiLmsux]+)\)/);
  if (m) { js = js.slice(m[0].length); if (m[1].includes("i")) flags += "i"; if (m[1].includes("s")) flags += "s"; if (m[1].includes("m")) flags += "m"; }
  js = js.replace(/\(\?P</g, "(?<").replace(/\\Z/g, "$");
  try {
    const r = checkSync(js, flags, { timeout: 10000 });
    out.push({ src, status: r.status, complexity: r.complexity ? r.complexity.type : null,
      degree: r.complexity && r.complexity.degree, checker: r.checker,
      pumps: r.attack ? r.attack.pumps : null, suffix: r.attack ? r.attack.suffix : null,
      error: r.error ? r.error.kind : null });
  } catch (e) { out.push({ src, status: "error", error: String(e).slice(0, 80) }); }
}
console.log(JSON.stringify(out));
