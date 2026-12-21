# 飞书私聊审阅

飞书私聊 `enabled`、群发 `allow_publish` 和批量审批 `allow_batch` 默认都关闭。可以只开私聊，让机器人把每条成片和对应文案发给一位审阅人。开启群发后，只有这位审阅人在绑定的私聊里批准的稿件，才能发到指定的内部群。

## 配置专用机器人

1. 在飞书开放平台建一个企业自建应用，开启机器人能力。使用同一应用收私信、发回执、上传视频和投递。把可用范围限制在需要的人，避免其他服务使用同一应用消费事件。
2. 配置长连接，订阅 `im.message.receive_v1`。申请读取与机器人单聊消息、读取消息历史、以应用身份发消息及上传文件与图片的权限。需要表情回执时再加表情写入权限，需要发群时再加群信息读取权限。发布应用版本，让管理员批准权限。无需用户登录或读取群聊历史。
3. 在运行服务的 Linux 账户安装 `lark-cli`、`ffmpeg` 和 `ffprobe`。下面的命令用 Bash，在仓库根目录执行。凭据仅交给专用的 CLI 配置，不写进项目或服务文件。先确认这些目录尚未用于其他机器人。

| 用途 | 飞书应用权限 |
|---|---|
| 单聊事件及历史 | `im:message.p2p_msg:readonly`、`im:message:readonly` |
| 私信与发布、媒体上传 | `im:message:send_as_bot`、`im:resource` |
| 表情回执，有文字回执兜底 | `im:message.reactions:write_only` |
| 核验目标群 | `im:chat:read` |

```bash
umask 077
export REPORT_STATE="${REPORT_STATE:-$HOME/.local/state/report-bot}"
export LARKSUITE_CLI_CONFIG_DIR="$HOME/.config/report-bot/lark"
mkdir -p "$REPORT_STATE/ivan" "$LARKSUITE_CLI_CONFIG_DIR"
read -rp 'App ID: ' APP_ID
read -rsp 'App Secret: ' APP_SECRET
printf '\n'
printf '%s' "$APP_SECRET" | lark-cli config init --app-id "$APP_ID" --app-secret-stdin
unset APP_SECRET
lark-cli --profile "$APP_ID" whoami --json
```

核对 `appId`。先停用同一应用的其他监听器，在本地终端运行下列命令，然后用审阅人的飞书账号给机器人私发一条普通文字。只在自己的终端查看返回的会话和发送者标识。用飞书后台核对发送者身份，不能根据第一位来信者自动授权。

```bash
lark-cli --profile "$APP_ID" event consume im.message.receive_v1 --as bot \
  --jq 'select(.chat_type=="p2p" and .sender_type=="user") | {chat:.chat_id,owner:.sender_id}'
```

按 Ctrl+C 停止这次查看。首次初始化时复制模板，已有配置时保留原文件。

```bash
test -e "$REPORT_STATE/ivan/binding.json" || install -m 600 binding.example.json "$REPORT_STATE/ivan/binding.json"
```

在本机编辑 `binding.json`。将 `app` 设为应用 ID，`owner` 设为该应用下审阅人的 Open ID，`chat` 设为两者之间的单聊 ID。先将 `allow_publish` 和 `allow_batch` 保持为 `false`，群字段留空。**打开 `enabled` 前先检查本地审阅目录**，启动时已有的带版本号、已制作完成的稿件也会上传到飞书，并私发给审阅人。

## 试运行和发布

将 `enabled` 改为布尔值 `true`。在同一终端执行 `python3 ivan.py`。首次启动会检查最近 50 条私聊消息中是否有指定审阅人发来的消息，只处理首次绑定完成后的新消息。更换机器人、审阅人或私聊时，请使用新的私有状态目录。录屏、改稿和普通问答还需按主文档启动制作进程，共用 `REPORT_STATE` 和 `REPORT_PUBLIC`。

