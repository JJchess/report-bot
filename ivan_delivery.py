"""Review payloads are immutable between private and group delivery."""

import json
import shutil
import subprocess as sp
import tempfile
import time
from pathlib import Path

from ivan import (
    CFG,
    MID,
    PUBLIC,
    ROOT,
    STATE,
    call,
    current,
    jobs,
    key,
    payload_hash,
    post,
    read,
    reply,
    save,
    unchanged,
)
from review import split_heading


def upload(directory, name, metadata, kind):
    args = ['im', kind + 's', 'create', '--data', json.dumps(metadata), '--file', name]
    preview = call(*args, '--dry-run', cwd=directory)
    (api,) = preview['api']
    if preview['context']['app_id'] != CFG['app'] or api['body']['file']['path'] != name:
        raise ValueError('File upload mismatch')
    return call(*args, cwd=directory, timeout=150)[kind + '_key']


def media(source):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        duration = float(
            sp.check_output(
                ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', source],
                timeout=15,
            )
        )
        video = folder / source.name
        ffmpeg = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-threads', '1', '-filter_threads', '1']
        if source.stat().st_size >= 29_500_000:
            # Keep the source; only compress the private upload copy.
            bit_rate = min(12000000, int(27_000_000 * 8 / duration))
            if bit_rate < 500000:
                raise ValueError('Video needs a shorter edit')
            sp.run(
                [
                    *ffmpeg,
                    '-i',
                    source,
                    '-an',
                    '-c:v',
                    'libx264',
                    '-threads',
                    '2',
                    '-pix_fmt',
                    'yuv420p',
                    '-b:v',
                    str(bit_rate),
                    '-maxrate',
                    str(bit_rate),
                    '-bufsize',
                    str(bit_rate),
                    '-movflags',
                    '+faststart',
                    video,
                ],
                check=True,
                timeout=300,
            )
        else:
            shutil.copyfile(source, video)
        if not 0 < video.stat().st_size < 30_000_000:
            raise ValueError('Video size')
        sp.run(
            [
                *ffmpeg,
                '-ss',
                str(min(2, duration / 3)),
                '-i',
                video,
                '-frames:v',
                '1',
                '-vf',
                'scale=960:-2',
                '-threads',
                '1',
                folder / 'cover.jpg',
            ],
            check=True,
            timeout=25,
        )
        fk = upload(
            folder,
            video.name,
            dict(file_type='mp4', file_name=video.name, duration=round(duration * 1000)),
            'file',
        )
        ik = upload(folder, 'cover.jpg', dict(image_type='message'), 'image')
        return dict(tag='media', file_key=fk, image_key=ik)


def prepare(job, clip):
    sha = job['sha']
    folder = job.get('folder', sha)
    revision = next((r['message_id'] for r in reversed(job.get('revisions', [])) if r['clip'] == clip), sha)
    # A revision of another clip does not invalidate an outstanding review.
    token = key('review:' + sha + ':' + clip + ':' + revision)
    marker = ROOT / token
    if marker.exists():
        return
    digest = current(job, clip)
    for p in ROOT.glob('om_*.json'):
        previous = read(p)
        if (
            previous['sha'] == sha
            and previous['clip'] == clip
            and previous['digest'] == digest
            and previous['status'] in ('pending', 'sent', 'sending')
        ):
            return
    base = PUBLIC / folder
    title, *lines = (base / (clip + '.txt')).read_text(encoding='utf-8-sig').strip().splitlines()
    if not title.startswith(f"v{job['version']}｜") or not split_heading(title)[0] or not any(lines):
        raise ValueError('Invalid notice title')
    rows = [[dict(tag='text', text=t)] for t in lines if t.strip()]
    rows.append([media(base / (clip + '.mp4'))])
    payload = dict(zh_cn=dict(title=title, content=rows))
    if current(job, clip) != digest:
        raise ValueError('Draft changed')
    stamp = int(time.time() * 1000)
    sent = post(CFG['chat'], payload, token)
    entry = dict(
        sha=sha,
        clip=clip,
        version=job['version'],
        digest=digest,
        folder=folder,
        title=title,
        payload=payload,
        payload_hash=payload_hash(payload),
        created=stamp,
        status='pending',
        private=sent['message_id'],
    )
    save(ROOT / (sent['message_id'] + '.json'), entry)
    save(marker, sent['message_id'])
    print('Private review delivered', job['version'], flush=True)


