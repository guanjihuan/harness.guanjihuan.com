"""括号外裸编号 → 站内链接（显示层）。

refs.py 的 strip_refs 负责括号内的作者索引（剥掉）；散在散文句子里的
编号（「那是方法01 所说的“放”」「标准详见兜底05」）删不得——剥掉句子
就残了。它们是作者留的路标，正确处置是把路标变成能点的：编号即锚点
（#d01 …），与卡片徽章、附A 金句的「见 目标05」同一套导航语义。

在 md_inline 输出之后调用（blocks.py）：content/ 原文不动，check.py
的交叉引用校验照旧按原文工作。编号 → id 的映射由 build 启动时装入。

规则：
- 完整编号（目标01 / 边界02 / …）→ <a class="ref-link" href="#id">。
- 连写展开：「方法09、10、11」「方法09–11」「方法09至11」「方法01/02/03」
  「方法01+02」里省略前缀的后续段，沿用首段前缀展开成完整编号再各自
  成链；后续段自带前缀时（「方法09、边界02」）用它的前缀；展开出一号
  不存在就整体放弃（宁缺毋错——「数据 07」这类非编号数字不受影响，
  但防御内容层把编号删了之后连写还挂着旧号）。
- 已在 <a>…</a> 内的文本跳过（related 药丸已是链接，不套娃）。
- series 先行展开、其输出用占位符暂存，full 只处理占位符外——
  两步不会互相套娃。
- 附录组（附A / 附B / 附C / 附D）→ 附录页内对应小节的锚点。
  正文说「依据见附D」时，读者按不到出处——那正是最该能按的一处。
  附D 的条目本身说「附A / 附B / 附C / 附D」，指的是别的附录组，
  故只认「附+单字母」这一形状，不认「附录」二字。

**名称路标**（2026-12-02 第三十三轮新增，第四十一轮收口）：
「」是内容层的显式路标语法。引号内与原则的 short / title 或附B 术语名
逐字相同，就转成对应锚点；不再要求前面必须出现「见」。这样「由『甲』
推出」「与『乙』并列」「见甲篇『丙』与乙篇『丁』」都走同一套规则，
并列中的连接词和卷名原样保留。

只匹配完整登记名，不匹配裸词，也不把标题冒号前后的片段自动注册成别名：
「高度」「现成」「实践」这类普通引文不会误成链。原则与术语同名时原则
优先，因为术语页本身已有编号回链，正文名称指向完整的论证卡更有用。
"""
import html as html_lib
import re

# 数字后面不能再跟数字：「方法01，2026 年」里的「20」不是连写的一段
NUM = r'\d{1,2}(?!\d)'


class Patterns:
    """一种语言的引用形状：编号前缀、连写分隔符、附录组、名称路标。

    中文：编号「目标01」、附录组「附D」、名称路标「名称」。
    英文：编号「Goals 01」、附录组「Appendix D」、名称路标 [[Name]]。
    两种语言各建一份；转链（make_linker）按语言取用。
    """

    def __init__(self, vol, sep, apx, name, quick, bare_name, space=False):
        self.vol = vol
        self.sep = sep
        # 编号的前缀与数字之间是否允许空格：英文「Goals 01」有，中文「目标01」没有。
        # 中文不加——check.py 的连写校验共用这份形状，带空格会被认成连写而误报。
        self.gap = r'\s*' if space else ''
        # 连写的后续段形状：分隔符 + 可省的前缀 + 数字
        self.series_tail = r'(?:%s%s?%s)+' % (sep, vol, NUM)
        self.full_re = re.compile(r'%s%s%s' % (vol, self.gap, NUM))
        self.series_re = re.compile(r'(%s%s%s)(%s)' % (vol, self.gap, NUM, self.series_tail))
        # 转链用的形状：前缀与数字之间一律允许空白，中文「方法 09」也认。
        # 校验仍用上面那一份（中文不带空格）：校验若也认空格，「趋势 20 年」
        # 「方法 3 步」这类行文会被误报成死引用。转链多认一种写法没有代价——
        # 查不到就原样留在文字里，不会变成死链。check.py 的注释写的就是这个
        # 分工（「带空格的写法只交给转链」），此前转链其实并不认。
        self.link_full_re = re.compile(r'%s\s*%s' % (vol, NUM))
        self.link_series_re = re.compile(r'(%s\s*%s)(%s)'
                                         % (vol, NUM, self.series_tail))
        self.seg_re = re.compile(r'%s(%s?%s)' % (sep, vol, NUM))
        self.apx_re = re.compile(apx)
        self.name_re = re.compile(name)
        # 整段里有没有需要处理的东西（都没有就原样返回）
        self.quick_re = re.compile(quick)
        # 名称路标转链后显示什么：中文保留「」，英文只留名称本身
        self.bare_name = bare_name

    def prefix_of(self, head):
        """连写首段的卷前缀（「方法09、10」里的「方法」）。"""
        m = re.match(self.vol, head)
        return m.group(0) if m else head


