// تصوير الإعلانات: node render_ads.js  (يحتاج playwright)
const { chromium } = require('playwright'); const path = require('path');
let open; try { open = require(process.env.SHOT_HELPER).open; } catch (e) { open = null; }
const sizes = { sq:[1080,1080], pt:[1080,1350], st:[1080,1920] };
(async () => {
  const b = await chromium.launch();
  for (const ad of (process.env.ADS||'1,2,3,4,5,6').split(',')) for (const [s,[w,h]] of Object.entries(sizes)) {
    const ctx = open ? await open(b, w, h) : await b.newContext({ viewport:{width:w,height:h} });
    const p = await ctx.newPage();
    await p.goto('file://' + path.join(__dirname,'ads.html') + `?ad=${ad}&size=${s}`, { waitUntil:'networkidle' });
    await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(300);
    await p.locator(`[data-ad="${ad}"]`).screenshot({ path: path.join(__dirname,'out',`ad${ad}_${s}.jpg`), type:'jpeg', quality:92 });
    await ctx.close();
  }
  await b.close();
})();
