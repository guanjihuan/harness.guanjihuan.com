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
import re

# 编号的「段」：完整（目标01）与省略前缀（10、11 / –04 / /02/03）
VOL = r'(?:目标|边界|方法|兜底|趋势)'
# 数字后面不能再跟数字：「方法01，2026 年」里的「20」不是连写的一段
NUM = r'\d{1,2}(?!\d)'
# 连写的分隔符（捕获分隔符本身，展开时原样留在链接外）与后续段形状。
# 转链（本文件）与内容校验（check.py 20 段）共用这一份：校验认得的写法
# 必须正好是转链会展开的写法。两处原先各写各的，集合互不相同——
# 「方法09、10、11」校验只认首段，「方法09至11」转链根本不认；删掉中间
# 那条之后，转链整体放弃（读者拿到一段死文本），校验却放行。
_SEP = r'\s*([、，,–\-—~至/／+＋])\s*'
SERIES_TAIL = r'(?:%s%s?%s)+' % (_SEP, VOL, NUM)
FULL_RE = re.compile(r'%s\s?%s' % (VOL, NUM))
SERIES_RE = re.compile(r'(%s%s)(%s)' % (VOL, NUM, SERIES_TAIL))
_SEG_RE = re.compile(r'%s(%s?%s)' % (_SEP, VOL, NUM))

# 附录组 → 附录页内的小节锚点（与 site.yaml 的 appendix.groups 同源）
APX_ANCHORS = {
    'A': 'apx-quote',    # 金句卡集
    'B': 'apx-term',     # 术语速查
    'C': 'apx-prompt',   # 场景提示词
    'D': 'apx-src',      # 依据与出处
}
# 「附A」到「附D」——附后紧跟单个字母即算附录组引用。
# 「附录」二字不匹配（录 不是 A–D）；「附件」「附表」也不匹配。
_APX_RE = re.compile(r'附([ABCD])')

# 与 <a> 无关的分段：偶数段是链接外文本，奇数段是完整 <a>…</a>
_A_SPLIT = re.compile(r'(<a\b[^>]*>.*?</a>)', re.S)

_QUOTED_NAME_RE = re.compile(r'「([^「」\n]{1,60})」')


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


def make_linker(no2id, name2id=None):
    """造一个 html → html 的链接函数；no2id 是「目标01 → d01」映射。

    name2id 是「原则名 / 术语名 → id」映射（第三十三轮新增）：正文里的
    编号已改写成名称，名称同样要能点。缺省为 None 时只认编号。
    """
    def link_full(m):
        # 前缀与数字之间允许一个空格（含全角空格）：查表前一律去掉，
        # 只去半角空格的话「方法　09」会查不到，链接静默丢失。
        href = no2id.get(re.sub(r'\s+', '', m.group(0)))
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
        prefix = head[:2]
        head_id = no2id.get(head)
        if not head_id:
            return m.group(0)
        # 头一段 + 后续各段（分隔符 + 补全前缀的编号），各自成链；
        # 分隔符留在链接外——「方法09、10、11」读者读作「09 到 11」，
        # 点的是编号本身，分隔符是排版不是路标。后续段自带前缀时
        # （「方法09、边界02」）用它的前缀，不套首段的。
        out = ['<a class="ref-link" href="#%s">%s</a>' % (head_id, head)]
        for seg in _SEG_RE.finditer(rest):
            sep, num = seg.group(1), seg.group(2)
            full = num if not num[0].isdigit() else prefix + num
            href = no2id.get(full)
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
        # 编号与前缀之间允许一个空格（「目标 01」），与 FULL_RE 同一形状。
        if not re.search(r'[目标边界方法兜底趋势]\s?\d|附[ABCD]|「', html):
            return html
        out = []
        PLACE = '\x01{}\x02'
        stash = []
        for i, seg in enumerate(_A_SPLIT.split(html)):
            if i % 2 == 1:          # 已在 <a> 内，原样保留
                out.append(seg)
                continue
            stash.clear()           # 每段独立，占位符不跨段
            seg = SERIES_RE.sub(lambda m: stash.append(
                expand_series(m)) or PLACE.format(len(stash) - 1), seg)
            seg = FULL_RE.sub(link_full, seg)
            seg = _APX_RE.sub(link_apx, seg)
            seg = _link_names(seg, name2id)
            seg = re.sub(r'\x01(\d+)\x02', lambda m: stash[int(m.group(1))], seg)
            out.append(seg)
        return ''.join(out)

    return linker


def _link_names(html, name2id):
    """把引号内的完整登记名替换成链接，其余字符一律原样保留。

    不做指针词或并列结构的特殊解析：逐个点替换天然覆盖
    「由『甲』推出」「『甲』与『乙』」「甲篇『乙』」等所有句式，
    也不会在拼接时丢掉连接词、卷名或标点。
    """
    if not html or not name2id or '「' not in html:
        return html

    def repl(m):
        href = name2id.get(m.group(1))
        if not href:
            return m.group(0)
        return '<a class="ref-link" href="#%s">%s</a>' % (href, m.group(0))

    return _QUOTED_NAME_RE.sub(repl, html)


# 构建/校验共用的单例：content 层的编号集合固定，启动时装一次。
_no2id = {}
_name2id = {}
# 映射装入前的兜底：init_refs 之前调用 link_refs 时原样返回 html
# （编号与名称都查不到，链接全部静默丢失），而不是抛 NameError。
_linker = make_linker(_no2id, _name2id)


def init_refs(no2id, name2id=None):
    """装入编号映射（build 与测试的入口）。

    name2id 是「原则名 / 术语名 → id」映射（第三十三轮新增），缺省则只认编号。
    """
    _no2id.clear()
    _no2id.update(no2id)
    _name2id.clear()
    _name2id.update(name2id or {})
    global _linker
    _linker = make_linker(_no2id, _name2id)


def link_refs(html):
    """编号与完整名称 → 站内链接。

    只能在 init_refs 之后调用——没装映射就转不了链，链接全部静默丢失
    比当场崩掉糟得多（那正是 audit_reflinks 要抓的事故）。"""
    return _linker(html)
