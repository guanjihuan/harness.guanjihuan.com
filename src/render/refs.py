"""把正文里的原则编号引用从界面上抹掉。

「（方法07、方法02）」「（趋势03 成本塌缩）」这类括号引用是作者的
索引，不是读者的话：读者记不住「方法07」，看到只会觉得乱。原则本身
的编号仍然留在卡片徽章、复制链接与附录的编号徽标里——那里编号是
导航，不是噪音；只有散在散文句子中间的这层引用被剥掉。

规则（括号内含编号才处理）：
- 括号里只剩编号与连接符（「方法01/02/03」「边界01 + 方法02」）→ 整段消失。
- 括号里还有实质文字 → 只留文字，编号照旧剥掉
  （「（趋势03 成本塌缩）」→「（成本塌缩）」，
    「（兜底04：先跑通场景再谈自研）」→「（先跑通场景再谈自研）」）。
- 括号内以「见」收尾（读者被指向一个编号，但那里没有别的话可读）
  → 砍掉那一截指引（「能力清单见 趋势06」→「能力清单」）。
- 剥完后只剩三个字以内（「与目标07 配套」→「配套」）→ 整段消失。

剥的是显示层：content/ 里的原文一字不动，check.py 仍按原文校验
「正文里的编号必须指得到东西」。

**名称路标同样按此办理**（2026-12-02 第三十三轮）：正文里仍有编号引用，
也有改写成名称的引用（「见『警惕过度工程』」）。名称写进括号里时，
它可能仍是**作者的索引**而非读者的话——若让它显形，等于凭空多出互引。
故括号内只含导航词的名称路标与编号引用一样处理：剥掉。

**名称路标的判定（第三十八轮）**：括号内若只剩导航——名称、编号，
以及「见 / 与 / 那条 / 配比 / 趋势篇」这类指路词——整段括号剥掉；
括号内若还有**实质文字**（「不是整句…」「原文第四维用词为 Range…」），
整段保留，其中的名称由 reflinks 转成可点的路标，读者按得到。
只认已登记的原则名，未登记的「…」当普通引文看待，不动它。
"""
import re

# 原则编号 token：目标01 / 边界02–04 / 方法01/02/03 / 趋势04 + 目标07
# 连写形式（方法01/02/03）必须整体匹配，否则会把「/02/03」漏在原地。
_CODE = (r'(?:目标|边界|方法|兜底|趋势)\s*\d{1,2}'
         r'(?:\s*[–\-—~至]\s*(?:目标|边界|方法|兜底|趋势)?\d{1,2}'
         r'|\s*[、/／+＋]\s*(?:目标|边界|方法|兜底|趋势)?\d{1,2})*')
CODE_RE = re.compile('(%s)' % _CODE)

# 括号内的名称路标：「见『警惕过度工程』」「『可验证才可委托』那条」。
# 与编号同等对待——括号内是作者索引，读者看不见。
# 名称表由 build 启动时装入（见 init_names）。
_NAME_RE = re.compile(r'(「[^」]{2,30}」)')
_names = set()


def init_names(names):
    """装入可识别的原则名（build 的入口）。

    names 是原则的 short 集合（可含 title 的主名）。装入后，括号内
    出现这些名称时，剥号规则把它们当编号一样处理掉。
    """
    _names.clear()
    _names.update(n.strip('「」') for n in names if n)


# 导航词：括号里去掉名称与编号之后，剩下的若全是这些词，
# 说明整段括号只是「指路」，读者看不见也不需要看见——整段剥掉。
# 剩下的若还有别的东西（「不是整句…」「原文第四维用词为 Range…」），
# 那是实质文字，整段保留，其中的名称由 reflinks 转成可点的路标。
_NAV_WORDS = (
    '详见', '参见', '参照', '靠的是', '对应到', '出自', '源于', '所说',
    '也是', '那条', '这条', '那把', '这把', '一条', '本条', '配比',
    '见', '即', '依', '的', '与', '和', '及', '或',
    '目标篇', '边界篇', '方法篇', '兜底篇', '趋势篇',
    '前', '后', '中', '内', '外',
)
# 按长度降序匹配：先吃掉「详见」，再轮到「见」；否则「详见」会被拆成
# 「详」+「见」而失配。
_NAV_SORTED = tuple(sorted(_NAV_WORDS, key=len, reverse=True))
# 括号内清点后剩下的标点——标点不是实质文字。
_PUNCT_ONLY_RE = re.compile(r'^[\s、，,。；;：:（）()「」“”"\'‘’…—–\-·/／]*$')


def _known_names(token):
    """括号内出现了几个已登记的原则名。"""
    if not _names:
        return 0
    return sum(1 for m in _NAME_RE.finditer(token)
               if m.group(0).strip('「」') in _names)


