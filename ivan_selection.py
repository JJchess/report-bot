"""Parse explicit choices within a single, caller-supplied review list."""

import re

_DIGITS = '零一二三四五六七八九'
_NUM = r'(?:[1-9][0-9]?|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九两])'
_UNIT = r'[条份个]'
_ALL = r'(?:全部|全都|全|都|所有|这一批|这批|这些|这几条|all)'
_ACTION = r'(?:approve|通过|批准|同意|发到群里|发到群|发群里|发群|发出|发送|发)'
_OTHERS = r'(?:其他|其它|其余|剩下的)'
_REF = re.compile(
    rf'(?P<edge>前|最后|后)(?P<count>{_NUM}){_UNIT}?|'
    rf'第?(?P<start>{_NUM}){_UNIT}?(?:[-到至~～]第?(?P<end>{_NUM}){_UNIT}?)?|'
    r'「(?P<quoted>[^「」]+)」|“(?P<curly>[^“”]+)”|(?P<key>[^「」“”]+?)(?:这|那)(?:一条|条|份|个)'
)
_NOT_COMMAND = re.compile(
    r'[?？\r\n]|吗|呢|么|是否|如何|能否|能不能|不要|先别|暂不|取消|撤回|给我|发我|私发|私聊|发了|发过|'
    r'如果|改一下|改成|重录|重剪|^(?:发送|发布|审批|发群)(?:失败|成功|回执|状态|记录|结果|进度)'
)


def _number(word):
    word = word.replace('两', '二')
    if word.isascii():
        return int(word)
    if '十' in word:
        tens, units = word.split('十')
        return _DIGITS.index(tens or '一') * 10 + _DIGITS.index(units or '零')
    return _DIGITS.index(word)


def _parse(text):
    if len(text) > 250:
        return None
    cmd = re.sub(r'[ \t\u3000]+', '', text.casefold()).rstrip('。.!！').removesuffix('吧')
    cmd = re.sub(r'^(?:麻烦|请)?(?:帮我)?把?', '', cmd)
    if _NOT_COMMAND.search(cmd):
        return None
    if cmd in ('批量', '批量审阅', '批量审批', '待审清单', '这批待审', '全部待审', '这批'):
        return 'list', ''
    cmd = re.sub(r'(?:approve|批准|通过)[,，]?(?:并|直接)?发(?:到)?群里?$', '发群', cmd)
    if re.fullmatch(
        rf'(?:这批|这一批|这几条|这些|这版|这组)?{_ALL}(?:稿件|审阅稿|更新)?(?:都|全部|一起)?(?:可以)?{_ACTION}|approveall',
        cmd,
    ):
        return 'all', ''
    count = re.fullmatch(rf'这?({_NUM}){_UNIT}(?:都|全|全部|一起){_ACTION}', cmd)
    if count:
        return 'count', count[1]
    rest = rf'(?:全都|都|全部|全)?{_ACTION}'
    exclude = re.fullmatch(rf'除了?(.+?)(?:以外|之外|外)?[,，]?{_OTHERS}?{rest}', cmd) or re.fullmatch(
        rf'(.+?)(?:先)?(?:不发|别发|跳过|除外)[,，]?{_OTHERS}{rest}', cmd
    )
    cmd = re.sub(rf'[,，]{_OTHERS}(?:先)?(?:不发|别发|留着|不动)$', '', cmd)
    choice = re.fullmatch(rf'只?{_ACTION}(.+)', cmd) or re.fullmatch(rf'只?(.+?)(?:都|一起)?(?:可以)?{_ACTION}', cmd)
    if not (exclude or choice):
        return None
    spec = (exclude or choice)[1]
    # Without 第, a single '2 条' is a quantity, not an ordinal.
    if re.fullmatch(rf'{_NUM}{_UNIT}|{_OTHERS}', spec):
        return 'list', ''
    refs = [_REF.fullmatch(token) for token in re.split(r'[,，、和及与+]', spec)]
    if all(refs):
        return ('except' if exclude else 'pick'), refs
    return None


def intent(text: str) -> bool:
    """An ambiguous choice may request a checklist but cannot approve it."""
    return _parse(text) is not None


def select(text: str, titles: list[str]) -> set[int] | None:
    """All references must resolve uniquely. Returned positions are zero-based."""
    action, spec = _parse(text) or ('list', '')
    # Removing spaces must never turn two indices into a different one.
    if action == 'list' or re.search(r'(?<=[\d一二三四五六七八九十两])\s+(?=[\d一二三四五六七八九十两])', text):
        return None
    total = len(titles)
    if action == 'all' or (action == 'count' and _number(spec) == total):
        return set(range(total))
    if action not in ('pick', 'except'):
        return None
    picked = set()
    for ref in spec:
        if ref['edge']:
            n = _number(ref['count'])
            if n > total:
                return None
            picked.update(range(n) if ref['edge'] == '前' else range(total - n, total))
        elif ref['start']:
            start, end = _number(ref['start']), _number(ref['end'] or ref['start'])
            if not start <= end <= total:
                return None
            picked.update(range(start - 1, end))
        else:
            key = ref['quoted'] or ref['curly'] or ref['key']
            if len(key) < 2 or re.search(r'不|别|先|暂|未|否|再|等等|等到', key):
                return None
            matches = [i for i, name in enumerate(titles) if key in ''.join(name.casefold().split())]
            if len(matches) != 1:
                return None
            picked.add(matches[0])
    return set(range(total)) - picked if action == 'except' else picked
