import unittest

from ivan_selection import intent, select


class TestSelection(unittest.TestCase):
    titles = ['标题对齐', '标题颜色', '表格过滤', '导出 PDF']

    def test_explicit_scope(self):
        for command, expected in (
            ('全部approve', {0, 1, 2, 3}),
            ('全部 APPROVE！', {0, 1, 2, 3}),
            ('approve all', {0, 1, 2, 3}),
            ('全部通过，发群吧', {0, 1, 2, 3}),
            ('这四条一起发', {0, 1, 2, 3}),
            ('只发第 1、3 条', {0, 2}),
            ('把第一和第三条发到群里', {0, 2}),
            ('第1到3条都批准', {0, 1, 2}),
            ('只发前两条', {0, 1}),
            ('最后两条通过，剩下的先不发', {2, 3}),
            ('只发表格那条', {2}),
            ('只发「pdf」', {3}),
            ('除了第二条，其余都发', {0, 2, 3}),
            ('除了第 2 条其他都发', {0, 2, 3}),
            ('除了表格那条都通过', {0, 1, 3}),
            ('第二条先不发，其他都发', {0, 2, 3}),
        ):
            with self.subTest(command=command):
                self.assertTrue(intent(command))
                self.assertEqual(select(command, self.titles), expected)

    def test_ambiguous_scope_only_offers_choices(self):
        for command in (
            '批量审阅', '待审清单', '只发标题那条', '只发第二条和缺失那条', '只发2条', '发一份', '只发第 1 2 条',
            '这五条都发吧', '第3、7条发吧', '只发第3至1条', '除了第五条都发', '只发前十条', '其他都发',
        ):
            with self.subTest(command=command):
                self.assertTrue(intent(command))
                self.assertIsNone(select(command, self.titles))

    def test_non_commands_do_not_grant_approval(self):
        for command in (
            'approve', '收到', '可以', '这批不要发', '先别全部approve', '全部approve？',
            '除了第二条，其余都发吗？', '第2条改一下，其余都发', '给我发前两条', '全部私发给我',
            '全部发了吧', '第1条发了', '如果第二条通过就都发', '全部\napprove', '全部' + ' ' * 250 + '发',
            '发送失败的那条消息', '请发送失败的那条', '发送累计几条', '第二条还没发', '第3条未批准',
            '发到群里的那条呢？', '我想说的需求是全部approve', '不要全部通过', '全部发，其他先不发',
        ):
            with self.subTest(command=command):
                self.assertFalse(intent(command))
                self.assertIsNone(select(command, self.titles))

    def test_number_boundaries(self):
        titles = [str(i) for i in range(1, 25)]
        self.assertEqual(select('只发第十到第十二条和第二十四条', titles), {9, 10, 11, 23})
        for command in ('发第零条', '第0条发', '只发第 1 2 条', '只发第十一 二条', '只发第1至0条', '第1、、2条发'):
            with self.subTest(command=command):
                self.assertIsNone(select(command, titles))

    def test_title_needs_explicit_reference(self):
        self.assertEqual(select('只发「筛选」', ['点击筛选', '保存草稿']), {0})
        for term in ('链接', '视频', '文案', '预览'):
            titles = ['支持' + term + '分享', '表格操作']
            with self.subTest(term=term):
                self.assertIsNone(select('只发' + term, titles))
                self.assertEqual(select('只发' + term + '那条', titles), {0})
