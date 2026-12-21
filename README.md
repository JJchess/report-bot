<p align="center">
  <img src=".github/assets/report-bot.svg" width="264" alt="Report Bot">
</p>

<p align="center">简体中文 &nbsp;·&nbsp; <a href="README.en.md">English</a></p>

<p align="center">
  <strong>把产品更新录成操作视频，按 Git 版本审阅和归档。</strong><br>
  点一句字幕回看操作，改稿后并排核对视频和文案。
</p>

<p align="center">
  <a href="docs/quickstart.md">本机试用</a> &nbsp;·&nbsp;
  <a href="https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip">下载示例包</a> &nbsp;·&nbsp;
  <a href="skills/record-update/SKILL.md">录屏技能</a> &nbsp;·&nbsp;
  <a href="docs/service.md">常驻运行</a> &nbsp;·&nbsp;
  <a href="docs/feishu.md">飞书审阅</a>
</p>

<p align="center">
  <img src=".github/assets/review.gif" width="980" alt="在 v1.0.0 审阅页点击字幕，回看稿件列表从四篇筛到两篇、再恢复四篇的过程">
</p>

## 录下两次点击

[示例脚本](skills/record-update/examples/record.mjs)在 Chromium 中打开四篇虚构稿件。点击「待审」后，脚本检查列表里只剩《雨后潮间带》和《海鸟迁徙图鉴》。点击「全部」后，再检查四篇稿件都回到列表。

```js
cue('筛选稿件', '点「待审」，列表只保留还没审阅的两篇稿件。');
await wait(650);
await click(page.getByRole('button', { name: '待审' }), 1000);
assert.deepEqual(await page.locator('li:visible strong').allTextContents(), ['雨后潮间带', '海鸟迁徙图鉴']);
```

[录屏技能](skills/record-update/SKILL.md)可独立安装。一次录制输出带字幕和无字幕两份 MP4、可编辑的 SRT 字幕和一份 TXT 更新说明。[按快速入门跑一遍](docs/quickstart.md)，安装依赖后可离线录制、导入和审计，无需模型或飞书账号。

## 点字幕回看，改稿后对照

在审阅页点 **00:03 查看全部**，视频从第二次点击前开始播放。点「隐藏字幕」可以在同一进度看无字幕版。每条字幕的缩略图取自这段操作约 70% 的位置，方便先看结果。

初稿写「只显示还没审阅的稿件」，修订稿补上「两篇」。展开「对比第 1 稿和当前稿」，可以逐个播放两份视频，对照下方的文案。

<p align="center">
  <img src=".github/assets/comparison.png" width="949" alt="同一操作的两稿对比。历史稿描述筛选条件，当前稿补充了两篇待审和两篇已审的具体数量">
</p>

## 核对归档

这次只改了文案，两份视频和字幕的 SHA-256 都没变。下面是示例仓库两次归档的实际审计结果，末列是各自 ZIP 的 SHA-256 前 16 位。

```console
$ python3 reporter.py audit 1.0.0
v1.0.0 r0 OK 758d65ebdc2f9e75
v1.0.0 r1 OK 096e4ed659f3f854
```

