import hashlib
import tempfile
import time
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import ivan as i
import ivan_delivery as delivery


class IvanCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.root = self.path / 'ivan'
        self.root.mkdir()
        self.config = dict(
            enabled=True,
            allow_publish=True,
            bot_open_id='ou_bot',
            app='cli_example',
            owner='ou_owner',
            chat='oc_private',
            group='oc_group',
            group_name='Demo',
            start=1,
            publish_since=1,
        )
        self.enterContext(patch.dict(i.CFG, self.config, clear=True))
        for module in (i, delivery):
            self.enterContext(patch.multiple(module, ROOT=self.root, PUBLIC=self.path, STATE=self.path))
        self.sha = 'a' * 40
        self.clip = 'demo'
        self.job = dict(sha=self.sha, version='1.2.3', status='ready', clips=['demo'])
        (self.path / self.sha).mkdir()
        (self.path / self.sha / 'demo.txt').write_text('v1.2.3｜Update｜测试\n\n一条。')
        (self.path / self.sha / 'demo.mp4').write_bytes(b'video')
        (self.path / self.sha / 'demo-clean.mp4').write_bytes(b'clean')
        (self.path / self.sha / 'demo.srt').write_bytes(b'subtitles')
        hashes = {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (self.path / self.sha).iterdir()
        }
        i.save(
            self.path / self.sha / 'manifest.json',
            dict(version='1.2.3', clips=dict(demo=dict(sha256=hashes, frames=[]))),
        )
        i.save(self.path / 'queue.json', {'jobs': [self.job]})
        self.msg = dict(
            message_id='om_first',
            sender_open_id=i.CFG['owner'],
            parent_id='om_review',
            text='approve',
            create_time_ms=int(time.time() * 1000) + 1000,
        )
        self.draft = self.root / 'om_review.json'
        self.bot = self.enterContext(patch.object(i, 'call', return_value={'reaction_id': 'test', 'open_id': 'ou_bot'}))
        self.history = self.enterContext(patch.object(i, 'prior_text', return_value=[]))
        self.send = self.enterContext(
            patch.object(delivery, 'post', return_value={'message_id': 'om_review'})
        )
        self.media = self.enterContext(
            patch.object(delivery, 'media', return_value={'tag': 'media', 'file_key': 'file_test'})
        )
        self.ack = self.enterContext(patch.object(i, 'reply'))
        self.notify = self.enterContext(patch.object(delivery, 'reply'))
        self.requests = self.enterContext(patch.object(i, 'replies', return_value=[self.msg]))


