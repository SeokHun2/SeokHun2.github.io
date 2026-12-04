// 빌드된 사이트에서 글 한 편의 화면을 검사한다.
// 사용법: node _automation/check_render.js http://localhost:4123 /ai/글-슬러그/ <스크린샷 폴더>
// 출력: JSON 한 줄(검사 결과) + 스크린샷(desktop.png, mobile.png, fig-N.png)
// 종료 코드: FAIL이 있으면 1
const { chromium, devices } = require('playwright');

(async () => {
  const [base, path, outDir = '.'] = process.argv.slice(2);
  const url = base.replace(/\/$/, '') + path;
  const res = [];
  const add = (level, id, msg) => res.push({ level, id, msg });
  const b = await chromium.launch();

  for (const [name, opts] of [['desktop', { viewport: { width: 1280, height: 900 } }], ['mobile', { ...devices['iPhone 13'] }]]) {
    const p = await b.newPage(opts);
    const errs = [];
    p.on('pageerror', e => errs.push(String(e)));
    const r = await p.goto(url, { waitUntil: 'load' });
    if (!r || r.status() >= 400) { add('FAIL', 'http', `${name}: ${url} → ${r && r.status()}`); continue; }
    if (errs.length) add('FAIL', 'js-error', `${name}: ${errs[0]}`);

    const info = await p.evaluate(() => {
      const out = { scroll: [document.documentElement.scrollWidth, window.innerWidth], svgOverflow: [], svgSmall: [], wideTables: 0, wideCode: 0, brokenImg: [] };
      document.querySelectorAll('.page__content svg[viewBox]').forEach((svg, i) => {
        const vb = svg.viewBox.baseVal;
        // 화면에 실제로 보이는 글자 크기 = 글자 px × (그려진 폭 ÷ viewBox 폭)  (B-6 → L-012)
        const k = vb.width ? svg.getBoundingClientRect().width / vb.width : 1;
        const sizes = [...svg.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize) * k).filter(x => x > 0);
        if (sizes.length && Math.min(...sizes) < 8) out.svgSmall.push(`도해 ${i + 1}: 최소 ${Math.min(...sizes).toFixed(1)}px`);
        svg.querySelectorAll('text').forEach(t => {
          try {
            const bb = t.getBBox();
            if (bb.x < vb.x - 1 || bb.y < vb.y - 1 || bb.x + bb.width > vb.x + vb.width + 1 || bb.y + bb.height > vb.y + vb.height + 1)
              out.svgOverflow.push(`도해 ${i + 1}: "${t.textContent.slice(0, 20)}"`);
          } catch (e) {}
        });
        // 같은 도해 안에서 글자끼리 겹치는지
        const boxes = [...svg.querySelectorAll('text')].map(t => { try { return [t.getBBox(), t.textContent]; } catch (e) { return null; } }).filter(Boolean);
        for (let a = 0; a < boxes.length; a++) for (let c = a + 1; c < boxes.length; c++) {
          const [x, tx] = boxes[a], [y, ty] = boxes[c];
          const ox = Math.min(x.x + x.width, y.x + y.width) - Math.max(x.x, y.x);
          const oy = Math.min(x.y + x.height, y.y + y.height) - Math.max(x.y, y.y);
          if (ox > 2 && oy > 2) out.svgOverflow.push(`도해 ${i + 1}: "${tx.slice(0, 12)}" ↔ "${ty.slice(0, 12)}" 겹침`);
        }
      });
      document.querySelectorAll('.page__content table').forEach(t => { if (t.scrollWidth > t.parentElement.clientWidth + 2) out.wideTables++; });
      document.querySelectorAll('.page__content pre').forEach(pre => { if (pre.scrollWidth > pre.clientWidth + 2) out.wideCode++; });
      document.querySelectorAll('.page__content img').forEach(img => { if (!img.complete || img.naturalWidth === 0) out.brokenImg.push(img.src); });
      out.links = [...document.querySelectorAll('.page__content a[href]')].map(a => a.href).filter(h => h.startsWith(location.origin));
      return out;
    });

    if (info.scroll[0] > info.scroll[1]) add('FAIL', 'h-scroll', `${name}: 페이지 가로 스크롤 (${info.scroll[0]} > ${info.scroll[1]})`);
    info.svgOverflow.slice(0, 5).forEach(m => add('FAIL', 'svg-text', `${name}: ${m}`));
    if (info.brokenImg.length) add('FAIL', 'img', `${name}: 깨진 이미지 ${info.brokenImg.join(', ')}`);
    if (name === 'mobile' && info.svgSmall.length) add('WARN', 'svg-font', `모바일에서 도해 글자가 8px 미만: ${info.svgSmall.join(', ')}`);
    if (name === 'mobile' && info.wideTables) add('WARN', 'table-scroll', `모바일에서 표 ${info.wideTables}개가 옆으로 스크롤됨`);
    if (name === 'mobile' && info.wideCode > 3) add('WARN', 'code-scroll', `모바일에서 코드 블록 ${info.wideCode}개가 옆으로 스크롤됨`);

    if (name === 'desktop') {
      for (const h of [...new Set(info.links.map(l => l.split('#')[0]))]) {
        const rr = await p.request.get(h);
        if (rr.status() >= 400) add('FAIL', 'link', `내부 링크 ${h} → ${rr.status()}`);
      }
      // 인라인 SVG 도해도 개별 스크린샷으로 남긴다 (2026-12-03: figure로 감싸지 않은 SVG가 빠졌음)
      const figs = await p.$$('.page__content figure, .page__content > svg[role=img], .page__content p > svg[role=img]');
      for (let i = 0; i < figs.length; i++) await figs[i].screenshot({ path: `${outDir}/fig-${i + 1}.png` });
    }
    // 테마의 intro 애니메이션이 끝난 뒤 찍는다 (2026-12-03: 모바일 스크린샷이 흐리게 찍혔음)
    await p.waitForTimeout(1500);
    await p.screenshot({ path: `${outDir}/${name}.png` });
    await p.close();
  }
  await b.close();
  const fails = res.filter(r => r.level === 'FAIL').length;
  console.log(JSON.stringify({ url, fails, warns: res.length - fails, results: res }, null, 1));
  process.exit(fails ? 1 : 0);
})();
