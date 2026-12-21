"""Feishu transport. Only explicit approvals from the bound reviewer may publish."""

import fcntl
import hashlib
import json
import os
import re
import subprocess as sp
import threading
import time

from inbox import CLI, prior_text, replies, verify_dm
from ivan_answers import _private
from reporter import CLIP, PUBLIC, SHA, STATE, atomic, request_revision, verified_digest
from reporter import VERSION as SEMVER

ROOT = STATE / 'ivan'
CFG = {}
WAKE = threading.Event()
MID = re.compile(r'om_[A-Za-z0-9_-]{5,100}')
EVENT = 'im.message.receive_v1'
ACK = re.compile(
    r'(?:ok(?:ay|了)?|好[的哒]?|嗯嗯?|收到[了]?|明白了?|知道了|了解了?|谢谢你?|多谢|回复|可以|'
    r'thanks?|thank you|thx|[👍👌🙏])[\s.。!！~～👍👌🙏🏻-🏿\ufe0f]*',
    re.I,
)


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False))


def call(*args, cwd=None, timeout=15):
    if CFG.get("enabled") is not True:
        raise RuntimeError("Feishu is disabled")
    r = sp.run(
        [*CLI, *args, '--json', '--as', 'bot'],
        capture_output=True,
        cwd=cwd or ROOT,
        timeout=timeout,
        stdin=sp.DEVNULL,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f'Feishu {args[1]} exit {r.returncode}')
    d = json.loads(r.stdout)
    if d.get('ok') is not True or d.get('identity') != 'bot':
        raise RuntimeError('Feishu bot response invalid')
    return d['data']


def key(s):
    return 'ivan-' + hashlib.sha256(s.encode()).hexdigest()[:40]


def bot_open_id():
    value = call('api', 'GET', '/open-apis/bot/v3/info').get('open_id')
    if not isinstance(value, str) or not re.fullmatch(r'ou_[A-Za-z0-9_-]+', value):
        raise RuntimeError('Missing bot identity')
    return value


def write_im(args, nonce, target, reply_to=None):
    args = ['im', *args, '--idempotency-key', key(nonce)]
    if target != CFG['chat'] and (
        CFG.get('allow_publish') is not True
        or target != CFG['group']
        or not nonce.startswith('approve:')
        or not MID.fullmatch(nonce[8:])
    ):
        raise ValueError('Invalid destination')
    preview = call(*args, '--dry-run')
    (api,) = preview['api']
    if (
        preview['context']['app_id'] != CFG['app']
        or api['method'] != 'POST'
        or api['body']['uuid'] != key(nonce)
    ):
        raise ValueError('Unexpected Feishu request')
    if reply_to:
        if (
            target != CFG['chat']
            or not MID.fullmatch(reply_to)
            or api['url'] != f'/open-apis/im/v1/messages/{reply_to}/reply'
        ):
            raise ValueError('Unexpected reply target')
    elif (
        api['body']['receive_id'] != target
        or api['params']['receive_id_type'] != 'chat_id'
        or api['url'] != '/open-apis/im/v1/messages'
    ):
        raise ValueError('Unexpected chat')
    data = call(*args)
    if data.get('chat_id') != target or not MID.fullmatch(data.get('message_id', '')):
        raise RuntimeError('Feishu receipt mismatch')
    return data


def reply(mid, text, stage):
    # Text is always literal, including any Markdown or @file text in a generated answer.
    body = json.dumps({'text': text}, ensure_ascii=False)
    return write_im(
        ['+messages-reply', '--message-id', mid, '--msg-type', 'text', '--content', body],
        stage + mid,
        CFG['chat'],
        mid,
    )


def post(target, content, nonce):
    rows = content['zh_cn']['content']
    if sum(el.get('tag') == 'media' for row in rows for el in row) > 1:
        raise ValueError('Split videos into separate Feishu posts')
    return write_im(
        [
            '+messages-send',
            '--chat-id',
            target,
            '--msg-type',
            'post',
            '--content',
            json.dumps(content, ensure_ascii=False, separators=(',', ':')),
        ],
        nonce,
        target,
    )


