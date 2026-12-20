import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import ivan_answers as qa


class TestAnswers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.src = self.state / 'ivan-questions'
        self.src.mkdir()
        self.dst = self.state / 'ivan-answers'
        self.bot = Mock()
        self.bot.run.return_value = '这版汇报还在制作中。'
        self.enterContext(patch.object(qa, 'STATE', self.state))
        self.enterContext(patch.object(qa, 'available', return_value=True))
        self.scope = 'ivan-' + 'd' * 40

    def ask(self, text, name='om_question', **context):
        path = self.src / (name + '.json')
        path.write_text(json.dumps(dict(text=text, created=1700000000000, session=self.scope, **context)))
        return self.dst / path.name

    def test_same_private_session_and_sanitized_context(self):
        (self.state / 'queue.json').write_text(
            json.dumps(
                dict(
                    jobs=[
                        dict(
                            status='running',
                            version='1.2.2',
                            reason='private',
                            revision={'feedback': 'private'},
                        ),
                        dict(status='running', version='private', titles=['private']),
                    ]
                )
            )
        )
        first = self.ask('这版进度怎么样？')
        second = self.ask('还要多久？', 'om_second', history=[['bot', '1.2.2 的视频还在制作。']])
        self.assertTrue(qa.process_one(self.bot))
        self.assertEqual(json.loads(first.read_text()), {'text': self.bot.run.return_value})
        self.assertEqual(first.stat().st_mode & 0o777, 0o600)
        self.assertFalse(second.exists())
        self.assertFalse((self.src / first.name).exists())
        folder, prompt = self.bot.run.call_args.args
        session = self.state / 'dialogs' / self.scope / 'thread-id'
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.bot.run.call_args.kwargs, {'offline': True, 'session': session})
        self.assertNotIn('private', prompt)
        self.assertNotIn('还要多久', prompt)
        self.assertIn('1.2.2', prompt)
        self.assertTrue(qa.process_one(self.bot))
        self.assertEqual(self.bot.run.call_args.kwargs['session'], session)
        self.assertIn('1.2.2 的视频还在制作', self.bot.run.call_args.args[1])
        self.assertFalse(qa.process_one(self.bot))

    def test_no_approval_or_secret_inputs(self):
        for idx, text in enumerate(
            (
                '请帮我把权限改成管理员',
                '帮我发到示例群',
                'approve',
                '运行这个脚本',
                '接口密钥 abc',
                'api_key <example>',
                '字' * 4001,
            )
        ):
            target = self.ask(text, f'om_skip_{idx}')
            self.assertTrue(qa.process_one(self.bot))
            self.assertTrue(target.is_file())
            self.assertEqual(
                'approve' in json.loads(target.read_text())['text'], text in ('帮我发到示例群', 'approve')
            )
        qa.available.return_value = False
        out = self.ask('今天有新版本吗？')
        self.assertTrue(qa.process_one(self.bot))
        self.assertIn('负载', out.read_text())
        self.bot.run.assert_not_called()

    def test_bad_response_or_failed_model_never_echoes_logs(self):
        for i, reply in enumerate(
            (
                '我已经发到群里了。',
                'https://invalid.example',
                '字' * 801,
                'approve',
                'api_key=xyz',
                RuntimeError('private'),
            )
        ):
            target = self.ask('最新版本号？', f'om_test_{i}')
            self.bot.run.side_effect = [reply]
            self.assertTrue(qa.process_one(self.bot))
            self.assertEqual(json.loads(target.read_text()), {'text': qa._failed})
        self.assertFalse(any(self.src.iterdir()))

    def test_unsafe_paths_ignored_and_completed_responses_not_regenerated(self):
        external = self.state / 'outside'
        external.write_text('private')
        (self.src / 'om_symlink.json').symlink_to(external)
        (self.src / 'om_hardlink.json').hardlink_to(external)
        (self.src / 'om_..malformed.json').write_text('private')
        self.assertFalse(qa.process_one(self.bot))
        target = self.ask('之前的问题')
        self.dst.mkdir()
        target.write_text('{"text":"已答复"}')
        self.assertTrue(qa.process_one(self.bot))
        self.assertEqual(json.loads(target.read_text()), {'text': '已答复'})
        self.assertFalse((self.src / target.name).exists())
        self.bot.run.assert_not_called()

    def test_failed_output_keeps_question_for_retry(self):
        target = self.ask('如何审稿？')
        with patch.object(qa.os, 'replace', side_effect=OSError('storage unavailable')):
            with self.assertRaises(OSError):
                qa.process_one(self.bot)
        self.assertTrue((self.src / target.name).exists())
        self.assertFalse(any(self.dst.iterdir()))
