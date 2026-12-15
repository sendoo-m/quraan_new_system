// تصدير الفيديو: node render_video.js [fps] [out.mp4]
// نسخة بيع النظام: MODE=system node render_video.js 30 quraan_system.mp4
// يلتقط كل إطار بـ render(t) ويمرره مباشرة إلى ffmpeg
const { chromium } = require('playwright'); const path = require('path'); const { spawn } = require('child_process');
let open; try { open = require(process.env.SHOT_HELPER).open; } catch (e) { open = null; }
const FPS = +(process.argv[2] || 30), OUT = process.argv[3] || path.join(__dirname, 'quraan_motion.mp4');
const PREVIEW = process.env.PREVIEW; // مثال: PREVIEW=1,7,14 لالتقاط صور لثوانٍ معينة فقط
(async () => {
  const b = await chromium.launch();
  const ctx = open ? await open(b, 1080, 1080) : await b.newContext({ viewport: { width: 1080, height: 1080 } });
  const p = await ctx.newPage();
  await p.goto('file://' + path.join(__dirname, 'motion.html') + (process.env.MODE ? '?mode=' + process.env.MODE : ''), { waitUntil: 'networkidle' });
  await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(500);
  if (PREVIEW) {
    for (const s of PREVIEW.split(',')) { await p.evaluate(t => render(t), +s);
      await p.screenshot({ path: path.join(__dirname, `preview_${s}.png`) }); }
    return b.close();
  }
  const D = await p.evaluate(() => DURATION), N = Math.round(D * FPS);
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'medium', '-crf', '20', '-movflags', '+faststart', OUT],
    { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = 0; i < N; i++) {
    await p.evaluate(t => render(t), i / FPS);
    const buf = await p.screenshot({ type: 'jpeg', quality: 92 });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 150 === 0) console.log(`frame ${i}/${N}`);
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
  await b.close(); console.log('done ->', OUT);
})();
