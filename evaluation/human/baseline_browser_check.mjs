// Mock-only browser journey; never contacts a model or the real budget ledger.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { createServer } from 'node:net';
const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const require = createRequire(join(root, 'frontend/package.json'));
const { chromium, expect } = require('@playwright/test');
const folder = mkdtempSync(join(tmpdir(), 'paper2learn-baseline-browser-'));
const python = join(root, 'backend/.venv/bin/python');
const listener = createServer();
await new Promise((resolveListen, reject) => { listener.once('error', reject); listener.listen(0, '127.0.0.1', resolveListen); });
const port = listener.address().port;
await new Promise(resolveClose => listener.close(resolveClose));
const base = `http://127.0.0.1:${port}`;
const child = spawn(python, [join(here, 'baseline.py'), '--mock', '--port', String(port), '--data-dir', folder]);
let output = '';
child.stdout.on('data', data => { output += data; });
child.stderr.on('data', data => { output += data; });
let browser;
try {
  const deadline = Date.now() + 15000;
  let ready = false;
  while (!ready && Date.now() < deadline) {
    try { const result = await fetch(`${base}/api/config`); ready = result.ok && (await result.json()).mock === true; } catch {}
    if (!ready) await new Promise(resolveWait => setTimeout(resolveWait, 100));
  }
  assert(ready, `Mock baseline failed to start: ${output}`);
  browser = await chromium.launch({ ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(base);
  await page.locator('#paper').setInputFiles(join(root, 'frontend/e2e/sample-paper.pdf'));
  await page.locator('#background').fill('No technical background. Synthetic rehearsal only.');
  await page.locator('#upload button').click();
  await expect(page.locator('#question')).toBeVisible();
  const id = new URL(page.url()).searchParams.get('session');
  assert(id);
  let session = await (await page.request.get(`${base}/api/sessions/${id}`)).json();
  assert.equal(session.requests.length, 0, 'Upload must not generate a guide or reply');
  await page.locator('#question').fill('What is the main idea?');
  await page.reload();
  await expect(page.locator('#question')).toHaveValue('What is the main idea?');
  // Let the server accept the request, then lose the delivery response.
  await page.route('**/chat', async route => { await route.fetch(); await route.abort(); }, { times: 1 });
  await page.locator('#send').click();
  await expect(page.locator('#messages')).toContainText('Mock reply for rehearsal only', { timeout: 10000 });
  await expect(page.locator('#question')).toBeEnabled();
  session = await (await page.request.get(`${base}/api/sessions/${id}`)).json();
  assert.equal(session.requests.length, 1);
  const request = session.requests[0];
  const replay = await page.request.post(`${base}/api/sessions/${id}/chat`, { data: { request_id: request.request_id, text: request.text } });
  assert.equal(replay.status(), 202);
  assert.equal((await replay.json()).requests.length, 1, 'Replaying delivery must not duplicate the chat');
  await page.reload();
  await expect(page.locator('#messages')).toContainText('What is the main idea?');
  await expect(page.locator('#messages')).toContainText('Mock reply for rehearsal only');
  const pdf = await page.request.get(base + session.pdf_url);
  assert.equal(pdf.status(), 200);
  assert((await pdf.body()).subarray(0, 5).equals(Buffer.from('%PDF-')));
  assert.match(pdf.headers()['content-security-policy'] || '', /frame-ancestors 'self'/, 'PDF must permit embedding inside the controlled learning page');
  assert.equal((await (await page.request.get(`${base}/api/budget?session_id=${id}`)).json()).mock, true);
  assert.equal(await page.getByRole('button', { name: /quiz|visual|guide/i }).count(), 0);
  if (process.env.STUDY_SCREENSHOTS) {
    await page.screenshot({ path: join(process.env.STUDY_SCREENSHOTS, 'baseline-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile horizontal overflow');
    await page.screenshot({ path: join(process.env.STUDY_SCREENSHOTS, 'baseline-mobile.png'), fullPage: true });
  }
  const exported = spawnSync(python, [join(here, 'baseline.py'), '--mock', '--data-dir', folder, '--export', join(folder, 'export.json')], { encoding: 'utf8' });
  assert.equal(exported.status, 0, exported.stderr);
  const data = JSON.parse(readFileSync(join(folder, 'export.json')));
  assert.equal(data.sessions[0].completed_replies, 1);
  assert.equal(data.sessions[0].mock, true);
  assert(!JSON.stringify(data).includes('What is the main idea?'), 'Private chat must not enter metrics export');

  // The same baseline UI closes its existing DOM and PDF frame at the deadline.
  let active = false;
  let offline = false;
  let end = Date.now() + 60_000;
  await page.route(`**/api/sessions/${id}/study-status`, route => offline ? route.abort() : route.fulfill({ json: {
    bound: true, active, reason: active ? 'learning' : 'not_started',
    remaining_seconds: Math.max(0, (end - Date.now()) / 1000),
    deadline: new Date(end).toISOString(), server_now: new Date().toISOString(), return_url: base + '/',
  } }));
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Start this session from the study.' })).toBeVisible();
  await expect(page.locator('#question')).toHaveCount(0);
  active = true;
  end = Date.now() + 4000;
  await page.reload();
  await expect(page.locator('#learning-countdown')).toBeVisible();
  await page.getByRole('button', { name: 'Read PDF', exact: true }).click();
  await expect(page.locator('#study-paper-frame iframe')).toBeVisible();
  await expect(page.locator('#study-paper-frame iframe')).toHaveAttribute('src', /#toolbar=0$/);
  await expect(page.locator('a[target="_blank"]')).toHaveCount(0);
  await page.route(base + '/', route => route.fulfill({ contentType: 'text/html', body: '<h1>Returned to study questions</h1>' }));
  await page.evaluate(() => { Date.now = () => 0; });
  offline = true;
  await expect(page.locator('#question')).toHaveCount(0, { timeout: 2500 });
  await expect(page.locator('#study-paper-frame iframe')).toHaveCount(0);
  await expect(page).toHaveURL(base + '/', { timeout: 6000 });
  await expect(page.getByRole('heading', { name: 'Returned to study questions' })).toBeVisible();
  assert.deepEqual(errors, []);
  console.log('Baseline browser checks passed: ordinary upload/chat/reload/export, timed-session gating, inline PDF, deadline after network loss/clock change, and automatic return to study.');
} finally {
  if (browser) await browser.close();
  child.kill('SIGTERM');
  rmSync(folder, { recursive: true, force: true });
}