def deliver(p):
    entry = read(p)
    if entry['status'] == 'sending':
        if (
            entry.get('private') != p.stem
            or not MID.fullmatch(entry['approval'])
            or entry['approved_at'] < entry['created']
        ):
            raise ValueError('Invalid approval')
        # An uncertain send must be reconciled, never blindly repeated after a restart.
        if not entry.get('attempt'):
            if (ROOT / 'hold').exists() or CFG.get('allow_publish') is not True:
                return
            group = call('im', 'chats', 'get', '--chat-id', CFG['group'])
            job = next((j for j in jobs() if j['sha'] == entry['sha']), None)
            if (
                entry['approved_at'] < CFG['publish_since']
                or entry['group'] != CFG['group']
                or entry['group_name'] != CFG['group_name']
                or read(ROOT / ('latest-' + p.stem), p.stem) != entry['approved_copy']
                or group['name'] != CFG['group_name']
                or group['chat_mode'] != 'group'
                or group.get('external') is not False
                or group['chat_status'] != 'normal'
                or not unchanged(job, entry)
            ):
                entry.update(status='blocked')
            else:
                entry['attempt'] = int(time.time() * 1000)
                save(p, entry)
                result = post(CFG['group'], entry['payload'], 'approve:' + p.stem)
                entry.update(status='sent', receipt={k: result[k] for k in ('chat_id', 'message_id')})
        else:
            entry.update(status='uncertain')
        save(p, entry)
    if entry['status'] in ('sent', 'uncertain', 'blocked') and not entry.get('notified'):
        note = {
            'sent': '已发到「' + entry['group_name'] + '」。',
            'uncertain': '还没拿到发送回执，已暂停重发，请先核对群消息。',
            'blocked': '群信息或稿件有变动，已停止发送。',
        }[entry['status']]
        reply(entry['approval'], note, 'delivery')
        entry['notified'] = True
        save(p, entry)
    if entry['status'] == 'revising':
        job = next((j for j in jobs() if j['sha'] == entry['sha']), None)
        if job and job['status'] == 'blocked':
            reply(p.stem, '改稿遇到问题，保留了原稿，没有发群。', 'blocked')
            entry['status'] = 'blocked-revision'
            save(p, entry)


def reviews():
    backoff = {}
    while True:
        try:
            for j in jobs():
                if j.get('version') and j['status'] == 'ready':
                    for clip in j['clips']:
                        identity = (j['sha'], clip)
                        if time.time() < backoff.get(identity, 0):
                            continue
                        try:
                            prepare(j, clip)
                        except Exception as error:
                            print('Draft retry', j['version'], type(error).__name__, flush=True)
                            backoff[identity] = time.time() + 300
        except Exception as error:
            print('Review check failed', type(error).__name__, flush=True)
        time.sleep(20)


def resend_review(mid, version, title):
    """Replay only an existing review to its owner. A copy shares the original approval state."""
    prefix = 'v' + version + '｜'
    selected = {}
    job = next((j for j in jobs() if j.get('version') == version), None)
    for p in ROOT.glob('om_*.json'):
        entry = read(p)
        if (
            entry['private'] != p.stem
            or entry['status'] not in ('pending', 'sent')
            or not unchanged(job, entry)
        ):
            continue
        selected[entry['clip']] = (entry['payload'], p.stem)
    if selected:
        parts = [selected[c] for c in job['clips'] if c in selected]
    elif job and job['status'] in ('running', 'queued', 'retry', 'blocked'):
        return f'{version} 的审阅视频还没准备好，暂时没有可发的成片。'
    else:
        parts = []
    if title.startswith(prefix):
        parts = [part for part in parts if part[0]['zh_cn']['title'] == title]
    if not parts:
        return f'没有找到 {version} 可以审阅的成片。请核对版本号。'
    for payload, original in parts:
        post_data = payload['zh_cn']
        videos = [el for row in post_data['content'] for el in row if el.get('tag') == 'media']
        if not post_data['title'].startswith(prefix) or len(videos) != 1 or not videos[0].get('file_key'):
            return f'{version} 的视频附件需要检查，暂时无法完整发送。'
        token = key('private-review:' + mid + ':' + original)
        marker = ROOT / token
        copy = read(marker)
        if not copy:
            copy = post(CFG['chat'], payload, token)['message_id']
            save(marker, copy)
        save(ROOT / ('copy-' + copy), original)
        save(ROOT / ('latest-' + original), copy)


def outbox():
    while True:
        try:
            for path in sorted(ROOT.glob('review-om_*'), key=lambda p: p.stat().st_mtime_ns):
                mid = path.name.removeprefix('review-')
                if not MID.fullmatch(mid):
                    continue
                try:
                    note = resend_review(mid, **read(path))
                except Exception as error:
                    print('Private review replay failed', type(error).__name__, flush=True)
                    note = '未能确认视频是否全部送达。请检查私聊中的附件，群里没有重发。'
                if note:
                    reply(mid, note, 'private-review')
                path.unlink()
            for path in (STATE / 'ivan-answers').glob('om_*.json'):
                if MID.fullmatch(path.stem) and (ROOT / ('question-' + path.stem)).is_file():
                    reply(path.stem, read(path)['text'][:3500], 'answer')
                    path.unlink()
                    (ROOT / ('question-' + path.stem)).unlink(missing_ok=True)
            for path in sorted(ROOT.glob('om_*.json'), key=lambda p: read(p).get('approved_at', 0)):
                deliver(path)
        except Exception as error:
            print('Outbox retry', type(error).__name__, flush=True)
            time.sleep(10)
        time.sleep(2)
