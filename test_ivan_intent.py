import unittest

from ivan_answers import _action, _claim


class TestIntent(unittest.TestCase):
    def test_references_and_status_questions_are_not_commands(self):
        for text in (
            '那条消息本来该是什么样的？',
            '发送失败的那条消息',
            '发送成功了吗？',
            '发送回执在哪里？',
            '发布过的内容是什么？',
            '发到群里的那条呢？',
        ):
            self.assertNotRegex(text, _action)

    def test_action_requests_stay_blocked(self):
        for text in (
            '发送这条消息',
            '请发送失败的那条消息',
            '帮我发到示例群',
            '重发上一条',
            '发送失败了，帮我重发',
            '直接批准',
            'approve',
            '运行这个脚本',
            '提升权限',
        ):
            self.assertRegex(text, _action)

    def test_receipts_are_not_claims_of_execution(self):
        self.assertNotRegex('1.2.1 有发送回执。', _claim)
        self.assertNotRegex('上次已有发送回执。', _claim)
        for text in ('我已经发到群里了。', '我会重发这条消息。', '发送成功。', '发布完成。'):
            self.assertRegex(text, _claim)