def _is_nav_only(token):
    """括号内去掉名称与编号之后，是否只剩导航词。

    True → 整段括号是作者的索引，剥掉；
    False → 括号里还有实质文字，整段保留。
    """
    rest = _NAME_RE.sub('', token)
    rest = CODE_RE.sub('', rest)
    if _PUNCT_ONLY_RE.match(rest):
        return True
    while rest:
        for w in _NAV_SORTED:
            if rest.startswith(w):
                rest = rest[len(w):]
                break
        else:
            return False
    return True

PAREN_RE = re.compile(r'（([^（）]*)）')

# 两个编号之间的连接符：只起分隔作用，编号剥掉后它们也不必留。
_CONNECTOR_RE = re.compile(r'^[\s、,，/／+＋·与和及或]*$')

# 括号内文字清理
_CJK = r'一-鿿'
_LEAD_PUNCT_RE = re.compile(r'^[\s、，,；;：:。.！!？?—\-的]+')
_TRAIL_PUNCT_RE = re.compile(r'[\s、，,；;：:。.！!？?]+$')
_TRAIL_SEE_RE = re.compile(r'见\s*$')
# 「见\x00的」——编号被剥走后留下的「见的」
_SEE_DE_RE = re.compile(r'见\s*\x00+\s*的')
_EMPTY_QUOTES_RE = re.compile(r'[“”"]{2}')
_SP_CJK_RE = re.compile(r'(?<=[%s])\s+(?=[%s])' % (_CJK, _CJK))
_SP_AFTER_PUNCT_RE = re.compile(r'(?<=[、，；：])\s+')
# 括号剥掉后若左右是「汉字 + 箭头」，补一个空格，
# 否则「雏形与计划书（方法06）→ git」会挤成「雏形与计划书→ git」。
# 破折号不算：「……（方法05）——先完成验收」剥掉后要贴着前面。
_GAP_CHARS = '→←/'


def _clean_inner(inner):
    """剥掉括号内的编号与名称路标，返回剩下的文字；空串表示整段括号消失。

    名称路标与编号同等对待：先把它替成 \\x00 标记，后面的
    连接符裁剪与收尾处理即可原样复用。只认已登记的原则名——
    未登记的「…」是普通引文（「原文第四维用词为 Range，本站统一称
    「广度」」），不是指路，抹掉就丢了正文。
    """
    if _names:
        def _mark_name(m):
            tok = m.group(0)
            return '\x00' if tok.strip('「」') in _names else tok
        inner = _NAME_RE.sub(_mark_name, inner)
    parts = CODE_RE.split(inner)
    # parts: 文字, 编号, 文字, 编号, …, 文字
    kept = []
    for i, p in enumerate(parts):
        kept.append(('code' if i % 2 else 'text', p))

    marked = []
    for idx, (kind, txt) in enumerate(kept):
        if kind == 'code':
            marked.append('\x00')
            continue
        prev_code = idx > 0 and kept[idx - 1][0] == 'code'
        next_code = idx < len(kept) - 1 and kept[idx + 1][0] == 'code'
        # 只有「夹在两个编号之间」的连接符才丢：夹在一句话里的顿号
        # 是词组分隔（「关于模型节奏、趋势03 关于成本结构」），
        # 丢了会把两半黏成一句。
        if prev_code and next_code and _CONNECTOR_RE.match(txt):
            continue
        marked.append(txt)
    t = ''.join(marked)

    # 「见边界01/边界02 的案例」：编号夹在「见」与「的」之间，
    # 编号一走就剩「见的案例」——把那个「的」并进「见」。
    t = _SEE_DE_RE.sub('见', t)

    # 指向性收尾：「……组队机制见趋势04 与方法11」→ 砍掉「见……」
    # 先去尾部标点（「……抽检比例，见兜底05。」的句号在括号内），
    # 再判「见」收尾——否则句号会把「见」挡在匹配之外。
    t = t.replace('\x00', '').rstrip()
    t = _TRAIL_PUNCT_RE.sub('', t)
    if _TRAIL_SEE_RE.search(t):
        cut = max(t.rfind('，'), t.rfind('；'), t.rfind('、'))
        t = t[:cut] if cut >= 0 else _TRAIL_SEE_RE.sub('', t)
    t = _EMPTY_QUOTES_RE.sub('', t)
    t = _SP_CJK_RE.sub('', t)
    t = _SP_AFTER_PUNCT_RE.sub('', t)
    t = _TRAIL_PUNCT_RE.sub('', t)
    t = _LEAD_PUNCT_RE.sub('', t)
    t = t.strip()
    # 只剩三个字以内的（「配套」「如」）——整段括号没有存在价值
    return '' if len(t) <= 3 else t


# ------------------------------------------------------------------
# 英文：括号里的作者索引同样剥掉。
# 「见 [[名称]]」「see Methods 07」这类括号是作者的索引，不是读者的话；
# 括号里还有实质文字的，编号剥掉、名称路标留着（由 reflinks 转链）。
_EN_PAREN_RE = re.compile(r'\(([^()]*)\)')
_EN_MARK_RE = re.compile(r'\[\[[^\[\]\n]{1,80}\]\]')
_EN_VOL = r'(?:Goals|Boundaries|Methods|Harness|Trends)'
# 连写一并匹配：「Methods 07, 08」整体算一处编号引用
_EN_CODE_RE = re.compile(
    r'%s\s?\d{1,2}(?!\d)(?:\s*[,;/+–—-]\s*(?:%s\s?)?\d{1,2}(?!\d))*' % (_EN_VOL, _EN_VOL))