[下载修订稿 sample.zip](https://raw.githubusercontent.com/JJchess/report-bot/main/.github/assets/sample.zip) 可查看四份文件、两张关键帧和 `manifest.json`。包内不含私有队列。快速入门只制作初稿，重新录制的摘要也会不同。

<details>
<summary>审计能确认什么</summary>

每次修订保留旧目录。清单记录四份文件的 SHA-256、每条字幕的起止时间和取帧位置。`python3 reporter.py audit` 只读检查所有版本，逐稿核对文件、字幕、关键帧和压缩包，并与私有队列里的归档摘要比对。检查失败会返回非零退出码。

审计依赖可信的私有队列。请将队列与审阅文件分开保护。视频是否对应指定提交、说明是否准确、版本是否已经部署，仍需人工核实。

</details>

## 接入自己的项目

| 需要做什么 | 从哪里开始 |
| --- | --- |
| 只录操作 | [改写录屏脚本](docs/recording.md)，替换演示页、字幕、鼠标操作和结果断言。 |
| 导入已有录屏 | 设置 `REPORT_REPO` 和 `REPORT_REF`，运行 `python3 reporter.py scan`。用 `python3 reporter.py status` 找到已打标签的待处理提交，执行 `python3 reporter.py import SHA 录屏目录`。 |
| 按版本自动制作 | 登录 Codex CLI，配置 `REPORT_PREVIEW_CMD`。用 `python3 reporter.py work` 处理一项，或用 `python3 resident.py` 常驻处理。可用 [systemd 定时器或 Git hook](docs/service.md) 触发扫描。 |

### 可选的飞书审阅

[飞书接入](docs/feishu.md)默认关闭。启用前请检查本地归档，**已有成片也会上传并私发给指定审阅人**。

1. 审阅人引用某条稿件提出修改意见，制作进程生成新稿，原稿保留。
2. 开启 `allow_publish` 并指定内部群后，审阅人在绑定的私聊中引用最新稿，单独回复 `approve`，只批准这一条。
3. 另行开启 [`allow_batch`](docs/feishu.md#批量审批) 并重启服务后，收到同一版本的完整一批稿件，可以说「全部 approve」或「只发第 1、3 条」。范围不明确时，机器人先私发清单或请你指定版本。
4. 用 `python3 ivan.py audit 1.0.0` 在本机核对稿件摘要、批准状态和群消息回执。回执只说明飞书已接收消息。

机器人发群前会核对绑定的 Open ID，改显示名不影响发送。「收到」、其他人的回复和模型输出都不能授权群发。

<details>
<summary>扫描范围与存放位置</summary>

首次扫描默认以当前提交为起点。要补录历史版本，用 `python3 reporter.py scan v1.2.0` 指定起点，不含该版本。后续扫描沿本地分支第一父链读取提交，按递增的 `vX.Y.Z` 或 `X.Y.Z` 标签划分任务。未打标签的提交继续等待。请用完整的 SHA-1 仓库，每个版本对应一个提交，并由发布流程同步分支和标签。

`REPORT_REPO` 默认当前目录，`REPORT_REF` 默认 `HEAD`。每个仓库和分支组合使用独立的 `REPORT_STATE`，默认 `~/.local/state/report-bot`。`REPORT_PUBLIC` 默认 `$REPORT_STATE/review`，需与父目录位于同一文件系统。只在本机提供审阅目录，包含变更记录和反馈的私有状态不得对外开放。

</details>

<details>
<summary>自动制作与数据隔离</summary>

自动制作会将变更内容和相关输入交给配置的模型。默认沿用 Codex 当前模型，推理强度为 `high`，可用 `REPORT_MODEL` 和 `REPORT_EFFORT` 调整。每次制作使用目标提交的独立归档。飞书私聊问答单独延续会话，近期相关私信和修改意见也会交给模型。

预览命令在归档的 `src/` 中运行，使用提供的 `PORT`，在 `127.0.0.1` 直接提供同源的 `/demo` 或子路径。补齐演示条件后可用 `python3 reporter.py retry SHA` 重新排队。

只运行可信项目和脚本，使用隔离的演示数据。浏览器的同源限制不覆盖服务端脚本，模型的工作区写入限制也不保证其他本地文件不可读。建议使用专用系统账户，将生产凭据、飞书密钥和私人文件与制作进程隔离，启用前核对模型工具和网络权限。

</details>

<details>
<summary>运行环境与测试</summary>

使用 Linux、Git、Python 3.12+、Node.js 20+、npm、支持 libx264 和 drawtext 的 FFmpeg、ffprobe、fontconfig 和 Noto Sans CJK SC 字体。安装步骤见[快速入门](docs/quickstart.md)。从仓库根目录运行以下命令，测试使用临时仓库、模拟的外部服务和本机媒体工具。

```bash
python3 -m unittest discover
(cd skills/record-update && node --test examples/record.test.mjs)
```

</details>

Report Bot 和独立录屏技能均采用 [Apache License 2.0](LICENSE)。