class TestIvan(IvanCase):
    @patch.object(i.sp, 'check_output', return_value='{"appId":"cli_example"}')
    @patch('inbox._page')
    def test_no_output_without_binding_and_valid_owner(self, page, who):
        self.addCleanup(i.CLI.__setitem__, slice(None), i.CLI.copy())
        for disabled in (None, {}, dict(self.config, enabled='false')):
            with self.assertRaises(SystemExit):
                i.configure(disabled)
        who.assert_not_called()
        page.assert_not_called()
        owner = dict(sender_type='user', id_type='open_id', id=self.config['owner'])
        message = dict(chat_id=self.config['chat'], chat_type='p2p', sender=owner)
        for bad in (
            dict(message, chat_type='group'),
            dict(message, chat_id='oc_other'),
            dict(message, sender=dict(owner, id='ou_other')),
            dict(message, sender=dict(owner, is_agent=True)),
        ):
            page.return_value = dict(items=[bad])
            with self.assertRaises(RuntimeError):
                i.configure(self.config)
        page.return_value = dict(items=[message])
        i.configure(self.config)
        self.assertEqual(i.CLI, ['lark-cli', '--profile', 'cli_example'])
        with self.assertRaises(RuntimeError):
            i.configure(dict(self.config, owner='ou_other'))
        self.send.assert_not_called()

    @patch.object(i.sp, 'check_output', return_value='{"appId":"cli_example"}')
    @patch.object(i, 'verify_dm')
    def test_bot_identity_and_batch_activation_survive_restart(self, verify, who):
        self.addCleanup(i.CLI.__setitem__, slice(None), i.CLI.copy())
        config = dict(self.config, allow_batch=True)
        with self.assertRaises(ValueError):
            i.configure(dict(config, allow_publish=False))
        self.bot.return_value = {}
        with self.assertRaises(RuntimeError):
            i.configure(config)
        self.assertFalse((self.root / 'identity.json').exists())
        self.bot.return_value = dict(open_id='ou_original', app_name='Example')
        with patch.object(i.time, 'time', return_value=2) as clock:
            i.configure(config)
            self.assertEqual(i.CFG['batch_since'], 2000)
            self.bot.return_value = dict(open_id='ou_original', app_name='Renamed')
            clock.return_value = 3
            i.configure(config)
            self.assertEqual(i.CFG['batch_since'], 2000)
            self.assertFalse(delivery.delivery_hold())
            self.bot.return_value = dict(open_id='ou_other', app_name='Example')
            i.configure(config)
            self.assertEqual(i.CFG['bot_open_id'], 'ou_original')
            self.assertTrue(delivery.delivery_hold())
            i.configure(self.config)
            self.assertIsNone(i.CFG['batch_since'])
            i.configure(config)
            self.assertEqual(i.CFG['batch_since'], 3000)
        self.send.assert_not_called()

    def test_single_approval_waits_for_correct_bot(self):
        delivery.prepare(self.job, self.clip)
        i.handle(self.msg)
        self.bot.return_value = dict(open_id='ou_different')
        delivery.deliver(self.draft)
        delivery.deliver(self.draft)
        self.assertNotIn('attempt', i.read(self.draft))
        self.notify.assert_called_once()
        self.send.assert_called_once()

    def test_private_mode_never_publishes(self):
        with patch.dict(i.CFG, allow_publish=False):
            delivery.prepare(self.job, self.clip)
            self.assertIn('未发群', i.handle(self.msg))
            self.assertEqual(i.read(self.draft)['status'], 'pending')
            delivery.deliver(self.draft)
            self.send.assert_called_once()
            with self.assertRaises(ValueError):
                i.post(i.CFG['group'], self.send.call_args.args[1], 'invalid')
            self.bot.assert_not_called()

    def test_approval_cannot_carry_over_to_a_new_recipient(self):
        delivery.prepare(self.job, self.clip)
        with patch.dict(i.CFG, publish_since=self.msg['create_time_ms'] + 1):
            self.assertIn('未发群', i.handle(self.msg))
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        self.send.assert_called_once()

    def test_changed_payload_is_blocked_before_group_send(self):
        delivery.prepare(self.job, self.clip)
        entry = i.read(self.draft)
        entry['payload']['zh_cn']['title'] = 'Changed'
        i.save(self.draft, entry)
        self.assertIn('未发群', i.handle(self.msg))
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        self.send.assert_called_once()

    def test_reject_mismatched_dry_run_before_send(self):
        nonce = 'approve:om_first'
        msg = {'zh_cn': {'content': [[{'tag': 'text', 'text': 'Test'}]]}}
        self.bot.return_value = {
            'context': {'app_id': i.CFG['app']},
            'api': [{
                'method': 'POST',
                'body': {'uuid': i.key(nonce), 'receive_id': 'oc_wrong'},
                'params': {'receive_id_type': 'chat_id'},
                'url': '/open-apis/im/v1/messages',
            }],
        }
        with self.assertRaises(ValueError):
            i.post(i.CFG['group'], msg, nonce)
        self.bot.assert_called_once()
        self.assertIn('--dry-run', self.bot.call_args.args)

    def test_disallow_group_changes_and_unknown_results(self):
        delivery.prepare(self.job, self.clip)
        i.handle(self.msg)
        with patch.object(
            delivery,
            'call',
            return_value=dict(name='Other', chat_mode='group', external=False, chat_status='normal'),
        ):
            delivery.deliver(self.draft)
        self.assertEqual(i.read(self.draft)['status'], 'blocked')
        self.send.assert_called_once()

    def test_lost_receipt_cannot_publish_twice(self):
        delivery.prepare(self.job, self.clip)
        i.handle(self.msg)
        self.send.side_effect = RuntimeError('connection closed')
        with patch.object(
            delivery,
            'call',
            return_value=dict(name='Demo', chat_mode='group', external=False, chat_status='normal'),
        ):
            with self.assertRaises(RuntimeError):
                delivery.deliver(self.draft)
            delivery.deliver(self.draft)
        self.assertEqual(i.read(self.draft)['status'], 'uncertain')
        self.assertEqual(self.send.call_count, 2)
        self.assertIn('暂停重发', self.notify.call_args.args[1])

    def test_first_private_then_approve(self):
        delivery.prepare(self.job, self.clip)
        delivery.prepare(self.job, self.clip)
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[0], i.CFG['chat'])
        payload = self.send.call_args.args[1]
        self.requests.return_value = [dict(self.msg, sender_open_id='ou_other')]
        i.process()
        self.ack.assert_not_called()
        self.requests.return_value = [self.msg, self.msg]
        i.process()
        i.process()
        self.bot.assert_called_once()
        self.ack.assert_not_called()
        self.send.return_value = {'chat_id': i.CFG['group'], 'message_id': 'om_reply'}
        with patch.object(
            delivery,
            'call',
            return_value=dict(
                name=i.CFG['group_name'], chat_mode='group', external=False, chat_status='normal'
            ),
        ):
            delivery.deliver(self.draft)
            delivery.deliver(self.draft)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args[:2], (i.CFG['group'], payload))
        self.notify.assert_called_once()
        with patch('sys.stdout', new_callable=StringIO) as log:
            i.audit('1.2.3')
            self.assertIn('群消息有回执', log.getvalue())
            self.assertIn('一致', log.getvalue())
            self.assertNotRegex(log.getvalue(), 'om_|oc_|ou_|cli_|测试|Demo|file_key|image_key')
            (self.path / self.sha / 'demo-clean.mp4').write_bytes(b'changed')
            i.audit()
            self.assertIn('文件缺失或已改动', log.getvalue())
            i.audit('1.2.4')
            self.assertIn('暂无匹配', log.getvalue())

    def test_modified_after_approval_blocks_delivery(self):
        delivery.prepare(self.job, self.clip)
        i.handle(self.msg)
        (self.path / self.sha / 'demo.srt').write_bytes(b'changed')
        with patch.object(
            delivery,
            'call',
            return_value=dict(name='Demo', chat_mode='group', external=False, chat_status='normal'),
        ):
            delivery.deliver(self.draft)
        self.assertEqual(i.read(self.draft)['status'], 'blocked')
        self.send.assert_called_once()

    def test_old_approval_change_and_stale(self):
        delivery.prepare(self.job, self.clip)
        i.handle(dict(self.msg, parent_id=''))
        i.handle(dict(self.msg, create_time_ms=1))
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        with patch.object(i, 'request_revision', return_value=True) as revision:
            i.handle(dict(self.msg, text='不要 approve，改一下'))
            revision.assert_called_once()
            i.handle(self.msg)
            self.assertEqual(i.read(self.draft)['status'], 'revising')
            delivery.deliver(self.draft)
            self.send.assert_called_once()

    def test_changed_file_invalidates_approval(self):
        delivery.prepare(self.job, self.clip)
        (self.path / self.sha / 'demo.mp4').write_bytes(b'changed')
        i.handle(self.msg)
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        self.send.assert_called_once()

    def test_ack_before_model(self):
        self.requests.return_value = [dict(self.msg, parent_id='', text='OK，哪条还没上线？', updated=True)]
        i.process()
        self.bot.assert_called_once()
        self.assertIn('OnIt', self.bot.call_args.args[-1])
        self.ack.assert_not_called()
        self.assertTrue((self.path / 'ivan-questions' / 'om_first.json').exists())
        self.send.assert_not_called()

    def test_edited_approval_neither_publishes_nor_revises(self):
        delivery.prepare(self.job, self.clip)
        self.requests.return_value = [dict(self.msg, updated=True)]
        with patch.object(i, 'request_revision') as revise:
            i.process()
            i.process()
            revise.assert_not_called()
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        self.ack.assert_called_once()
        self.assertIn('未发群', self.ack.call_args.args[1])
        self.bot.assert_not_called()
        self.send.assert_called_once()

    def test_question_carries_verified_report_without_ids(self):
        self.history.return_value = [('本人', '接口密钥 abc'), ('bot', '当前是 1.2.1。')]
        delivery.prepare(self.job, self.clip)
        self.requests.return_value = [dict(self.msg, parent_id='', text='发送失败的那条消息')]
        i.process()
        req = i.read(self.path / 'ivan-questions' / 'om_first.json')
        self.assertEqual(req['history'], [['bot', '当前是 1.2.1。']])
        (report,) = req['reports']
        self.assertIn('v1.2.3｜Update｜测试', report)
        self.assertEqual(report.count('【视频】'), 1)
        self.assertNotRegex(str(req), 'file_key|image_key|om_example|接口密钥')
        with patch.dict(i.CFG, owner='ou_different'):
            self.assertNotEqual(req['session'], i.question(self.msg)['session'])

    def test_missing_history_page_does_not_forget_an_ack(self):
        now = self.msg['create_time_ms'] // 1000
        item = dict(self.msg, parent_id='', text='ok')
        i.save(self.root / 'cursor.json', dict(since=(now - 125) * 1000, seen={}))
        self.requests.side_effect = [[item], [], [dict(item, updated=True)]]
        with patch.object(i.time, 'time', return_value=now + 2) as clock:
            i.process()
            clock.return_value += 35
            i.process()
            i.process()
        self.bot.assert_called_once()

    def test_acknowledgement_only_once_without_a_model(self):
        for idx, text in enumerate(('ok', ' 好的！', 'OK.', '收到👌', '谢谢', '👍🏻', '明白了')):
            mid = f'om_reply{idx}'
            m = dict(self.msg, parent_id='om_welcome' if idx else '', message_id=mid, text=text)
            self.requests.return_value = [m, m]
            i.process()
            i.process()
            self.assertEqual(self.bot.call_count, idx + 1)
            self.assertEqual(self.bot.call_args.args[:3], ('im', 'reactions', 'create'))
            self.assertIn(mid, self.bot.call_args.args[4])
            self.assertIn('THUMBSUP', self.bot.call_args.args[-1])
            self.assertFalse((self.root / ('question-' + mid)).exists())
        self.assertFalse((self.path / 'ivan-questions').exists())
        self.ack.assert_not_called()
        self.send.assert_not_called()

    def test_acknowledgement_does_not_modify_or_publish_draft(self):
        delivery.prepare(self.job, self.clip)
        with patch.object(i, 'request_revision') as revise:
            self.assertEqual(i.handle(dict(self.msg, text='OK！')), {'reaction': 'THUMBSUP'})
            revise.assert_not_called()
            self.assertEqual(i.read(self.draft)['status'], 'pending')
            i.handle(dict(self.msg, text='好的，第二句再短点'))
            revise.assert_called_once()
            self.assertEqual(i.read(self.draft)['status'], 'revising')

    def test_review_reply_and_question_do_not_invalidate_approval(self):
        delivery.prepare(self.job, self.clip)
        draft = i.read(self.draft)
        with patch.object(i, 'request_revision') as revise:
            self.requests.return_value = [
                dict(self.msg, message_id='om_reply', text='回复'),
                dict(self.msg, message_id='om_asked', text='是否发了？'),
            ]
            i.process()
            self.assertIn('THUMBSUP', self.bot.call_args_list[0].args[-1])
            question = i.read(self.path / 'ivan-questions' / 'om_asked.json')
            self.assertIn(draft['title'], question['reports'][0])
            self.assertIn('引用的审阅稿，待审', question['reports'][0])
            self.assertNotRegex(str(question), 'om_review|file_key|file_test')
            self.assertEqual(i.read(self.draft), draft)
            self.requests.return_value = [self.msg]
            i.process()
            revise.assert_not_called()
        self.assertEqual(i.read(self.draft)['status'], 'sending')
        self.send.assert_called_once()

    def test_only_explicit_edits_retire_a_review(self):
        delivery.prepare(self.job, self.clip)
        draft = i.read(self.draft)
        with patch.object(i, 'request_revision') as revise:
            for text in (
                '谢谢', '可以', 'approve？', '修改进度', '可以改短一点吗', '不要修改',
                '收到没', '文案改得很好', '修改记录', '状态', '是否发了',
            ):
                i.handle(dict(self.msg, text=text))
                self.assertEqual(i.read(self.draft), draft, text)
            revise.assert_not_called()
            for text in ('改短一点', '文案太啰嗦', '把第二句删掉', '不要 approve，改一下'):
                i.save(self.draft, draft)
                i.handle(dict(self.msg, text=text))
                self.assertEqual(i.read(self.draft)['status'], 'revising', text)
                self.assertEqual(revise.call_args.args[2], text)

    def test_reaction_failure_uses_one_short_receipt(self):
        self.bot.side_effect = RuntimeError
        self.requests.return_value = [dict(self.msg, parent_id='', text='ok')]
        i.process()
        i.process()
        self.ack.assert_called_once_with('om_first', '收到。', 'ack')
        self.assertFalse((self.path / 'ivan-questions').exists())

    def test_reject_two_videos_before_sending(self):
        two = {'zh_cn': {'content': [[{'tag': 'media'}], [{'tag': 'text'}], [{'tag': 'media'}]]}}
        with self.assertRaises(ValueError):
            i.post(i.CFG['group'], two, 'invalid')
        self.bot.assert_not_called()

    def test_video_review_uses_recent_dm_and_never_reopens_group_approval(self):
        delivery.prepare(self.job, self.clip)
        self.send.return_value = {'message_id': 'om_private_copy'}
        self.history.return_value = [('bot', '你说的是 1.2.3，还在审阅中。')]
        self.requests.return_value = [dict(self.msg, parent_id='', text='请把录屏发给我审阅')]
        i.process()
        ticket = i.read(self.root / 'review-om_first')
        self.assertEqual(ticket, dict(version='1.2.3', title=''))
        self.assertFalse((self.path / 'ivan-questions').exists())
        self.assertIsNone(delivery.resend_review('om_first', **ticket))
        self.assertIsNone(delivery.resend_review('om_first', **ticket))
        self.assertEqual(self.send.call_count, 2)
        self.assertTrue(all(c.args[0] == i.CFG['chat'] for c in self.send.call_args_list))
        self.assertEqual(self.send.call_args.args[1], self.send.call_args_list[0].args[1])
        self.assertIn('最近', i.handle(self.msg))
        self.assertEqual(i.read(self.draft)['status'], 'pending')
        i.handle(dict(self.msg, parent_id='om_private_copy', message_id='om_approval'))
        self.assertEqual(i.read(self.draft)['status'], 'sending')
        self.assertEqual(len(list(self.root.glob('om_*.json'))), 1)

    def test_review_copy_is_not_a_revision_or_a_second_publish(self):
        delivery.prepare(self.job, self.clip)
        i.save(self.draft, dict(i.read(self.draft), status='sent', notified=True))
        with patch.object(i, 'request_revision') as revision:
            self.requests.return_value = [dict(self.msg, text='把视频再发给我看一下')]
            i.process()
            ticket = i.read(self.root / 'review-om_first')
            self.assertEqual(ticket['title'], i.read(self.draft)['title'])
            self.send.return_value = {'message_id': 'om_copy2'}
            delivery.resend_review('om_first', **ticket)
            self.assertIn('已经发过', i.handle(dict(self.msg, parent_id='om_copy2')))
            revision.assert_not_called()
        self.assertEqual(i.read(self.draft)['status'], 'sent')
        self.assertEqual(self.send.call_args.args[0], i.CFG['chat'])

    def test_review_asks_for_version_on_ambiguity(self):
        self.history.return_value = [('bot', '1.2.3 和 1.2.4')]
        self.requests.return_value = [dict(self.msg, text='把视频发给我', parent_id='')]
        i.process()
        self.ack.assert_called_once_with('om_first', i.ASK_VERSION, 'version')
        self.assertFalse(list(self.root.glob('review-*')))
        self.history.return_value = [('bot', i.ASK_VERSION)]
        self.requests.return_value = [dict(self.msg, text='1.2.3', parent_id='', message_id='om_version')]
        i.process()
        self.assertEqual(i.read(self.root / 'review-om_version')['version'], '1.2.3')

    def test_explicit_version_wins_and_group_or_negative_text_never_replays(self):
        self.requests.return_value = [dict(self.msg, text='私发 1.1.0 的视频', parent_id='')]
        self.history.return_value = [('bot', '1.1.3')]
        i.process()
        ticket = i.read(self.root / 'review-om_first')
        self.assertEqual(ticket['version'], '1.1.0')
        self.assertIn('没有找到', delivery.resend_review('om_first', **ticket))
        self.send.assert_not_called()
        for text in (
            '不要把视频发给我',
            '把视频发到群里',
            '只要文字，不要视频',
            '重发视频给别人',
            '给我把视频再剪辑一下',
            '发送失败的那条消息',
            'approve',
        ):
            self.assertFalse(i.wants_review(text), text)
