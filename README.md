<p align="center">
  <img src=".github/assets/report-bot.svg" width="264" alt="Report Bot">
</p>

<p align="center">
  <strong>按 Git 版本录制操作视频、撰写更新说明。在飞书里审稿，批准后发群。</strong>
</p>

<p align="center">
  <a href="README.en.md">English</a>　<a href="#飞书审阅演示">看样片</a>　<a href="#系统架构">架构图</a>　<a href="#终端安装向导">接入项目</a>　<a href="skills/record-update/SKILL.md">录屏技能</a>
</p>

<p align="center">
  <img src=".github/assets/release-story.png" width="920" alt="v1.0.0 的 Git 变更进入录制器。鼠标点击筛选按钮，列表从四行变成两行。操作视频、字幕和更新说明一同归档。">
</p>

1. **在飞书里直接审稿。** 视频和文案一起发到私聊。引用初稿说「把第一句改短」，就能收到修订稿。
2. **同一个会话，按上下文理解指令。** 问完「这版改了什么」可以追问「发过了吗」。服务重启后仍保留会话。
3. **多模态审阅。** 在本机点字幕回看、对比两稿。在飞书里可以逐条批准，或批量指定「只发第 1、3 条」。
4. **统一的汇报格式。** 标题写明版本号、类型和功能名。正文按操作顺序写清点了哪里、界面有什么变化。

## 飞书审阅演示

初稿只说筛选后会显示待审稿件。审阅人要求补上数量，收到新稿后，引用这条消息回复 `approve`。

<p align="center">
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/feishu-review.mp4"><img src=".github/assets/review.gif" width="804" alt="在飞书私聊里播放录屏，回复初稿要求补上数量，核对修订稿并批准，收到发送回执"></a>
</p>

<p align="center">
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/feishu-review.mp4">观看完整演示（22 秒，带字幕）</a>
</p>

演示按脱敏后的飞书界面重现。文案和录屏来自公开示例，收发和群回执在本机模拟。下面是审阅通过的文案。

> **v1.0.0｜Update｜筛选待审稿件**
>
> 1. 在稿件列表点「待审」，只保留还没审阅的两篇稿件。
> 2. 点「全部」，两篇已审稿件重新出现。

[下载稿件筛选示例](https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip)　[查看录制脚本](skills/record-update/examples/record.mjs)　[自己录一遍](docs/quickstart.md)

## 系统架构

<p align="center">
  <a href=".github/assets/architecture.svg"><img src=".github/assets/architecture.svg" width="980" alt="本地 Git 标签进入版本队列，在源码副本中录制并归档。飞书私聊收到审阅稿后，改稿请求回到制作环节，明确批准的稿件经核对后发到指定群。问答会话只读。"></a>
</p>

- **录制。** 服务按 Git 标签整理提交和差异。每次录制都使用对应版本的独立源码副本，Codex 用 Playwright 操作演示页并核对结果，FFmpeg 输出视频。
- **审阅。** 机器人结合消息内容、引用和当前批次识别指令。改稿沿用原版本，生成新稿后重新送审。追问沿用同一个只读 Codex 会话，结合近期私信、相关稿件和发送回执回答。
- **投递。** 审阅人批准后，机器人复核身份、稿件版本、文件校验值和目标群。发送成功后保存回执，结果不确定时暂停该批次，避免重复发送。

## 终端安装向导

在 Linux 上准备好 Node.js 20+、npm 和 Python 3.12+。内置样片无需登录，也不会扫描你的项目。

在 Report Bot 源码目录运行以下命令。

```bash
npx --yes "file:$PWD" demo
```

发布到 npm 后，也可以用 `npx create-report-bot@latest demo` 试用。

打开终端显示的地址，点 **00:03 查看全部** 跳到第二次点击前。切换字幕时，播放位置保持不变。按 Ctrl+C 关闭示例。

### 接入自己的项目

常驻录制还需要 Git、systemd 用户服务、FFmpeg 和中文字体。[检查录制环境](docs/recording.md)后，在要跟踪的项目目录运行。下面假设 Report Bot 的源码在 `~/report-bot`，也可以换成本地 `.tgz` 包的路径。

```bash
npx --yes "file:$HOME/report-bot"
```

npm 发布后的安装命令为 `npx create-report-bot@latest`。

1. **选择审阅方式。** 可以只在本机制作，也可以把成片发到飞书私聊，或在批准后发到指定内部群。
2. **确认项目和分支。** 向导识别根目录的 `preview:demo` 脚本。没有脚本时，填入能从源码归档离线启动的命令，在 `127.0.0.1:$PORT/demo` 提供隔离的演示数据。
3. **按终端提示连接账号。** 向导安装缺少的工具并引导登录 Codex。选择飞书后，打开授权链接，再到机器人私聊发送一次性配对码。已有专用应用可加 `--app-id cli_…`。
4. **等下一个版本。** 首次扫描从当前提交开始，之后每五分钟检查一次本地分支。发布流程需要把分支和 `vX.Y.Z` 标签同步到这台机器。

> **启用飞书前请检查已有成片。** 启用后，历史成片也会上传并私发给绑定的审阅人。群发和批量审批需分别开启。

