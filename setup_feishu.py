"""Interactive, bot-only setup. Never send a message as part of installation."""
import base64
import getpass
import gzip
import json
import os
import re
import secrets
import subprocess as sp
import threading
import time

import inbox
from ivan import EVENT

OPEN = 'https://open.feishu.cn'
SCOPES = ('im:message.p2p_msg:readonly', 'im:message:readonly', 'im:message:send_as_bot', 'im:resource')


def inspect_cli(*args):
    result = sp.run([*inbox.CLI, *args, '--json'], capture_output=True, timeout=25)
    if result.returncode:
        return {}
    return json.loads(result.stdout)


def bot(*args):
    response = inspect_cli(*args, '--as', 'bot')
    if response.get('ok') is True and response.get('identity') == 'bot':
        return response['data']
    return {}


def connect(directory, existing):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ['LARKSUITE_CLI_CONFIG_DIR'] = str(directory)
    inbox.CLI[:] = ['lark-cli']
    app = inspect_cli('whoami').get('appId')
    if existing and app and app != existing:
        raise ValueError('此账户已配置其他专用应用，保留原配置。')
    if not app:
        if (directory / 'config.json').exists():
            raise RuntimeError(f'无法读取专用飞书配置，请检查 {directory}。')
        app = existing
        if not app:
            print('创建应用　打开链接或扫码新建专用机器人。', flush=True)
            sp.run(['lark-cli', 'config', 'init', '--new', '--brand', 'feishu', '--lang', 'zh'], check=True)
        else:
            if not re.fullmatch(r'cli_[a-zA-Z0-9_-]+', app):
                raise ValueError('App ID 应以 cli_ 开头。')
            print(f'在「凭证与基础信息」复制 App Secret\n{OPEN}/app/{app}/baseinfo')
            secret = getpass.getpass('App Secret（输入不回显）  ')
            result = sp.run(['lark-cli', 'config', 'init', '--app-id', app, '--app-secret-stdin'],
                            input=secret.encode(), capture_output=True)
            if result.returncode:
                raise RuntimeError('应用配置失败，请检查凭证和飞书 CLI 的安全存储。')
        app = inspect_cli('whoami').get('appId')
    if not re.fullmatch(r'cli_[a-zA-Z0-9_-]+', app or '') or (existing and app != existing):
        raise RuntimeError('专用机器人尚未配置成功。')
    inbox.CLI[:] = ['lark-cli', '--profile', app]
    if inspect_cli('whoami').get('appId') != app:
        raise RuntimeError('飞书配置身份不一致，已停止。')
    return app


def missing(version, group):
    granted = {v['scope'] for v in version.get('scopes') or []
               if v.get('token_types') is None or 'tenant' in v['token_types']}
    events = {v['event_type'] for v in version.get('event_infos') or []}
    required = (*SCOPES, 'im:chat:read') if group else SCOPES
    return [s for s in required if s not in granted], [] if EVENT in events else [EVENT]


def grant_link(app, scopes, events):
    # Feishu CLI's page/launcher contract. Request only missing tenant capabilities.
    addons = {}
    if scopes:
        addons['scopes'] = {'tenant': scopes, 'user': []}
    if events:
        addons['events'] = {'items': {'tenant': events, 'user': []}}
    encoded = base64.urlsafe_b64encode(gzip.compress(json.dumps(addons).encode(), mtime=0))
    return f'{OPEN}/page/launcher?clientID={app}&addons=' + encoded.decode().rstrip('=')


