# Report Bot

把一次产品更新做成一段操作视频，连同字幕、关键帧和更新说明，按 Git 版本放到同一个审阅页。改稿后可以翻回原版，核对哪段画面、哪句文案发生了变化。

例如，更新说明写着「点待审，只保留还没审阅的两篇稿件」。在审阅页可以先看这条字幕对应的画面，再播放视频，确认鼠标点了哪里、列表里剩下哪两篇。归档后还能核对文件是否被改过。

[录屏技能](skills/record-update/SKILL.md) · [编写操作脚本](docs/recording.md) · [常驻运行](docs/service.md) · [飞书接入](docs/feishu.md) · [GitHub](https://github.com/JJchess/report-bot)

## 先在本机试一遍

示例会实际点击浏览器中的「待审」和「全部」，检查列表从四篇变为两篇，再恢复为四篇。演示数据是虚构的。安装依赖后，录制、导入和审计都可以离线完成，无需模型、飞书账号或发布权限。

使用 Linux、Git、Python 3.12+、Node.js 20+ 和 npm。系统需安装支持 libx264、drawtext 的 FFmpeg、ffprobe、fontconfig 和 Noto Sans CJK SC 字体。详见[录制环境](docs/recording.md)。

### 1. 录制一段示例

在同一个 Bash 终端执行以下步骤。

```bash
git clone https://github.com/JJchess/report-bot.git
cd report-bot
demo=$(mktemp -d)
echo "${demo:?}"
(
  cd skills/record-update &&
  npm ci &&
  npx playwright install chromium &&
  npm run demo -- "$demo/out"
)
```

打开 `$demo/out`，可以看到带字幕的 `sample.mp4`、无字幕的 `sample-clean.mp4`、可编辑的 `sample.srt` 和更新说明 `sample.txt`。

**只需要录屏，到这里就可以了。** [record-update](https://github.com/JJchess/report-bot/tree/main/skills/record-update) 可整目录独立安装。保留目录结构，按其中的 [SKILL.md](skills/record-update/SKILL.md) 安装依赖，再按[示例脚本](skills/record-update/examples/record.mjs)编写操作步骤。

### 2. 导入本地审阅页

下面的命令在临时目录里创建一个示例仓库、两次提交和一个本地标签。所有示例配置只在括号内生效。不会改动你的产品仓库、推送标签或启动机器人。

```bash
(
  set -eu
  : "${demo:?}"
  umask 077
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
  export REPORT_REPO="$demo/repo" REPORT_REF=HEAD
  export REPORT_STATE="$demo/state" REPORT_PUBLIC="$demo/state/review"
  git init -q --template= "$REPORT_REPO"
  git -C "$REPORT_REPO" config user.name Demo
  git -C "$REPORT_REPO" config user.email demo@example.invalid
  git -C "$REPORT_REPO" commit -qm "Initial" --allow-empty
  cp skills/record-update/examples/demo.html "$REPORT_REPO/"
  git -C "$REPORT_REPO" add demo.html
  git -C "$REPORT_REPO" commit -qm "Filter drafts"
  git -C "$REPORT_REPO" tag v1.0.0
  python3 reporter.py scan HEAD~1
  python3 reporter.py import "$(git -C "$REPORT_REPO" rev-parse HEAD)" "$demo/out"
  python3 reporter.py audit 1.0.0
  python3 review.py --port 4177 --directory "$REPORT_PUBLIC"
)
```

打开 [http://localhost:4177/](http://localhost:4177/)，检查 v1.0.0 的两个操作、字幕和更新说明，下载 `report.zip`。终端里的 `r0 OK` 表示初稿通过了完整性检查。按 Ctrl+C 停止本机预览。示例文件保留在上面打印的临时目录里。

## 审阅和审计分别检查什么

| 核对对象 | 方法 |
| --- | --- |
| 操作与描述 | 审阅页把视频、字幕、关键帧和文案放在一起。每条字幕从无字幕视频的对应时段约 70% 处取一帧，方便先看操作结果。实际过程和描述是否相符仍需人工判断。 |
| 稿件与历史版本 | 每次修订生成独立目录，保留旧稿。每版的 `manifest.json` 记录四个交付文件的 SHA-256、字幕起止时间和取帧位置。压缩包同时包含清单与关键帧。 |
| 文件是否改动 | `python3 reporter.py audit` 只读检查所有已归档版本。加上 `1.2.3` 可限定版本。命令逐稿核对文件、字幕、关键帧和压缩包，并与私有队列保存的压缩包摘要比对。失败时返回非零退出码。 |
| 批准与发送 | 已启用飞书时，`python3 ivan.py audit 1.2.3` 在本地核对审阅稿摘要、批准状态和群消息回执。回执只能证明飞书接收了消息。 |

完整性核对依赖私有队列可信。请将队列与审阅文件分开保护。摘要无法证明录像来源、文案准确性或版本已部署。手工导入时，操作者负责确认视频确实对应指定提交。

## 接入自己的项目

按需选择流程，扫描、自动制作和飞书投递分别启动。

| 方式 | 用法 |
| --- | --- |
| 手动制作 | 设置 `REPORT_REPO`、`REPORT_REF`，运行 `python3 reporter.py scan`。从 `python3 reporter.py status` 找到已打标签的待处理提交，用 `python3 reporter.py import SHA 录屏目录` 导入。 |
| 自动制作 | 登录 Codex CLI，配置 `REPORT_PREVIEW_CMD`。运行 `python3 reporter.py work` 处理一项，或运行 `python3 resident.py` 常驻处理队列。定期扫描可选用 [systemd 定时器或 Git hook](docs/service.md)。 |
| 飞书私聊审阅 | 默认关闭。按[飞书接入说明](docs/feishu.md)配置专用应用。启用后，已有成片也会上传并私发给指定审阅人。群发需单独启用，且审阅人须在私聊中引用最新稿单独回复 `approve`。 |

**版本范围。** 首次扫描默认从当前提交开始。要纳入历史版本，用 `python3 reporter.py scan v1.2.0` 指定不含在内的起点。后续扫描只读本地分支第一父链，按递增的 `vX.Y.Z` 或 `X.Y.Z` 标签划分任务。未打标签的提交继续等待。请先在发布流程中同步分支和标签。使用完整的 SHA-1 仓库，每个版本对应一个提交。

**存放位置。** `REPORT_REPO` 默认当前目录，`REPORT_REF` 默认 `HEAD`。每个仓库和分支组合使用独立的 `REPORT_STATE`，默认 `~/.local/state/report-bot`。只向本机提供 `REPORT_PUBLIC` 下的文件，默认是 `$REPORT_STATE/review`。审阅目录与其父目录需在同一文件系统。私有状态中可能包含变更记录和反馈，请勿对外开放。

**制作环境。** 自动制作会将变更内容和相关输入交给配置的模型。默认使用 Codex 当前模型，推理强度为 `high`，可用 `REPORT_MODEL` 和 `REPORT_EFFORT` 调整。每次制作使用独立的目标提交归档，私聊问答单独延续会话。预览命令在归档的 `src/` 中运行，需使用提供的 `PORT`，在 `127.0.0.1` 上直接提供同源的 `/demo` 或其子路径。缺少演示条件时，补齐后用 `python3 reporter.py retry SHA` 重新排队。

**隔离。** 只运行可信项目和脚本，使用隔离的演示数据。生产凭据、飞书私钥和私人文件应与制作进程隔离。浏览器的同源限制不覆盖服务端脚本，模型的工作区写入限制也无法保证其他本地文件均不可读。推荐使用专用系统账户，核对模型工具和网络权限后再启用自动制作。

## 开发与许可

在仓库根目录执行 `python3 -m unittest discover`。录制器测试在 `skills/record-update` 下执行 `node --test examples/record.test.mjs`。测试使用临时仓库、模拟的外部服务和本机媒体工具。

项目及独立录屏技能采用 [Apache License 2.0](LICENSE)。
