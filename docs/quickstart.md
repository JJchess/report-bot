# 在本机录制和审阅一次更新

[返回首页](../README.md) · [English](quickstart.en.md)

示例页面、字幕和文案均为中文。脚本在 Chromium 中点击「待审」，核对四篇虚构稿件中只剩两篇待审稿，再点「全部」确认四篇都回到列表。安装依赖后可以离线完成录制、导入和审计，无需模型、飞书账号或发布权限。

## 1. 安装依赖并录制

使用 Linux、Git、Python 3.12+、Node.js 20+ 和 npm。系统还需安装支持 libx264 和 drawtext 的 FFmpeg、ffprobe、fontconfig 及 Noto Sans CJK SC 字体。Debian 和 Ubuntu 的安装命令见[录制环境](recording.md)。

在同一个 Bash 终端依次执行。已有仓库时，进入仓库根目录，跳过前两行。

```bash
git clone https://github.com/JJchess/report-bot.git
cd report-bot
demo=$(mktemp -d)
echo "${demo:?}"
(
  set -eu
  cd skills/record-update
  npm ci
  npx playwright install chromium
  npm run demo -- "$demo/out"
)
```

打开 `$demo/out` 查看带字幕的 `sample.mp4`、无字幕的 `sample-clean.mp4`、可编辑字幕 `sample.srt` 和更新说明 `sample.txt`。

只需要录屏时可停在这里。[录屏技能](../skills/record-update/SKILL.md)可以整目录独立安装，参考[示例脚本](../skills/record-update/examples/record.mjs)编写自己的操作步骤。

## 2. 导入示例并启动审阅页

以下命令在临时目录里创建一个 Git 仓库。第一次提交是基线，第二次提交加入演示页并打上本地标签 `v1.0.0`。`scan HEAD~1` 从基线之后开始登记，`import` 把录屏关联到第二次提交。括号里的配置只对本次示例生效，不改动产品仓库，不推送标签，也不启动机器人。

```bash
(
  set -eu
  : "${demo:?}"
  umask 077
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
  unset GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_DEFAULT_HASH=sha1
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

## 3. 核对画面和文件

打开 [http://localhost:4177/](http://localhost:4177/)，对照关键帧、字幕和更新说明播放视频，检查两次点击后的列表。下载 `report.zip` 可获得四份交付文件（文案已标注版本）、关键帧和 `manifest.json`。服务仅监听 `127.0.0.1`。按 Ctrl+C 停止预览，示例文件保留在第一步打印的临时目录里。

终端显示 `v1.0.0 r0 OK` 和摘要前缀，表示初稿通过完整性检查。`audit` 只读核对该版本各稿的文件、字幕、关键帧和压缩包，并与私有队列中的归档摘要比对。结果依赖队列可信。录屏是否对应提交、文案是否准确、该版本是否已部署，都需要另行核实。