def authorize(app, group):
    shown = None
    for _ in range(60):
        data = bot('api', 'GET', f'/open-apis/application/v6/applications/{app}/app_versions',
                   '--params', '{"lang":"zh_cn","page_size":2}')
        if not isinstance(data.get('items'), list):
            raise RuntimeError(f'无法核对已发布的应用权限，请检查凭证和网络。\n{OPEN}/app/{app}')
        version = next((v for v in data['items'] if v.get('status') == 1 and v.get('publish_time')), {})
        scopes, events = missing(version, group)
        if not scopes and not events:
            return
        link = grant_link(app, scopes, events)
        if shown != link:
            print('补齐授权　打开下方链接，确认应用权限和消息订阅。按页面提示提交发布。')
            print(link)
            print('如需手动操作，请开启机器人和长连接，确认以下权限和事件后发布。')
            print('  '.join(scopes + events))
            print(f'{OPEN}/app/{app}')
            print('等待权限生效，自动检查中。需要管理员审核时可按 Ctrl+C，稍后重跑。', flush=True)
            shown = link
        time.sleep(5)
    raise RuntimeError(f'授权仍未生效。请检查机器人能力、长连接订阅和版本审核。\n{OPEN}/app/{app}')


def verified(event, code, since):
    if (event.get('chat_type') != 'p2p' or event.get('sender_type') != 'user'
            or event.get('message_type') != 'text' or event.get('content') != code
            or event.get('reply_to') or event.get('update_time')):
        return False
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        messages = inbox.replies(event['chat_id'], event['sender_id'], since)
        if any(m['message_id'] == event.get('message_id') and m['text'] == code
               and not m['updated'] and not m['parent_id'] for m in messages):
            return True
    return False


def pair(app):
    code = secrets.token_hex(8)
    since = int(time.time() * 1000)
    args = [*inbox.CLI, 'event', 'consume', EVENT, '--as', 'bot',
            '--jq', 'select(.chat_type=="p2p" and .sender_type=="user" and .message_type=="text")']
    with sp.Popen(args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, text=True) as listener:
        # Closing stdin gracefully detaches this consumer from the CLI's shared bus.
        timeout = threading.Timer(180, listener.stdin.close)
        timeout.start()
        try:
            for line in listener.stdout:
                if line.startswith('[event] ready event_key=' + EVENT):
                    print('绑定审阅人　打开机器人私聊，3 分钟内用自己的账号发送下面这行配对码。')
                    print(f'https://applink.feishu.cn/client/bot/open?appId={app}')
                    print(code, flush=True)
                elif line.startswith('{'):
                    event = json.loads(line)
                    if verified(event, code, since):
                        return dict(app=app, chat=event['chat_id'], owner=event['sender_id'])
        finally:
            timeout.cancel()
            listener.stdin.close()
    raise RuntimeError(f'未核实配对码。请检查消息订阅、可用范围和长连接后重试。\n{OPEN}/app/{app}')


def internal(chat):
    return (chat.get('chat_mode') == 'group' and chat.get('external') is False
            and chat.get('chat_status') == 'normal' and bool((chat.get('name') or '').strip()))


def select_group(app):
    while True:
        data = bot('im', '+chat-list', '--page-all', '--page-size', '100')
        if not isinstance(data.get('chats'), list):
            raise RuntimeError(f'无法读取群列表，请核对机器人的群信息权限。\n{OPEN}/app/{app}')
        # Older list responses omit chat_mode. The detail lookup is authoritative.
        groups = [g for g in data['chats'] if internal({'chat_mode': 'group', **g})
                  and re.fullmatch(r'oc_[A-Za-z0-9_-]+', g.get('chat_id', ''))]
        print('选择接收群　找不到目标群时，在群设置里添加此机器人，回车刷新。')
        if data.get('has_more'):
            print('列表未加载完整，请为汇报使用专用机器人。')
        for i, g in enumerate(groups, 1):
            print(f"  {i}  {safe_name(g['name'])}  ({g['chat_id'][-6:]})")
        answer = input('输入编号，回车刷新，0 仅私聊  ').strip()
        if answer == '0':
            return {}
        if answer not in map(str, range(1, len(groups) + 1)):
            continue
        group = groups[int(answer) - 1]
        current = bot('im', 'chats', 'get', '--chat-id', group['chat_id'])
        if internal(current) and current['name'] == group['name']:
            return dict(group=group['chat_id'], group_name=group['name'], allow_publish=True)
        print('群信息已变化，请重新选择。')


def safe_name(text):
    return ''.join(c if c.isprintable() else ' ' for c in text)
