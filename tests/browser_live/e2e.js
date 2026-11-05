// Drives the private Live Analysis page in real Chromium and records every request the browser makes.
// usage: node e2e.js <base_url> <docx> <pdf>   (DRAFT env var = the pasted text)
const pw = require('playwright');
const engine = pw[process.env.PW_BROWSER || 'chromium'];
const [base, docx, pdf] = process.argv.slice(2);
(async () => {
  const browser = await engine.launch();
  const device = process.env.PW_DEVICE ? pw.devices[process.env.PW_DEVICE] : {};
  const out = {};
  for (const kind of ['paste', 'docx', 'pdf']) {
    const page = await browser.newPage(device);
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
