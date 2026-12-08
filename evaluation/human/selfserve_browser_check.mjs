// Free UI check with the real study state machine and simulated learning preparation/downloads.
// Backend preparation, packaging, and real mock-app integration are tested separately.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(resolve(here, '../..'), 'frontend/package.json'));
const { chromium, expect } = require('@playwright/test');
const temporary = mkdtempSync(join(tmpdir(), 'paper2learn-selfserve-ui-'));
const config = JSON.parse(readFileSync(join(here, 'study.json')));
config.learning_seconds = 3;
writeFileSync(join(temporary, 'study.json'), JSON.stringify(config));
const server = spawn(process.env.PYTHON || 'python3', [join(here, 'server.py'), 'serve', '--demo', '--port', '0', '--config', join(temporary, 'study.json'), '--data-dir', join(temporary, 'data')]);
let browser, output = '';
server.stdout.on('data', data => { output += data.toString(); });
server.stderr.on('data', data => { output += data.toString(); });
const errors = [];
const preparationCalls = [];
let preparationChecks = 0;
const prepared = new Map();
let failDownload = true;
let downloadCalls = 0;
const zip = Buffer.from('504b0506000000000000000000000000000000000000', 'hex');

try {
  const base = await new Promise((resolveUrl, reject) => {
    const timeout = setTimeout(() => reject(new Error(`Study server failed to start: ${output}`)), 10_000);
    const onData = () => {
      const match = output.match(/study: (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) { clearTimeout(timeout); server.stdout.off('data', onData); resolveUrl(match[1]); }
    };
    server.stdout.on('data', onData);
    server.on('error', reject);
    server.on('exit', code => { if (code) { clearTimeout(timeout); reject(new Error(output)); } });
    onData();
  });
  browser = await chromium.launch({ ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}) });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, acceptDownloads: true });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/api/config', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), self_serve: true } });
  });
  const stateFor = async token => (await page.request.get(`${base}/api/session?token=${encodeURIComponent(token)}`)).json();
  const publicConfig = await (await page.request.get(`${base}/api/config`)).json();
  const tokenKey = `paper2learn-human-study-token-v2:${publicConfig.storage_id}`;
  const currentToken = async () => page.evaluate(key => JSON.parse(localStorage.getItem(key)), tokenKey);
  // Real learning interfaces and their hard cutoffs are covered by the full-stack
  // check. Here, intercept only the assigned fake pages so same-tab navigation
  // can be exercised without contacting any live app or model.
  for (const condition of Object.values(config.conditions)) {
    await page.route(`${condition.base_url}/?session=ui-prepared-*`, route => route.fulfill({
      contentType: 'text/html', body: '<!doctype html><html><body><h1>Simulated learning page</h1></body></html>',
    }));
  }
  await page.route('**/api/prepare', async route => {
    const payload = route.request().postDataJSON();
    const current = await stateFor(payload.token);
    assert.equal(current.stage, 'ready', 'Preparation was requested before the prequiz finished');
    assert.equal(payload.revision, current.revision);
    preparationCalls.push({ index: current.paper_index, retry: payload.retry });
    const key = `${payload.token}:${current.paper_index}`;
    let result = prepared.get(key);
    if (!result) {
      result = { status: current.paper_index === 0 ? 'preparing' : 'error', message: 'Simulated preparation', can_retry: current.paper_index !== 0 };
      prepared.set(key, result);
    }
    if (payload.retry) {
      assert.equal(result.status, 'error');
      result = { status: 'ready', app_url: `${config.conditions[current.condition].base_url}/?session=ui-prepared-${current.paper_index}` };
      prepared.set(key, result);
    }
    await route.fulfill({ json: result });
  });
  await page.route('**/api/preparation?*', async route => {
    preparationChecks += 1;
    const token = new URL(route.request().url()).searchParams.get('token');
    const current = await stateFor(token);
    await route.fulfill({ json: prepared.get(`${token}:${current.paper_index}`) || { status: 'idle' } });
  });
  await page.route('**/api/results', async route => {
    assert.equal(route.request().method(), 'POST');
    const payload = route.request().postDataJSON();
    assert.deepEqual(Object.keys(payload), ['token']);
    const current = await stateFor(payload.token);
    assert(['complete', 'stopped'].includes(current.stage));
    downloadCalls += 1;
    if (failDownload) {
      failDownload = false;
      await route.fulfill({ status: 503, json: { error: 'Simulated export interruption. Please retry.' } });
    } else await route.fulfill({ body: zip, contentType: 'application/zip', headers: { 'Content-Disposition': `attachment; filename="paper2learn-${current.participant_id}-results.zip"` } });
  });
  await page.goto(base);
  await page.locator('#participant_id').selectOption('P01');
  await page.locator('input[name=consent]').check();
  await page.locator('button[type=submit]').click();
  assert.equal(preparationCalls.length, 0);
  const requiredQuiz = async expectedStage => {
    await expect(page.locator('.quiz-question')).toHaveCount(4);
    await expect(page.locator('.quiz-question .skip')).toHaveCount(0);
    const token = await currentToken();
    const before = await stateFor(token);
    assert.equal(before.stage, expectedStage);
    assert.equal(await page.locator('#study-form').evaluate(form => form.checkValidity()), false);
    await page.locator('button[type=submit]').click();
    assert.equal((await stateFor(token)).revision, before.revision, 'Unanswered quiz must not advance');
    const rejected = await page.request.post(`${base}/api/advance`, { data: {
      token, revision: before.revision, response: { answers: {} },
    } });
    assert.equal(rejected.status(), 400, 'Server must reject missing quiz answers too');
    const uncertain = page.locator('.quiz-question input[value="dont_know"]');
    await uncertain.first().check();
    await page.locator('button[type=submit]').click();
    assert.equal((await stateFor(token)).revision, before.revision, 'One answer must not satisfy the complete quiz');
    for (const option of await uncertain.all()) await option.check();
    assert.equal(await page.locator('#study-form').evaluate(form => form.checkValidity()), true);
    await page.locator('button[type=submit]').click();
  };
  for (let index = 0; index < 2; index += 1) {
    await expect(page.locator('#prior_familiarity')).toBeVisible();
    await page.locator('button[type=submit]').click();
    await expect(page.locator('.quiz-question')).toHaveCount(4);
    assert.equal(preparationCalls.filter(call => call.index === index).length, 0);
    await requiredQuiz('pre');
    await expect(page.locator('#preparation-status')).toBeVisible();
    await expect(page.locator('#app_url')).toBeHidden();
    await expect(page.locator('#timer')).toHaveCount(0);
    await expect(page.locator('#open-app')).toHaveCount(0);
    await expect(page.locator('#page-ready')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Start learning', exact: false })).toBeHidden();
    if (index === 0) {
      await expect.poll(() => preparationCalls.length).toBe(1);
      const checksBeforeReload = preparationChecks;
      await page.reload();
      await expect.poll(() => preparationChecks).toBeGreaterThan(checksBeforeReload);
      assert.equal(preparationCalls.length, 1, 'Reload should check status without creating a new session');
      assert.equal(prepared.size, 1, 'Reload should reuse the same preparation');
      const token = await currentToken();
      prepared.set(`${token}:0`, { status: 'ready', app_url: `${config.conditions.baseline.base_url}/?session=ui-prepared-0` });
    } else {
      await expect(page.locator('#retry-preparation')).toHaveText('Try preparation again');
      assert.equal(preparationCalls.filter(call => call.index === 1).length, 1, 'A failed model preparation must not retry itself');
      await page.locator('#retry-preparation').click();
      await expect.poll(() => preparationCalls.at(-1).retry).toBe(true);
    }
    await expect(page.getByRole('button', { name: 'Start learning', exact: false })).toBeVisible();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile ready page overflow');
    const token = await currentToken();
    const beforeLearning = await stateFor(token);
    assert.equal(beforeLearning.learning_started_at, null, 'Preparation must be outside the timer');
    const appUrl = prepared.get(`${token}:${index}`).app_url;
    await page.locator('button[type=submit]').click();
    await page.waitForURL(appUrl);
    await expect(page.getByRole('heading', { name: 'Simulated learning page' })).toBeVisible();
    assert.equal(context.pages().length, 1, 'Starting learning must use the same browser tab');
    const duringLearning = await stateFor(token);
    assert.equal(duringLearning.stage, 'learning');
    assert(duringLearning.learning_started_at && duringLearning.learning_deadline, 'Opening the assigned page must start the timer');
    await expect.poll(async () => (await stateFor(token)).stage, { timeout: 6000 }).toBe('learning_notes');
    await page.goto(base);
    await expect(page.locator('#interruptions')).toBeVisible();
    await page.locator('button[type=submit]').click();
    await requiredQuiz('post');
    await expect(page.getByRole('heading', { name: 'Apply what you learned', exact: true })).toBeVisible();
    await requiredQuiz('application');
    await expect(page.locator('#most_helpful')).toBeVisible();
    await expect(page.locator('.clear-rating')).toHaveCount(0);
    assert.equal(await page.locator('#study-form').evaluate(form => form.checkValidity()), false);
    await page.locator('button[type=submit]').click();
    assert.equal((await stateFor(token)).stage, 'survey', 'All six software ratings are required');
    for (const rating of ['confidence', 'clarity', 'ease', 'enjoyment', 'reuse']) {
      await page.locator(`input[name="${rating}"][value="3"]`).check();
    }
    await page.locator('button[type=submit]').click();
    assert.equal((await stateFor(token)).stage, 'survey', 'Five ratings must not satisfy the six required ratings');
    await page.locator('input[name="background_fit"][value="3"]').check();
    await page.locator('button[type=submit]').click();
  }
  await expect(page.locator('#comparison')).toBeVisible();
  assert.equal(await page.locator('#study-form').evaluate(form => form.checkValidity()), false);
  await page.locator('button[type=submit]').click();
  assert.equal((await stateFor(await currentToken())).stage, 'final', 'Final preference is required');
  await page.locator('#preferred_approach').selectOption('unsure');
  await page.locator('button[type=submit]').click();
  await expect(page.locator('#download-results')).toBeVisible();
  await expect(page.locator('body')).not.toContainText('Edward');
  await expect(page.locator('body')).toContainText('Send this ZIP to the person who invited you.');
  await page.locator('#download-results').click();
  await expect(page.locator('#form-error')).toContainText('Simulated export interruption');
  await expect(page.locator('#download-results')).toBeEnabled();
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const downloadEvent = page.waitForEvent('download');
    await page.locator('#download-results').click();
    const download = await downloadEvent;
    assert.equal(download.suggestedFilename(), 'paper2learn-P01-results.zip');
    assert.deepEqual(readFileSync(await download.path()), zip);
  }
  await page.reload();
  await expect(page.locator('#download-results')).toBeVisible();
  await page.getByText('Facilitator: prepare for the next participant', { exact: true }).click();
  await page.locator('#new-participant').click();
  await page.locator('#participant_id').selectOption('P02');
  await page.locator('input[name=consent]').check();
  await page.locator('button[type=submit]').click();
  await page.locator('#stop-study').click();
  await page.locator('#confirm-stop').click();
  await expect(page.getByRole('heading', { name: 'Your study has stopped.' })).toBeVisible();
  const partialEvent = page.waitForEvent('download');
  await page.locator('#download-results').click();
  assert.equal((await partialEvent).suggestedFilename(), 'paper2learn-P02-results.zip');
  assert.equal(downloadCalls, 4);
  assert.deepEqual(errors, []);
  console.log('Self-serve UI checks passed: all quiz items required with dont_know accepted, six ratings/final preference required with comments optional, preparation only after prequiz, reload reuse, explicit retry, single Start learning action with same-tab navigation and fixed server deadline, both conditions, failed/repeated ZIP download, resume and partial results. Learning pages/APIs and ZIP bytes were simulated; no paid calls.');
} finally {
  if (browser) await browser.close();
  if (server.exitCode === null && server.signalCode === null) {
    const exited = new Promise(resolveExit => server.once('exit', resolveExit));
    server.kill('SIGTERM');
    await exited;
  }
  rmSync(temporary, { recursive: true, force: true });
}
