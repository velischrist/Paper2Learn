// Regression for stale browser credentials after changing study folders/versions.
// Uses one browser origin across real temporary study-server restarts; no model calls.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(resolve(here, '../..'), 'frontend/package.json'));
const { chromium, expect } = require('@playwright/test');
const temporary = mkdtempSync(join(tmpdir(), 'paper2learn-resume-browser-'));
const config = JSON.parse(readFileSync(join(here, 'study.json')));
const configPath = join(temporary, 'study.json');
writeFileSync(configPath, JSON.stringify(config));
const python = process.env.PYTHON || 'python3';
const legacyTokenKey = 'paper2learn-human-study-token-v1';
const legacyEnrollmentKey = 'paper2learn-human-study-enrollment-v1';
let browser, server, base, port = '0', output = '';
const pageErrors = [];

async function stopServer() {
  if (!server) return;
  const prior = server;
  server = null;
  if (prior.exitCode === null) {
    const done = new Promise(resolveExit => prior.once('exit', resolveExit));
    prior.kill('SIGTERM');
    await done;
  }
}

async function startServer(name, { participants = 4, demo = true } = {}) {
  await stopServer();
  output = '';
  server = spawn(python, [join(here, 'server.py'), 'serve', '--port', port,
    '--config', configPath, '--data-dir', join(temporary, name), '--participants', String(participants), ...(demo ? ['--demo'] : [])]);
  server.stdout.on('data', data => { output += data; });
  server.stderr.on('data', data => { output += data; });
  base = await new Promise((resolveUrl, reject) => {
    const timeout = setTimeout(() => reject(new Error(`Study server startup failed: ${output}`)), 10_000);
    const ready = () => {
      const match = output.match(/study: (http:\/\/127\.0\.0\.1:(\d+))/);
      if (!match) return;
      clearTimeout(timeout);
      port = match[2];
      server.stdout.off('data', ready);
      resolveUrl(match[1]);
    };
    server.stdout.on('data', ready);
    server.once('error', error => { clearTimeout(timeout); reject(error); });
    server.once('exit', code => { if (code) { clearTimeout(timeout); reject(new Error(output)); } });
    ready();
  });
  return base;
}

async function api(context, path, payload) {
  const response = payload === undefined ? await context.request.get(base + path)
    : await context.request.post(base + path, { data: payload });
  assert(response.ok(), `Study API failed: ${path}, HTTP ${response.status()}`);
  return response.json();
}

async function storage(page) {
  return page.evaluate(() => Object.fromEntries(Object.entries(localStorage).map(([key, value]) => {
    try { return [key, JSON.parse(value)]; } catch { return [key, value]; }
  })));
}

async function scopedToken(page, namespace) {
  const saved = await storage(page);
  return saved[`paper2learn-human-study-token-v2:${namespace}`];
}

async function welcome(page) {
  await expect(page.locator('#participant_id')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'We couldn’t resume your study.' })).toHaveCount(0);
}

