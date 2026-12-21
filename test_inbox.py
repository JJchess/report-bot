import json
import subprocess
import unittest
from unittest.mock import patch

import inbox


def response(*items, token=''):
    data = dict(items=items, page_token=token, has_more=bool(token))
    return subprocess.CompletedProcess([], 0, json.dumps(dict(ok=True, identity='bot', data=data)).encode())


owner = dict(id_type='open_id', sender_type='user', id='ou_owner')
msg = dict(
    message_id='om_ok',
    chat_id='oc_dm',
    chat_type='p2p',
    sender=owner,
    msg_type='text',
    parent_id='om_review',
    create_time='12345',
    deleted=False,
    updated=False,
    body=dict(content=json.dumps(dict(text='approve'))),
)
post = dict(
    msg, message_id='om_draft', create_time='12344', parent_id='', msg_type='post',
    sender=dict(id='cli_example', sender_type='app'),
)


@patch('inbox.subprocess.run')
class TestInbox(unittest.TestCase):
    def preceding(self):
        return inbox.preceding_posts('oc_dm', 'cli_example', 'om_ok', 12345, owner='ou_owner')

    def test_immediately_preceding_reviews_stop_at_discussion(self, run):
        first = dict(post, message_id='om_first', create_time='12343')
        discussion = dict(msg, message_id='om_question', create_time='12342')
        run.return_value = response(
            dict(msg, message_id='om_later', create_time='12346'), msg, post, first,
            discussion, dict(post, message_id='om_old', create_time='12341'), token='more',
        )
        self.assertEqual(self.preceding(), [('om_draft', 12344), ('om_first', 12343)])
        params = json.loads(run.call_args.args[0][-1])
        self.assertEqual(params['sort_type'], 'ByCreateTimeDesc')
        self.assertEqual(params['end_time'], '13')
        self.assertEqual(params['container_id'], 'oc_dm')
        run.return_value = response(msg, dict(post, msg_type='text'), first)
        self.assertEqual(self.preceding(), [('om_draft', 12344)])

    def test_ambiguous_or_incomplete_history_does_not_authorize(self, run):
        earlier = dict(post, message_id='om_first', create_time='12343')
        for result in [
            response(post),
            response(msg, post, token='more'),
            response(msg, post, dict(earlier, create_time='12344')),
            response(msg, dict(post, msg_type='text'), dict(earlier, create_time='12344')),
            response(msg, post, dict(earlier, create_time='12345')),
            response(msg, post, dict(earlier, message_id='om_draft')),
            response(msg, post, dict(earlier, chat_id='oc_other')),
            response(msg, post, dict(earlier, sender=dict(owner, id='ou_other'))),
            response(dict(msg, create_time='12346'), post),
            response(dict(msg, sender=dict(owner, id='ou_other')), post),
            response(dict(msg, updated=True), post),
            response(msg, dict(post, deleted=True), earlier),
            response(msg, dict(post, upper_message_id='om_forward'), earlier),
            response(msg, dict(post, sender=dict(id='cli_other', sender_type='app')), earlier),
            response(msg, dict(post, msg_type='image'), earlier),
            response(msg, dict(post, chat_type='group')),
            response(msg, dict(post, create_time='invalid')),
            subprocess.TimeoutExpired([], 25),
        ]:
            with self.subTest(result=result):
                run.side_effect = [result]
                self.assertEqual(self.preceding(), [])

    def test_empty_then_direct_reply(self, run):
        run.side_effect = [
            response(),
            response(dict(msg, parent_id=None, body={'content': json.dumps({'text': '请缩短第一句。'})})),
        ]
        self.assertEqual(inbox.replies('oc_dm', 'ou_owner', 12345), [])
        (reply,) = inbox.replies('oc_dm', 'ou_owner', 12345)
        self.assertEqual((reply['parent_id'], reply['text']), ('', '请缩短第一句。'))

    def test_paginate_and_filter(self, run):
        rejected = dict(msg, message_id='om_rejected')
        run.side_effect = [
            response(
                dict(rejected, sender=dict(owner, id='ou_other')),
                dict(rejected, sender=dict(owner, sender_type='app')),
                dict(rejected, sender=dict(owner, is_agent=True)),
                dict(rejected, chat_type='group'),
                dict(rejected, chat_id='oc_group'),
                dict(rejected, deleted=True),
                dict(rejected, upper_message_id='om_forward'),
                dict(rejected, create_time='12344'),
                token='next',
            ),
            response(
                msg,
                msg,
                dict(
                    msg,
                    message_id='om_file',
                    msg_type='file',
                    parent_id='',
                    root_id='om_review',
                    create_time='12346',
                ),
            ),
        ]
        self.assertEqual(
            inbox.replies('oc_dm', 'ou_owner', 12345),
            [
                dict(
                    message_id='om_ok',
                    parent_id='om_review',
                    sender_open_id='ou_owner',
                    create_time_ms=12345,
                    text='approve',
                    updated=False,
                ),
                dict(
                    message_id='om_file',
                    parent_id='',
                    sender_open_id='ou_owner',
                    create_time_ms=12346,
                    text='',
                    updated=False,
                ),
            ],
        )
        for call, cursor in zip(run.call_args_list, ['', 'next'], strict=True):
            args = call.args[0]
            self.assertEqual(args[:6], ['lark-cli', 'api', 'GET', '/open-apis/im/v1/messages', '--as', 'bot'])
            params = json.loads(args[-1])
            self.assertEqual(params['container_id'], 'oc_dm')
            self.assertEqual(params['start_time'], '12')
            self.assertEqual(params.get('page_token', ''), cursor)

    def test_updated_private_text_is_delivered_with_approval_guard(self, run):
        text = '请再私发一次录屏。'
        actual = dict(
            msg, parent_id='', updated=True, update_time='12459', body={'content': json.dumps({'text': text})}
        )
        run.return_value = response(
            actual, actual, dict(actual, message_id='om_earlier', create_time='12344')
        )
        (item,) = inbox.replies('oc_dm', 'ou_owner', 12345)
        self.assertEqual((item['text'], item['updated'], item['create_time_ms']), (text, True, 12345))

    def test_untrusted_or_missing_response_never_yields_partial_approval(self, run):
        for failure in [
            response(token='next'),
            subprocess.TimeoutExpired([], 25),
            subprocess.CompletedProcess([], 1, b'', b'private'),
            subprocess.CompletedProcess([], 0, b'{"ok":true,"identity":"user"}'),
            response(dict(msg, body=dict(content='private'))),
        ]:
            run.side_effect = [response(msg, token='next'), failure]
            with self.assertRaises(RuntimeError) as e:
                inbox.replies('oc_dm', 'ou_owner', 12345)
            self.assertNotIn('private', str(e.exception))

    def test_bad_parameters_no_request(self, run):
        for args in [('oc_dm', 'ou_owner', 0), ('oc_dm', '', 12345), ('--as user', 'ou_owner', 12345)]:
            with self.assertRaises(ValueError):
                inbox.replies(*args)
        run.assert_not_called()

    def test_context_is_only_prior_owner_and_bot_text(self, run):
        bot = dict(
            msg,
            sender={'id': 'cli_example', 'sender_type': 'app'},
            body=dict(content=json.dumps({'text': '1.2.1'})),
        )
        run.return_value = response(
            dict(msg, create_time='12346'),
            dict(bot, deleted=True),
            dict(msg, sender=dict(owner, id='ou_others')),
            dict(bot, chat_id='oc_group'),
            dict(bot, sender={'id': 'cli_other', 'sender_type': 'app'}),
            bot,
            dict(msg, create_time='12344'),
        )
        self.assertEqual(
            inbox.prior_text('oc_dm', 'ou_owner', 'cli_example', 10000, 12346),
            [('本人', 'approve'), ('bot', '1.2.1')],
        )

    def test_context_uses_review_titles_without_attachment_keys(self, run):
        post = {'title': 'v1.2.1', 'content': [[{'tag': 'media', 'file_key': 'private'}]]}
        app = dict(
            msg,
            msg_type='post',
            sender={'id': 'cli_example', 'sender_type': 'app'},
            body={'content': json.dumps(post)},
        )
        run.return_value = response(app, dict(app, sender=owner))
        self.assertEqual(
            inbox.prior_text('oc_dm', 'ou_owner', 'cli_example', 10000, 12346),
            [('bot', 'v1.2.1（含 1 段视频）')],
        )
