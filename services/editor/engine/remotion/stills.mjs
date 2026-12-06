import { existsSync } from "node:fs";
// Batch stills helper: bundles Remotion once and renders multiple frames with ANGLE GPU acceleration.
// Usage (from remotion/):
//   node stills.mjs <Composition> '<props json>' <outdir> <scale> <frame:name> [<frame:name> ...]
// Example:
//   node stills.mjs Main '{"project":"example","proxy":true}' ../projects/example/work/stills 0.5 25:intro 120:step1
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";
import fs from "node:fs";
// `auto` (the Docker default) means the GPU when an Nvidia GPU is visible.
const glBackend = (process.env.REMOTION_GL ?? "angle") === "auto"
  ? (existsSync("/dev/nvidiactl") ? "angle-egl" : "swangle")
  : (process.env.REMOTION_GL ?? "angle");

const [comp, propsJson, outDir, scale, ...frames] = process.argv.slice(2);
if (!comp || !propsJson || !outDir || !scale || frames.length === 0) {
  console.error("Usage: node stills.mjs <Composition> '<props json>' <outdir> <scale> <frame:name> [...]");
  process.exit(1);
}
const inputProps = JSON.parse(propsJson);
// Theme overrides (`REMOTION_ACCENT`, `REMOTION_FONT`, ...) reach the bundle like they do through the Remotion CLI.
const envVariables = Object.fromEntries(Object.entries(process.env).filter(([key]) => key.startsWith("REMOTION_")));
fs.mkdirSync(outDir, { recursive: true });

const serveUrl = await bundle({
  entryPoint: path.resolve("src/index.ts"),
  publicDir: path.resolve("../projects"),
  symlinkPublicDir: true,
  enableCaching: true,
});
const composition = await selectComposition({
  serveUrl,
  id: comp,
  inputProps,
  envVariables,
  chromiumOptions: { gl: glBackend },
});

for (const spec of frames) {
  const [frame, name] = spec.split(":");
  const output = path.join(outDir, `${name ?? frame}.png`);
  await renderStill({
    serveUrl,
    composition,
    inputProps,
    envVariables,
    frame: Number(frame),
    output,
    scale: Number(scale),
    chromiumOptions: { gl: glBackend },
  });
  console.log(output);
}
