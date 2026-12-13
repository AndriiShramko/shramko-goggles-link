// Regenerates the golden files next to this script from upstream tinkerglass' own planner.
// Run from the upstream checkout (pinned f5042f0) with its tsx:
//   cd C:/dev/_wt/tg-build
//   C:/dev/_tools/node-v24.24.0-win-x64/node.exe node_modules/.bin/tsx <this file> <bundle.zip> <out dir>
// Stub values (the planner needs no device): firmware 01.00.1600, platform zv902 (contract/device.json),
// selection mods=[analog], bootStart=true.
import { readFileSync, writeFileSync } from "node:fs";
import { readBundle } from "file:///C:/dev/_wt/tg-build/host/core/src/bundle.ts";
import { makePlan } from "file:///C:/dev/_wt/tg-build/host/core/src/plan.ts";

const [zip, out] = process.argv.slice(2);
const bundle = await readBundle(new Uint8Array(readFileSync(zip)), "local");
const plan = await makePlan(bundle, { mods: ["analog"], bootStart: true }, "01.00.1600");
const text = (name: string) => new TextDecoder().decode(plan.files.find((f) => f.path === name)!.data);
writeFileSync(`${out}/index`, plan.index);
writeFileSync(`${out}/menu`, text("menu"));
writeFileSync(`${out}/settings`, text("settings"));
writeFileSync(`${out}/dir.txt`, plan.dir + "\n");
console.log(plan.dir, plan.files.length, plan.warnings);
