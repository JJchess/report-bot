# 在 Linux 上常驻运行

这些可选模板使用 `systemd --user`。单独启用扫描定时器只会读取本地 Git 仓库并写入队列。自动录制需要 Codex，飞书投递另行启用。模板固定使用 `~/.local/state/report-bot`，审阅目录是其中的 `review/`，运行一个项目和一条分支。使用其他状态目录时，请同时调整三个服务中的目录和访问限制。

## 使用向导

在要跟踪的项目里运行 [README 中的安装命令](../README.md#终端安装向导)。安装前先用 `--dry-run` 核对仓库和分支。根目录有 `preview:demo` 脚本时，默认命令为 `npm run preview:demo -- --host 127.0.0.1 --port "$PORT"`。请确保项目能从该版本的源码归档离线启动，提前准备好依赖和演示数据。向导不会运行项目代码来猜测页面地址。

确认安装后，程序复制到 `~/.local/share/report-bot`，配置放在 `~/.config/report-bot`。向导优先使用已有的 Codex CLI 和飞书 CLI，缺失时装在自己的 `tools` 目录。Playwright 依赖按锁文件安装。设备登录和飞书授权在终端中进行。没有管理员权限时，可请管理员安装[系统媒体依赖](recording.md)。

等待授权时可按 Ctrl+C 退出，在同一仓库、同一分支重跑会复用已保存的配置。配置、代码或服务模板与现有文件冲突时，向导会停止并保留原文件。已有飞书绑定时，使用 `status` 查看状态。若完成绑定后用户服务启动失败，先检查下面的日志。确认现有绑定和投递范围后再用最后一行重试飞书服务。

```bash
journalctl --user -u 'report-bot-*' -n 30 --no-pager
systemctl --user enable --now report-bot-feishu.service
```

仅本机模式不会启用飞书服务。需要退出 SSH 后仍常驻时，按终端提示检查 `loginctl enable-linger "$USER"`。以下各节也可用于手动安装。

## 安装模板

将源码放在 `~/.local/share/report-bot`。新安装可用下列命令。如果已经有这个目录，直接进入目录并核对源码。自动录制还需要按[录屏文档](recording.md)安装浏览器和录制依赖。

```bash
umask 077
mkdir -p "$HOME/.local/share" "$HOME/.config/systemd/user" "$HOME/.config/report-bot"
git clone https://github.com/JJchess/report-bot.git "$HOME/.local/share/report-bot"
cd "$HOME/.local/share/report-bot"
systemd-analyze --user verify systemd/report-bot-*
install -m 644 systemd/report-bot-* "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
```

在 `~/.config/report-bot/project.env` 中填写可信项目的本地绝对路径和固定分支。下面的命令用 Bash 检查分支并生成初始配置，已有配置时请手动核对。首次扫描以当时分支最新提交为起点。要包含历史版本，请先按主文档执行带基线的首次扫描。

```bash
read -rp '要监控的本地仓库绝对路径: ' repo
read -rp '本地分支名: ' branch
project="$HOME/.config/report-bot/project.env"
if [[ "$repo" = /* && ! -e "$project" ]] && git -C "$repo" show-ref --verify --quiet "refs/heads/$branch"; then
  printf 'REPORT_REPO="%s"\nREPORT_REF=refs/heads/%s\n' "$repo" "$branch" > "$project"
fi
systemctl --user start report-bot-scan.service
python3 reporter.py status
```

## 定时扫描或 Git hook

通常用定时器即可。用户服务管理器启动 30 秒后第一次触发，之后每次扫描结束约 5 分钟再触发。它只看本地已有的提交和版本标签，不会自行拉取远端更新。发布流程需要把分支和版本标签同步到这个仓库。

```bash
systemctl --user enable --now report-bot-scan.timer
systemctl --user list-timers report-bot-scan.timer
```

需要打标签后立即扫描时，可以在被监控仓库的 `reference-transaction` hook 中加入以下片段。保留原有脚本和退出逻辑，新增脚本时请设置可执行权限。只在引用变更已提交后触发，定时器也可保留用于补漏。也可以在同步后让运行用户服务的账户直接执行 `systemctl --user start report-bot-scan.service`。

```sh
#!/bin/sh
if [ "$1" = committed ]; then
  systemctl --user --no-block start report-bot-scan.service || :
fi
```

## 启用自动制作

先在同一账户安装并登录 Codex CLI，确认本地项目能用隔离数据从归档启动。新建 `~/.config/report-bot/worker.env`，例如下面这样。替换预览命令，确保只用本机依赖、监听 `127.0.0.1` 和工作进程提供的 `PORT`，演示入口为 `/demo`。指定模型时再写入 `REPORT_MODEL`。环境文件内不要写登录令牌或飞书密钥。

```ini
REPORT_EFFORT=high
REPORT_PREVIEW_CMD='npm run preview:demo -- --host 127.0.0.1 --port "$PORT"'
```

```bash
systemctl --user enable --now report-bot-worker.service
systemctl --user status report-bot-worker.service
journalctl --user -u report-bot-worker.service -n 30 --no-pager
```

制作进程会把变更记录和必要的输入提交给配置的模型。请只启用获准交给模型处理的仓库。没有可用预览时可手动导入录屏。创建 `~/.local/state/report-bot/pause` 空文件可暂停领取新制作任务，已有任务继续，私聊问答仍可运行。

## 单独启用飞书

按照[飞书接入文档](feishu.md)配置专用应用。先结束手动试运行的 `ivan.py`。只有 `binding.json` 存在且 `enabled` 为 `true` 时服务才启动。**开启后，已有待审成片也会上传并私发给绑定的审阅人。** 保持 `allow_publish` 为 `false` 时不会向群里发送消息。

```bash
systemctl --user enable --now report-bot-feishu.service
systemctl --user status report-bot-feishu.service
journalctl --user -u report-bot-feishu.service -n 30 --no-pager
python3 ivan.py audit
```

## 停止与排查

先停用自己加入的 hook 片段，避免下一次打标签又触发扫描。按实际启用的服务执行，停用会保留队列、审批记录和成片。

```bash
systemctl --user disable --now report-bot-feishu.service
systemctl --user disable --now report-bot-scan.timer report-bot-worker.service
systemctl --user stop report-bot-scan.service
```

- 长驻服务意外失败时会在 15 秒后尝试重启。修改配置后可执行 `systemctl --user restart report-bot-worker.service` 或 `systemctl --user restart report-bot-feishu.service`。单次扫描成功后显示 `inactive` 属于正常情况。
- 用户服务不读取交互式 shell 的启动文件。默认路径包括 `~/.local/bin`、`/usr/local/bin`、`/usr/bin`、`/bin`。找不到可执行文件时用 `systemctl --user edit` 为对应服务补充 `[Service]` 下的 `Environment=PATH=...`，使用完整路径列表。
- 服务用 `InaccessiblePaths` 隐藏飞书配置和 Codex 凭据目录，依赖系统支持非特权用户命名空间。如遇 `NAMESPACE` 错误，请检查系统策略。共用系统账户无法提供完整隔离，请在专用账户或容器中处理可信项目。
- 默认用户服务的生命周期取决于登录会话。需要退出登录后继续运行时，请先确认管理员允许为该账户启用 linger。
