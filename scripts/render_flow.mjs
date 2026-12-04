import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import { spawn } from 'node:child_process';
import { once } from 'node:events';

const moduleName = process.env.PLAYWRIGHT_MODULE;
const { chromium } = await import(moduleName ? pathToFileURL(resolve(moduleName)).href : 'playwright');
let browser;
let browserServer;
let encoder;
const stop = async () => {
  encoder?.kill('SIGKILL');
  if (browserServer) {
    let timeout;
    try {
      await Promise.race([
        browserServer.close(),
        new Promise(resolve => { timeout = setTimeout(() => { browserServer.process().kill('SIGKILL'); resolve(); }, 4000); }),
      ]);
    } finally { clearTimeout(timeout); }
  }
};
process.once('SIGTERM', async () => { await stop(); process.exit(1); });
process.once('SIGINT', async () => { await stop(); process.exit(1); });
try {
  const check = process.argv[2] === '--check';
  const config = check ? { chromium: process.argv[3] } : JSON.parse(await readFile(process.argv[2], 'utf8'));
  browserServer = await chromium.launchServer({ headless: true, ...(config.chromium ? { executablePath: config.chromium } : {}) });
  browser = await chromium.connect(browserServer.wsEndpoint());
  if (!check) {
    const plan = JSON.parse(await readFile(config.plan, 'utf8'));
    const script = (await readFile(config.script, 'utf8')).replace(/^export /gm, '');
    const style = await readFile(config.style, 'utf8');
    const mount = config.mount || 'mountFlowMap';
    if (!/^[A-Za-z_$][A-Za-z0-9_$]*$/.test(mount)) throw new Error('Invalid scene mount');
    const fps = config.fps ?? 15;
    if (!Number.isInteger(fps) || fps < 1 || fps > 60) throw new Error('Invalid frame rate');
    // Escape JSON script terminators and unicode separators; user content is textContent only.
    const safe = JSON.stringify(plan).replaceAll('<', '\\u003c').replaceAll('\u2028', '\\u2028').replaceAll('\u2029', '\\u2029');
    const html = `<!doctype html><meta charset="utf-8"><style>${style}</style><div id="root"></div><script>${script}\nwindow.flow = ${mount}(document.getElementById('root'), ${safe});</script>`;
    const pageFile = join(dirname(config.output), 'scene.html');
    await writeFile(pageFile, html, 'utf8');
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
    await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
    await page.goto(pathToFileURL(pageFile).href);
    await page.evaluate(() => document.fonts.ready);
    encoder = spawn(config.ffmpeg, ['-y', '-v', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
      '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-pix_fmt', 'yuv420p',
      '-movflags', '+faststart', config.output], { stdio: ['pipe', 'ignore', 'pipe'] });
    let errorText = '';
    encoder.stderr.on('data', chunk => { errorText += chunk.toString().slice(0, 2000); });
    let pipeError;
    encoder.stdin.on('error', error => { pipeError = error; });
    const finished = new Promise((resolve, reject) => {
      encoder.once('error', reject);
      encoder.once('exit', code => code === 0 ? resolve() : reject(new Error('Video encoder failed')));
    });
    // Attach rejection handling immediately, including early failures before the loop finishes.
    finished.catch(() => {});
    let previousKey, frame;
    const totalFrames = Math.ceil(plan.duration * fps);
    const report = async done => {
      if (config.progress) {
        const temp = config.progress + '.pending';
        await writeFile(temp, JSON.stringify({ done, total: totalFrames }), 'utf8');
        const { rename } = await import('node:fs/promises');
        await rename(temp, config.progress);
      }
    };
    await report(0);
    for (let n = 0; n < totalFrames; n++) {
      if (pipeError || encoder.exitCode !== null) throw new Error('Video encoder stopped');
      const key = await page.evaluate(time => window.flow.seek(time), n / fps);
      if (key !== previousKey) {
        frame = await page.screenshot({ type: 'png' }); previousKey = key;
      }
      if (!encoder.stdin.write(frame)) await Promise.race([once(encoder.stdin, 'drain'), finished.then(() => { throw new Error('Encoder stopped early'); })]);
      if ((n + 1) % 15 === 0) await report(n + 1);
    }
    encoder.stdin.end();
    await finished;
    await report(totalFrames);
    process.stdout.write('Video encoded.\n');
  }
} finally {
  await stop();
}
// This is a standalone worker. Some local browser builds leave a referenced pipe
// after close; the encoded file is complete and cleanup above has finished.
process.exit(0);