_EN_APX_RE = re.compile(r'\bAppendix\s+[ABCD]\b')
# 去掉路标、编号与附录组之后，括号里只剩这些词与标点 → 整段只是指路
_EN_NAV_ONLY_RE = re.compile(
    r'^(?:[\s,;/+–—·&]|see|cf\.|and|or|also|plus|e\.g\.|i\.e\.|in|of|the|a|an|to|with'
    r'|for|as|per|but|not|than|rather|instead|on|at|by|from)*$', re.I)


def strip_refs_text_en(text):
    """英文正文的括号路标。英文的括号是普通标点，剥掉之后要收拾空格。"""
    if not text or '(' not in text:
        return text
    out = []
    last = 0
    for m in _EN_PAREN_RE.finditer(text):
        inner = m.group(1)
        if not (_EN_MARK_RE.search(inner) or _EN_CODE_RE.search(inner)):
            continue
        rest = _EN_APX_RE.sub('', _EN_MARK_RE.sub('', _EN_CODE_RE.sub('', inner)))
        s = text[last:m.start()]
        nxt = text[m.end()] if m.end() < len(text) else ''
        out.append(s)
        last = m.end()
        if not _EN_NAV_ONLY_RE.match(rest):
            kept = re.sub(r' {2,}', ' ', _EN_CODE_RE.sub('', inner)).strip()
            out.append('(%s)' % kept)
            continue
        # 整段消失。括号两侧的空格要按「最后留下的可见文字」处理：
        # 括号前可能是 </b> 这类标签，不能只看 out[-1] 的最后一个字符。
        before = out[-1]
        had_space = before.endswith(' ')
        prev_plain = re.sub(r'<[^>]+>', '', before)
        prev_char = prev_plain[-1:] if prev_plain else ''
        if nxt == ' ':
            # 括号后已有空格：括号前若也有空格，留一个并吃掉后面那个；
            # 括号前没有空格时保留后面那个，不要把两个词黏起来。
            if had_space:
                last = m.end() + 1
        elif nxt == '' or not (nxt.isalnum() or nxt in '(['):
            # 后面是标点或句末：括号前那个多余空格不留
            if had_space:
                out[-1] = before[:-1]
        elif not had_space and prev_char.isalnum():
            # 括号前后都是词，且原文没有空格：补一个空格
            out.append(' ')
    out.append(text[last:])
    return ''.join(out)


def strip_refs_text(text, lang='zh'):
    """处理文本中的编号及已登记名称括号引用。"""
    if lang == 'en':
        return strip_refs_text_en(text)
    if not text or '（' not in text:
        return text
    out = []
    last = 0
    for m in PAREN_RE.finditer(text):
        inner = m.group(1)
        has_code = bool(CODE_RE.search(inner))
        has_name = _known_names(inner) > 0
        if not has_code and not has_name:
            continue
        if has_name and not has_code:
            # 纯名称路标：括号里若只剩导航，整段剥掉；
            # 若还有实质文字，整段保留（名称已由 reflinks 转链）。
            if not _is_nav_only(inner):
                continue
            cleaned = ''
        else:
            cleaned = _clean_inner(inner)
        out.append(text[last:m.start()])
        if cleaned:
            out.append('（%s）' % cleaned)
        else:
            # 整段消失：左右若需要空格（汉字 + 箭头）就补一个
            prev = text[m.start() - 1] if m.start() > 0 else ''
            nxt = text[m.end()] if m.end() < len(text) else ''
            if nxt and nxt in _GAP_CHARS and prev:
                out.append(' ')
        last = m.end()
    out.append(text[last:])
    return ''.join(out)


def strip_refs(obj, lang='zh'):
    """递归处理数据结构中所有字符串的编号及名称括号引用。"""
    if isinstance(obj, dict):
        return {k: strip_refs(v, lang) for k, v in obj.items()}
    if isinstance(obj, list):
        return [strip_refs(v, lang) for v in obj]
    if isinstance(obj, str):
        return strip_refs_text(obj, lang) if lang == 'en' else strip_refs_text(obj)
    return obj


# ------------------------------------------------------------------
# 括号外的裸编号 → 站内链接：实现在 reflinks.py，由 blocks.md_inline
# 在 Markdown 渲染之后调用。设计说明见 reflinks.py 模块注释：
# 括号内是「作者索引」剥掉；括号外是「路标」转成可点的链接。
# （本文件不再实现链接器——早先的 _expand_span_ids / make_ref_linker
#   兼容入口在第六十七轮删除：全仓无调用方，留着的正则还是一份会漂移的副本。）
