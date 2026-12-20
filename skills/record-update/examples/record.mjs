import assert from 'node:assert/strict';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { record } from '../record.mjs';

const out = process.argv[2];
assert(out, 'Pass a fresh output directory as the first argument');
const html = readFileSync(new URL('demo.html', import.meta.url));
const demo = createServer((request, response) => {
  if (request.url !== '/demo') return response.writeHead(404).end();
  response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(html);
});
demo.listen(0, '127.0.0.1');
await once(demo, 'listening');
const base = 'http://127.0.0.1:' + demo.address().port;
const copy = `Update｜筛选待审稿件

1. 在稿件列表点「待审」，只显示还没审阅的稿件。
2. 点「全部」，已审稿件也会重新显示。`;

try {
  await record({
    base, out, name: 'sample', copy, colorScheme: 'light',
    async prepare(page) {
      const response = await page.goto('/demo');
      assert.equal(response.status(), 200);
      assert.equal(await page.locator('li:visible').count(), 4);
    }
  }, async ({ page, cue, startAt, click, wait }) => {
    await startAt(330, 380);
    cue('筛选稿件', '点「待审」，列表只保留还没审阅的两篇稿件。');
    await wait(650);
    await click(page.getByRole('button', { name: '待审' }), 1000);
    assert.deepEqual(await page.locator('li:visible strong').allTextContents(), ['雨后潮间带', '海鸟迁徙图鉴']);
    await wait(1200);
    cue('查看全部', '切回「全部」，两篇已审稿件重新出现。');
    await click(page.getByRole('button', { name: '全部' }), 680);
    assert.equal(await page.locator('li:visible').count(), 4);
    await wait(1400);
  });
  console.log('Saved sample.mp4, sample-clean.mp4, sample.srt and sample.txt in', out);
} finally {
  demo.close();
}
