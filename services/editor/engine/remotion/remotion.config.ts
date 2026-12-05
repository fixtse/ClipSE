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
Config.setChromiumOpenGlRenderer((process.env.REMOTION_GL ?? "angle") as Parameters<typeof Config.setChromiumOpenGlRenderer>[0]);