在安装命令后加 `--dry-run` 可只检查项目，加 `status` 看服务和队列，加 `review` 打开本机审阅页。[常驻服务与恢复](docs/service.md)　[飞书授权与配对](docs/feishu.md)

## 在飞书里审一批稿

| 在机器人私聊里说 | 机器人怎么处理 |
| --- | --- |
| `待审` | 列出还没批准的稿件。 |
| `把 1.0.0 的视频发给我审阅` | 找到已制作的稿件，把视频和文案一起补发给你。 |
| 引用最新稿说 `把第一句改短` | 只修改这一条。旧稿保留，新稿重新送审。 |
| 引用最新稿回复 `approve` | 只批准引用的这一条。 |
| `只发第 1、3 条` 或 `除了第 2 条其他都发` | 开启批量审批后，按同一版本里刚收到的那批稿件选取。 |

开启群发和[批量审批](docs/feishu.md#批量审批)后，刚收到唯一一份新稿时，直接说「发吧」即可。收到多份稿时，「全部 approve」只指当前这批。范围不清楚时，机器人会列出清单或询问版本号。「收到」只表示已读。

视频和文案一起送审，修改意见和批准指令用文字回复。只有绑定的审阅人能授权发群。**模型回答、群内消息和过期稿件都不能触发发布。**

## 一条汇报包含什么

修复用 `Debug`，日常功能改动用 `Update`，新增完整能力或改变主要工作流程用 `BigBang`。每条汇报按版本归档，包含带字幕和无字幕两份 MP4、可编辑的 SRT 字幕、TXT 更新说明，以及关键帧和校验清单。

在本机审阅页展开「对比第 1 稿和当前稿」，可以并排看两版录屏。示例中，文案补上了「两篇」，视频和字幕保持原样。

<p align="center">
  <img src=".github/assets/comparison.png" width="949" alt="两稿并排显示相同的筛选操作，修订后的文案补充了两篇待审和两篇已审的数量">
</p>

<details>
<summary>怎么核对归档和群消息回执？</summary>

在源码目录运行以下命令，将版本号换成要核对的版本。第一条核验文件、字幕、关键帧、清单和 ZIP，第二条查看私聊审阅及群消息回执。

```bash
python3 reporter.py audit 1.0.0
python3 ivan.py audit 1.0.0
```

示例只改了文案，两份视频和字幕的 SHA-256 均未变化。两次归档的 ZIP 摘要前 16 位分别为 `758d65ebdc2f9e75` 和 `096e4ed659f3f854`。校验依赖可信的私有队列。群消息回执表示飞书已接收该消息，版本是否已部署仍需另行核实。

</details>

<details>
<summary>如何只用录屏技能，或导入已有录屏？</summary>

[录屏技能](skills/record-update/SKILL.md)可以独立使用。[示例脚本](skills/record-update/examples/record.mjs)在点击后检查画面里的结果，确认只剩预期的两篇稿件。

```js
cue('筛选稿件', '点「待审」，列表只保留还没审阅的两篇稿件。');
await wait(650);
await click(page.getByRole('button', { name: '待审' }), 1000);
assert.deepEqual(await page.locator('li:visible strong').allTextContents(), ['雨后潮间带', '海鸟迁徙图鉴']);
```

已有录屏时，设置 `REPORT_REPO` 和 `REPORT_REF`，运行 `python3 reporter.py scan`。用 `python3 reporter.py status` 找到已打标签的待处理提交，再运行 `python3 reporter.py import SHA 录屏目录`。[完整导入示例](docs/quickstart.md)

</details>

<details>
<summary>扫描范围和数据边界</summary>

向导为每个系统账户跟踪一个完整的 SHA-1 仓库和一条本地分支。扫描沿第一父链读取提交，按递增的 `vX.Y.Z` 或 `X.Y.Z` 标签分组。未打标签的提交等待后续扫描。需要历史版本时，在首次扫描前手动运行 `python3 reporter.py scan v1.2.0`，从该标签之后开始。

手动运行时，`REPORT_REPO` 默认当前目录，`REPORT_REF` 默认 `HEAD`。请为每个仓库和分支组合设置独立的 `REPORT_STATE`，默认 `~/.local/state/report-bot`。`REPORT_PUBLIC` 默认 `$REPORT_STATE/review`，需与父目录位于同一文件系统。仅在本机开放审阅目录，保护好包含变更和私信的私有状态。

自动制作和问答会将相关代码变更、私信和修改意见交给配置的模型。默认使用 Codex 当前模型和 `high` 推理强度，可用 `REPORT_MODEL` 和 `REPORT_EFFORT` 调整。请使用专用系统账户和隔离数据，避免制作进程读取生产凭据、飞书密钥或私人文件。浏览器同源限制不能约束服务端脚本。

预览命令在源码归档的 `src/` 中运行。请只运行可信项目和脚本。补齐缺失的依赖或演示数据后，用 `python3 reporter.py retry SHA` 重新排队。

</details>

<details>
<summary>开发与测试</summary>

按[快速入门](docs/quickstart.md)安装依赖。在仓库根目录运行以下命令，测试使用临时仓库、模拟的外部服务和本机媒体工具。

```bash
python3 -m unittest discover
(cd skills/record-update && node --test examples/record.test.mjs)
```

</details>

Report Bot 和独立录屏技能均采用 [Apache License 2.0](LICENSE)。
