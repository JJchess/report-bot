# 录制一段可复核的操作

录制器在临时 Chromium 中打开本机演示页，实际移动鼠标、点击和输入。鼠标箭头、悬停手形和按下反馈只在录制时显示。字幕放在画面下方。整个流程不需要机器人账号、模型或发布权限。

## 先跑离线示例

使用 Linux、Node.js 20 或更高版本和 npm。系统需安装 FFmpeg、ffprobe、fontconfig 和支持中文的字体。FFmpeg 应支持 libx264 和 drawtext。例如在 Debian 或 Ubuntu 上执行以下命令。

```sh
sudo apt-get install ffmpeg fontconfig fonts-noto-cjk
cd skills/record-update
npm ci
npx playwright install --with-deps chromium
node --test examples/record.test.mjs
out=$(mktemp -d)
npm run demo -- "$out"
ls "$out"
```

安装时需要网络。录制示例只使用环回地址，随机端口在录制结束时关闭。页面显示四篇虚构稿件，脚本点击「待审」并验证筛选结果，再点「全部」并验证四篇稿件都回到列表。

| 文件 | 用途 |
| --- | --- |
| `sample.mp4` | H.264，30 fps，1440 × 810，带中文字幕 |
| `sample-clean.mp4` | 同一操作，1440 × 726，保留录制光标，去掉字幕栏 |
| `sample.srt` | 可编辑字幕，与操作时间对齐 |
| `sample.txt` | 更新分类、标题和简介 |

脚本不会覆盖同名文件。重录请换空目录。将示例与正式汇报分开存放。

## 录制自己的产品

参考 [示例脚本](../skills/record-update/examples/record.mjs)。把演示服务绑定到 `127.0.0.1` 的独立端口。使用隔离数据，在 `/demo` 或其子路径提供一个无需登录、可直接操作的页面。把所需的资源和模拟接口放在同一来源。修改示例中的地址、文案、操作和结果断言。

```js
import assert from 'node:assert/strict';
import { record } from './record.mjs';

await record({
  base: 'http://127.0.0.1:4100',
  out: process.argv[2],
  name: 'drafts',
  copy: 'Update｜筛选稿件\n\n在列表点「待审」，只显示还没审阅的稿件。',
  colorScheme: 'light',
  async prepare(page) {
    await page.goto('/demo');
    assert.equal(await page.locator('li:visible').count(), 4);
  }
}, async ({ page, cue, click, wait }) => {
  cue('筛选稿件', '点「待审」，列表只保留两篇待审稿件。');
  await click(page.getByRole('button', { name: '待审' }));
  assert.equal(await page.locator('li:visible').count(), 2);
  await wait(1800);
});
```

脚本放在 `record.mjs` 旁，或调整导入路径。每段视频至少 2 秒，至少一条字幕。文件名只含英文字母、数字、连字符和下划线，最长 80 个字符，不能以 `-clean` 结尾。文案第一行用 `Debug｜标题`、`Update｜标题` 或 `BigBang｜标题`，空一行写正文。修复和日常更新单项写一句，多项按操作顺序编号。重大更新可分两段以上或编号说明。

| 调用 | 用途 |
| --- | --- |
| `cue(title, body)` | 切换单行字幕，标题最多 7 字，正文最多 39 字。首条从开头显示，末条保持到片尾 |
| `await startAt(x,y)` | 放置初始光标，坐标以画面左上角为原点 |
| `await click(locator,ms,fx,fy)` | 用时 ms 移动到目标并点击，默认 650 毫秒。fx、fy 为目标内的相对位置，默认均为 0.5 |
| `await pos(locator,fx,fy)` | 返回目标对应的坐标数组，便于使用 `page.mouse.down()` 和 `page.mouse.up()` 拖动 |
| `await move(x,y,ms)` | 以平滑轨迹移到指定位置，默认 640 毫秒 |
| `await insert(text,ms)` | 逐字输入当前焦点控件，每字默认间隔 85 毫秒 |
| `await wait(ms)` | 留出观看时间。验证状态用 Playwright 定位器与断言 |

## 隔离与审阅

`base` 仅接受带端口的 `http://127.0.0.1` 或 `http://localhost`。请勿填写密码、调用真实后端或加载生产数据。录制时使用空白浏览器上下文，禁用服务工作线程，并限制浏览器访问其他来源。此限制不覆盖演示服务器的后端请求或你编写的 Node.js 脚本。只运行可信脚本，敏感环境应另行隔离进程与网络。

交付前播放两个版本，核对点击、画面、字幕和描述。检查地址、姓名、账号、文件名和错误提示中是否出现真实信息。录制器只生成本地文件，不发送消息。
