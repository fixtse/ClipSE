import { chmodSync, existsSync, readdirSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { Config } from "@remotion/cli/config";

Config.setRspack(true);
Config.setVideoImageFormat("jpeg");
Config.setJpegQuality(100);
Config.setPixelFormat("yuv420p");
Config.setOverwriteOutput(true);
// Serve ../projects as the public directory -> staticFile("<project>/out/talking_cut.mp4")
Config.setPublicDir("../projects");
// Render graphics on the GPU via ANGLE instead of CPU rasterization (~7x faster on 4K graphic scenes).
// `REMOTION_GL` overrides it (e.g. `angle-egl` for an Nvidia GPU in Docker, `swangle` for CPU-only containers).
// `auto` (the Docker default, resolved by the editor service for its jobs) means: the GPU when Nvidia is visible.
const gl = process.env.REMOTION_GL ?? "angle";
const autoGl = existsSync("/dev/nvidiactl") ? "angle-egl" : "swangle";
Config.setChromiumOpenGlRenderer((gl === "auto" ? autoGl : gl) as Parameters<typeof Config.setChromiumOpenGlRenderer>[0]);

// Chrome only paints on the GPU when told to: without this flag the pages are rasterized on the CPU (98% of the render
// time) even with a GPU renderer. Remotion has no option for it, so Chrome is started through a one-line script.
const gpuChrome = (): string | null => {
  if (gl !== "auto" && gl !== "angle-egl") return null;
  if (!existsSync("/dev/nvidiactl")) return null;
  const root = path.join(process.cwd(), "node_modules/.remotion/chrome-headless-shell");
  if (!existsSync(root)) return null;
  const chrome = readdirSync(root, { recursive: true, encoding: "utf8" }).find((f) => path.basename(f) === "chrome-headless-shell" && f.includes("linux64/"));
  if (!chrome) return null;
  const script = path.join(tmpdir(), `clipse-gpu-chrome-${process.pid}.sh`);
  writeFileSync(script, `#!/bin/sh\nexec "${path.join(root, chrome)}" --enable-gpu-rasterization "$@"\n`);
  chmodSync(script, 0o755);
  process.on("exit", () => { try { unlinkSync(script); } catch { /* already gone */ } });
  return script;
};
const chrome = gpuChrome();
if (chrome) Config.setBrowserExecutable(chrome);
