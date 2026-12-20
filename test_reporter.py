import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import reporter as bot
import resident


class Releases(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1'))
        self.enterContext(
            patch.multiple(bot, STATE=root / 'state', PUBLIC=root / 'site', REPO=root / 'repo', REF='HEAD')
        )
        self.enterContext(patch.object(bot, 'available', return_value=True))
        bot.REPO.mkdir()
        bot.git('init', '-q', '-b', 'main')
        bot.git('config', 'user.name', 'Tester')
        bot.git('config', 'user.email', 'test@example.invalid')
        self.start = self.commit('start')

    def commit(self, name):
        (bot.REPO / 'page.txt').write_text(name)
        bot.git('add', 'page.txt')
        bot.git('commit', '-qm', name)
        return bot.commit('HEAD')

    def queue(self):
        return json.loads((bot.STATE / 'queue.json').read_text())

    def release(self):
        sha = self.commit('test change')
        bot.git('tag', 'v1.2.3')
        bot.scan(self.start)
        return sha

    def test_split_tags_and_merge_tail(self):
        bot.scan()
        self.assertFalse(self.queue()['jobs'])
        first = self.commit('private title')
        bot.git('tag', '1.2.9')
        self.commit('more')
        second = self.commit('another')
        bot.git('tag', '-a', 'v1.2.10', '-m', 'release')
        self.commit('tail')
        bot.git('tag', 'v1.2.11-beta')
        bot.scan()
        tail = self.commit('rest')
        bot.scan()
        bot.scan()
        jobs = self.queue()['jobs']
        self.assertEqual(
            [(j['sha'], j['version'], j['count']) for j in jobs],
            [(first, '1.2.9', 1), (second, '1.2.10', 2), (tail, None, 2)],
        )
        bot.git('tag', 'v1.2.11')
        bot.scan()
        self.assertEqual(self.queue()['jobs'][-1]['version'], '1.2.11')
        self.assertNotIn('private title', (bot.PUBLIC / 'index.html').read_text())

    def test_ignore_hook_repository(self):
        with patch.dict(os.environ, GIT_DIR=str(bot.REPO / 'unrelated')):
            self.assertEqual(bot.commit('HEAD'), self.start)

    def test_scan_rollback(self):
        head = self.release()
        self.commit('another')
        bot.git('tag', 'v1.0.0')
        with self.assertRaises(ValueError):
            bot.scan()
        self.assertEqual(self.queue()['cursor'], head)
        with patch.object(bot, 'REF', 'main'), self.assertRaises(ValueError):
            bot.scan()
        with patch.object(bot, 'PUBLIC', bot.STATE.parent), self.assertRaises(ValueError):
            bot.scan()
        self.assertEqual(self.queue()['cursor'], head)

    def test_worker_gets_archive_and_private_evidence(self):
        sha = self.release()
        (bot.REPO / 'local').write_text('not tracked')

        def run(folder, prompt):
            self.assertEqual((folder / 'src/page.txt').read_text(), 'test change')
            self.assertFalse((folder / 'src/.git').exists())
            self.assertFalse((folder / 'src/local').exists())
            self.assertIn('test change', (folder / 'changes.patch').read_text())
            self.assertEqual(json.loads(prompt.splitlines()[-1])['version'], '1.2.3')
            (folder / 'result.json').write_text(json.dumps(dict(status='blocked', evidence='private reason')))

        bot.work(Mock(run=run))
        self.assertEqual(self.queue()['jobs'][0]['status'], 'blocked')
        self.assertNotIn('private reason', (bot.PUBLIC / 'index.html').read_text())
        self.assertIn('private reason', (bot.STATE / (sha + '.json')).read_text())
        with patch('sys.argv', ['reporter.py', 'retry', sha[:9]]):
            bot.main()
        self.assertEqual(self.queue()['jobs'][0]['status'], 'queued')

    def test_unsafe_archive(self):
        (bot.REPO / 'outside').symlink_to('/etc')
        bot.git('add', 'outside')
        self.release()
        worker = Mock()
        with self.assertRaises(bot.tarfile.FilterError):
            bot.work(worker)
        worker.run.assert_not_called()

    def test_crash_recovery_and_deferral(self):
        self.release()
        with bot.transaction() as state:
            state['jobs'][0].update(status='running', attempts=1)
        with patch.object(bot, 'process') as process:
            bot.work(Mock())
            process.assert_not_called()
            with bot.transaction() as state:
                item = state['jobs'][0]
                self.assertEqual(item['status'], 'retry')
                item['after'] = 0
            process.return_value = 'deferred', [], 'low memory'
            bot.work(Mock())
            bot.work(Mock())
            process.assert_called_once()
            with bot.transaction() as state:
                item = state['jobs'][0]
                self.assertEqual((item['status'], item['attempts']), ('queued', 1))
                item['after'] = 0
            process.side_effect = RuntimeError
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    bot.work(Mock())
                with bot.transaction() as state:
                    state['jobs'][0]['after'] = 0
            self.assertEqual(self.queue()['jobs'][0]['status'], 'blocked')

    def test_revision_rejects_sibling_writes_and_symlinks(self):
        folder = bot.REPO
        (folder / 'demo.txt').touch()
        (folder / 'other.txt').touch()
        link = folder.parent / 'link'
        link.symlink_to(folder)
        for target in (folder, link):
            with self.assertRaises(ValueError):
                bot.complete_revision(target, folder, 'demo', ['demo', 'other'])
        (folder / 'demo.mp4').symlink_to('/dev/null')
        bot.PUBLIC.mkdir()
        with self.assertRaises(ValueError):
            bot.publish(folder, self.start, '1.2.3')
        self.assertFalse((bot.PUBLIC / self.start).exists())

    def test_captions_and_copy(self):
        self.assertTrue(bot.valid_copy('Debug｜表格工具栏\n\n复制按钮显示了正确的提示。'))
        self.assertTrue(bot.valid_copy('Update｜文件名\n\n1. 悬停时显示文件全名。'))
        self.assertTrue(bot.valid_copy('BigBang｜新版首页\n\n翻开书页。\n\n和作者一起阅读。'))
        for copy in (
            '',
            '标题\n\n1. 未分类',
            'Bug｜标题\n\n1. 分类不符',
            'Update｜\n\n无标题',
            'Update｜Debug｜标题\n\n1. 重复分类',
            'BigBang｜新版首页\n\n只有一段。',
        ):
            self.assertFalse(bot.valid_copy(copy))
        sub = bot.REPO / 'test.srt'
        sub.write_text('1\n00:00:00,000 --> 00:00:02,000\nHello\n\n2\n00:00:01,000 --> 00:00:03,000\nWorld')
        with self.assertRaises(ValueError):
            bot.captions(sub)

    @unittest.skipUnless(
        shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required for integration'
    )
    def test_manual_archive_revision_and_integrity(self):
        sha = self.release()
        out = bot.REPO.parent / 'draft'
        out.mkdir()
        video, clean, sub, copy = bot.clip_files(out, 'sample')
        subprocess.run(
            [
                'ffmpeg',
                '-nostdin',
                '-loglevel',
                'error',
                '-f',
                'lavfi',
                '-i',
                'color=s=128x72:d=3',
                '-threads',
                '1',
                '-c:v',
                'mpeg4',
                video,
            ],
            check=True,
        )
        shutil.copyfile(video, clean)
        sub.write_text('\ufeff1\n00:00:00,000 --> 00:00:03,000\nSample\n')
        copy.write_text('Update｜测试\n\n原稿。')
        with patch('sys.argv', ['reporter.py', 'import', sha[:9], str(out)]):
            bot.main()
        self.assertEqual(self.queue()['jobs'][0]['status'], 'ready')
        self.assertTrue(copy.read_text().startswith('Update｜'))
        folder = bot.PUBLIC / sha
        with zipfile.ZipFile(folder / 'report.zip') as z:
            self.assertIsNone(z.testzip())
            clip = json.loads(z.read('manifest.json'))['clips']['sample']
            self.assertEqual(clip['frames'][0]['at'], 2.1)
            self.assertTrue(z.read(clip['frames'][0]['file']).startswith(b'\xff\xd8'))
            self.assertTrue(z.read(copy.name).startswith(b'v1.2.3'))
        digest = bot.verified_digest(folder, 'sample', '1.2.3')
        worker = Mock()

        def request(text='只改第一句。', mid='om_1'):
            return bot.request_revision(sha, 'sample', text, mid, expected_folder=sha)

        with self.assertRaises(ValueError):
            request('see https://example.invalid')
        self.assertTrue(request())
        self.assertFalse(request())
        worker.run.return_value = json.dumps(
            dict(status='ready', verified=True, evidence='edited', copy='Update｜测试\n\n修改稿。')
        )
        bot.work(worker)
        self.assertTrue(worker.run.call_args.kwargs['offline'])
        self.assertFalse(request())
        with self.assertRaises(ValueError):
            request(mid='om_2')
        revised = bot.PUBLIC / (sha + '-r1')
        self.assertNotEqual(bot.verified_digest(revised, 'sample', '1.2.3'), digest)
        self.assertEqual(bot.verified_digest(folder, 'sample', '1.2.3'), digest)
        self.assertEqual(self.queue()['jobs'][0]['revisions'][0]['source'], sha)
        self.assertNotIn('只改第一句', (bot.PUBLIC / 'index.html').read_text())
        with patch('builtins.print') as messages:
            bot.audit()
            self.assertEqual(messages.call_count, 2)
            with self.assertRaises(SystemExit):
                bot.audit('1.0.0')
            frame = revised / 'frames' / 'sample' / '1.jpg'
            image = frame.read_bytes()
            frame.write_bytes(b'tampered')
            with self.assertRaises(SystemExit):
                bot.audit('1.2.3')
            frame.write_bytes(image)
            bot.audit('1.2.3')
        (revised / sub.name).write_text('tampered')
        with self.assertRaises(ValueError):
            bot.verified_digest(revised, 'sample', '1.2.3')
        (folder / 'alias').hardlink_to(folder / video.name)
        with self.assertRaises(ValueError):
            bot.verified_digest(folder, 'sample', '1.2.3')


class Sessions(unittest.TestCase):
    def test_reporter_credentials_do_not_enter_model_process(self):
        with (
            patch.dict(os.environ, LARK_TEST='x', FEISHU_TEST='x', REPORT_TEST='x'),
            patch.object(resident.shutil, 'which', return_value='codex'),
            patch.object(resident.subprocess, 'Popen') as popen,
            patch.object(resident.Codex, 'call'),
            patch.object(resident.Codex, 'send'),
            patch.object(resident.signal, 'alarm'),
            resident.Codex(),
        ):
            env = popen.call_args.kwargs['env']
            self.assertFalse({'LARK_TEST', 'FEISHU_TEST', 'REPORT_TEST'}.intersection(env))

    def test_offline_answer(self):
        client = object.__new__(resident.Codex)
        client.proc = Mock()
        client.call = Mock(
            side_effect=[
                dict(
                    thread=dict(id='t'),
                    model=resident.MODEL,
                    reasoningEffort=resident.EFFORT,
                    sandbox=dict(type='readOnly', networkAccess=False),
                ),
                dict(turn=dict(id='q')),
                {},
            ]
        )

        def answer(text, turn='q', phase='final_answer'):
            return dict(
                method='item/completed',
                params=dict(
                    threadId='t', turnId=turn, item=dict(type='agentMessage', phase=phase, text=text)
                ),
            )

        client.receive = Mock(
            side_effect=[
                answer('final'),
                answer('draft', phase='commentary'),
                answer('wrong', 'other'),
                dict(
                    method='turn/completed', params=dict(threadId='t', turn=dict(status='completed', id='q'))
                ),
            ]
        )
        with patch.object(resident.signal, 'alarm'), patch('builtins.print'):
            self.assertEqual(client.run(Path('/tmp'), 'prompt', offline=True), 'final')
        params = client.call.call_args_list[0].args[1]
        self.assertEqual(params['sandbox'], 'read-only')
        self.assertEqual(params['config']['web_search'], 'disabled')
        self.assertFalse(params['config']['features']['shell_tool'])

    def test_dialog_survives_restart_but_jobs_are_ephemeral(self):
        def client():
            c = object.__new__(resident.Codex)
            c.proc = Mock()
            c.call = Mock(
                return_value=dict(
                    thread=dict(id='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
                    model=resident.MODEL,
                    reasoningEffort=resident.EFFORT,
                    sandbox=dict(type='readOnly', networkAccess=False),
                )
            )
            return c

        with tempfile.TemporaryDirectory() as d, patch('builtins.print'):
            folder = Path(d)
            sid = folder / 'thread-id'
            first = client()
            thread = first._thread(folder, True, sid)
            self.assertFalse(first.call.call_args.args[1]['ephemeral'])
            self.assertEqual(first._thread(folder, True, sid), thread)
            first.call.assert_called_once()
            first._thread(folder, True, None)
            self.assertTrue(first.call.call_args.args[1]['ephemeral'])
            with self.assertRaises(ValueError):
                first._thread(folder, False, sid)
            restarted = client()
            self.assertEqual(restarted._thread(folder, True, sid), thread)
            method, options = restarted.call.call_args.args
            self.assertEqual(
                (method, options['threadId'], options['sandbox']), ('thread/resume', thread, 'read-only')
            )
            self.assertNotIn('ephemeral', options)
            invalid = client()
            invalid.call.return_value['thread'] = {'id': 'different'}
            with self.assertRaises(RuntimeError):
                invalid._thread(folder, True, sid)
            self.assertEqual(sid.read_text(), thread)

    def test_private_questions_first(self):
        worker = Mock()
        worker.proc.poll.side_effect = [None, None, None, 1]
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(bot, 'STATE', Path(d)),
            patch('ivan_answers.process_one', side_effect=[True, False, False]) as read,
            patch.object(resident.time, 'sleep') as wait,
            patch.object(Path, 'read_text', return_value='{"jobs":[]}') as scan,
        ):
            (Path(d) / 'queue.json').touch()
            with self.assertRaisesRegex(RuntimeError, 'exited'):
                resident.serve(worker)
            self.assertEqual(read.call_count, 3)
            scan.assert_called_once()
            wait.assert_called_with(2)