| 审阅人的操作 | 结果 |
|---|---|
| 私发「在吗」或「待审」 | 直接回复在线状态或待审列表 |
| 私发「把 1.2.3 的视频发给我审阅」 | 私聊补发已有成片。补发后请引用最新副本，原先已发送的稿件不会重新开放审批 |
| 回复某条稿件「把第一句话改短」 | 将这条反馈交给制作进程，修订稿需重新审阅 |
| 回复「好的」或「收到」 | 给出回执，稿件状态保持不变 |
| 引用最新稿单独回复 `approve` | 仅批准所引用的一条。须先启用群发 |

编辑过的消息、转发、群内消息和其他人的回复均不能授权发布。

启用群发前，手动将专用机器人添加到预定的内部群。停下私信服务，在 `binding.json` 内填写准确的群 ID `group` 和完整群名 `group_name`，将 `allow_publish` 设为布尔值 `true`，重启服务。私聊模式下回复的 `approve` 不会在开启群发后补发，请重新引用并批准。

首次启用群发时，服务核对 `appId`，自动读取机器人的 Open ID 并保存在 `$REPORT_STATE/ivan/identity.json`。每次发群前都会重新核对机器人身份、目标群、群名和群状态。机器人改显示名后仍可发送。更换机器人时请使用新的状态目录。

每条私信展示文案和一段带字幕的视频。大视频会先压缩上传副本。发群时复用私信中的视频和文案。私发、审批、发送前均校验带字幕视频、无字幕视频、字幕文件和文案的摘要，任一文件改变都会阻止发送。

## 批量审批

群发启用后，在 `binding.json` 中将 `allow_batch` 设为布尔值 `true`，重启私聊服务。只处理开启后新发的批量指令。直接引用一条最新稿回复 `approve` 仍只批准这一条。

机器人刚在私聊里连续发齐同一版本的稿件时，可以直接按收到的顺序选稿。相邻两条间隔最多 3 分钟，请在最后一条发出后 30 分钟内回复。**范围明确时直接发群**，每次只处理一个版本。

| 私聊指令 | 发送范围 |
|---|---|
| `全部 approve` 或 `approve all` | 这一批中所有待审稿 |
| `只发第 1、3 条` | 第 1 和第 3 条 |
| `前两条通过` | 第 1 和第 2 条 |
| `除了第 2 条其他都发` | 跳过第 2 条，发送其余待审稿 |
| `只发「筛选」` | 标题中含有「筛选」的唯一一条，关键词至少两个字 |

想先核对范围，可以发 `批量审阅` 或 `1.2.3 待审清单`。私聊历史不完整、超过时限或选稿有歧义时，机器人会先发清单或请你指定版本。引用最新清单回复 `approve`，只批准清单上列出的稿件。也可以按清单中的编号继续选稿。

机器人不会重复发送已发稿件。旧稿、变动过的稿件和编辑过的指令不能用于发布。如果某条消息的发送结果无法确认，机器人会暂停这一批剩余稿件。请先核对群里的实际消息和本机回执。

## 本机审计和恢复

```bash
python3 ivan.py audit
python3 ivan.py audit 1.2.3
```

这两条命令只读本机记录，无需配置应用或访问网络。每条私聊审阅稿显示版本号、四件套摘要前 16 位、批准状态、群消息回执和原始归档完整性。回执只代表飞书接收了消息，无法证明收件人看过。发送过程中连接中断且未收到回执时，机器人会停止自动重发，请先在群里人工核对。保留私有状态目录，避免丢失去重记录。

使用主文档中的用户服务时，用 `systemctl --user status report-bot-feishu.service` 查看状态。服务和交互终端应使用同一系统账户、`LARKSUITE_CLI_CONFIG_DIR` 和状态目录，只启动一个私聊服务实例。长连接用于唤醒，定期查询私聊历史补漏。创建 `$REPORT_STATE/ivan/hold` 空文件可暂停尚未开始的群发，私聊继续运行。恢复前请用审计命令核对所有已批准待发稿件，移走该文件后队列会继续。需要完全停止收发时请停掉私聊服务，修改配置后重启才生效。

**隐私边界**。限定状态目录权限为本人可读写，禁止对外托管。私聊问答会将近期相关私信、已审文案和任务状态交给配置的模型，修改意见也会交给模型。不要发送密钥或未授权内容。群聊历史不参与问答，模型的输出没有发群权限。本地记录用于操作核对，具备状态目录写权限的人可以更改记录。