# 编号的「段」：完整（目标01）与省略前缀（10、11 / –04 / /02/03）
VOL = r'(?:目标|边界|方法|兜底|趋势)'
# 连写的分隔符（捕获分隔符本身，展开时原样留在链接外）与后续段形状。
# 转链（本文件）与内容校验（check.py 20 段）共用这一份：校验认得的写法
# 必须正好是转链会展开的写法。两处原先各写各的，集合互不相同——
# 「方法09、10、11」校验只认首段，「方法09至11」转链根本不认；删掉中间
# 那条之后，转链整体放弃（读者拿到一段死文本），校验却放行。
# 整个分隔符（含两侧空白）作为第 1 组：英文逗号后的空格必须留着，
# 否则「Methods 07, 08」转链后会变成「Methods 07,Methods 08」。
_SEP = r'(\s*[、，,–\-—~至/／+＋]\s*)'
# 「附A」到「附D」——附后紧跟单个字母即算附录组引用。
# 「附录」二字不匹配（录 不是 A–D）；「附件」「附表」也不匹配。
_APX_RE = re.compile(r'附([ABCD])')
_QUOTED_NAME_RE = re.compile(r'「([^「」\n]{1,60})」')

ZH_PAT = Patterns(VOL, _SEP, r'附([ABCD])', r'「([^「」\n]{1,60})」',
                  r'[目标边界方法兜底趋势]\s?\d|附[ABCD]|「', False)
EN_PAT = Patterns(r'(?:Goals|Boundaries|Methods|Harness|Trends)',
                  r'(\s*[,–\-—~/+]\s*)', r'\bAppendix\s+([ABCD])\b',
                  r'\[\[([^\[\]\n]{1,80})\]\]',
                  r'(?:Goals|Boundaries|Methods|Harness|Trends)\s*\d|Appendix\s+[ABCD]|\[\[',
                  True, space=True)
PATTERNS = {'zh': ZH_PAT, 'en': EN_PAT}

# 模块级的名字保持中文那一份：check.py 按它们校验中文正文
SERIES_TAIL = ZH_PAT.series_tail
FULL_RE = ZH_PAT.full_re
SERIES_RE = ZH_PAT.series_re
_SEG_RE = ZH_PAT.seg_re

# 附录组 → 附录页内的小节锚点（与 site.yaml 的 appendix.groups 同源）
APX_ANCHORS = {
    'A': 'apx-quote',    # 金句卡集
    'B': 'apx-term',     # 术语速查
    'C': 'apx-prompt',   # 场景提示词
    'D': 'apx-src',      # 依据与出处
}

# 与 <a> 无关的分段：偶数段是链接外文本，奇数段是完整 <a>…</a>
_A_SPLIT = re.compile(r'(<a\b[^>]*>.*?</a>)', re.S)


