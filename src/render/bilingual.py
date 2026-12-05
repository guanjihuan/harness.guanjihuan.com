"""中英对照页：把两版的渲染上下文配成一份。

对照页（dist/zh-en/index.html）与两个单语版走同一套模板：sitebuild 按
中、英各派生一份上下文（prepare），这里按结构逐层配对——同一位置的
文字合成一个 Bi（中文一行、英文一行），两版相同的结构（id、锚点、
计数）原样保留，模板不必为对照页另写一份。

配对只认结构，不认文字：两版字面相同的字段（id、href、卷的英文标签）
保持普通字符串，免得模板把它们当文字印两遍，或把带标签的 HTML 塞进
属性里。
"""
import contextlib

from markupsafe import Markup, escape

from . import reflinks


def _text(value):
    """值当文字用时的样子（None 当空串）。"""
    return '' if value is None else str(value)


def _html(value):
    """值进 HTML 时的样子：已是受控 HTML 的原样，其余转义。"""
    if hasattr(value, '__html__'):
        return value.__html__()
    return escape(value)


class Bi:
    """一处中英两行的文字。

    模板里 {{ x }} 走 __html__：中文一行、英文一行，各带 lang。进属性
    或字符串拼接时走 __str__：「中文 / English」——模板里的属性位置要
    用 | plain 过滤器显式取这个形态，{{ x }} 直接进属性会把标签印进去。
    """

    __slots__ = ('zh', 'en')

    def __init__(self, zh, en):
        self.zh = zh
        self.en = en

    def __bool__(self):
        return bool(self.zh or self.en)

    def __eq__(self, other):
        # 模板里两处文字比较（总表按组分段：r.group != 上一个组名）
        if isinstance(other, Bi):
            return (self.zh, self.en) == (other.zh, other.en)
        return NotImplemented

    def __str__(self):
        return ' / '.join(_text(p) for p in (self.zh, self.en) if _text(p))

    def __html__(self):
        cols = []
        for cls, lang, value in (('bi-zh', 'zh-CN', self.zh),
                                 ('bi-en', 'en', self.en)):
            if not value:
                continue
            cols.append('<span class="%s" lang="%s">%s</span>'
                        % (cls, lang, _html(value)))
        return Markup('<span class="bi">%s</span>' % ''.join(cols))


class BlockPair:
    """卡内的一个块：中文一份、英文一份（块序对不上时各是一整列）。"""

    __slots__ = ('zh', 'en')

    def __init__(self, zh, en):
        self.zh = zh
        self.en = en


def pair(zh, en, zh_only=frozenset()):
    """两份同构的数据逐层配对。

    zh_only 里的键只取中文那份：计数单位（「8 条」）在对照页里不译，
    数字两版一样，译出来只是多一行噪音。
    列表长度不同时（英文落后于中文，check_en 只提示不拦）按中文那份
    逐项配，中文多出的照常显示，英文多出的接在后面——没有内容会丢。
    """
    if isinstance(zh, dict) and isinstance(en, dict):
        out = {}
        for key, value in zh.items():
            out[key] = value if key in zh_only else pair(value, en.get(key), zh_only)
        for key, value in en.items():
            if key not in out:
                out[key] = value
        return out
    if isinstance(zh, list) and isinstance(en, list):
        out = [pair(a, b, zh_only) for a, b in zip(zh, en)]
        out.extend(zh[len(en):])
        out.extend(en[len(zh):])
        return out
    if isinstance(zh, str) and isinstance(en, str) and zh != en:
        return Bi(zh, en)
    return zh if zh is not None else en


def pair_blocks(zh_blocks, en_blocks, visible):
    """卡内块的中英配对，返回（主张层，论证层）。

    块序一致时逐块配对，两层的划分仍按中文那份。块序对不上时整卡退成
    两栏：左栏是中文的全部块，右栏是英文的全部块——逐块错位配对会把
    两句不相干的话摆在一起，比不配更糟。
    """
    if [b['type'] for b in zh_blocks] != [b['type'] for b in en_blocks]:
        return [BlockPair(zh_blocks, en_blocks)], []
    head, detail = [], []
    for z, e in zip(zh_blocks, en_blocks):
        (head if z['type'] in visible else detail).append(BlockPair(z, e))
    return head, detail


def pair_principle(zh, en, visible):
    """一条原则的中英配对。en 为 None（英文版缺这张卡）时只留中文。"""
    skip = ('blocks', 'head_blocks', 'detail_blocks')
    out = {}
    for key, value in zh.items():
        if key not in skip:
            out[key] = pair(value, (en or {}).get(key))
    for key, value in (en or {}).items():
        if key not in out and key not in skip:
            out[key] = value
    head, detail = pair_blocks(zh['blocks'], (en or {}).get('blocks') or [], visible)
    out['head_blocks'] = head
    out['detail_blocks'] = detail
    out['has_detail'] = bool(detail)
    return out


def pick(value, lang):
    """取某一版的文字：对照页里 Bi 按 lang 取一行，单语版原样返回。

    给「一句话由好几处文字拼成」的模板用（见 appendix.html.j2 的金句
    出处行）：逐处配对会把「·」「见」这些连接词各拆成一行。
    """
    return getattr(value, lang) if isinstance(value, Bi) else value


def cat(first, *rest):
    """把几段拼成一处文字；其中有 Bi 时中英各拼各的。"""
    parts = (first,) + rest
    zh = ''.join(_text(pick(p, 'zh')) for p in parts)
    en = ''.join(_text(pick(p, 'en')) for p in parts)
    return zh if zh == en else Bi(zh, en)


def replace(value, old, new, count=None):
    """Jinja 的 replace，认得 Bi：两行各按本语言替换。

    「第一问」与「Question 1」各换各的序号；纯中文的提示语（属性里的
    aria-label）换进去的是中文那一半。
    """
    n = -1 if count is None else count
    if isinstance(value, Bi):
        # 序号本身也可能是 Bi（中文「一」/ 英文「1」）：各语言各取一份，
        # 不能两行都替换成中文值。
        zh = value.zh.replace(_text(pick(old, 'zh')), _text(pick(new, 'zh')), n)
        en = value.en.replace(_text(pick(old, 'en')), _text(pick(new, 'en')), n)
        return zh if zh == en else Bi(zh, en)
    return _text(value).replace(_text(pick(old, 'zh')), _text(pick(new, 'zh')), n)


class Langs:
    """两版的转链表：渲染对照页时按行切换。

    reflinks 的链接器是模块级单例（装一次用到底）；对照页一行里中英
    各要转一次链，编号与名称又各按本语言登记，故每渲染一行就切到那一
    版的表，渲染完还原。
    """

    def __init__(self, zh_state, en_state):
        self._states = {'zh': zh_state, 'en': en_state}

    @contextlib.contextmanager
    def use(self, lang):
        prev = reflinks.snapshot()
        reflinks.restore(self._states[lang])
        try:
            yield
        finally:
            reflinks.restore(prev)

    def each(self, fn):
        """把「单语 → 单语」的过滤器变成认得 Bi 的过滤器。"""
        def run(value, *args, **kwargs):
            if not isinstance(value, Bi):
                return fn(value, *args, **kwargs)
            out = []
            for lang, part in (('zh', value.zh), ('en', value.en)):
                with self.use(lang):
                    out.append(fn(part, *args, **kwargs))
            return Bi(out[0], out[1])
        return run