try {
  await startServer('old-version');
  browser = await chromium.launch({ ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}) });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.goto(base);
  await welcome(page);
  const configA = await api(context, '/api/config');
  assert.equal(typeof configA.storage_id, 'string');
  let stateA = await api(context, '/api/start', { participant_id: 'P01', consent: true, background: {} });
  stateA = await api(context, '/api/advance', { token: stateA.token, revision: stateA.revision, response: {} });
  const questionA = stateA.paper.questions[0];
  await page.evaluate(({ legacyTokenKey, legacyEnrollmentKey, token, revision, question }) => {
    // Simulate storage left by the prior frontend, before v2 scopes existed.
    for (const key of Object.keys(localStorage)) if (key.includes("-v2:")) localStorage.removeItem(key);
    localStorage.setItem(legacyTokenKey, JSON.stringify(token));
    localStorage.setItem(legacyEnrollmentKey, JSON.stringify({ participant_id: 'P04', background: { field: 'nontechnical' } }));
    localStorage.setItem(`paper2learn-human-draft:${token}:${revision}`, JSON.stringify({ answers: { [question]: 'dont_know' } }));
  }, { legacyTokenKey, legacyEnrollmentKey, token: stateA.token, revision: stateA.revision, question: questionA.id });

  // Reproduce the screenshot exactly: one origin, old unscoped token, new data.
  await startServer('new-version');
  await page.goto(base);
  await welcome(page);
  const configB = await api(context, '/api/config');
  assert.notEqual(configA.storage_id, configB.storage_id, 'Different study folders shared a browser namespace');
  assert.equal((await storage(page))[legacyTokenKey], stateA.token, 'Old resume credential was erased');
  await expect(page.locator('#participant_id')).toHaveValue('');
  await expect(page.locator('#field')).toHaveValue('');
  await page.locator('#participant_id').selectOption('P01');
  await page.locator('input[name=consent]').check();
  await page.getByRole('button', { name: 'Begin study' }).click();
  await expect(page.locator('#prior_familiarity')).toBeVisible();
  const tokenB = await scopedToken(page, configB.storage_id);
  assert(typeof tokenB === 'string' && tokenB !== stateA.token, 'Fresh enrollment did not save a distinct token');
  await page.locator('#prior_familiarity').selectOption('2');
  await page.locator('#read_before').selectOption('no');

  // Restart and expand participants while keeping the same browser and data.
  await startServer('new-version', { participants: 6 });
  const restartedConfig = await api(context, '/api/config');
  assert.equal(restartedConfig.storage_id, configB.storage_id, 'Restart/assignment extension changed the namespace');
  await page.reload();
  await expect(page.locator('#prior_familiarity')).toHaveValue('2');
  await expect(page.locator('#read_before')).toHaveValue('no');
  await page.locator('button[type=submit]').click();
  await expect(page.locator('.quiz-question')).toHaveCount(4);
  const stateB = await api(context, '/api/session?token=' + encodeURIComponent(tokenB));
  const questionB = stateB.paper.questions[0];
  await page.locator(`input[name="answer_${questionB.id}"][value="${questionB.options[0].id}"]`).check();

  // Return to the old folder: valid legacy credential migrates, its draft stays.
  await startServer('old-version');
  await page.goto(base);
  await expect(page.locator(`input[name="answer_${questionA.id}"][value="dont_know"]`)).toBeChecked();
  assert((await scopedToken(page, configA.storage_id)) === stateA.token, 'Valid legacy resume did not migrate');
  await startServer('new-version', { participants: 6 });
  await page.goto(base);
  await expect(page.locator(`input[name="answer_${questionB.id}"][value="${questionB.options[0].id}"]`)).toBeChecked();
  assert((await scopedToken(page, configB.storage_id)) === tokenB, 'Returning to the newer folder resumed the wrong run');

  // A temporary failure must not be classified as a missing session.
  await page.route('**/api/session?*', route => route.fulfill({ status: 503, json: { error: 'Temporary test interruption' } }));
  await page.reload();
  await expect(page.locator('#retry-load')).toBeVisible();
  await expect(page.locator('#participant_id')).toHaveCount(0);
  assert((await scopedToken(page, configB.storage_id)) === tokenB, 'Transient failure discarded the valid credential');
  await page.unroute('**/api/session?*');
  await page.locator('#retry-load').click();
  await expect(page.locator('.quiz-question')).toHaveCount(4);

  // An explicit bad link must not replace the saved good session.
  await page.goto(base + '/#resume=invalid-test-link');
  await expect(page.locator('#retry-load')).toBeVisible();
  assert((await scopedToken(page, configB.storage_id)) === tokenB, 'Bad explicit resume overwrote the current valid credential');
  await page.locator('#reset-resume').click();
  await expect(page.locator(`input[name="answer_${questionB.id}"][value="${questionB.options[0].id}"]`)).toBeChecked();

  // A hot-loaded frontend must also recover against an older running server.
  await page.route('**/api/config', async route => {
    const response = await route.fetch();
    const payload = await response.json();
    delete payload.storage_id;
    await route.fulfill({ response, json: payload });
  });
  await page.reload();
  await welcome(page);
  await page.unroute('**/api/config');
  await page.reload();
  await expect(page.locator('.quiz-question')).toHaveCount(4);

  // A session started against an older running backend migrates on its next
  // restart when a durable storage ID becomes available.
  const compatibilityContext = await browser.newContext();
  const compatibilityPage = await compatibilityContext.newPage();
  compatibilityPage.on('pageerror', error => pageErrors.push(error.message));
  await compatibilityPage.route('**/api/config', async route => {
    const response = await route.fetch();
    const payload = await response.json();
    delete payload.storage_id;
    await route.fulfill({ response, json: payload });
  });
  await compatibilityPage.goto(base);
  await welcome(compatibilityPage);
  await compatibilityPage.locator('#participant_id').selectOption('P02');
  await compatibilityPage.locator('input[name=consent]').check();
  await compatibilityPage.getByRole('button', { name: 'Begin study' }).click();
  await expect(compatibilityPage.locator('#prior_familiarity')).toBeVisible();
  await compatibilityPage.locator('#prior_familiarity').selectOption('3');
  const compatibilityId = `compat:${encodeURIComponent(config.version)}:demo`;
  const compatibilityToken = await scopedToken(compatibilityPage, compatibilityId);
  assert(typeof compatibilityToken === 'string', 'Old backend did not save a compatibility token');
  await compatibilityPage.unroute('**/api/config');
  await compatibilityPage.reload();
  await expect(compatibilityPage.locator('#prior_familiarity')).toHaveValue('3');
  assert((await scopedToken(compatibilityPage, configB.storage_id)) === compatibilityToken,
    'Upgraded backend did not migrate the valid compatibility token');
  await compatibilityContext.close();

  // An actually deleted scoped session returns to enrollment, retaining its
  // old credential in local recovery storage rather than destroying it.
  const removed = spawnSync(python, [join(here, 'server.py'), 'delete', 'P01', '--confirm', 'P01',
    '--data-dir', join(temporary, 'new-version')], { encoding: 'utf8' });
  assert.equal(removed.status, 0, removed.stderr);
  await page.reload();
  await welcome(page);
  const retained = await storage(page);
  assert(JSON.stringify(retained).includes(tokenB), 'Missing-session recovery destroyed the original credential');
  assert(!await scopedToken(page, configB.storage_id), 'Missing session remained active');
  assert(retained[legacyTokenKey] === stateA.token, 'Other study credential was changed');

  // Real and rehearsal directories share an origin but cannot share a run.
  await startServer('real-mode', { demo: false });
  await page.goto(base);
  await welcome(page);
  const realConfig = await api(context, '/api/config');
  assert.equal(realConfig.demo, false);
  assert.notEqual(realConfig.storage_id, configB.storage_id);
  assert.notEqual(realConfig.storage_id, configA.storage_id);
  assert.equal(pageErrors.length, 0, pageErrors.join('\n'));
  console.log('Resume browser checks passed: stale legacy token recovers to welcome, separate folders/modes, stable restart/participant expansion, valid legacy migration with drafts, switching back resumes the right run, transient failures preserve credentials, bad explicit links preserve good sessions, old-server fallback, and deleted-session recovery. All data were temporary; no model calls.');
} finally {
  await browser?.close();
  await stopServer();
  rmSync(temporary, { recursive: true, force: true });
}