def build_name_index(principles, terms=()):
    """生成「完整条目名 → 锚点 id」的唯一注册表。

    原则只登记 short 与完整 title。标题主名（例如「高度」「广度」）
    常常是普通词，自动当别名会把正文引文误做链接，故不登记。
    附B 术语使用自己的完整 name；与原则同名时不抢占原则入口。
    返回 (注册表, 冲突清单)，冲突名称不注册，交由 check.py 报出。
    """
    owners = {}

    def add(name, target):
        name = (name or '').strip()
        target = (target or '').strip()
        if name and target:
            owners.setdefault(name, set()).add(target)

    for p in principles:
        add(p.get('short'), p.get('id'))
        add(p.get('title'), p.get('id'))
    principle_names = set(owners)
    for t in terms:
        name = (t.get('name') or '').strip()
        if name not in principle_names:
            add(name, t.get('id'))

    conflicts = [(name, sorted(ids)) for name, ids in owners.items()
                 if len(ids) > 1]
    index = {name: next(iter(ids)) for name, ids in owners.items()
             if len(ids) == 1}
    return index, conflicts


def make_linker(no2id, name2id=None, pat=None):
    """造一个 html → html 的链接函数；no2id 是「目标01 → d01」映射。

    name2id 是「原则名 / 术语名 → id」映射（第三十三轮新增）：正文里的
    编号已改写成名称，名称同样要能点。缺省为 None 时只认编号。
    pat 是语言形状（Patterns），缺省为中文。
    """
    pat = pat or ZH_PAT

    compact_no2id = {re.sub(r'\s+', '', k): v for k, v in no2id.items()}

    def lookup(no):
        # 前缀与数字之间允许空格（含全角空格）：输入和键都压缩空白后再查，
        # 否则英文映射里的「Methods 07」遇到 Methods07 仍会失配。
        return no2id.get(no) or compact_no2id.get(re.sub(r'\s+', '', no))

    def link_full(m):
        href = lookup(m.group(0))
        if not href:
            return m.group(0)
        return '<a class="ref-link" href="#%s">%s</a>' % (href, m.group(0))

    def link_apx(m):
        """「附D」→「附D 小节锚点」。

        与原则编号同一套语义：编号是路标，附录组也是路标。正文里
        「依据见附D」出现十余次，是全站最该能按的一处指引——它指的不是
        某个原则，是附录里的「依据与出处」那一节。
        """
        anchor = APX_ANCHORS.get(m.group(1))
        if not anchor:
            return m.group(0)
        return '<a class="ref-link" href="#%s">%s</a>' % (anchor, m.group(0))

    def expand_series(m):
        head, rest = m.group(1), m.group(2)
        prefix = pat.prefix_of(head)
        # 首段的前缀与数字之间有空白时（英文「Methods 09」），后续段沿用同样的空白
        gap = re.match(r'\s*', head[len(prefix):]).group(0)
        head_id = lookup(head)
        if not head_id:
            return m.group(0)
        # 头一段 + 后续各段（分隔符 + 补全前缀的编号），各自成链；
        # 分隔符留在链接外——「方法09、10、11」读者读作「09 到 11」，
        # 点的是编号本身，分隔符是排版不是路标。后续段自带前缀时
        # （「方法09、边界02」）用它的前缀，不套首段的。
        out = ['<a class="ref-link" href="#%s">%s</a>' % (head_id, head)]
        for seg in pat.seg_re.finditer(rest):
            sep, num = seg.group(1), seg.group(2)
            full = num if not num[0].isdigit() else prefix + gap + num
            href = lookup(full)
            if not href:
                return m.group(0)   # 展开出一号不存在就整体放弃，宁缺毋错
            out.append('%s<a class="ref-link" href="#%s">%s</a>'
                       % (sep, href, full))
        return ''.join(out)

    def linker(html):
        if not html:
            return html
        # 快速判定：这段里有没有需要处理的东西。名称路标也算——
        # 正文改写成名称之后，一段里往往只有「见『某某』」而没有编号，
        # 早退条件若只看编号与附组，名称路标就永远轮不到被处理。
        # 编号与前缀之间允许空白（「目标 01」），形状见 link_full_re。
        if not pat.quick_re.search(html):
            return html
        out = []
        PLACE = '\x01{}\x02'
        stash = []
        for i, seg in enumerate(_A_SPLIT.split(html)):
            if i % 2 == 1:          # 已在 <a> 内，原样保留
                out.append(seg)
                continue
            stash.clear()           # 每段独立，占位符不跨段
            seg = pat.link_series_re.sub(lambda m: stash.append(
                expand_series(m)) or PLACE.format(len(stash) - 1), seg)
            seg = pat.link_full_re.sub(link_full, seg)
            seg = pat.apx_re.sub(link_apx, seg)
            seg = _link_names(seg, name2id, pat)
            seg = re.sub(r'\x01(\d+)\x02', lambda m: stash[int(m.group(1))], seg)
            out.append(seg)
        return ''.join(out)

    return linker


