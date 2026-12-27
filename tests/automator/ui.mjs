// Run only against a fresh instance of the ephemeral fixture lab.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const address = new URL(process.argv[2]);
assert.equal(address.protocol, 'http:');
assert.equal(address.hostname, '127.0.0.1');
const browser = await chromium.launch({ headless:true });
try {
  const page = await browser.newPage({ viewport:{width:1366, height:880} });
  page.setDefaultTimeout(7000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route =>
    new URL(route.request().url()).origin === address.origin ? route.continue() : route.abort());
  await page.goto(address.href);
  const button = name => page.locator('[data-action="'+name+'"]');
  const nav = name => page.locator('[data-page="'+name+'"]').click();
  const api = async () => page.evaluate(async () => (await fetch('/api')).json());
  async function send(name, expected=200) {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url() === address.origin+'/api' && r.request().method()==='POST'),
      button(name).click()
    ]);
    await page.locator('main:not([aria-busy])').waitFor();
    assert.equal(response.status(),expected,await response.text());
    return response.json();
  }
  async function fits() {
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  }
  await button('preview').waitFor();
  const fresh = await api();
  assert.equal(fresh.card.schema, 'kiros.automator.card.v1');
  assert.equal(fresh.card.mode,'fixture');
  assert.equal(fresh.runs.length,0,'Use an empty fixture lab');
  assert(fresh.templates.every(t=>!t.active));
  assert(await button('activate').isDisabled());
  await fits();
  await button('list').click();
  await page.locator('.canvas.list').waitFor();
  await button('down').first().click();
  await send('preview',400);
  assert(await button('test').isDisabled());
  await button('reset').click();
  await button('graph').click();
  await page.locator('#worker').selectOption('Claude');
  await send('preview');
  const verified=await send('test');
  assert.equal(verified.runs.length,0);
  assert(verified.templates[0].tested);
  await send('activate');
  const initial=await send('trigger');
  assert.equal(initial.runs[0].worker,'Claude');
  assert.equal((await send('advance')).runs[0].step,1);
  assert.equal((await send('pause')).runs[0].state,'paused');
  assert(await button('advance').isDisabled());
  assert.equal((await send('resume')).runs[0].state,'ready');
  // A second fixture operator completes step 2. The old view must never start step 3.
  const second=await browser.newPage();
  second.setDefaultTimeout(7000);
  await second.goto(address.href);
  await second.locator('[data-page="Läufe"]').click();
  await second.locator('[data-action="advance"]').click();
  await second.locator('main:not([aria-busy])').waitFor();
  await second.close();
  assert.equal((await api()).runs[0].step,2);
  await send('advance',400);
  assert.match(await page.locator('#notice').innerText(),/Kein erneuter Versand/);
  assert.equal((await api()).runs[0].receipts.length,2);
  const done=await send('advance');
  assert.equal(done.runs[0].state,'completed');
  assert.equal(done.runs[0].receipts.length,3);
  assert(await button('advance').isDisabled());
  const duplicate=await send('redeliver');
  assert.equal(duplicate.runs.length,1);
  assert.deepEqual(duplicate.runs[0].receipts,done.runs[0].receipts);
  assert.match(duplicate.message,/Duplikat/);
  await page.setViewportSize({width:375,height:790});
  for (const name of ['Läufe','Übersicht','Vorlagen','Skills','Hooks','Workflows']) {
    await nav(name);
    await fits();
  }
  await send('trigger');
  assert.equal((await send('stop')).runs[0].state,'stopped');
  await nav('Workflows');
  await send('rollback');
  assert(await button('trigger').isDisabled());
  await page.locator('#workflow').selectOption('prices');
  await button('down').first().click();
  await send('preview');
  await send('test');
  await send('activate');
  const priceRun=await send('trigger');
  const ordered=priceRun.runs[0].steps.map(s=>s.id);
  assert.deepEqual(ordered,[fresh.templates.find(t=>t.id==='prices').steps[1].id,
    fresh.templates.find(t=>t.id==='prices').steps[0].id,'prices.diff']);
  for (const _ of ordered) await send('advance');
  assert.equal((await api()).runs[0].state,'completed');
  await fits();
  assert.deepEqual(errors,[]);
  console.log('PASS desktop/mobile, dependency rejection, preview, test, activate, worker, pause, resume, stale step rejection, receipts, deduplication, stop, rollback, reordered price check');
} finally {
  await browser.close();
}
