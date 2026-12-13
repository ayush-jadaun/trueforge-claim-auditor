// Frame-by-frame render of scene.html with Playwright + Chromium, then encode with ffmpeg.
//
//   node render.mjs                 1920x1080 -> mp4 + webm + poster + json
//   node render.mjs --mobile        1080x1350 -> bimaaudit-demo-mobile.mp4
//   node render.mjs --stills 3,12,31  only write PNG stills to frames/stills (for QA)
//   options: --fps 30  --keep (keep frames/)  --out <dir>
//
// Time is driven explicitly: for frame i we call window.seek(i / fps) and take a screenshot,
// so every frame is exact and the output is reproducible.
import { chromium } from 'playwright';
import { spawnSync } from 'node:child_process';
import { mkdirSync, rmSync, statSync, writeFileSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (name, def) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : def; };
const MOBILE = args.includes('--mobile');
const FPS = Number(opt('--fps', 30));
const OUT = resolve(opt('--out', join(here, '..', 'web', 'public', 'media')));
const STILLS = opt('--stills', null);
const FRAMES = join(here, 'frames', MOBILE ? 'mobile' : 'main');

function ff(argv) {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...argv], { stdio: 'inherit' });
  if (r.status !== 0) throw new Error('ffmpeg failed: ' + argv.join(' '));
}
const size = f => (statSync(f).size / 1048576).toFixed(2) + ' MB';

const browser = await chromium.launch();
const url = pathToFileURL(join(here, 'scene.html')).href + (MOBILE ? '?format=mobile' : '');
const W = MOBILE ? 1080 : 1920, H = MOBILE ? 1350 : 1080;
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
await page.goto(url);
await page.evaluate(() => window.sceneReady);
const meta = await page.evaluate(() => window.VIDEO);
const stage = page.locator('#stage');

async function shot(t, file) {
  await page.evaluate(tt => window.seek(tt), t);
  await stage.screenshot({ path: file, type: 'png', animations: 'disabled', caret: 'hide' });
}

if (STILLS) {
  const dir = join(here, 'frames', 'stills');
  mkdirSync(dir, { recursive: true });
  for (const t of STILLS.split(',').map(Number)) {
    const f = join(dir, `${MOBILE ? 'm' : 'd'}-${t.toFixed(1)}.png`);
    await shot(t, f);
    console.log(f);
  }
  await browser.close();
  process.exit(0);
}

rmSync(FRAMES, { recursive: true, force: true });
mkdirSync(FRAMES, { recursive: true });
mkdirSync(OUT, { recursive: true });
const total = Math.round(meta.duration * FPS);
const t0 = Date.now();
for (let i = 0; i < total; i++) {
  await shot(i / FPS, join(FRAMES, `f${String(i).padStart(5, '0')}.png`));
  if (i % 150 === 0) console.log(`frame ${i}/${total}  ${((Date.now() - t0) / 1000).toFixed(0)}s`);
}
const posterPng = join(FRAMES, 'poster.png');
if (!MOBILE) await shot(meta.poster, posterPng);
await browser.close();

const input = ['-framerate', String(FPS), '-i', join(FRAMES, 'f%05d.png')];
if (MOBILE) {
  const mp4 = join(OUT, 'bimaaudit-demo-mobile.mp4');
  ff([...input, '-c:v', 'libx264', '-preset', 'slow', '-crf', '23', '-pix_fmt', 'yuv420p', '-tune', 'animation', '-movflags', '+faststart', '-an', mp4]);
  console.log(mp4, size(mp4));
} else {
  const mp4 = join(OUT, 'bimaaudit-demo.mp4');
  const webm = join(OUT, 'bimaaudit-demo.webm');
  const jpg = join(OUT, 'bimaaudit-demo-poster.jpg');
  ff([...input, '-c:v', 'libx264', '-preset', 'slow', '-crf', '22', '-pix_fmt', 'yuv420p', '-tune', 'animation', '-movflags', '+faststart', '-an', mp4]);
  const pass = join(FRAMES, 'vp9');
  const vp9 = ['-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', '34', '-pix_fmt', 'yuv420p', '-row-mt', '1', '-deadline', 'good', '-cpu-used', '2', '-an', '-passlogfile', pass];
  ff([...input, ...vp9, '-pass', '1', '-f', 'webm', process.platform === 'win32' ? 'NUL' : '/dev/null']);
  ff([...input, ...vp9, '-pass', '2', webm]);
  ff(['-i', posterPng, '-q:v', '4', jpg]);
  writeFileSync(join(OUT, 'bimaaudit-demo.json'), JSON.stringify({
    duration_s: meta.duration, width: meta.width, height: meta.height, fps: FPS, has_audio: false,
    poster_t: meta.poster,
    sources: { mp4: '/media/bimaaudit-demo.mp4', webm: '/media/bimaaudit-demo.webm', poster: '/media/bimaaudit-demo-poster.jpg',
      ...(existsSync(join(OUT, 'bimaaudit-demo-mobile.mp4')) ? { mobile_mp4: '/media/bimaaudit-demo-mobile.mp4' } : {}) },
    chapters: meta.chapters,
  }, null, 2) + '\n');
  for (const f of [mp4, webm, jpg]) console.log(f, size(f));
}
if (!args.includes('--keep')) rmSync(FRAMES, { recursive: true, force: true });
console.log(`done in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
