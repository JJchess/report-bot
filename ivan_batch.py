"""Bind a selection to the exact private drafts the reviewer saw."""

import re

import ivan as dm
from inbox import preceding_posts
from ivan_selection import intent, select
from review import split_heading

RECENT_MS = 30 * 60_000
GAP_MS = 3 * 60_000


def binding():
    return [dm.CFG.get(k) for k in (
        'app', 'bot_open_id', 'owner', 'chat', 'group', 'group_name', 'publish_since', 'batch_since'
    )]


def command_id(m):
    return dm.key(repr(tuple(m[k] for k in ('message_id', 'sender_open_id', 'parent_id', 'text', 'create_time_ms'))))


def reserved():
    return {
        row['private']
        for path in dm.ROOT.glob('batch-om_*')
        if not (batch := dm.read(path)).get('done')
        for row in batch['rows']
    }


def snapshot(entry):
    mid = entry['private']
    return dict(latest=dm.read(dm.ROOT / ('latest-' + mid), mid), **{
        k: entry[k] for k in ('private', 'sha', 'version', 'clip', 'digest', 'payload_hash', 'title')
    })


def valid(row, before):
    mid = row['private']
    if not dm.MID.fullmatch(mid):
        return False
    entry = dm.read(dm.ROOT / (mid + '.json'), {})
    job = next((j for j in dm.jobs() if j['sha'] == row['sha']), None)
    return (
        entry.get('status') == 'pending' and entry['created'] < before
        and entry.get('private') == mid and snapshot(entry) == row
        and entry['payload']['zh_cn']['title'] == row['title'] and dm.unchanged(job, entry)
    )


def _recent(posts, rows, before, single):
    n = len(rows)
    return (
        [mid for mid, _ in posts[:n]] == [row['latest'] for row in reversed(rows)]
        and 0 < before - posts[0][1]
        and (before - posts[0][1] <= RECENT_MS or (single and n == 1))
        and all(0 < posts[i-1][1] - posts[i][1] <= GAP_MS for i in range(1, n))
        and (len(posts) == n or posts[n-1][1] - posts[n][1] > GAP_MS)
    )


def _reviews(anchor, quoted, version, before, posts, single):
    # A fallback can suggest a checklist, but cannot establish permission to publish.
    entries = {}
    for p in dm.ROOT.glob('om_*.json'):
        e = dm.read(p)
        if (e.get('private') == p.stem and dm.MID.fullmatch(p.stem) and e['created'] < before
                and e['status'] in ('pending', 'sending', 'sent')):
            entries[p.stem] = e
    entry = entries.get(dm.original_review(anchor))
    if quoted and (not entry or (version and version != entry['version'])):
        return '引用的稿件和版本无法对应，未发群。请引用最新稿。'
    if not version:
        latest = entry or max(entries.values(), key=lambda e: e['created'], default={})
        version = latest.get('version')
    jobs = [j for j in dm.jobs() if version and j.get('version') == version and j['status'] == 'ready']
    if len(jobs) != 1:
        return '没有定位到一批可审阅的稿件。请指定版本号或引用最新稿。'
    job = jobs[0]
    matches = [e for e in entries.values() if e['sha'] == job['sha'] and e['version'] == version]
    by_clip = {e['clip']: e for e in matches}
    if not matches or len(matches) != len(by_clip) or sorted(by_clip) != sorted(job['clips']):
        return f'v{version} 的稿件还没发齐或已有变动，未发群。请等最新稿发齐。'
    ordered = [by_clip[c] for c in job['clips']]
    rows = [snapshot(e) for e in ordered]
    if quoted and anchor not in {row['latest'] for row in rows}:
        return '这条是旧稿，未发群。请引用最新审阅稿。'
    pending = {i for i, e in enumerate(ordered) if e['status'] == 'pending'}
    return rows, pending, _recent(posts, rows, before, single)