def _link_names(html, name2id, pat=None):
    """把引号内的完整登记名替换成链接，其余字符一律原样保留。

    不做指针词或并列结构的特殊解析：逐个点替换天然覆盖
    「由『甲』推出」「『甲』与『乙』」「甲篇『乙』」等所有句式，
    也不会在拼接时丢掉连接词、卷名或标点。
    """
    pat = pat or ZH_PAT
    if not html or not name2id or not pat.name_re.search(html):
        return html

    def repl(m):
        key = m.group(1)
        # reflink 过滤器先转义再转链：名称里的 ' 和 & 已变成实体，
        # 查表前还原；链接文字仍用转义后的 key，避免重新引入特殊字符。
        href = name2id.get(key) or name2id.get(html_lib.unescape(key))
        if not href:
            return m.group(0)
        label = key if pat.bare_name else m.group(0)
        return '<a class="ref-link" href="#%s">%s</a>' % (href, label)

    return pat.name_re.sub(repl, html)


# 构建/校验共用的单例：content 层的编号集合固定，启动时装一次。
_no2id = {}
_name2id = {}
# 映射装入前的兜底：init_refs 之前调用 link_refs 时原样返回 html
# （编号与名称都查不到，链接全部静默丢失），而不是抛 NameError。
_linker = make_linker(_no2id, _name2id)


def init_refs(no2id, name2id=None, lang='zh'):
    """装入编号映射（build 与测试的入口）。

    name2id 是「原则名 / 术语名 → id」映射（第三十三轮新增），缺省则只认编号。
    lang 决定认哪种形状的引用（中文「目标01」「附D」「「名称」」，
    英文「Goals 01」「Appendix D」「[[Name]]」）。
    """
    _no2id.clear()
    _no2id.update(no2id)
    _name2id.clear()
    _name2id.update(name2id or {})
    global _linker
    _linker = make_linker(_no2id, _name2id, PATTERNS.get(lang, ZH_PAT))


def snapshot():
    """当前的编号表、名称表与链接器。

    对照页在同一次渲染里要按中文、英文各转一遍链：两版的编号与名称
    各登记各的，链接器又按语言取形状（Patterns）。调用方各存一份快照，
    渲染哪一行就 restore 哪一份（见 render/bilingual.py）。
    """
    return dict(_no2id), dict(_name2id), _linker


def restore(state):
    """装回 snapshot() 存下的状态。"""
    no2id, name2id, linker = state
    _no2id.clear()
    _no2id.update(no2id)
    _name2id.clear()
    _name2id.update(name2id)
    global _linker
    _linker = linker


def link_refs(html):
    """编号与完整名称 → 站内链接。

    只能在 init_refs 之后调用——没装映射就转不了链，链接全部静默丢失
    比当场崩掉糟得多（那正是 audit_reflinks 要抓的事故）。"""
    return _linker(html)
