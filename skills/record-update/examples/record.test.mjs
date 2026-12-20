import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { record } from '../record.mjs';

const clip = { name: 'sample', copy: 'Update｜筛选\n\n列表可以筛选。' };

test('rejects unsafe origins and filenames before opening a browser', async () => {
  for (const base of ['https://example.org', 'http://127.0.0.1.example.org:3000',
    'http://user@localhost:3000', 'http://127.0.0.1:3000/admin']) {
    await assert.rejects(record({ ...clip, base }), /offline preview/);
  }
  for (const name of ['../sample', 'sample-clean', 'sample.mp4']) {
    await assert.rejects(record({ ...clip, name }), /filename/);
  }
});

test('the demo cannot reach another port or navigate to login, including redirects', async t => {
  async function listen(handler) {
    const server = createServer(handler).listen(0, '127.0.0.1');
    t.after(() => server.close());
    await once(server, 'listening');
    return 'http://127.0.0.1:' + server.address().port;
  }
  const out = mkdtempSync(join(tmpdir(), 'record-test-'));
  t.after(() => rmSync(out, { recursive: true }));
  let hits = 0;
  const other = await listen((_, res) => { hits++; res.end('unexpected'); });
  const base = await listen((req, res) => {
    if (req.url === '/login') hits++;
    if (req.url === '/demo/oauth') return res.writeHead(302, { Location: '/login' }).end();
    if (req.url === '/redirect') return res.writeHead(302, { Location: other }).end();
    res.writeHead(200, { 'Content-Type': 'text/html' }).end('<p>demo</p>');
  });
  await assert.rejects(record({
    ...clip, base, out,
    async prepare(page) {
      await page.goto('/demo');
      for (const path of [other, '/redirect']) {
        await page.evaluate(url => fetch(url).catch(() => {}), path);
      }
      await assert.rejects(page.goto('/login'), /net::ERR_/);
      const otherTab = await page.context().newPage();
      await assert.rejects(otherTab.goto('/demo/oauth'), /net::ERR_/);
      throw Error('intentional stop');
    }
  }), /intentional stop/);
  assert.equal(hits, 0);
  assert.deepEqual(readdirSync(out), []);
});
