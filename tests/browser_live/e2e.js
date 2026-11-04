// Drives the private Live Analysis page in real Chromium and records every request the browser makes.
// usage: node e2e.js <base_url> <docx> <pdf>   (DRAFT env var = the pasted text)
const { chromium } = require('playwright');
const [base, docx, pdf] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch();
  const out = {};
  for (const kind of ['paste', 'docx', 'pdf']) {
    const page = await browser.newPage();
    const reqs = [];
    page.on('request', (r) => reqs.push({ url: r.url(), method: r.method(), body: r.postData() || '' }));
    await page.goto(base + '/live-analysis/private');
    if (kind === 'paste') await page.fill('#laText', process.env.DRAFT);
    else await page.setInputFiles('#laFile', kind === 'docx' ? docx : pdf);
    await page.click('#laAnalyze');
    await page.waitForSelector('#caseReaderPanel:not([hidden])', { timeout: 180000 });
    await page.waitForSelector('#decisionTarget >> text=/.+/', { timeout: 30000 });
    out[kind] = {
      requests: reqs,
      reader: await page.innerText('#caseReaderPanel'),
      sent: await page.innerText('#laSentBody').catch(() => ''),
      error: await page.innerText('#laError').catch(() => ''),
      title: await page.innerText('#decisionTitle'),
    };
    await page.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
