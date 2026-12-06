import { existsSync } from "node:fs";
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
