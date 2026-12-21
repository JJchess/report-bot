"""Exercise the private inbox and durable outbox with local review archives only."""

from unittest.mock import patch

import ivan as dm
import ivan_batch as batch
import ivan_delivery as delivery
import reporter
from test_ivan import IvanCase


class BatchReview(IvanCase):
    def setUp(self):
        super().setUp()
        dm.CFG.update(allow_batch=True, batch_since=1)
        self.posts = []
        self.paths = []
        self.msg.update(text='全部 approve', parent_id='')
        self.now = self.msg['create_time_ms']
        self.queue = self.root / ('batch-' + self.msg['message_id'])
        self.job['clips'] = ['a', 'b', 'c']
        folder = self.path / self.sha
        manifest = dict(version='1.2.3', clips={})
        dm.save(self.path / 'queue.json', {'jobs': [self.job]})
        for n, (clip, title) in enumerate(zip(self.job['clips'], ['文章筛选', '文章归档', '导出记录'])):
            mid = 'om_draft' + clip
            self.paths.append(self.root / (mid + '.json'))
            self.posts.insert(0, (mid, self.now - 5000 + n * 1000))
            for file in reporter.clip_files(folder, clip):
                file.write_text(f'v1.2.3｜Update｜{title}\n\n测试文案。')
            manifest['clips'][clip] = dict(sha256=reporter.checksums(folder, clip))
            dm.save(folder / 'manifest.json', manifest)
            self.send.return_value = {'message_id': mid}
            delivery.prepare(self.job, clip)
        self.send.reset_mock()
        self.send.return_value = dict(chat_id='oc_group', message_id='om_received')
        self.ack.return_value = dict(message_id='om_choices')
        self.recent = self.enterContext(patch.object(batch, 'preceding_posts', return_value=self.posts))
        self.enterContext(patch.object(delivery, 'call', return_value=dict(
            name='Demo', external=False, chat_mode='group', chat_status='normal'
        )))
        self.enterContext(patch.object(dm, 'question', side_effect=AssertionError('unexpected model call')))

    def command(self, text, **changes):
        return dm.handle(dict(self.msg, text=text, **changes))

    def statuses(self):
        return [dm.read(p)['status'] for p in self.paths]

    def test_one_visible_review_does_not_require_a_quote(self):
        self.job['clips'] = ['c']
        dm.save(self.path / 'queue.json', {'jobs': [self.job]})
        for path in self.paths[:2]:
            dm.save(path, dict(dm.read(path), sha='c' * 40, version='1.2.2'))
        self.recent.return_value = self.posts[:1]
        for text in ('approve', '这条通过', '发吧', '可以发了', '就发这条吧'):
            with self.subTest(text=text):
                response = self.command(text, create_time_ms=self.now + 3600000)
                self.assertEqual([r['clip'] for r in response['batch']['rows']], ['c'])
        self.msg['text'] = 'approve'
        self.requests.return_value = [self.msg, self.msg]
        dm.process()
        self.send.assert_not_called()
        delivery.deliver_batch(self.queue)
        delivery.deliver_batch(self.queue)
        self.send.assert_called_once()
        self.assertEqual(self.statuses(), ['pending', 'pending', 'sent'])

    def test_standalone_approval_needs_one_clear_target_and_permission(self):
        for text in ('approve', '发吧', '这条通过'):
            self.assertEqual(len(self.command(text)['choices']['rows']), 3)
        for config in (dict(allow_publish=False), dict(allow_batch=False), dict(single_since=self.now + 1)):
            with patch.dict(dm.CFG, **config):
                self.assertIn('未发群', self.command('approve'))
        for text in ('可以', '已经发了', '发吧？', '先不要发', 'approve?', 'a p p r o v e'):
            self.assertNotIn('batch', batch.plan(dict(self.msg, text=text)) or {})
        self.recent.return_value = []
        self.msg['text'] = '只发第 2 条'
        self.requests.return_value = [self.msg]
        dm.process()
        self.assertFalse(self.queue.exists())
        self.recent.return_value = [('om_choices', self.now + 10)]
        result = self.command('发吧', create_time_ms=self.now + 50, message_id='om_confirm')
        self.assertEqual([r['clip'] for r in result['batch']['rows']], ['b'])
        self.send.assert_not_called()

    def test_scope_and_replay(self):
        self.msg['text'] = 'v1.2.3 只发第 1、3 条'
        self.requests.return_value = [self.msg, self.msg]
        dm.process()
        dm.process()
        self.ack.assert_called_once()
        self.send.assert_not_called()
        self.assertIn('发送', self.command('approve', parent_id='om_drafta'))
        self.assertNotIn('batch', self.command('全部通过'))
        delivery.deliver_batch(self.queue)
        delivery.deliver_batch(self.queue)
        for p in self.paths:
            delivery.deliver(p)
        self.assertEqual(self.statuses(), ['sent', 'pending', 'sent'])
        self.assertEqual([c.args[2] for c in self.send.call_args_list], ['approve:om_drafta', 'approve:om_draftc'])
        self.assertTrue(all(c.args[0] == 'oc_group' for c in self.send.call_args_list))
        self.notify.assert_called_once()
        self.assertTrue(dm.read(self.queue)['done'])

    def test_batch_off_and_no_old_or_edited_commands(self):
        for override in [dict(allow_batch=False), dict(allow_publish=False),
                         dict(batch_since=self.now+1), dict(publish_since=self.now+1)]:
            with patch.dict(dm.CFG, **override):
                self.assertIn('未发群', self.command('全部approve'))
        for fields in [dict(updated=True), dict(sender_open_id='ou_other'), dict(parent_id='om_other')]:
            self.assertIn('未发群', self.command('全部approve', **fields))
        self.assertEqual(self.statuses(), ['pending'] * 3)
        self.send.assert_not_called()

    def test_approve_all_never_sweeps_another_version_or_later_review(self):
        older = dict(self.job, version='1.2.2', sha='b' * 40)
        dm.save(self.path / 'queue.json', dict(jobs=[older, self.job]))
        outside = []
        for index, stamp in enumerate((self.now - 30_000, self.now + 1)):
            mid = f'om_other{index}'
            e = dict(dm.read(self.paths[0]), created=stamp, private=mid, sha=older['sha'], version=older['version'])
            outside.append(self.root / (mid + '.json'))
            dm.save(outside[-1], e)
        dm.process()
        delivery.deliver_batch(self.queue)
        self.assertEqual(self.statuses(), ['sent'] * 3)
        self.assertEqual([dm.read(p)['status'] for p in outside], ['pending', 'pending'])
        self.assertEqual(self.send.call_count, 3)

    def test_ambiguous_history_does_not_authorize(self):
        for posts in ([], self.posts[:2], self.posts[::-1], self.posts + [('om_other', self.now-6000)],
                      [(mid, ts-2_000_000) for mid, ts in self.posts],
                      [*self.posts[:2], ('om_drafta', self.now-300_000)]):
            with self.subTest(posts=posts):
                self.recent.return_value = posts
                self.assertIn('choices', self.command('全部approve'))
        self.recent.return_value = self.posts
        for text in ('只发文章那条', '这四条都发', '只发第 1、4 条', '1.2.3 待审清单'):
            self.assertIn('choices', self.command(text))
        self.assertIn('未发群', self.command('1.2.4 全部approve', parent_id='om_drafta'))
        self.paths[-1].unlink()
        self.assertIn('未发群', self.command('全部approve'))

    def test_checklist_only_approves_the_shown_subset(self):
        self.recent.return_value = []
        self.msg['text'] = '除第二条外其余都发'
        dm.process()
        self.assertFalse(self.queue.exists())
        note = self.ack.call_args.args[1]
        self.assertIn('文章筛选', note)
        self.assertNotIn('文章归档', note)
        msg = dict(self.msg, parent_id='om_choices', text='approve', message_id='om_confirm',
                   create_time_ms=self.now + 100)
        self.requests.return_value = [msg]
        dm.process()
        delivery.deliver_batch(self.root / 'batch-om_confirm')
        self.assertEqual(self.statuses(), ['sent', 'pending', 'sent'])

    def test_only_latest_checklist_in_bound_chat(self):
        self.msg['text'] = '批量审阅'
        dm.process()
        self.recent.return_value = [('om_choices', self.now + 1)]
        followup = dict(create_time_ms=self.now + 2, message_id='om_second')
        selected = self.command('只发「归档」', **followup)
        self.assertEqual([r['clip'] for r in selected['batch']['rows']], ['b'])
        self.assertNotIn('batch', self.command('approve', **followup))
        followup.update(parent_id='om_choices')
        with patch.dict(dm.CFG, group='oc_new'):
            self.assertIn('失效', self.command('approve', **followup))
        dm.save(self.root / 'latest-choices', 'om_other')
        self.assertIn('失效', self.command('approve', **followup))

    def test_edit_before_ack_retry_is_not_an_approval(self):
        self.ack.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            dm.process()
        self.assertFalse(self.queue.exists())
        self.ack.side_effect = None
        self.requests.return_value = [dict(self.msg, text='取消', updated=True)]
        dm.process()
        self.assertFalse(self.queue.exists())
        self.send.assert_not_called()

    def test_validate_whole_batch_before_first_send(self):
        dm.process()
        dm.save(self.root / 'latest-om_draftc', 'om_newcopy')
        delivery.deliver_batch(self.queue)
        self.assertEqual(self.statuses(), ['pending'] * 3)
        self.send.assert_not_called()

    def test_modified_media_in_last_draft_stops_every_send(self):
        dm.process()
        (self.path / self.sha / 'c-clean.mp4').write_bytes(b'changed')
        delivery.deliver_batch(self.queue)
        self.send.assert_not_called()

    def test_changed_target_invalidates_authorization(self):
        dm.process()
        with patch.dict(dm.CFG, group='oc_other'):
            delivery.deliver_batch(self.queue)
        self.assertTrue(dm.read(self.queue)['done'])
        self.send.assert_not_called()

    def test_target_change_during_hold_releases_unattempted_drafts(self):
        dm.process()
        hold = self.root / 'hold'
        hold.touch()
        delivery.deliver_batch(self.queue)
        self.assertTrue(dm.read(self.queue)['waiting'])
        hold.unlink()
        with patch.dict(dm.CFG, group='oc_changed'):
            delivery.deliver_batch(self.queue)
        self.assertEqual(self.statuses(), ['pending'] * 3)
        self.assertNotIn('approval', dm.read(self.paths[0]))
        delivery.deliver_batch(self.queue)
        self.send.assert_not_called()
        self.assertIn('batch', self.command('全部通过', message_id='om_next1'))

    def test_identity_hold_and_uncertain_result_stop_in_order(self):
        dm.process()
        self.bot.return_value = dict(open_id='ou_wrong')
        delivery.deliver_batch(self.queue)
        delivery.deliver_batch(self.queue)
        self.notify.assert_called_once()
        self.send.assert_not_called()
        self.bot.return_value = dict(open_id='ou_bot', app_name='New display name')
        self.send.side_effect = [dict(message_id='om_receipt', chat_id='oc_group'), TimeoutError]
        with self.assertRaises(TimeoutError):
            delivery.deliver_batch(self.queue)
        delivery.deliver_batch(self.queue)
        for p in self.paths:
            delivery.deliver(p)
        delivery.deliver_batch(self.queue)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.statuses(), ['sent', 'uncertain', 'pending'])
        self.assertIn('1/3', self.notify.call_args.args[1])

    def test_unreachable_batch_receipt_does_not_stall_next_approval(self):
        self.msg['text'] = '只发第一条'
        dm.process()
        self.requests.return_value = [dict(self.msg, message_id='om_second', text='只发第二条')]
        dm.process()
        self.notify.side_effect = [RuntimeError('reply unavailable'), {}, {}]
        with patch.object(delivery.time, 'sleep', side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                delivery.outbox()
        self.assertEqual(self.statuses(), ['sent', 'sent', 'pending'])
        delivery.deliver_batch(self.queue)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.notify.call_count, 3)
