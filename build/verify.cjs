/* 无头浏览器交互检查：四关学习页 + 课程索引页。
 *
 * 用法：
 *   node build/verify.cjs dist/005/index.html [--shots /tmp/shots] [--index dist/index.html]
 *
 * 环境变量：
 *   PLAYWRIGHT_CORE  playwright-core 模块路径
 *   CHROME_PATH      Chromium 可执行文件路径
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { pathToFileURL } = require('url');

const htmlPath = process.argv[2];
if (!htmlPath) {
  console.error('usage: node build/verify.cjs <index.html> [--shots <dir>] [--index <index.html>]');
  process.exit(2);
}
const argVal = (flag) => {
  const i = process.argv.indexOf(flag);
  return i > -1 ? process.argv[i + 1] : null;
};
const SHOTS = argVal('--shots');
const INDEX_PATH = argVal('--index') || path.join(path.dirname(htmlPath), '..', 'index.html');
if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });

function loadPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_CORE,
    'playwright-core',
    path.join(os.homedir(), '.workbuddy/skills/md-to-pdf/scripts/node_modules/playwright-core'),
  ].filter(Boolean);
  for (const c of candidates) {
    try { return require(c); } catch (_) { /* try next */ }
  }
  throw new Error('找不到 playwright-core，可用 PLAYWRIGHT_CORE 指定路径');
}
const EXE_CANDIDATES = [
  process.env.CHROME_PATH,
  path.join(os.homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-mac-arm64/chrome-headless-shell'),
].filter(Boolean);
const EXE = EXE_CANDIDATES.find((p) => fs.existsSync(p));
const { chromium } = loadPlaywright();

const LESSON_KEY = 'wayne-study:v1:005';
const SAVED_STORY_ZH = {
  v: 1, stage: 2, maxStage: 2, done: [true, true, false, false], showZh: true, completed: false,
  decks: [
    { queue: [], total: 20, passed: 20, again: 0, finished: true, flipped: false },
    { queue: [], total: 10, passed: 10, again: 0, finished: true, flipped: false },
  ],
};
const SAVED_DIALOGUE = {
  v: 1, stage: 3, maxStage: 3, done: [true, true, true, false], showZh: false, completed: false,
  decks: SAVED_STORY_ZH.decks,
};
const SAVED_COMPLETE = {
  v: 1, stage: 3, maxStage: 3, done: [true, true, true, true], showZh: false, completed: true,
  decks: SAVED_STORY_ZH.decks,
};

async function setSaved(page, state) {
  await page.evaluate(([key, val]) => {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (_) {}
  }, [LESSON_KEY, state]);
  await page.reload();
  await page.waitForTimeout(140);
}

(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true });
  let failed = false;
  const check = (name, ok, detail) => {
    console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (detail ? ' ' + detail : ''));
    if (!ok) failed = true;
  };

  /* ================= 桌面：完整四关流程 ================= */
  const ctx = await browser.newContext({ viewport: { width: 980, height: 1240 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push('PAGEERROR: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('CONSOLE: ' + m.text()); });

  const lessonUrl = pathToFileURL(path.resolve(htmlPath)).href;
  await page.goto(lessonUrl);
  await page.waitForTimeout(180);

  check('初始进入第 1 关单词卡', await page.locator('.fcard').count() === 1 && await page.locator('.big-word').innerText() === 'utensil');
  check('四步步骤条与头部', await page.locator('.rail-step').count() === 4 && (await page.locator('.session-title h1').innerText()).includes('Kitchen'));
  check('初始进度 1 / 4', (await page.locator('.session-progress b').innerText()).replace(/\s+/g, '') === '1/4');

  await page.locator('.speak-btn[data-clip="w0"]').click();
  await page.waitForTimeout(150);
  check('单词卡发音按钮可点读', await page.locator('.speak-btn[data-clip="w0"].is-playing').count() === 1);

  await page.locator('.fcard').click({ position: { x: 260, y: 80 } });
  await page.waitForTimeout(650);
  check('轻点卡片翻面显示中文', await page.locator('.fcard.flipped').count() === 1 && (await page.locator('.face.back .back-zh').innerText()).includes('炊具'));
  check('翻面后仅显示背面（正面隐藏）', await page.locator('.face.front').evaluate(el => getComputedStyle(el).visibility) === 'hidden' && await page.locator('.face.back').evaluate(el => getComputedStyle(el).visibility) === 'visible');
  await page.locator('.fcard').click({ position: { x: 260, y: 80 } });
  await page.waitForTimeout(650);
  check('再点翻回正面（背面隐藏）', await page.locator('.fcard.flipped').count() === 0 && await page.locator('.face.front').evaluate(el => getComputedStyle(el).visibility) === 'visible' && await page.locator('.face.back').evaluate(el => getComputedStyle(el).visibility) === 'hidden');
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'desktop-01-word-front.png') });

  await page.locator('[data-action="card-again"]').click();
  await page.waitForTimeout(80);
  check('还不熟会重排到队尾', await page.locator('.big-word').innerText() === 'countertop' && (await page.locator('.deck-progress').innerText()).includes('0 / 20'));

  for (let i = 0; i < 20; i++) {
    await page.locator('[data-action="card-know"]').click();
    await page.waitForTimeout(15);
  }
  await page.waitForTimeout(80);
  check('20 张单词过完出现过关卡', await page.locator('.done-card h3').innerText() === '单词过关');
  check('单词过关卡带进入短语按钮', (await page.locator('.done-card [data-action="next-stage"]').innerText()).includes('进入 短语'));

  await page.locator('.done-card [data-action="next-stage"]').click();
  await page.waitForTimeout(120);
  check('第 2 关进入短语卡', (await page.locator('.stage-title').innerText()).includes('短语') && await page.locator('.big-word.phrase').innerText() === 'prepare a meal from scratch');
  check('第 2 关进度 2 / 4', (await page.locator('.session-progress b').innerText()).replace(/\s+/g, '') === '2/4');
  for (let i = 0; i < 10; i++) {
    await page.locator('[data-action="card-know"]').click();
    await page.waitForTimeout(15);
  }
  await page.waitForTimeout(80);
  check('10 张短语过完出现过关卡', await page.locator('.done-card h3').innerText() === '短语过关');

  await page.locator('.done-card [data-action="next-stage"]').click();
  await page.waitForTimeout(120);
  check('第 3 关故事一段一卡：9 段 / 22 句', await page.locator('.para-card').count() === 9 && await page.locator('.para-card .sent').count() === 22);
  check('故事第 1 张卡标题与正文', (await page.locator('.para-card').first().innerText()).includes('PARAGRAPH 01') && (await page.locator('.para-card .sent').first().innerText()).includes('On Saturday afternoon'));
  check('故事默认隐藏中文译文卡片', !(await page.locator('.story-list.show-zh').count()));

  await page.locator('.para-card .sent').first().click();
  await page.waitForTimeout(150);
  check('点故事句子可播放整句', await page.locator('.para-card .sent.is-playing').count() >= 1);

  const kw = page.locator('.kw.playable').first();
  const kwKey = await kw.getAttribute('data-clip');
  await kw.click();
  await page.waitForTimeout(150);
  check('点高亮词可播放单词并弹中文释义', await page.locator(`.kw.playable[data-clip="${kwKey}"].is-playing`).count() >= 1 && await page.locator('#tip').isVisible() && (await page.locator('#tip').innerText()).length > 0);

  await page.locator('[data-action="toggle-zh"]').click();
  await page.waitForTimeout(100);
  const zhVisible = await page.locator('.para-card .para-zh').first().isVisible();
  const zhText = await page.locator('.para-card .para-zh').first().innerText();
  check('故事译文开关：一段一卡内显示中文', zhVisible && zhText.includes('周六下午') && zhText.includes('开始之前'));
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'desktop-02-story-zh.png'), fullPage: true });

  await page.locator('.para-play').first().click();
  await page.waitForTimeout(160);
  check('段落「播放本段」可连播', await page.locator('.para-play.on').count() === 1 && await page.locator('.para-card .sent').first().evaluate((el) => el.classList.contains('is-playing')));
  await page.locator('.para-play').first().click();
  await page.waitForTimeout(80);
  check('再次点击停止连播', await page.locator('.para-play.on').count() === 0);

  await page.locator('[data-action="finish-story"]').click();
  await page.waitForTimeout(160);
  check('第 4 关进入对话：22 轮', await page.locator('.turn').count() === 22 && (await page.locator('.turn').first().innerText()).includes('Daniel, could you help me'));
  check('005 对话无中文时不显示翻译开关', await page.locator('.dlg [data-action="toggle-zh"]').count() === 0);
  await page.locator('.turn').first().click();
  await page.waitForTimeout(150);
  check('点对话句子可播放', await page.locator('.turn.is-playing').count() === 1);

  await page.locator('.fab').click();
  await page.waitForTimeout(120);
  check('右下角打开本课词汇抽屉', await page.locator('.sheet').isVisible() && await page.locator('.vocab-row').count() === 20);
  await page.locator('.vocab-row').first().click();
  await page.waitForTimeout(150);
  check('词汇抽屉单词可点读', await page.locator('.vocab-row.is-playing').count() === 1);
  await page.locator('.sheet [data-action="sheet-tab"][data-tab="phrases"]').click();
  await page.waitForTimeout(100);
  check('词汇抽屉可切到短语', await page.locator('.vocab-row').count() === 10 && (await page.locator('.vlist').innerText()).includes('prepare a meal from scratch'));
  await page.locator('.sheet [data-action="close-vocab"]').click();
  await page.waitForTimeout(100);
  check('词汇抽屉可关闭', await page.locator('.sheet').count() === 0);

  await page.locator('[data-action="finish-lesson"]').click();
  await page.waitForTimeout(160);
  check('四关走完显示完成页', await page.locator('.complete-card h2').innerText() === '四关都走完了');
  check('完成页有加练入口提示（1 题）', await page.locator('.bonus-callout').isVisible() && (await page.locator('.bonus-callout').innerText()).includes('IELTS 加练 · 1 题'));
  await page.locator('[data-action="goto-bonus"]').click();
  await page.waitForTimeout(700);
  check('点「去加练」可滚到加练区', await page.evaluate(() => { const b = document.getElementById('ielts').getBoundingClientRect(); return b.top >= -4 && b.top < window.innerHeight * 0.6; }));
  check('完成页含加练区 IELTS 1 题', await page.locator('.bonus .qa').count() === 1 && (await page.locator('.bonus').innerText()).includes('Do you enjoy cooking?'));
  check('完成页加练区 4 句参考回答', await page.locator('.bonus .answer .sent').count() === 4);
  await page.locator('.bonus .qrow').click();
  await page.waitForTimeout(150);
  check('加练区题目可点读', await page.locator('.bonus .qrow.is-playing').count() === 1);
  await page.locator('.bonus .answer .sent').first().click();
  await page.waitForTimeout(150);
  check('加练区回答句子可点读', await page.locator('.bonus .answer .sent.is-playing').count() >= 1);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'desktop-03-complete.png'), fullPage: true });

  await page.reload();
  await page.waitForTimeout(160);
  check('刷新后本地进度仍停在完成页', await page.locator('.complete-card h2').innerText() === '四关都走完了');
  await page.locator('[data-action="restart"]').click();
  await page.waitForTimeout(140);
  check('再走一遍回到第 1 关', await page.locator('.fcard').count() === 1 && await page.locator('.big-word').innerText() === 'utensil');

  if (SHOTS) {
    await page.screenshot({ path: path.join(SHOTS, 'desktop-00-words-front.png') });
    await setSaved(page, SAVED_STORY_ZH);
    await page.screenshot({ path: path.join(SHOTS, 'desktop-story.png'), fullPage: true });
    await setSaved(page, SAVED_COMPLETE);
    await page.screenshot({ path: path.join(SHOTS, 'desktop-complete.png'), fullPage: true });
    await page.evaluate((k) => localStorage.removeItem(k), LESSON_KEY);
  }

  check('桌面流程无 JS 报错', errors.length === 0, errors.slice(0, 3).join(' | '));
  await ctx.close();

  /* ================= 移动端：390px 无溢出 + 各阶段截图 ================= */
  const mctx = await browser.newContext({
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
  });
  const mp = await mctx.newPage();
  const merrors = [];
  mp.on('pageerror', (e) => merrors.push('PAGEERROR: ' + e.message));
  mp.on('console', (m) => { if (m.type() === 'error') merrors.push('CONSOLE: ' + m.text()); });
  await mp.goto(lessonUrl);
  await mp.waitForTimeout(180);

  const noOverflow = async (label) => {
    const r = await mp.evaluate(() => ({
      vw: window.innerWidth,
      sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
    }));
    check('移动端无横向溢出 · ' + label, r.sw <= r.vw + 1, `scrollW=${r.sw} vw=${r.vw}`);
  };
  await noOverflow('单词卡');
  if (SHOTS) await mp.screenshot({ path: path.join(SHOTS, 'mobile-01-words.png') });

  await mp.locator('.fcard').click({ position: { x: 180, y: 70 } });
  await mp.waitForTimeout(550);
  if (SHOTS) await mp.screenshot({ path: path.join(SHOTS, 'mobile-02-word-back.png') });
  await noOverflow('单词卡背面');

  await setSaved(mp, SAVED_STORY_ZH);
  await noOverflow('故事卡片');
  if (SHOTS) await mp.screenshot({ path: path.join(SHOTS, 'mobile-03-story.png') });

  await setSaved(mp, SAVED_DIALOGUE);
  await noOverflow('对话');
  if (SHOTS) await mp.screenshot({ path: path.join(SHOTS, 'mobile-04-dialogue.png') });

  await setSaved(mp, SAVED_COMPLETE);
  await noOverflow('完成页与加练区');
  if (SHOTS) await mp.screenshot({ path: path.join(SHOTS, 'mobile-05-complete.png'), fullPage: true });

  check('移动端无 JS 报错', merrors.length === 0, merrors.slice(0, 3).join(' | '));
  await mctx.close();

  /* ================= 课程索引页 ================= */
  if (fs.existsSync(INDEX_PATH)) {
    const ictx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
    const ip = await ictx.newPage();
    const ierrs = [];
    ip.on('pageerror', (e) => ierrs.push('PAGEERROR: ' + e.message));
    const idxUrl = pathToFileURL(path.resolve(INDEX_PATH)).href;
    await ip.goto(idxUrl);
    await ip.waitForTimeout(150);
    check('索引页列出课程卡片', await ip.locator('.lesson-card').count() >= 1 && (await ip.locator('.lesson-card').innerText()).includes('Kitchen'));
    check('索引页卡片链接指向 ./005/', await ip.locator('.lesson-card').first().getAttribute('href') === './005/');
    const r = await ip.evaluate(() => ({ vw: window.innerWidth, sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) }));
    check('索引页移动端无横向溢出', r.sw <= r.vw + 1, `scrollW=${r.sw} vw=${r.vw}`);
    check('索引页无 JS 报错', ierrs.length === 0, ierrs.slice(0, 2).join(' | '));
    if (SHOTS) await ip.screenshot({ path: path.join(SHOTS, 'mobile-00-index.png'), fullPage: true });
    await ictx.close();
  }

  await browser.close();
  process.exit(failed ? 1 : 0);
})();