def jobs():
    return sorted(
        read(STATE / 'queue.json', {'jobs': []})['jobs'],
        key=lambda j: tuple(map(int, (j.get('version') or '9999').split('.'))),
    )


def current(job, clip):
    sha, folder = job['sha'], job.get('folder', job['sha'])
    if (
        job['status'] != 'ready'
        or clip not in job['clips']
        or not re.fullmatch(SHA, sha)
        or not re.fullmatch(sha + r'(?:-r[0-9]+)?', folder)
        or not re.fullmatch(CLIP, clip)
    ):
        raise ValueError('Invalid draft')
    return verified_digest(PUBLIC / folder, clip, job['version'])


def payload_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def unchanged(job, entry):
    try:
        return bool(
            job
            and job['sha'] == entry['sha']
            and job['version'] == entry['version']
            and payload_hash(entry['payload']) == entry['payload_hash']
            and current(job, entry['clip']) == entry['digest']
        )
    except (KeyError, TypeError, OSError, ValueError):
        return False


def audit(version=None):
    """Print only validated version numbers, digest prefixes and local review decisions."""
    if version and not re.fullmatch(SEMVER, version):
        raise SystemExit('Use a numeric version such as 1.2.3')
    rows = []
    for p in ROOT.glob('om_*.json'):
        try:
            entry = read(p)
            v = entry['version']
            if version and v != version:
                continue
            if (
                type(entry['created']) is not int
                or entry['private'] != p.stem
                or not MID.fullmatch(p.stem)
                or not re.fullmatch(SEMVER, v)
                or not re.fullmatch('[a-f0-9]{64}', entry['digest'])
            ):
                raise ValueError
            # Previous revisions retain their own archive. Compare against the reviewed files.
            original = dict(
                sha=entry['sha'], folder=entry['folder'], version=v, clips=[entry['clip']], status='ready'
            )
            valid = unchanged(original, entry)
            receipt = entry.get('receipt', {})
            approved = bool(
                MID.fullmatch(entry.get('approval', '')) and entry['approved_at'] >= entry['created']
            )
            status = {
                'pending': '待审',
                'revising': '已要求修改',
                'blocked-revision': '改稿受阻',
                'blocked': '已阻止发送',
                'sending': '等待发送',
                'uncertain': '发送结果待核对',
            }.get(entry['status'], '无有效回执')
            if entry['status'] == 'sending' and entry.get('attempt'):
                status = '发送结果待核对'
            if (
                entry['status'] == 'sent'
                and approved
                and MID.fullmatch(receipt.get('message_id', ''))
                and receipt.get('chat_id') == entry['group']
            ):
                status = '群消息有回执'
            rows.append(
                (
                    tuple(map(int, v.split('.'))),
                    entry['created'],
                    f"v{v}  {entry['digest'][:16]}  "
                    f"{'已批准' if approved else '未批准'}  {status}  {'一致' if valid else '文件缺失或已改动'}",
                )
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            print('发现无效审阅记录，无法核验。')
    if not rows:
        print('暂无匹配的私聊审阅记录。')
    for _, _, line in sorted(rows):
        print(line)


VERSION = re.compile(r'(?<![\d.])\d+\.\d+\.\d+(?!\d)')
ASK_VERSION = '想看哪个版本？请回复版本号，我把文案和视频一起私发给你。'


def history(created):
    try:
        prior = prior_text(CFG['chat'], CFG['owner'], CFG['app'], CFG['start'], created)
    except (RuntimeError, sp.TimeoutExpired, KeyError, ValueError, TypeError):
        print('Private history unavailable, using saved thread', flush=True)
        prior = []
    return [
        (role, t) for role, t in prior if isinstance(t, str) and 0 < len(t) <= 4000 and not _private.search(t)
    ]


def wants_review(text):
    if (
        len(text) > 300
        or _private.search(text)
        or re.search(
            r'群|转发|approve|撤回|不要|不用|不必|别发|先不|无需|只要文字|修改|改成|剪辑|重录|再短|给(?!我)',
            text,
            re.I,
        )
    ):
        return False
    return bool(
        re.search(
            r'(?:视频|录屏|审阅稿|审稿|审阅|预览|\d+\.\d+\.\d+).{0,30}(?:给我|发我|一起发|再发|补发|重发|我看看)'
            r'|(?:发我|给我|私发|想看|要看|重发|补发|再发).{0,30}(?:视频|录屏|审阅|审稿|预览)'
            r'|^(?:视频|录屏)呢[？?]?$|^(?:重发|再发|补发)(?:给我)?(?:一遍|一次)?[吧。！!]?$',
            text,
        )
    )


def wants_revision(text):
    # Only a direct editing request can retire a draft. Questions stay in the DM.
    if re.search(r'[?？]|(?:吗|么|呢|了没)[。！!\s]*$|是否|如何|怎么|能否|要不要|能不能|可不可以', text):
        return False
    target = r'(?:第[一二三四五六七八九十\d]+[句段条]|文案|标题|字幕|视频|录屏|开头|结尾)'
    return bool(
        re.search(
            r'(?:^|[，,。！!；;\n])\s*(?:(?:请|麻烦|帮我|给我|再|把|将|先)\s*){0,4}'
            rf'(?:{target}\s*)?'
            r'(?:改(?:一下|下|成|为|短|长)|换成|加上|再?(?:短|长|简洁)一?点|太(?:啰嗦|长|短|快|慢)'
            r'|(?:修改|调整|重写|重录|重剪|剪辑|精简|删除|删掉|去掉|补充)'
            rf'(?=\s*(?:一?下|一遍|{target}|吧|[，,。!！\n]|$)))',
            text,
        )
    )


def original_review(parent):
    return read(ROOT / ('copy-' + parent), parent) if MID.fullmatch(parent) else ''


def question(m):
    # Context comes from this DM and local reports only.
    created = m['create_time_ms']
    scope = key(json.dumps([CFG['app'], CFG['chat'], CFG['owner']]))
    prior = history(created)
    quoted = original_review(m.get('parent_id', ''))
    records = []
    for path in sorted(ROOT.glob('om_*.json'), key=lambda p: p.stat().st_mtime):
        entry = read(path)
        if entry.get('private') != path.stem or entry['created'] >= created:
            continue
        status = {'pending': '待审', 'revising': '修改中', 'sent': '有群消息回执'}.get(
            entry['status'], '状态待核实'
        )
        if path.stem == quoted:
            records = [('本条引用的审阅稿，' + status, entry['payload']['zh_cn'])]
            break
        records.append((status, entry['payload']['zh_cn']))
    references = set(VERSION.findall(' '.join([t for _, t in prior] + [m['text']])))
    reports = []
    for index, (status, payload) in enumerate(records):
        if index < len(records) - 5 and not any(v + '｜' in payload['title'] for v in references):
            continue
        lines = [
            el.get('text', '') if el['tag'] == 'text' else '【视频】'
            for row in payload['content']
            for el in row
            if el['tag'] in ('text', 'media')
        ]
        body = '\n'.join([status, payload['title'], *lines])
        if not _private.search(body):
            reports.append(body)
    return dict(text=m['text'].strip(), created=created, session=scope, history=prior, reports=reports)


def is_approval(text):
    """Only an explicit approval can authorize a send. Scope is resolved separately."""
    return bool(re.fullmatch(
        r'(?:(?:这一?[条份稿]|这个)[ \t]*)?'
        r'(?:approve|通过|批准|可以发了|直接发|(?:同意|确认|就|直接|可以)?发(?:送|布|群里?|到群里?|这一?[条份]|这个|吧))'
        r'吧?[。.!！]*', text.strip(), re.I | re.ASCII))


def handle(m):
    from ivan_batch import plan, reserved

    mid, parent, text = m['message_id'], m['parent_id'], m['text'].strip()
    # Acknowledging a draft never starts a revision or grants permission to publish.
    if ACK.fullmatch(text):
        return {'reaction': 'THUMBSUP'}
    approve = text.lower() == 'approve' or (CFG.get('allow_batch') is True and is_approval(text))
    if approve and m.get('updated'):
        return '这条消息编辑过，未发群。请另发一条确认。'
    if approve and (not parent or text.lower() != 'approve') and m['create_time_ms'] < CFG.get('single_since', 0):
        return '旧指令不会重新执行，未发群。'
    original = original_review(parent)
    draft = ROOT / (original + '.json') if MID.fullmatch(original) else None
    entry = read(draft) if draft else None
    if entry and entry.get('private') != original:
        return '审阅记录与原稿不符。未发群。'
    if not text:
        return '收到了。图片和语音暂时无法处理，请用文字告诉我要改哪里。'
    selection = plan(m)
    if selection is not None:
        return selection
    if wants_review(text) or (
        VERSION.fullmatch(text) and history(m['create_time_ms'])[-1:] == [('bot', ASK_VERSION)]
    ):
        # This route can only retrieve an existing private review. It cannot approve, edit or name a recipient.
        return {'reaction': 'OnIt', 'review': entry['title'] if entry else ''}
    if not entry:
        if approve:
            return '这条引用没有对应的审阅稿，未发群。回复「待审」查看稿件。'
        if text.lower() in ('hi', 'hello', 'ping', '你好', '在吗', '在吗？', '测试', 'test'):
            return '在。'
        if text in ('进度', '状态', 'status', '待审'):
            pending = [v['title'] for p in ROOT.glob('om_*.json') if (v := read(p))['status'] == 'pending']
            hint = '\n回复「批量审阅」查看最近一批。' if CFG.get('allow_batch') is True else ''
            return '待审稿有 ' + str(len(pending)) + ' 条。' + '\n'.join([''] + pending[:12]) + hint
    if not entry or (not approve and not wants_revision(text)):
        if len(text) > 4000:
            return '收到了。这条超过了 4000 字，请分开发给我。'
        if _private.search(text):
            return '请去掉链接、内部标识和敏感信息后再问。'
        return {'reaction': 'OnIt', 'question': True}
    if entry['status'] == 'sent':
        return '这条已经发过了，没有重复发布。'
    if entry['status'] == 'sending' or original in reserved() or read(draft) != entry:
        return '发送结果还在核对，暂不重复发布。'
    if read(ROOT / ('latest-' + original), original) != parent:
        return '请引用我最近发给你的那一份审阅稿。'
    if entry['status'] != 'pending' or m['create_time_ms'] < entry['created']:
        return '这份稿件已经失效，请等新稿发来后再回复。'
    job = next((j for j in jobs() if j['sha'] == entry['sha']), None)
    if not unchanged(job, entry):
        return '稿件正在修改或已有变动，未发群。请等最新版发来后再回复。'
    if not approve:
        try:
            request_revision(entry['sha'], entry['clip'], text, mid, expected_folder=entry['folder'])
        except ValueError:
            return '这条没有进入改稿队列，请引用最新稿并去掉链接、敏感信息，反馈不超过 4000 字。'
        entry['status'] = 'revising'
        save(draft, entry)
        return '收到修改意见。我会把改过的版本发给你重新审阅。'
    if CFG.get('allow_publish') is not True:
        return '仅启用了私聊审阅。未发群。'
    if m['create_time_ms'] < CFG['publish_since']:
        return '这条回复早于当前群发设置。未发群，请重新引用并确认。'
    entry.update(
        status='sending',
        approval=mid,
        approved_at=m['create_time_ms'],
        approved_copy=parent,
        group=CFG['group'],
        group_name=CFG['group_name'],
    )
    save(draft, entry)
    return {'reaction': 'OnIt'}


def acknowledge(mid, response):
    if isinstance(response, str):
        return reply(mid, response, 'ack')
    if 'note' in response:
        sent = reply(mid, response['note'], 'ack')
        if 'choices' in response:
            save(ROOT / ('choices-' + sent['message_id']), response['choices'])
            save(ROOT / 'latest-choices', sent['message_id'])
        else:
            # Nothing enters the outbox until the private acknowledgement succeeds.
            path = ROOT / ('batch-' + mid)
            if not path.exists():
                save(path, response['batch'])
        return sent
    try:
        call(
            'im',
            'reactions',
            'create',
            '--params',
            json.dumps({'message_id': mid}),
            '--data',
            json.dumps({'reaction_type': {'emoji_type': response['reaction']}}),
            timeout=5,
        )
    except (RuntimeError, sp.TimeoutExpired):
        # Keep a receipt even if the app loses its reaction permission.
        print('Reaction unavailable, falling back to a short receipt', flush=True)
        return reply(mid, '收到。', 'ack')


def process():
    from ivan_batch import binding, command_id

    cursor = ROOT / 'cursor.json'
    state = read(cursor, dict(since=CFG['start'], seen={}))
    before = int(time.time() * 1000)
    items = replies(CFG['chat'], CFG['owner'], state['since'])
    done = state['seen']
    changed = False
    for m in items:
        mid = m['message_id']
        if (
            not MID.fullmatch(mid)
            or mid in done
            or m['sender_open_id'] != CFG['owner']
            or m['create_time_ms'] < max(CFG['start'], state['since'])
        ):
            continue
        ack = ROOT / ('ack-' + mid)
        if not ack.exists():
            save(ack, handle(m))
        response = read(ack)
        if isinstance(response, dict) and 'note' in response:
            selection = response.get('batch') or response['choices']
            if (m.get('updated') or selection['command'] != command_id(m)
                    or selection['binding'] != binding() or CFG.get('allow_batch') is not True):
                response = '指令或群发设置已变动，未新增群发任务。请重新确认。'
        acknowledge(mid, response)
        if isinstance(response, dict) and 'review' in response:
            versions = set(VERSION.findall(m['text']))
            title = response['review']
            if not versions and title:
                versions = set(VERSION.findall(title))
            if not versions:
                for _, line in reversed(history(m['create_time_ms'])):
                    versions = set(VERSION.findall(line))
                    if versions:
                        break
            if len(versions) == 1:
                save(ROOT / ('review-' + mid), dict(version=versions.pop(), title=title))
            else:
                reply(mid, ASK_VERSION, 'version')
        if isinstance(response, dict) and response.get('question'):
            file = STATE / 'ivan-questions' / (mid + '.json')
            file.parent.mkdir(exist_ok=True)
            if not (ROOT / ('question-' + mid)).exists():
                save(ROOT / ('question-' + mid), m['create_time_ms'])
            if not file.exists() and not (STATE / 'ivan-answers' / file.name).exists():
                save(file, question(m))
        changed = True
        done[mid] = m['create_time_ms']
        save(cursor, state)
        ack.unlink(missing_ok=True)
        print('DM acknowledged, ms', max(0, int(time.time() * 1000) - m['create_time_ms']), flush=True)
    # Overlap to allow for delayed indexing. Replayed events only trigger a history query.
    since = max(state['since'], before - 120000)
    if since - state['since'] >= 30000:
        save(cursor, dict(since=since, seen={mid: ts for mid, ts in done.items() if ts >= since}))
    return changed


def listen():
    selector = (
        f'select(.chat_type=="p2p" and .chat_id=="{CFG["chat"]}" and '
        f'.sender_id=="{CFG["owner"]}" and .sender_type=="user") | {{message_id}}'
    )
    while True:
        try:
            with sp.Popen(
                [*CLI, 'event', 'consume', EVENT, '--as', 'bot', '--jq', selector],
                stdin=sp.PIPE,
                stdout=sp.PIPE,
                stderr=sp.PIPE,
                text=True,
            ) as p:
                for line in p.stderr:
                    if line.startswith('[event] ready event_key=' + EVENT):
                        print('Private message events ready', flush=True)
                        WAKE.set()
                        break
                else:
                    raise RuntimeError('Cannot start event subscription')

                def diagnostics(stream):
                    for line in stream:
                        if 'connected' in line or 'WARN' in line or 'drop' in line:
                            WAKE.set()

                threading.Thread(target=diagnostics, args=(p.stderr,), daemon=True).start()
                for line in p.stdout:
                    if MID.fullmatch(json.loads(line).get('message_id', '')):
                        WAKE.set()
        except Exception as error:
            print('Event reconnect', type(error).__name__, flush=True)
        time.sleep(5)


def configure(config):
    if not config or config.get('enabled') is not True:
        raise SystemExit('Feishu disabled. See docs/feishu.md to enable private reviews.')
    fields = {'app': 'cli_', 'chat': 'oc_', 'owner': 'ou_'}
    if config.get('allow_batch') is True and config.get('allow_publish') is not True:
        raise ValueError('Batch approval requires group delivery')
    if config.get('allow_publish') is True:
        fields['group'] = 'oc_'
        if config.get('chat') == config.get('group') or not (config.get('group_name') or '').strip():
            raise ValueError('Set a distinct target group and its exact name')
    if not all(
        re.fullmatch(prefix + r'[A-Za-z0-9_-]+', config.get(field, '')) for field, prefix in fields.items()
    ):
        raise ValueError('Check the IDs in binding.json')
    CLI[:] = ['lark-cli', '--profile', config['app']]
    app = json.loads(sp.check_output([*CLI, 'whoami', '--json'], timeout=15, stderr=sp.DEVNULL))
    if app.get('appId') != config['app']:
        raise RuntimeError('Incorrect bot profile')
    identity = ROOT / 'identity.json'
    bound = read(identity)
    scope = {k: config[k] for k in ('app', 'owner', 'chat')}
    if bound:
        if any(bound[k] != value for k, value in scope.items()):
            raise RuntimeError('Use a separate state directory for a new DM or app')
    else:
        verify_dm(scope['chat'], scope['owner'])
        bound = dict(scope, start=int(time.time() * 1000))
    # A message created before a recipient change cannot authorize the new destination.
    target = [config['group'], config['group_name']] if config.get('allow_publish') is True else None
    now = int(time.time() * 1000)
    if bound.get('target') != target or 'publish_since' not in bound:
        bound.update(target=target, publish_since=now)
    if config.get('allow_batch') is True:
        bound.setdefault('batch_since', now)
        bound.setdefault('single_since', now)
    else:
        bound.pop('batch_since', None)
        bound.pop('single_since', None)
    # Bind the verified app's stable bot ID once. Display names are editable.
    CFG.clear()
    CFG['enabled'] = True
    if target and not bound.get('bot_open_id'):
        bound['bot_open_id'] = bot_open_id()
    save(identity, bound)
    CFG.update(config, start=bound['start'], publish_since=bound['publish_since'],
               bot_open_id=bound.get('bot_open_id'), batch_since=bound.get('batch_since'),
               single_since=bound.get('single_since', 0))


def main():
    os.umask(0o077)
    if ROOT.resolve().is_relative_to(PUBLIC):
        raise SystemExit('Keep the private state outside the review directory.')
    config = read(ROOT / 'binding.json')
    if not config:
        raise SystemExit('Missing binding.json. See docs/feishu.md to enable private reviews.')
    with (ROOT / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        configure(config)
        from ivan_delivery import outbox, reviews

        for task in (listen, reviews, outbox):
            threading.Thread(target=task, daemon=True).start()
        quick_retry = False
        while True:
            try:
                changed = process()
            except Exception as error:
                print('Inbox retry', type(error).__name__, flush=True)
                changed = False
            event = WAKE.wait(1 if quick_retry and not changed else 12)
            quick_retry = event
            if event:
                WAKE.clear()
                time.sleep(0.1)


if __name__ == '__main__':
    # Keep one module instance when the outbox imports the transport.
    import sys

    sys.modules['ivan'] = sys.modules[__name__]
    if sys.argv[1:2] == ['audit'] and len(sys.argv) <= 3:
        audit(sys.argv[2] if len(sys.argv) == 3 else None)
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit('Usage: python3 ivan.py [audit [1.2.3]]')
