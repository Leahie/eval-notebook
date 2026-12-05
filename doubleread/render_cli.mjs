// Render DoubleRead v2 specs with the unmodified browser renderer (vendor/v2_render.js).
// stdin: JSON list of {spec, png}  ->  stdout: JSON list of {W, H, errs, vm}  (vm = base64 of the 0/1/2 value map)
// @napi-rs/canvas supplies canvas + Path2D, so SVG path parsing matches the browser.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";
import { createCanvas, Path2D } from "@napi-rs/canvas";

const src = readFileSync(fileURLToPath(new URL("./vendor/v2_render.js", import.meta.url)), "utf8");
const ctx = vm.createContext({ Math, Uint8Array, Int8Array, Path2D, document: { createElement: () => createCanvas(1, 1) } });
vm.runInContext(src + "\nthis.DR = DR;", ctx);

const jobs = JSON.parse(readFileSync(0, "utf8"));
const out = jobs.map(({ spec, png }) => {
  const cv = createCanvas(1, 1);
  try {
    const r = ctx.DR.render(spec, cv);
    if (png) writeFileSync(png, cv.toBuffer("image/png"));
    return { W: r.W, H: r.H, errs: r.errs, vm: Buffer.from(r.vm).toString("base64") };
  } catch (e) {
    return { W: 0, H: 0, errs: ["render crashed: " + e.message], vm: "" };
  }
});
process.stdout.write(JSON.stringify(out));
