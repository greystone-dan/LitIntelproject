// Drives the private-mode page in real Chromium and records every request the browser makes.
// usage: node e2e.js <base_url> <docx> <pdf> <marker>
const { chromium } = require('playwright');
const [base, docx, pdf, marker] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch();
  const out = {};
  for (const kind of ['paste', 'docx', 'pdf']) {
    const page = await browser.newPage();
    const reqs = [];
    page.on('request', (r) => reqs.push({ url: r.url(), method: r.method(), body: r.postData() || '' }));
    await page.goto(base + '/live-analysis/private');
    if (kind === 'paste') await page.fill('#text', `${marker} The Applicant relies on Vavilov, 2019 SCC 65 and 2020 FC 1. `);
    else await page.setInputFiles('#file', kind === 'docx' ? docx : pdf);
    await page.click('#go');
    await page.waitForSelector('#result:not([hidden])', { timeout: 30000 });
    out[kind] = {
      requests: reqs,
      rows: await page.$$eval('#rows tr', (t) => t.map((r) => r.innerText)),
      doc: await page.innerText('#doc'),
      sent: await page.innerText('#sent'),
      error: await page.innerText('#err'),
    };
    await page.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
