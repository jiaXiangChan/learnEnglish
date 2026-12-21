/* 无头浏览器交互检查：加载构建出的课页，模拟点击并确认播放逻辑正常。
 *
 * 用法：
 *   node build/verify.cjs dist/006/index.html [--shots /tmp/shots]
 *
 * 环境变量：
 *   PLAYWRIGHT_CORE  playwright-core 模块路径（默认沿用本机已装的路径）
 *   CHROME_PATH      Chromium 可执行文件路径
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

const htmlPath = process.argv[2];
if (!htmlPath) {
  console.error('usage: node build/verify.cjs <index.html> [--shots <dir>]');
  process.exit(2);
}
const shotsIdx = process.argv.indexOf('--shots');
const SHOTS = shotsIdx > -1 ? process.argv[shotsIdx + 1] : null;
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

const { chromium } = loadPlaywright();
const EXE_CANDIDATES = [
  process.env.CHROME_PATH,
  path.join(os.homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-mac-arm64/chrome-headless-shell'),
].filter(Boolean);
const EXE = EXE_CANDIDATES.find((p) => fs.existsSync(p));

(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true });
  const page = await browser.newPage({ viewport: { width: 900, height: 1200 }, deviceScaleFactor: 2 });
  const errors = [];
  let failed = false;
  const check = (name, ok, detail) => {
    console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (detail ? ' ' + detail : ''));
    if (!ok) failed = true;
  };
  page.on('pageerror', (e) => errors.push('PAGEERROR: ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('CONSOLE: ' + m.text()); });

  await page.addInitScript(() => {
    const Orig = window.Audio;
    window.__plays = [];
    window.Audio = function (...a) {
      const inst = new Orig(...a);
      window.__audio = inst;
      const origPlay = inst.play.bind(inst);
      inst.play = function () {
        window.__plays.push({ t: Date.now(), src: (inst.src || '').slice(-40), rate: inst.playbackRate });
        return origPlay();
      };
      return inst;
    };
    window.Audio.prototype = Orig.prototype;
  });

  await page.goto('file://' + path.resolve(htmlPath));
  await page.waitForTimeout(600);

  const counts = await page.evaluate(() => ({
    words: document.querySelectorAll('.wcard:not(.phrase)').length,
    phrases: document.querySelectorAll('.wcard.phrase').length,
    sents: document.querySelectorAll('.sent').length,
    dlines: document.querySelectorAll('.dline').length,
    kws: document.querySelectorAll('.kw.playable').length,
    ielts: document.querySelectorAll('.qline').length,
    clipN: document.getElementById('clip-n').textContent,
    bodyH: document.body.scrollHeight,
  }));
  console.log('counts', JSON.stringify(counts));

  // 1) 点第一个单词
  await page.click('.wcard');
  await page.waitForTimeout(150);
  let st = await page.evaluate(() => ({
    playing: [...document.querySelectorAll('.is-playing')].map((e) => e.className),
    paused: window.__audio && window.__audio.paused,
    plays: window.__plays.length,
  }));
  check('点击单词卡触发播放', st.plays === 1 && st.paused === false, JSON.stringify(st));

  // 2) 点故事第一句按钮
  await page.waitForTimeout(900);
  await page.click('.sent .pbtn');
  await page.waitForTimeout(200);
  st = await page.evaluate(() => ({
    playing: [...document.querySelectorAll('.is-playing')].map((e) => e.dataset.sent),
    paused: window.__audio.paused, plays: window.__plays.length,
  }));
  check('点击句子按钮触发播放', st.plays >= 2 && st.playing.includes('s0'), JSON.stringify(st));

  // 3) 连播故事：等待自动切到下一句
  await page.click('#auto-story');
  await page.waitForTimeout(300);
  const autoOn = await page.evaluate(() => document.getElementById('auto-story').classList.contains('on'));
  let seq = [];
  for (let i = 0; i < 6; i++) {
    await page.waitForTimeout(1000);
    seq.push(await page.evaluate(() => {
      const el = document.querySelector('.sent.is-playing');
      return el ? el.dataset.sent : null;
    }));
  }
  check('连播故事自动推进', autoOn && new Set(seq.filter(Boolean)).size >= 2, 'seq=' + JSON.stringify(seq));
  await page.click('#auto-story');
  await page.waitForTimeout(150);
  st = await page.evaluate(() => ({ autoOn: document.getElementById('auto-story').classList.contains('on'), paused: window.__audio.paused }));
  check('停止连播', st.autoOn === false && st.paused === true, JSON.stringify(st));

  // 4) 语速
  await page.click('.speed button[data-rate="0.75"]');
  if (counts.phrases > 0) await page.click('.wcard.phrase');
  else await page.click('.wcard');
  await page.waitForTimeout(100);
  st = await page.evaluate(() => ({ rate: window.__audio.playbackRate }));
  check('语速 0.75x 生效', Math.abs(st.rate - 0.75) < 0.01, JSON.stringify(st));
  await page.click('.speed button[data-rate="1"]');

  // 5) 句子里的加粗词
  await page.waitForTimeout(1600);
  const kw = await page.$('.kw.playable');
  if (kw) {
    await kw.click();
    await page.waitForTimeout(120);
    st = await page.evaluate(() => ({
      cls: [...document.querySelectorAll('.is-playing')].map((e) => e.tagName + '.' + e.className),
      playing: !window.__audio.paused,
    }));
    check('加粗词点读', st.cls.some((c) => c.includes('kw')) && st.playing, JSON.stringify(st));
  } else {
    console.log('SKIP 加粗词点读（页面无 .kw.playable）');
  }

  // 6) 译文开关
  await page.click('#zh-btn');
  st = await page.evaluate(() => ({ shown: document.getElementById('zh').classList.contains('show'), paras: document.querySelectorAll('#zh p').length }));
  check('译文开关', st.shown && st.paras > 0, JSON.stringify(st));
  await page.click('#zh-btn');

  // 7) 对白 / IELTS
  await page.waitForTimeout(900);
  await page.click('.dline .pbtn');
  await page.waitForTimeout(150);
  st = await page.evaluate(() => ({ playing: [...document.querySelectorAll('.dline.is-playing')].map((e) => e.dataset.sent) }));
  check('对白行点播', st.playing.length === 1, JSON.stringify(st));

  await page.click('#auto-dialogue');
  await page.waitForTimeout(1200);
  await page.click('#auto-dialogue');

  if (counts.ielts > 0) {
    await page.waitForTimeout(600);
    await page.click('.qline .pbtn');
    await page.waitForTimeout(150);
    st = await page.evaluate(() => ({ playing: [...document.querySelectorAll('.qline.is-playing')].length }));
    check('IELTS 题目点播', st.playing === 1, JSON.stringify(st));
  }

  // 8) 截图（可选）
  if (SHOTS) {
    await page.click('.wcard');
    await page.waitForTimeout(120);
    await page.screenshot({ path: path.join(SHOTS, 'preview-top-playing.png') });
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(SHOTS, 'preview-full.png'), fullPage: true });
  }

  // 9) 移动端：无横向溢出、可点击区域正常
  const m = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  await m.goto('file://' + path.resolve(htmlPath));
  await m.waitForTimeout(400);
  const overflow = await m.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check('移动端 390px 无横向溢出', overflow === false);
  if (SHOTS) await m.screenshot({ path: path.join(SHOTS, 'preview-mobile.png') });

  check('无页面错误', errors.length === 0, errors.length ? JSON.stringify(errors) : '');
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
