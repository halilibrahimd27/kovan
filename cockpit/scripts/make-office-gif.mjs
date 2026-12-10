// Records docs/office.gif from `kovan --demo` (synthetic data only): the office with the demo crews at their desks
// while the built-in tour runs a small job from the boss's request to the pull request.
//
//   python3 -m kovan --demo --no-browser      # serves on 127.0.0.1:8789
//   node scripts/make-office-gif.mjs [chrome-path]   # needs ffmpeg on PATH
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const BASE = 'http://127.0.0.1:8789';
const OUT = new URL('../docs/office.gif', import.meta.url).pathname;
const SPEED = 4;          // the tour's own clock: walking, speech bubbles and waits all scale with it
const LIMIT = 60;         // seconds; the recording stops shortly after the tour says "Done"
const CHROME = process.argv[2] || [
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
].find(existsSync);
if (!CHROME) throw new Error('Chrome not found; pass its path as the first argument');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const work = mkdtempSync(join(tmpdir(), 'kovan-office-gif-'));
// No --disable-gpu: the office is WebGL. Without a GPU Chrome falls back to SwiftShader.
const chrome = spawn(CHROME, ['--headless=new', '--enable-unsafe-swiftshader', '--no-first-run', '--no-default-browser-check',
  '--hide-scrollbars', '--remote-debugging-port=9338', `--user-data-dir=${join(work, 'profile')}`, 'about:blank'], { stdio: 'ignore' });
let target;
for (let i = 0; i < 60 && !target; i++) {
  try { target = (await (await fetch('http://127.0.0.1:9338/json/list')).json()).find((t) => t.type === 'page'); } catch {}
  if (!target) await sleep(200);
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let seq = 0;
const waiting = {};
ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting[m.id]) { waiting[m.id](m); delete waiting[m.id]; } };
const cmd = (method, params = {}) => new Promise((r) => { const id = ++seq; waiting[id] = r; ws.send(JSON.stringify({ id, method, params })); });
const js = async (expression) => (await cmd('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result?.result?.value;

await cmd('Page.enable');
await cmd('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
await cmd('Page.navigate', { url: `${BASE}/office` });
await sleep(1500);
await js(`localStorage.setItem('kovan.lang', 'en');
  localStorage.setItem('kovan.office.v1', JSON.stringify({ boss: 'Boss', cat: 'Mochi', names: {}, auto: {}, look: 'short' })); true`);
await cmd('Page.navigate', { url: 'about:blank' });
await cmd('Page.navigate', { url: `${BASE}/office?tour&auto&speed=${SPEED}` });
await sleep(1200);   // models load before the first frame

const frames = [];
let n = 0, last = Date.now();
let end = last + LIMIT * 1000;
while (Date.now() < end) {
  if (end - Date.now() > 2500 && await js(`document.body.innerText.includes('The pull request is open')`)) end = Date.now() + 2000;
  const r = await cmd('Page.captureScreenshot', { format: 'jpeg', quality: 92 });
  const now = Date.now();
  if (frames.length) frames.at(-1).seconds = (now - last) / 1000;
  last = now;
  const file = join(work, `f${String(n++).padStart(4, '0')}.jpg`);
  writeFileSync(file, Buffer.from(r.result.data, 'base64'));
  frames.push({ file, seconds: 0.15 });
  await sleep(110);
}
frames.at(-1).seconds = 2.5;   // rest on the last frame before the loop starts again
console.log('errors in page:', await js('JSON.stringify(window.__errors || [])'));
ws.close();
chrome.kill();

const list = frames.map((f) => `file '${f.file}'\nduration ${f.seconds.toFixed(3)}`).join('\n') + `\nfile '${frames.at(-1).file}'\n`;
writeFileSync(join(work, 'frames.txt'), list);
const ff = (args) => { const r = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', ...args], { stdio: 'inherit' }); if (r.status) throw new Error('ffmpeg failed'); };
const scale = 'fps=8,scale=960:-1:flags=lanczos';
ff(['-f', 'concat', '-safe', '0', '-i', join(work, 'frames.txt'), '-vf', `${scale},palettegen=max_colors=128:stats_mode=diff`, join(work, 'palette.png')]);
ff(['-f', 'concat', '-safe', '0', '-i', join(work, 'frames.txt'), '-i', join(work, 'palette.png'),
  '-lavfi', `${scale}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle`, '-loop', '0', OUT]);
rmSync(work, { recursive: true, force: true });
console.log('saved', OUT, frames.length, 'frames');
process.exit(0);