def plan(m):
    parent, raw = m['parent_id'], m['text'].strip()
    prefix = re.match(rf'^[vV]?({dm.SEMVER})(?![\d.])[\s,，:：]*', raw)
    version, text = (prefix[1], raw[prefix.end():]) if prefix else (None, raw)
    checklist = dm.read(dm.ROOT / ('choices-' + parent)) if dm.MID.fullmatch(parent) else None
    single = dm.is_approval(raw)
    if single and parent and not checklist:
        return None
    confirm = checklist and text.lower() in ('approve', '确认发送', '确认发群')
    if not (single or confirm or intent(text)):
        return None
    if not (dm.CFG.get('allow_batch') is True and dm.CFG.get('allow_publish') is True):
        return '群发未开启，未发群。' if dm.CFG.get('allow_publish') is not True else '批量审批未开启，未发群。请引用最新稿回复 approve。'
    before, mid = m['create_time_ms'], m['message_id']
    if (not dm.MID.fullmatch(mid) or m.get('updated') or m['sender_open_id'] != dm.CFG['owner']
            or before < max(dm.CFG['batch_since'], dm.CFG['publish_since'], dm.CFG['start'])
            or dm._private.search(raw) or '\n' in raw or '\r' in raw or dm.VERSION.search(text)):
        return '这条消息无法用于批量审批，未发群。请另发一条指令，一次只选一个版本。'
    posts = [] if checklist else preceding_posts(dm.CFG['chat'], dm.CFG['app'], mid, before, owner=dm.CFG['owner'])
    anchor = parent or (posts[0][0] if posts else '')
    if not parent and dm.MID.fullmatch(anchor):
        checklist = dm.read(dm.ROOT / ('choices-' + anchor))
        if checklist and version and version != checklist['rows'][0]['version']:
            checklist = None
    if checklist:
        rows = checklist['rows']
        if (anchor != dm.read(dm.ROOT / 'latest-choices') or checklist['binding'] != binding()
                or before <= checklist['created'] or version and version != rows[0]['version']):
            return '这份清单已失效，未发群。请重新查看待审清单。'
        pending = set(range(len(rows)))
        direct = bool(parent) or 0 < before - posts[0][1] <= RECENT_MS or (single and len(rows) == 1)
    else:
        result = _reviews(anchor, bool(parent), version, before, posts, single)
        if isinstance(result, str):
            return result
        rows, pending, direct = result
    names = [split_heading(r['title'])[1] for r in rows]
    if single and not confirm:
        selected = {0} if len(rows) == 1 else None
    else:
        selected = pending if confirm else select(text, names)
    positions = pending if selected is None else pending & selected
    targets = [row for i, row in enumerate(rows) if i in positions]
    if not targets:
        return '没有选中待审稿，未重复发送。'
    if reserved().intersection(r['private'] for r in targets):
        return '所选稿件已有发送任务，未重复提交。'
    if not all(valid(r, before) for r in targets):
        return '稿件已变动或已处理，未发群。请重新查看待审清单。'
    batch = dict(binding=binding(), request=mid, command=command_id(m), created=before, rows=targets)
    version = rows[0]['version']
    lines = '\n'.join(f'{i}. {names[n]}' for i, n in enumerate(sorted(positions), 1))
    if not direct or selected is None:
        note = f'v{version} 有 {len(targets)} 条待确认，尚未发群。\n{lines}\n'
        if len(targets) == 1:
            note += f'确认发到「{dm.CFG["group_name"]}」吗？直接回复「发吧」即可。'
        else:
            note += f'要发到「{dm.CFG["group_name"]}」的是哪几条？可以说「只发第 1 条」或「全部 approve」。'
        return dict(note=note, choices=batch)
    note = f'收到，准备把 v{version} 的 {len(targets)} 条更新发到「{dm.CFG["group_name"]}」。\n{lines}'
    return dict(note=note, batch=batch)
