// Free, isolated browser verification. Uses the existing frontend Playwright dependency.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const require = createRequire(join(root, 'frontend/package.json'));
const { chromium, expect } = require('@playwright/test');
const temporary = mkdtempSync(join(tmpdir(), 'paper2learn-human-browser-'));
const config = JSON.parse(readFileSync(join(here, 'study.json')));
config.learning_seconds = 2;
// Preserve coverage of the optional manual facilitator workflow. The self-serve
// check and backend deadline tests cover enforced automatic expiry separately.
config.enforce_learning_deadline = false;
writeFileSync(join(temporary, 'study.json'), JSON.stringify(config));
const dataDir = join(temporary, 'data');
const server = spawn(process.env.PYTHON || 'python3', [join(here, 'server.py'), 'serve', '--demo', '--port', '0', '--config', join(temporary, 'study.json'), '--data-dir', dataDir]);
let browser;
let serverOutput = '';
server.stdout.on('data', data => { serverOutput += data.toString(); });
server.stderr.on('data', data => { serverOutput += data.toString(); });
const errors = [];
const snapshots = process.env.STUDY_SCREENSHOTS;

try {
  const base = await new Promise((resolveUrl, reject) => {
    const timeout = setTimeout(() => reject(new Error(`Study server failed to start: ${serverOutput}`)), 10_000);
    const onData = () => {
      const match = serverOutput.match(/study: (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) { clearTimeout(timeout); server.stdout.off('data', onData); resolveUrl(match[1]); }
    };
    server.stdout.on('data', onData);
    server.on('error', reject);
    server.on('exit', code => { if (code) { clearTimeout(timeout); reject(new Error(serverOutput)); } });
    onData();
  });
  browser = await chromium.launch({ ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}) });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(base);
  await expect(page.locator('#participant_id')).toBeVisible();
  if (snapshots) await page.screenshot({ path: join(snapshots, 'study-welcome.png'), fullPage: true });
  const publicConfig = await (await page.request.get(`${base}/api/config`)).json();
  assert(!JSON.stringify(publicConfig).includes('source_note'));
  assert(!JSON.stringify(publicConfig).includes('"answer"'));
  for (const paper of config.papers) for (const q of paper.application_questions || []) {
    assert(!JSON.stringify(publicConfig).includes(q.prompt), 'Fresh question leaked in public configuration');
  }
  await page.locator('#participant_id').selectOption('P01');
  await page.locator('input[name=consent]').check();
  await page.getByRole('button', { name: 'Begin study' }).click();

  for (const assignment of config.assignments.P01) {
    const paper = config.papers.find(p => p.id === assignment.paper_id);
    const condition = assignment.condition;
    await expect(page.locator('#prior_familiarity')).toBeVisible();
    await page.locator('#prior_familiarity').selectOption('0');
    await page.locator('#read_before').selectOption('no');
    await page.locator('input[name=confidence][value="1"]').check();
    await page.locator('button[type=submit]').click();
    const first = paper.questions[0];
    await expect(page.locator(`input[name="answer_${first.id}"][value="dont_know"]`)).toBeVisible();
    await expect(page.locator('.quiz-question')).toHaveCount(4);
    await expect(page.locator('.quiz-question .skip')).toHaveCount(0);
    for (const q of paper.application_questions || []) await expect(page.getByText(q.prompt, { exact: true })).toHaveCount(0);
    await page.locator(`input[name="answer_${first.id}"][value="dont_know"]`).check();
    await page.reload();
    await expect(page.locator(`input[name="answer_${first.id}"][value="dont_know"]`)).toBeChecked();
    for (const q of paper.questions) await page.locator(`input[name="answer_${q.id}"][value="dont_know"]`).check();
    await page.locator('button[type=submit]').click();
    await expect(page.locator('#app_url')).toBeVisible();
    const conditionUrl = config.conditions[condition].base_url;
    const realSessionUrl = condition === 'baseline' ? process.env.STUDY_BASELINE_SESSION_URL : process.env.STUDY_PAPER2LEARN_SESSION_URL;
    await page.locator('#app_url').fill(realSessionUrl || `${conditionUrl}/?session=browser-check-${paper.id}`);
    await page.locator('#page-ready').check();
    await page.locator('button[type=submit]').click();
    await expect(page.locator('#timer')).toBeVisible();
    await page.reload();
    await expect(page.locator('#timer')).toBeVisible();
    if (realSessionUrl) {
      const learningPage = await page.context().newPage();
      const response = await learningPage.goto(realSessionUrl);
      assert(response.ok(), 'Linked learning app failed to open');
      await expect(learningPage.locator('body')).toContainText(/mock/i);
      await expect(learningPage.locator('textarea:visible').first()).toBeVisible();
      await learningPage.close();
      console.log(`Verified linked ${condition} mock app during the study.`);
    }
    await expect(page.locator('#time-finished')).toBeVisible({ timeout: 6000 });
    await page.locator('button[type=submit]').click();
    await expect(page.locator('#interruptions')).toBeVisible();
    await page.locator('#interruptions').fill('Automated notes entered after learning ended.');
    await page.locator('button[type=submit]').click();
    await expect(page.locator('.quiz-question')).toHaveCount(4);
    for (const q of paper.application_questions || []) await expect(page.getByText(q.prompt, { exact: true })).toHaveCount(0);
    for (const q of paper.questions) await page.locator(`input[name="answer_${q.id}"][value="${q.answer}"]`).check();
    await page.locator('button[type=submit]').click();
    const application = paper.application_questions || [];
    if (application.length) {
      await expect(page.getByRole('heading', { name: 'Apply what you learned', exact: true })).toBeVisible();
      await expect(page.locator('.quiz-question')).toHaveCount(application.length);
      for (const q of paper.questions) await expect(page.getByText(q.prompt, { exact: true })).toHaveCount(0);
      await page.locator(`input[name="answer_${application[0].id}"][value="${application[0].answer}"]`).check();
      await page.reload();
      await expect(page.locator(`input[name="answer_${application[0].id}"][value="${application[0].answer}"]`)).toBeChecked();
      for (const [index, q] of application.entries()) {
        await page.locator(`input[name="answer_${q.id}"][value="${index < 2 ? q.answer : 'dont_know'}"]`).check();
      }
      if (snapshots && paper.id === config.papers[0].id) {
        await page.screenshot({ path: join(snapshots, 'study-application.png'), fullPage: true });
        await page.setViewportSize({ width: 390, height: 844 });
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Application page mobile horizontal overflow');
        await page.screenshot({ path: join(snapshots, 'study-application-mobile.png'), fullPage: true });
        await page.setViewportSize({ width: 1280, height: 900 });
      }
      await page.route('**/api/advance', route => route.abort(), { times: 1 });
      await page.locator('button[type=submit]').click();
      await expect(page.locator('#form-error')).toBeVisible();
      await expect(page.locator(`input[name="answer_${application[0].id}"][value="${application[0].answer}"]`)).toBeChecked();
      await page.locator('button[type=submit]').click();
    }
    await expect(page.locator('#most_helpful')).toBeVisible();
    for (const key of ['confidence', 'clarity', 'ease', 'enjoyment', 'reuse']) await page.locator(`input[name="${key}"][value="4"]`).check();
    const backgroundFit = condition === 'baseline' ? 2 : 5;
    await page.locator(`input[name="background_fit"][value="${backgroundFit}"]`).check();
    const newFeatures = ['equation', 'picture', 'primer', 'linkup'];
    const helpful = condition === 'baseline' ? 'chat' : 'primer';
    if (condition === 'baseline') {
      await expect(page.locator('input[name=features]')).toHaveCount(2);
      for (const feature of ['visuals', ...newFeatures]) {
        await expect(page.locator(`input[name=features][value=${feature}]`)).toHaveCount(0);
        await expect(page.locator(`#most_helpful option[value=${feature}]`)).toHaveCount(0);
      }
      await page.locator('input[name=features][value=chat]').check();
    } else {
      for (const feature of newFeatures) {
        await expect(page.locator(`#most_helpful option[value=${feature}]`)).toBeDisabled();
        await page.locator(`input[name=features][value=${feature}]`).check();
        await expect(page.locator(`#most_helpful option[value=${feature}]`)).toBeEnabled();
      }
    }
    await page.locator('#most_helpful').selectOption(helpful);
    await page.reload();
    await expect(page.locator(`input[name="background_fit"][value="${backgroundFit}"]`)).toBeChecked();
    await expect(page.locator('#most_helpful')).toHaveValue(helpful);
    if (condition === 'paper2learn') for (const feature of newFeatures) await expect(page.locator(`input[name=features][value=${feature}]`)).toBeChecked();
    await page.locator('#confusing').fill('Automated rehearsal only; not human feedback.');
    // Network failure must leave selected ratings and feedback intact for retry.
    await page.route('**/api/advance', route => route.abort(), { times: 1 });
    await page.locator('button[type=submit]').click();
    await expect(page.locator('#form-error')).toBeVisible();
    await expect(page.locator('#confusing')).toHaveValue('Automated rehearsal only; not human feedback.');
    await expect(page.locator(`input[name="background_fit"][value="${backgroundFit}"]`)).toBeChecked();
    if (snapshots) {
      const suffix = condition === 'baseline' ? '-baseline' : '';
      await page.screenshot({ path: join(snapshots, `study-survey${suffix}.png`), fullPage: true });
      await page.setViewportSize({ width: 390, height: 844 });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile horizontal overflow');
      await page.screenshot({ path: join(snapshots, `study-mobile${suffix}.png`), fullPage: true });
      await page.setViewportSize({ width: 1280, height: 900 });
    }
    await page.locator('button[type=submit]').click();
  }
  await expect(page.locator('#comparison')).toBeVisible();
  await page.locator('#preferred_approach').selectOption('paper2learn');
  await page.locator('#comparison').fill('Synthetic preference, not human feedback.');
  await page.locator('#improvement').fill('Synthetic browser verification.');
  await page.locator('button[type=submit]').click();
  await expect(page.getByRole('heading', { name: 'Thank you for your time.' })).toBeVisible();
  await page.getByText('Facilitator: prepare for the next participant', { exact: true }).click();
  await page.locator('#new-participant').click();
  await page.locator('#participant_id').selectOption('P02');
  await page.locator('input[name=consent]').check();
  await page.locator('button[type=submit]').click();
  await expect(page.locator('.paper-title')).toContainText(config.papers.find(p => p.id === config.assignments.P02[0].paper_id).title);
  await expect(page.locator('.paper-title')).toContainText(config.conditions[config.assignments.P02[0].condition].label);
  const token = await page.evaluate(key => JSON.parse(localStorage.getItem(key)), `paper2learn-human-study-token-v2:${publicConfig.storage_id}`);
  await page.evaluate(() => localStorage.clear());
  await page.goto(`${base}/#resume=${token}`);
  await expect(page.locator('#prior_familiarity')).toBeVisible();
  await expect.poll(() => new URL(page.url()).hash).toBe('');
  await page.locator('#stop-study').click();
  await page.locator('#confirm-stop').click();
  await expect(page.getByRole('heading', { name: 'Your study has stopped.' })).toBeVisible();

  const exported = spawnSync(process.env.PYTHON || 'python3', [join(here, 'server.py'), 'export', '--data-dir', dataDir, '--output', join(temporary, 'export'), '--include-demo'], { encoding: 'utf8' });
  assert.equal(exported.status, 0, exported.stderr);
  const summary = JSON.parse(readFileSync(join(temporary, 'export/summary.json')));
  assert.equal(summary.demo, true);
  assert.equal(summary.participants_enrolled, 2);
  assert.equal(summary.participants_complete, 1);
  assert.equal(summary.paper_sessions_with_paired_scores, 2);
  for (const paper of config.papers) {
    assert.equal(summary.papers[paper.id].paired_scores[0].gain_points, 4);
    const condition = config.assignments.P01.find(a => a.paper_id === paper.id).condition;
    for (const key of ['confidence', 'clarity', 'ease', 'enjoyment', 'reuse', 'background_fit']) {
      const expected = key === 'background_fit' ? (condition === 'baseline' ? 2 : 5) : 4;
      assert.equal(summary.by_paper_condition[paper.id][condition].ratings[key].mean, expected);
      assert.equal(summary.by_paper_condition[paper.id][condition].ratings[key].n, 1);
    }
    if (paper.application_questions?.length) {
      assert.equal(summary.papers[paper.id].application_score.mean, 2);
      assert.equal(summary.by_paper_condition[paper.id][condition].application_score.mean, 2);
    }
  }
  assert.equal(summary.participant_contrasts[0].gain_difference_points, 0);
  assert.equal(summary.participant_contrasts[0].rating_differences.background_fit, 3);
  const exportedRaw = JSON.parse(readFileSync(join(temporary, 'export/raw.json'), 'utf8'));
  const complete = exportedRaw.sessions.find(s => s.participant_id === 'P01');
  assert.deepEqual(complete.papers.map(p => p.condition), ['baseline', 'paper2learn']);
  for (const block of complete.papers) {
    const paper = config.papers.find(p => p.id === block.paper_id);
    const feedback = block.survey.response;
    assert.equal(feedback.background_fit, block.condition === 'baseline' ? 2 : 5);
    assert.deepEqual(feedback.features, block.condition === 'baseline' ? ['chat'] : ['equation', 'picture', 'primer', 'linkup']);
    assert.equal(feedback.most_helpful, block.condition === 'baseline' ? 'chat' : 'primer');
    assert.equal(block.assessment_scores.post.total, 4, 'Fresh items contaminated repeated score');
    if (paper.application_questions?.length) {
      assert.equal(block.assessment_scores.application.score, 2);
      assert.equal(block.assessment_scores.application.total, paper.application_questions.length);
    }
  }
  assert.equal(complete.final.response.preferred_approach, 'paper2learn');
  assert(!readFileSync(join(temporary, 'export/raw.json'), 'utf8').includes(token), 'Resume token leaked in export');
  assert.deepEqual(errors, []);
  console.log('Browser checks passed: manual learning workflow, both conditions/papers, required complete quiz answers and six ratings, fresh application items withheld until core post submission, independent scores, reload/drafts/timer, failed-save retry, order, preference, resume, stopping, condition contrasts, and hidden keys. All data were synthetic.');
} finally {
  if (browser) await browser.close();
  if (server.exitCode === null && server.signalCode === null) {
    const exited = new Promise(resolveExit => server.once('exit', resolveExit));
    server.kill('SIGTERM');
    await exited;
  }
  rmSync(temporary, { recursive: true, force: true });
}
