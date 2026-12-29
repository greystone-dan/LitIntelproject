// Opens the real reader page in Chromium with made-up data and presses the "Go to paragraph" buttons.
// usage: node reader_go_to_paragraph.js <base_url>   prints one JSON line with where each paragraph ended up
const { chromium } = require('playwright');
const base = process.argv[2];
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(base + '/data-explorer?case_id=7');
  await page.waitForSelector('#decisionBody .fmt-para[data-para="60"]', { state: 'attached' });
  await page.click('#decisionTarget [data-v6-tab="intel"]');
  await page.waitForSelector('[data-v6-sides] details', { state: 'attached' });
  await page.waitForSelector('[data-v6-usage] details', { state: 'attached' });
  // where the paragraph is inside the part of the text column that shows on screen, once the scroll has settled
  const place = (n) => page.evaluate(async (n) => {
    const find = () => document.querySelector(`#decisionBody .fmt-para[data-para="${n}"]`);
    const pane = document.querySelector('.reader-pane.source');
    let last = null, same = 0;
    for (let i = 0; i < 100 && same < 8; i++) {
      await new Promise((r) => setTimeout(r, 50));
      const top = find() ? find().getBoundingClientRect().top : null;
      same = top === last ? same + 1 : 0;
      last = top;
    }
    const el = find();
    if (!el) return { shown: false };
    const a = el.getBoundingClientRect(), b = pane.getBoundingClientRect();
    const low = Math.max(b.top, 0), high = Math.min(b.bottom, innerHeight);
    return { shown: a.top >= low && a.bottom <= high, top: a.top, low, high, scrolled: pane.scrollTop };
  }, n);
  const press = async (box, n) => {
    const button = page.locator(`${box} [data-v6-gopara="${n}"]`);
    await button.evaluate((b) => { b.closest('details').open = true; });
    const before = await place(n);
    await button.click();
    return { before, after: await place(n) };
  };
  const out = {};
  out.usage = await press('[data-v6-usage]', 45);
  out.back = await press('[data-v6-sides]', 5);
  out.sides = await press('[data-v6-sides]', 60);
  await press('[data-v6-sides]', 5);
  await page.evaluate(() => setReaderMode('chunks'));
  out.fromChunks = await press('[data-v6-sides]', 60);
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
