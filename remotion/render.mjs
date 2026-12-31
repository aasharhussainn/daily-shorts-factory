import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k.startsWith("--")) {
      const key = k.slice(2);
      const val = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[++i] : "true";
      args[key] = val;
    }
  }
  return args;
}

function findChromeExecutable() {
  const candidates = [
    process.env.REMOTION_CHROME_EXECUTABLE,
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
  ].filter(Boolean);

  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return p;
    }
  }
  return undefined;
}

async function renderOne(serveUrl, browser, compositionId, propsPath, outPath, crf, concurrency, scale = 1) {
  const inputProps = JSON.parse(fs.readFileSync(propsPath, "utf-8"));
  const composition = await selectComposition({
    serveUrl,
    id: compositionId,
    inputProps,
    puppeteerInstance: browser,
  });

  fs.mkdirSync(path.dirname(path.resolve(outPath)), { recursive: true });
  let lastLoggedPct = -10;

  await renderMedia({
    composition,
    serveUrl,
    puppeteerInstance: browser,
    codec: "h264",
    outputLocation: path.resolve(outPath),
    inputProps,
    scale,
    pixelFormat: "yuv420p",
    imageFormat: "jpeg",
    jpegQuality: 80,
    crf,
    x264Preset: compositionId === "LongFormVideo" ? "superfast" : "veryfast",
    concurrency,
    enforceAudioTrack: false,
    timeoutInMilliseconds: 180000,
    muted: !inputProps.audioSrc,
    onProgress: ({ progress }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= lastLoggedPct + 10 || pct === 100) {
        lastLoggedPct = pct;
        console.log(`[remotion] ${path.basename(outPath)} -> ${pct}%`);
      }
    },
  });
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const batchManifestPath = args["batch-manifest"];
  const compositionId = args["composition"] || "ShortVideo";
  const propsPath = args["props"];
  const outPath = args["out"];
  const scale = Number(args["scale"] || 1);

  const cpuCount = Math.max(1, os.cpus().length || 2);
  const defaultConc = Math.min(4, cpuCount);
  const concurrency = Math.max(1, Math.min(4, Number(args["concurrency"] || defaultConc)));
  const preferredExecutable = process.env.REMOTION_CHROME_EXECUTABLE || undefined;

  console.log(
    `[remotion] Bundling composition (chrome=${preferredExecutable || "chrome-headless-shell"}, concurrency=${concurrency}, scale=${scale})...`
  );

  const publicDir = path.join(__dirname, "public");
  fs.mkdirSync(publicDir, { recursive: true });

  const serveUrl = await bundle({
    entryPoint: path.join(__dirname, "src", "index.ts"),
    publicDir,
  });

  let browser;
  try {
    browser = await openBrowser("chrome-headless-shell", {
      browserExecutable: preferredExecutable,
      chromiumOptions: {
        gl: "swangle",
        disableWebSecurity: false,
      },
    });
  } catch (err) {
    const fallbackChrome = findChromeExecutable();
    console.warn(`[remotion] chrome-headless-shell failed (${err?.message || err}); falling back to ${fallbackChrome || "default chrome"}`);
    browser = await openBrowser("chrome", {
      browserExecutable: fallbackChrome,
      chromiumOptions: {
        gl: "swangle",
        disableWebSecurity: false,
      },
    });
  }

  try {
    if (batchManifestPath) {
      const manifest = JSON.parse(fs.readFileSync(batchManifestPath, "utf-8"));
      const compId = manifest.composition || "LongFormVideo";
      const crf = Number(manifest.crf ?? 22);
      const manifestScale = Number(manifest.scale ?? scale);
      const items = manifest.chapters || manifest.items || [];
      console.log(`[remotion] Rendering ${items.length} chapter segment(s) in single bundle/browser session...`);
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        console.log(`[remotion] Chapter ${i + 1}/${items.length}: ${path.basename(item.outMp4)}`);
        await renderOne(serveUrl, browser, compId, item.propsPath, item.outMp4, crf, concurrency, manifestScale);
      }
    } else {
      if (!propsPath || !outPath) {
        throw new Error("Provide either --batch-manifest <path> or both --props <path> and --out <path>.");
      }
      const crf = Number(args["crf"] ?? (compositionId === "ShortVideo" ? 20 : 22));
      await renderOne(serveUrl, browser, compositionId, propsPath, outPath, crf, concurrency, scale);
    }
  } finally {
    await browser.close({ silent: true });
  }
  console.log("[remotion] Render finished cleanly.");
}

main().catch((err) => {
  console.error("[remotion] FATAL:", err);
  process.exit(1);
});
