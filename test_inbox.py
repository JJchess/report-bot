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


@patch('inbox.subprocess.run')
class TestInbox(unittest.TestCase):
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
