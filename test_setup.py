import base64
import contextlib
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import setup_feishu as fs
import setup_report as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def test_minimal_tenant_grants(self):
        app = dict(scopes=[dict(scope=s) for s in fs.SCOPES], event_infos=[dict(event_type=fs.EVENT)])
        self.assertEqual(fs.missing(app, False), ([], []))
        app['scopes'][0]['token_types'] = ['user']
        scopes, events = fs.missing(app, True)
        self.assertEqual(scopes, [fs.SCOPES[0], 'im:chat:read'])
        url = urlparse(fs.grant_link('cli_test', scopes, events))
        self.assertEqual(url.netloc, 'open.feishu.cn')
        query = parse_qs(url.query)
        self.assertEqual(query['clientID'], ['cli_test'])
        body = json.loads(gzip.decompress(base64.urlsafe_b64decode(query['addons'][0] + '===')))
        self.assertEqual(body, dict(scopes=dict(tenant=scopes, user=[])))

    def test_waits_for_published_changes_and_skips_on_restart(self):
        live = dict(scopes=[dict(scope=s) for s in fs.SCOPES], event_infos=[dict(event_type=fs.EVENT)],
                    status=1, publish_time='1')
        with patch.object(fs, 'bot', side_effect=[dict(items=[dict(live, status=0)]), dict(items=[live]),
                                                  dict(items=[live])]), patch.object(fs.time, 'sleep') as pause:
            fs.authorize('cli_demo', False)
            fs.authorize('cli_demo', False)
            pause.assert_called_once()

    def test_requires_matching_original_dm(self):
        event = dict(chat_type='p2p', sender_type='user', message_type='text', content='code',
                     sender_id='ou_user', chat_id='oc_dm', message_id='om_demo')
        message = dict(message_id='om_demo', text='code', parent_id='', updated=False)
        with patch.object(fs.inbox, 'replies', return_value=[message]) as history, patch.object(fs.time, 'sleep'):
            for changed in [dict(content='other'), dict(chat_type='group'), dict(sender_type='bot'),
                            dict(reply_to='om_parent'), dict(update_time='42')]:
                self.assertFalse(fs.verified(dict(event, **changed), 'code', 1))
            history.assert_not_called()
            self.assertTrue(fs.verified(event, 'code', 1))
            history.assert_called_once_with('oc_dm', 'ou_user', 1)
            for changed in [dict(text='other'), dict(updated=True), dict(parent_id='om_old'),
                            dict(message_id='om_other')]:
                history.return_value = [dict(message, **changed)]
                self.assertFalse(fs.verified(event, 'code', 1))

    def test_skips_external_and_rechecks_selection(self):
        group = dict(chat_id='oc_one', chat_mode='group', name='研发', external=False, chat_status='normal')
        listing = dict(chats=[dict(group, external=True, chat_id='oc_bad'), group])
        with patch.object(fs, 'bot', side_effect=[listing, dict(group, name='改名'), listing, group]), \
                patch('builtins.input', side_effect=['1', '1']):
            self.assertEqual(fs.select_group('cli_demo'),
                             dict(group='oc_one', group_name='研发', allow_publish=True))

    def test_decline_does_not_save_binding(self):
        path = self.root / 'binding.json'
        with patch.object(setup, 'BINDING', path), patch.object(fs, 'connect', return_value='cli_demo'), \
                patch.object(fs, 'authorize'), patch.object(fs, 'pair', return_value=dict(owner='ou_user')), \
                patch('builtins.input', return_value=''):
            self.assertFalse(setup.setup_bot(False, None))
            self.assertFalse(path.exists())

    def test_demo_renders_downloadable_review_without_setup(self):
        def check(directory, port):
            page = (directory / 'index.html').read_text()
            self.assertIn('sample.mp4', page)
            self.assertEqual(len(list(directory.glob('*/report.zip'))), 1)
            self.assertIn('内置示例', page)
        with patch.object(setup, 'serve', side_effect=check):
            setup.demo(4177)

    def test_stable_install_and_no_overwrite(self):
        with patch.object(setup, 'DEST', self.root):
            setup.runtime()
            setup.runtime()
            self.assertTrue((self.root / 'reporter.py').exists())
            self.assertTrue((self.root / 'skills/record-update/package-lock.json').exists())
            target = self.root / 'worker.md'
            target.write_text('custom')
            with self.assertRaises(ValueError):
                setup.runtime()
            self.assertEqual(target.read_text(), 'custom')
            with self.assertRaises(ValueError):
                setup.env_line('REPORT_REPO', 'x\nREPORT_STATE=/tmp')


if __name__ == '__main__':
    unittest.main()
