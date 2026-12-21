"""Read missed replies from the verified private conversation."""

import json
import re
import subprocess

CLI = ["lark-cli"]


def _page(params):
    # The shortcut renders message bodies. Approval needs the original text,
    # direct parent and millisecond timestamp from the history endpoint.
    result = subprocess.run(
        [
            *CLI,
            'api',
            'GET',
            '/open-apis/im/v1/messages',
            '--as',
            'bot',
            '--json',
            '--params',
            json.dumps(params),
        ],
        timeout=25,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f'Feishu history failed (CLI exit {result.returncode})')
    envelope = json.loads(result.stdout)
    if envelope.get('ok') is not True or envelope.get('identity') != 'bot':
        raise RuntimeError('Invalid Feishu bot response')
    return envelope['data']


def from_owner(message, chat_id, owner):
    sender = message.get('sender') or {}
    return (
        message.get('chat_id') == chat_id
        and message.get('chat_type') == 'p2p'
        and not message.get('deleted')
        and not message.get('upper_message_id')
        and sender.get('sender_type') == 'user'
        and not sender.get('is_agent')
        and sender.get('id_type') == 'open_id'
        and sender.get('id') == owner
    )


def verify_dm(chat_id, owner):
    # Pin the private conversation before uploading. A chat ID alone could point to a group.
    page = _page(
        dict(container_id_type='chat', container_id=chat_id, page_size=50, sort_type='ByCreateTimeDesc')
    )
    if not any(from_owner(m, chat_id, owner) for m in page['items']):
        raise RuntimeError('Verify the owner and send a private message to the bot before starting')


def prior_text(chat_id, owner, app_id, start, before):
    """Include visible DM replies produced outside the model, never bystanders or later turns."""
    page = _page(
        dict(
            container_id_type='chat',
            container_id=chat_id,
            page_size=30,
            sort_type='ByCreateTimeDesc',
            start_time=str(start // 1000),
            end_time=str(before // 1000 + 1),
        )
    )
    history = []
    for m in reversed(page['items']):
        if (
            m.get('chat_id') != chat_id
            or m.get('chat_type') != 'p2p'
            or m.get('deleted')
            or m.get('upper_message_id')
            or m.get('msg_type') not in ('text', 'post')
            or not start <= int(m['create_time']) < before
        ):
            continue
        sender = m['sender']
        if sender.get('sender_type') == 'app' and sender.get('id') == app_id:
            role = 'bot'
        elif from_owner(m, chat_id, owner):
            role = '本人'
        else:
            continue
        body = json.loads(m['body']['content'])
        if m['msg_type'] == 'text':
            history.append((role, body['text']))
        elif role == 'bot' and body.get('title'):
            videos = sum(el.get('tag') == 'media' for row in body.get('content', []) for el in row)
            history.append((role, f"{body['title']}（含 {videos} 段视频）"))
    return history


def preceding_posts(chat_id, app_id, mid, before, *, owner) -> list[tuple[str, int]]:
    """Return only consecutive bot posts or the last checklist before a verified command."""
    try:
        page = _page(dict(
            container_id_type='chat', container_id=chat_id, page_size=50,
            sort_type='ByCreateTimeDesc', end_time=str(before // 1000 + 1),
        ))
        posts = []
        seen = set()
        previous = None
        checklist = False
        for row in page['items']:
            ident = row['message_id']
            created = int(row['create_time'])
            if (
                row['chat_id'] != chat_id or row['chat_type'] != 'p2p'
                or not re.fullmatch(r'om_[A-Za-z0-9_-]+', ident) or ident in seen
                or created <= 0 or (previous is not None and created >= previous)
            ):
                return []
            previous = created
            seen.add(ident)
            if mid not in seen:
                continue
            if checklist:
                return posts
            sender = row['sender']
            if row.get('deleted') or row.get('updated') or row.get('upper_message_id'):
                return []
            if ident == mid:
                if created != before or row['msg_type'] != 'text' or not from_owner(row, chat_id, owner):
                    return []
                continue
            if sender['sender_type'] != 'app' or sender['id'] != app_id:
                return posts if from_owner(row, chat_id, owner) else []
            checklist = not posts and row['msg_type'] == 'text'
            if not checklist and row['msg_type'] != 'post':
                return posts
            posts.append((ident, created))
        # A page ending in posts may hide other drafts from the same delivery.
        return posts if page['has_more'] is False else []
    except (OSError, subprocess.TimeoutExpired, RuntimeError, KeyError, ValueError, AttributeError, TypeError):
        return []


def replies(chat_id: str, owner_open_id: str, since_ms: int) -> list[dict]:
    """Return owner messages in creation order, inclusive. Dedupe across polls by message_id."""
    if (
        not re.fullmatch(r'oc_[a-zA-Z0-9_-]+', chat_id)
        or not re.fullmatch(r'ou_[a-zA-Z0-9_-]+', owner_open_id)
        or type(since_ms) is not int
        or since_ms <= 0
    ):
        raise ValueError('Invalid Feishu DM cursor')
    params = dict(
        container_id_type='chat',
        container_id=chat_id,
        page_size=50,
        sort_type='ByCreateTimeAsc',
        start_time=str(since_ms // 1000),
    )
    seen_tokens = set()
    found = {}
    try:
        while True:
            page = _page(params)
            for message in page['items']:
                if not from_owner(message, chat_id, owner_open_id):
                    continue
                timestamp = int(message['create_time'])
                if timestamp < since_ms:
                    continue
                mid = message['message_id']
                parent = message.get('parent_id') or ''
                text = json.loads(message['body']['content'])['text'] if message['msg_type'] == 'text' else ''
                if (
                    not isinstance(text, str)
                    or not mid.startswith('om_')
                    or (parent and not parent.startswith('om_'))
                ):
                    raise ValueError
                # Feishu can mark fresh text updated before the first poll. Only approval needs this flag.
                updated = bool(message.get('updated') or found.get(mid, {}).get('updated'))
                found[mid] = dict(
                    message_id=mid,
                    parent_id=parent,
                    sender_open_id=owner_open_id,
                    create_time_ms=timestamp,
                    text=text,
                    updated=updated,
                )
            if page['has_more'] is False:
                return sorted(found.values(), key=lambda item: item['create_time_ms'])
            token = page['page_token']
            if not token or token in seen_tokens:
                raise RuntimeError('Invalid Feishu history pagination')
            seen_tokens.add(token)
            params['page_token'] = token
    except (OSError, subprocess.TimeoutExpired, KeyError, ValueError, AttributeError, TypeError):
        # Never expose reply content or CLI output in a service log.
        raise RuntimeError('Could not read complete Feishu DM history') from None
