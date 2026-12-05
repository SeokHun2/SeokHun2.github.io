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
      const out = { scroll: [document.documentElement.scrollWidth, window.innerWidth], svgOverflow: [], svgSmall: [], svgLine: [], wideTables: 0, wideCode: 0, brokenImg: [] };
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
        // 선(line·path)이 글자 위를 지나가는지 (2026-12-06: 화살표가 가운데 상자 글자를 가로질렀음)
        const segs = [];
        // 화살표(marker)가 달린 선만 본다. 눈금선·기준선은 글자 뒤를 지나도 일부러 그린 것이 많다
        const isArrow = el => !el.closest('defs, marker') && (getComputedStyle(el).markerEnd !== 'none' || getComputedStyle(el).markerStart !== 'none');
        svg.querySelectorAll('line').forEach(l => { if (isArrow(l)) segs.push([+l.getAttribute('x1'), +l.getAttribute('y1'), +l.getAttribute('x2'), +l.getAttribute('y2')]); });
        svg.querySelectorAll('path').forEach(pa => {
          if (!isArrow(pa)) return;
          const d = pa.getAttribute('d') || '';
          if (/[^MLHVZmlhvz0-9.,\s-]/.test(d) || /[a-z]/.test(d.replace(/z/g, ''))) return;  // 절대 좌표 직선만 본다
          let cx = 0, cy = 0, sx = 0, sy = 0;
          for (const [, cmd, args] of d.matchAll(/([MLHVZ])([^MLHVZ]*)/gi)) {
            const n = (args.match(/-?[\d.]+/g) || []).map(Number);
            if (cmd === 'M' || cmd === 'm') { cx = n[0]; cy = n[1]; sx = cx; sy = cy; for (let j = 2; j + 1 < n.length; j += 2) { segs.push([cx, cy, n[j], n[j + 1]]); cx = n[j]; cy = n[j + 1]; } }
            else if (cmd === 'L') for (let j = 0; j + 1 < n.length; j += 2) { segs.push([cx, cy, n[j], n[j + 1]]); cx = n[j]; cy = n[j + 1]; }
            else if (cmd === 'H') { segs.push([cx, cy, n[0], cy]); cx = n[0]; }
            else if (cmd === 'V') { segs.push([cx, cy, cx, n[0]]); cy = n[0]; }
            else if (cmd === 'Z' || cmd === 'z') { segs.push([cx, cy, sx, sy]); cx = sx; cy = sy; }
          }
        });
        // 화살표가 다른 상자(rect) 안을 가로지르는지: 상자 안쪽(2px 안)으로 4px 넘게 들어가면 걸린다. 도해 전체 배경 rect는 뺀다
        svg.querySelectorAll('rect').forEach(r => {
          if (r.closest('defs, marker')) return;
          const bb = r.getBBox();
          if (bb.width * bb.height > 0.5 * vb.width * vb.height || bb.width < 8 || bb.height < 8) return;
          const x0 = bb.x + 2, x1 = bb.x + bb.width - 2, y0 = bb.y + 2, y1 = bb.y + bb.height - 2;
          for (const [ax, ay, bx, by] of segs) {
            const steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay)));
            let inside = 0;
            for (let k = 0; k <= steps; k++) {
              const px = ax + (bx - ax) * k / steps, py = ay + (by - ay) * k / steps;
              if (px > x0 && px < x1 && py > y0 && py < y1) inside++;
            }
            if (inside > 4) { out.svgLine.push(`도해 ${i + 1}: 화살표가 상자(${Math.round(bb.x)},${Math.round(bb.y)}) 안을 지남`); break; }
          }
        });
        boxes.forEach(([bb, tx]) => {
          const x0 = bb.x + 1, x1 = bb.x + bb.width - 1, y0 = bb.y + 2, y1 = bb.y + bb.height - 2;
          for (const [ax, ay, bx, by] of segs) {
            const steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay)));
            let hit = false;
            for (let k = 0; k <= steps && !hit; k++) {
              const px = ax + (bx - ax) * k / steps, py = ay + (by - ay) * k / steps;
              hit = px > x0 && px < x1 && py > y0 && py < y1;
            }
            if (hit) { out.svgLine.push(`도해 ${i + 1}: 선이 "${tx.slice(0, 16)}" 위를 지남`); break; }
          }
        });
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
    if (name === 'desktop' && info.svgLine.length) add('WARN', 'svg-line-text', info.svgLine.slice(0, 5).join(', '));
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
