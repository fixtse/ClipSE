/**
 * Prints the full-screen camera of chosen frames as JSON, for the hybrid renderer's overlay compositor
 * (`pipeline/tools/hybrid_render.py`): it draws the talking head itself and lays Remotion's transparent graphics on top.
 *
 * Usage: node camera-params.js <project out dir> <motion file> <requests.json>
 * requests.json: [[cutFrame, segmentStart], ...]  ->  stdout: [{dx, scale, sp, faceX, fill}, ...]
 */
import fs from "node:fs";
import path from "node:path";
import { afterCard } from "../Final";
import { cameraAt, DEFAULT_CARD, Layout } from "../Main";
import { resolvePlan } from "../motion/types";

const [out, motionFile, reqFile] = process.argv.slice(2);
const read = (f: string) => JSON.parse(fs.readFileSync(path.join(out, f), "utf8"));
const edl = read("edl.json");
const layout: Layout = fs.existsSync(path.join(out, "layout.json")) ? read("layout.json") : { card: DEFAULT_CARD, full: [], punchIn: 1.08 };
layout.card = { ...DEFAULT_CARD, ...layout.card };
const words = fs.existsSync(path.join(out, "transcript_cut.json")) ? read("transcript_cut.json").words : [];
const plan = fs.existsSync(path.join(out, motionFile)) ? resolvePlan(read(motionFile), words) : undefined;
const fps = edl.fps_float;
const reqs: [number, number][] = JSON.parse(fs.readFileSync(reqFile, "utf8"));
const plans = new Map<number, typeof plan>();
const res = reqs.map(([f, seg]) => {
  if (!plans.has(seg)) plans.set(seg, afterCard(plan, seg, fps));
  const c = cameraAt(f, fps, edl, layout, plans.get(seg));
  return {
    full: Boolean(c.full),
    dx: c.rf.dx,
    scale: Math.max(c.zoom, c.rf.scale) * (1 + 0.06 * c.sp),
    sp: c.sp,
    faceX: c.faceX,
    fill: Math.abs(c.rf.dx) > 0.001,
  };
});
process.stdout.write(JSON.stringify(res));
