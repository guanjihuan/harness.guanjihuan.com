"""构建：content/ → dist/（index.html + 图片资产）。

派生（不存内容，只算出来）：
- 侧栏（按卷 / 小节）
- 原则总表
- 所有计数（原则条数 / 各卷 / 各小节 / 附录——一律现算，不写死）
- 页序列与页间导航（书卷模式：序 → 五卷各一页 → 附录一页，共 7 页）
- hero 统计与五卷地图行
- 通读时长（howto 文案的 {read_minutes}）与「内容校订」年月
"""
import base64
import datetime
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from console import setup, repo_root

setup()

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from derive import EXPECTED_VOL_ORDER, hero_stats, write_atomic
from render.blocks import md_inline, render_block
from render.content import load_all_principles, load_yaml, read
from render.refs import strip_refs
from render import refs
from render import reflinks

ROOT = repo_root()

TPL_DIR = os.path.join(ROOT, 'src', 'templates')
CSS_ORDER = [
    'tokens.css', 'base.css', 'topbar.css', 'layout.css', 'hero.css',
    'volume.css', 'cards.css', 'blocks.css', 'appendix.css', 'index.css',
    'search.css', 'pager.css', 'responsive.css', 'print.css',
]
JS_ORDER = [
    'theme.js', 'motion.js', 'progress.js', 'nav.js', 'toast.js', 'clipboard.js',
    'sidebar.js', 'pager.js', 'search.js',
]
# 主题初始化必须在首帧之前跑（否则存过亮色的用户首载会闪黑屏），置入
# <head> 且排在 <style> 之后——applyTheme 现读 --bg 改写 theme-color meta，
# 样式表未解析时取不到计算值，改写会静默跳过；其余脚本操作 DOM，放 body 末尾。
THEME_JS = 'theme.js'

# 卷序的中文序号（目标/边界/方法/兜底/趋势 = 第一问…第五问）
CN_ORD = {1: '一', 2: '二', 3: '三', 4: '四', 5: '五'}

# 卡片两层的划分：主张层（默认可见）与论证层（.detail，常显）。
# 过去论证层默认 hidden、由折叠按钮展开（VISIBLE_BLOCKS 决定归属）；
# 现在两层都渲染，归属只决定排版位置——细线之上是主张，之下是论证。
VISIBLE_BLOCKS = {'core', 'spectrum', 'formula', 'ratio', 'steps', 'plan', 'map'}


def _icon_uri():
    """顶栏 logo 的图标 → data URI（读不到就退回相对路径）。

    产物号称「单文件，双击可开」：logo 原是相对引用，index.html 被单独
    拷走或单独部署时顶栏就是一张破图。构建期内联之后，这一个文件自带
    全部可见内容（favicon 与 apple-touch-icon 仍是相对引用，见模板注释）。
    读不到文件不拦构建——图标是锦上添花，不该让内容构建失败。
    """
    try:
        with open(os.path.join(ROOT, 'src', 'assets', 'icon.jpg'), 'rb') as f:
            return 'data:image/jpeg;base64,' + base64.b64encode(f.read()).decode('ascii')
    except OSError:
        return 'icon.jpg'


def _copy_atomic(src, dst):
    """同目录临时文件复制完成后再替换，避免并行构建写出半截文件。"""
    directory = os.path.dirname(dst)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(dst) + '.',
                               suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as out, open(src, 'rb') as inp:
            shutil.copyfileobj(inp, out)
        shutil.copystat(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sync_dist(html):
    """把页面和它引用的本地图片收拢到 dist/，供整目录上传。

    dist/ 是唯一的构建产物目录，也是本地预览与验证的站点根；根目录
    不再保留 index.html 副本。只写 HTML 会让 favicon 与 og.png 在线上
    404，因此缺任一资产都应让构建失败，而不是生成不完整的发布目录。
    """
    dist = os.path.join(ROOT, 'dist')
    assets = os.path.join(ROOT, 'src', 'assets')
    names = ('icon.jpg', 'og.png')
    for name in names:
        src = os.path.join(assets, name)
        if not os.path.isfile(src):
            raise FileNotFoundError('发布缺少资产：%s' % src)
    write_atomic(os.path.join(dist, 'index.html'), html)
    for name in names:
        _copy_atomic(os.path.join(assets, name), os.path.join(dist, name))
    print('dist/  发布目录已更新：index.html + icon.jpg + og.png')


def _similar(a, b):
    """两句中文是否指同一件事（用于剥掉卷导语里重复的问题句）。

    判据：去掉标点与空白后，两句的最长公共子序列覆盖了较短句的
    八成以上——「浪潮把我们带向哪里，个人该投向什么」与
    「浪潮把我们带向哪里，我该投向什么」只差两字，判为同一句；
    真正不同的句子（如「日常怎么干」vs「什么交给智能体」）差得远。
    """
    def norm(s):
        return re.sub(r'[，,。、：:；;！!？?\s·—–]', '', s)
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # 最长公共子序列
    la, lb = len(a), len(b)
    dp = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            dp[i][j] = (dp[i - 1][j - 1] + 1 if a[i - 1] == b[j - 1]
                        else max(dp[i - 1][j], dp[i][j - 1]))
    lcs = dp[la][lb]
    return lcs >= 0.8 * min(la, lb)


def build():
    # 名称表在剥号之前装好：原则是 short / 完整 title，附B 是术语名。
    # 内容层用「完整名称」显式标记路标；构建与校验共用同一份注册表。
    raw_principles = load_all_principles()
    raw_appendix = load_yaml('content/appendix.yaml')
    name2id, name_conflicts = reflinks.build_name_index(
        raw_principles, raw_appendix.get('terms') or [])
    if name_conflicts:
        raise SystemExit('同一名称指向多个条目：%s' % name_conflicts)
    refs.init_names(name2id.keys())

    # 正文里的编号引用在显示层剥掉：读者记不住「方法07」，
    # 括号里只剩编号的整段消失，只剩文字的只留文字。
    # content/ 里的原文不动——check.py 仍按原文校验「编号指得到东西」。
    site = strip_refs(load_yaml('content/site.yaml'))
    volumes = strip_refs(load_yaml('content/volumes.yaml'))
    appendix = strip_refs(raw_appendix)
    principles = strip_refs(raw_principles)

    by_id = {p['id']: p for p in principles}

    # 裸编号 → 站内链接（reflinks）：括号剥不掉的散文编号（「那是方法01
    # 所说的“放”」）转成可点的路标。装入编号映射后 md_inline 才会生效。
    reflinks.init_refs({p['no']: p['id'] for p in principles}, name2id)

    # 每卷的中文序号（第几问）——侧栏与五卷地图共用
    for v in volumes:
        v['cn'] = CN_ORD.get(v.get('ord'), '')
        # 卷描述以「**第N问：本卷的问题**。…」开头（内容层以此自检），
        # 但卷头的「—— 问题」已经说过一遍——渲染时剥掉这个前缀，
        # 否则同一句话在 40px 内出现两次。
        # 用「相似度」而非全等来判定：卷导语里那句问题常与 q 有几个字的
        # 出入（趋势篇的导语写「个人该投向什么」，q 写「我该投向什么」），
        # 全等匹配会漏剥，同一句话仍在卷头出现两次。
        desc = v.get('desc') or ''
        q = v.get('q') or ''
        m = re.match(r'^\*\*(第[一二三四五]问：.{2,40}?)\*\*', desc)
        if m:
            stated = m.group(1).split('：', 1)[-1]
            if q and _similar(stated, q):
                v['desc'] = desc[m.end():].lstrip('。')
        # 卷名拆成「主名 + 副题」：volumes.yaml 的 title 写成
        # 「目标篇 — 为什么这样对待智能体」，卷头整句渲染会在 32px
        # 大标题里塞进一整个从句。拆开后主名是大字，副题是小字。
        # 副题与本卷问题（q）逐字相同时不渲染——卷头的「第N问 · …」
        # 已经说过一遍，两处都印就是同一句话说两遍。
        title = (v.get('title') or '').strip()
        if '—' in title:
            main, _, sub = title.partition('—')
            v['title_main'] = main.strip()
            sub = sub.strip()
            v['title_sub'] = '' if (sub and sub == q) else sub
        else:
            v['title_main'] = title
            v['title_sub'] = ''

    # ---- 每条原则拆「主张层 / 论证层」两段（不再折叠：detail 常显） ----
    # 卡片内的层级靠排版表达：核心句与图示在前，细线（.detail 的
    # border-top）之后是释义 / 实践 / 边界 / 清单，卡底收「相关」。
    # 过去 detail 默认 hidden、由折叠按钮展开；现在 detail 仍然存在
    # （它是「论证层」的结构钩子），只是常显——CSS 不再有 [hidden] 规则。
    for p in principles:
        head, detail = [], []
        for b in p['blocks']:
            (head if b['type'] in VISIBLE_BLOCKS else detail).append(b)
        p['head_blocks'] = head
        p['detail_blocks'] = detail
        p['has_detail'] = bool(detail)

    # ---- 卷 → 原则（按卷内顺序）----
    vol_principles = {v['id']: [] for v in volumes}
    for p in principles:
        vol_principles.setdefault(p['volume'], []).append(p)

    # ---- 计数 ----
    total = len(principles)
    vol_count = {v['id']: len(vol_principles.get(v['id'], [])) for v in volumes}

    # 通读时长派生：howto 文案里的「约 N 分钟」由「条数 × 每条分钟」算出，
    # {read_minutes} 占位符在渲染前替换——增删原则后文案不会静默过期。
    mpc = site.get('howto', {}).get('minutes_per_card')
    if mpc is not None:
        read_minutes = int(round(total * float(mpc) / 5.0) * 5)
        for c in site.get('howto', {}).get('cards', []):
            if isinstance(c.get('exp'), str) and '{read_minutes}' in c['exp']:
                c['exp'] = c['exp'].replace('{read_minutes}', str(read_minutes))

    # 组内计数直接数 g.cards（组的权威定义），不按 group id 全局反查——
    # 反查在两个卷撞了 group id 时会互相污染（同名 id 计数翻倍）。
    group_count = {}
    for v in volumes:
        for g in v['groups']:
            if g['id'] in group_count:
                raise SystemExit('组 id 重复：%s（卷 %s）——组 id 必须全局唯一'
                                 % (g['id'], v['id']))
            group_count[g['id']] = len(g.get('cards', []))

    # ---- hero 统计 / 五卷地图行：改为派生 ----
    site['hero']['stats'] = hero_stats(site, volumes, principles, appendix)

    # ---- hero h1 分色：h1 若按「词 · 词 · 词 · 词 · 词」写成五段，
    #      五段按顺序对应五卷（目标→目标、边界→边界、方法→方法、兜底→兜底、趋势→趋势），
    #      各词染所在卷的颜色——首屏一眼看出这是五卷、且五卷各有其色。
    #      只派生，site.yaml 不新增手写字段（h1 原样保留给 og:title / JSON-LD 用）。
    #      段数对不上五卷的写法不拆分、整行单色。
    #
    #      分段渲染成 **flex 项**：一项 = 「词 + 紧跟的分隔符」，断行只发生在
    #      项与项之间。原来用 inline <i> + white-space:nowrap 拼，词两侧的空格
    #      也包在 nowrap 里，词与词之间就没有断行机会了——1024px 宽时整行
    #      变成一条不可断的原子流，最后一个词「趋势」被挤出视口。 ----
    vol_ids = [v['id'] for v in sorted(
        [v for v in volumes if v['id'] in EXPECTED_VOL_ORDER],
        key=lambda v: v.get('ord') or 0)]
    h1 = (site['hero'].get('h1') or '').strip()
    if h1 and len(vol_ids) == len(EXPECTED_VOL_ORDER):
        parts = re.split(r'([·・•])', h1)
        words = [p.strip() for p in parts if p.strip() not in ('·', '・', '•')]
        seps = [p.strip() for p in parts if p.strip() in ('·', '・', '•')]
        if len(words) == len(vol_ids):
            spans = []
            for wi, word in enumerate(words):
                item = ''
                # 分隔符放在后一个词前面，与该词同组换行：行尾不会留下
                # 孤零零的「·」，行首也不会只有分隔符。
                if wi > 0 and wi - 1 < len(seps):
                    item += '<i class="hs">%s</i>' % seps[wi - 1]
                item += ('<i class="hw" style="--hc:var(--vol-%s)">%s</i>'
                         % (vol_ids[wi], word))
                spans.append('<span class="hitem">%s</span>' % item)
            site['hero']['h1_spans'] = ''.join(spans)

    # ---- 五卷地图（vrows）：整张地图由 volumes.yaml 派生 ----
    # 每行 = 一卷：卷字 / 卷名 / 本卷的问题 / 一句提要 / 条数。
    # 数据全部来自 volumes.yaml（q / chain_desc / short），site.yaml 不另抄。
    vrows = []
    for v in sorted([v for v in volumes if v['id'] != 'apx'],
                    key=lambda v: v.get('ord') or 0):
        vrows.append({
            'vol': v['id'],
            'glyph': v['glyph'],
            'title': v['short'],
            'en': v.get('en', ''),
            'ord': v.get('ord'),
            'cn': CN_ORD.get(v.get('ord'), ''),
            'q': v.get('q', ''),
            'desc': v.get('chain_desc', ''),
            'count': vol_count.get(v['id'], 0),
        })
    site['volmap']['vrows'] = vrows

    # ---- 无结果面板的建议词：从各卷第一张卡的标题派生 ----
    # 写死「野心 · 验证 · Token · 验收」会在改稿后指向空结果——
    # 标题词搜索必命中，永远跟着内容走。每卷取首卡标题里第一个
    # ≥2 字的连续中文段，五卷各一，取前四。
    suggestions = []
    for v in sorted([v for v in volumes if v['id'] != 'apx'],
                    key=lambda v: v.get('ord') or 0):
        first_card_id = (v['groups'][0].get('cards') or [None])[0] if v['groups'] else None
        p = by_id.get(first_card_id) if first_card_id else None
        if not p:
            continue
        m = re.search(r'[一-鿿]{2,}', p.get('title') or '')
        if m and m.group(0) not in suggestions:
            suggestions.append(m.group(0))
    site['no_hit'] = {'suggestions': suggestions[:4]}

    # ---- 页序列（书卷模式的权威定义）----
    # 一页 = 一卷（或序 / 附录），页内连续滚动：
    #   序（主张 + 五卷地图 + 读法 + 总表）→ 目标 → 边界 → 方法 → 兜底 → 趋势 → 附录
    # prev/next 由序列现算；侧栏与页脚都从这里派生。
    # 搜索时会退出分页（连续视图），因此锚点跳转仍全部可用。
    pages = []
    pages.append({'id': 'pg-hero', 'anchor': 'hero', 'kind': 'hero',
                  'label': '核心主张', 'crumb': '序', 'title': '序 · 核心主张'})
    for v in volumes:
        if v['id'] == 'apx':
            continue
        pages.append({
            'id': 'pg-vol-%s' % v['id'],
            'anchor': 'vol-%s' % v['id'],
            'kind': 'vol',
            'vol': v['id'],
            'glyph': v['glyph'],
            'label': v['short'],
            'crumb': '%s · %s' % (v['glyph'], v['short']),
            'title': '%s · %s' % (v['glyph'], v['short']),
            'first_card': (v['groups'][0].get('cards') or [None])[0] if v['groups'] else None,
        })
    apx_groups = (site.get('appendix', {}).get('groups') or [])
    pages.append({
        'id': 'pg-apx', 'anchor': 'vol-apx', 'kind': 'apx',
        'label': '附录 · 速查', 'crumb': '附 · 速查', 'title': '附录 · 速查',
        'groups': apx_groups,
    })
    for i, pg in enumerate(pages):
        pg['n'] = i + 1
        pg['prev'] = pages[i - 1] if i else None
        pg['next'] = pages[i + 1] if i + 1 < len(pages) else None
    site['pages'] = pages

    # ---- 侧栏 ----
    # 序 + 五卷 + 附录，每卷一条页链接；子项是卷内各组的锚点（页内跳转）。
    CN_GRP = {1: '一', 2: '二', 3: '三', 4: '四', 5: '五', 6: '六', 7: '七'}
    sidebar = []
    sidebar.append({'href': '#hero', 'text': '核心主张', 'nc': None,
                    'page': 'pg-hero', 'total': total})
    # 总表是序页内的一节
    sidebar.append({'href': '#index', 'text': '原则总表', 'nc': None,
                    'page': 'pg-hero'})
    for v in volumes:
        if v['id'] == 'apx':
            continue
        pg_id = 'pg-vol-%s' % v['id']
        items = []
        for gi, g in enumerate(v['groups']):
            items.append({
                'href': '#' + g['id'],
                'no': CN_GRP.get(gi + 1, str(gi + 1)),
                'text': g['name'],
                'desc': g.get('desc', ''),
                'count': len(g.get('cards', [])),
                'page': pg_id,
            })
        sidebar.append({
            'group': True,
            'id': v['id'],
            'glyph': v['glyph'],
            'ord': CN_ORD.get(v.get('ord'), ''),
            'name': v['glyph'],
            'title': v['short'],
            'q': v.get('q', ''),
            'count': vol_count.get(v['id'], 0),
            'unit': '条',
            'page': pg_id,
            # 卷首锚点：一级标题用它跳转（点卷名回到该卷开头）
            'head_href': '#vol-%s' % v['id'],
            'items': items,
        })
    apx_items = site.get('appendix', {}).get('groups') or []
    apx_counts = {s['href']: s['num'] for s in site['hero']['stats'] if s.get('href')}
    sidebar.append({
        'group': True,
        'id': 'apx',
        'glyph': '附',
        'ord': '',
        'name': '附录',
        'title': '附录速查',
        'q': '金句、术语、提示词与依据',
        'count': len(apx_items),
        'unit': '组',
        'page': 'pg-apx',
        'head_href': '#vol-apx',
        'items': [{'href': g['href'], 'no': g['no'], 'text': g['text'],
                   'count': apx_counts.get(g['href'], ''), 'page': 'pg-apx'}
                  for g in apx_items],
    })
    site['sidebar'] = sidebar

    # ---- 金句卡：refs（如「目标05」）解析成原则锚点，让「见 目标05」可点 ----
    no_to_id = {p['no']: p['id'] for p in principles}
    for q in appendix['quotes']:
        links = []
        for ref in q.get('refs', []):
            pid = no_to_id.get(ref)
            if pid:
                links.append({'no': ref, 'href': '#' + pid})
            else:
                links.append({'no': ref, 'href': None})
        q['ref_links'] = links

    # ---- 附D 出处：tags（支撑哪些原则）同样解析成锚点 ----
    # 原则 → 附D 早就能按（reflinks 认「附D」），但附D → 原则原是死文本：
    # 读者在出处清单里看到「目标08」，没法跳回那张卡，等于挂靠只通了一半。
    # 附D 的 tags 是作者写的编号，与 check.py 11b 校验的同一份字段——
    # 解析成链接不会改变内容层，只改显示层。
    # ru_html 里的「 · 」分隔符在栏窄时折行，「·」会孤悬在下一行行首
    # （实测某条出处的链接间隔符与「NIST AI 600-1 · 生成式…」的
    # 链接内文字各折出一次，2026-12-03）。两类同治：把「·」与它**前面**
    # 的空格绑成 nbsp，**后面**的空格保持可断——折行永远落在「·」之后，
    # 第二行以词或链接开头，行首不再出现「·」。转换只在显示层：
    # content/appendix.yaml 原文不动。
    _RU_SEP_RE = re.compile(r' · ')

    def _bind_ru_sep(html):
        return _RU_SEP_RE.sub('&nbsp;· ', html)

    for r in appendix['refs']:
        r['tag_links'] = [
            {'no': t, 'href': ('#' + no_to_id[t]) if t in no_to_id else None}
            for t in (r.get('tags') or [])
        ]
        if r.get('ru_html'):
            r['ru_html'] = _bind_ru_sep(r['ru_html'])

    # ---- 原则总表 ----
    # 总表卷标题分两段：卷名（醒目）与副标题「· 为什么」（弱化），
    # 副标题由卷的 tag 派生。原先两段拼成一串「目标篇 · 为什么」
    # 塞在同一个字号里，卷名与副题抢同一份视觉重量。
    idx_vols = []
    group_name = {g['id']: g['name'] for v in volumes for g in v['groups']}
    for v in volumes:
        if v['id'] == 'apx':
            continue
        rows = []
        for p in vol_principles.get(v['id'], []):
            rows.append({
                'id': p['id'],
                # 总表按卷分组、卷头已写明「目标篇 · 为什么」，
                # 行内再写一遍卷前缀是重复信息，还把编号列撑到 52px
                # （两字编号后零余量）。行内只留卷内序号，
                # 完整编号「目标01」在原则卡徽章与复制链接里保留。
                'no': re.sub(r'^[^\d]+', '', p['no']),
                'title': p['short'],
                'summary': p['summary'],
                'group': group_name.get(p.get('group'), ''),
            })
        idx_vols.append({
            'id': v['id'],
            'glyph': v['glyph'],
            'title': v['short'],
            'tag': v.get('tag', ''),
            'count': vol_count.get(v['id'], 0),
            'rows': rows,
        })

    # ---- 组装渲染上下文 ----
    # 「内容校订」年月 = 构建时刻（模板里的 {revised} 占位符）。
    today = datetime.date.today()
    revised = '%d 年 %d 月' % (today.year, today.month)
    # JSON-LD 的 dateModified 要 ISO 形状（schema.org 校验器与搜索引擎都按它解析）
    revised_iso = today.isoformat()
    ctx = {
        'revised': revised,
        'revised_iso': revised_iso,
        'icon': _icon_uri(),
        'site': site,
        'volumes': volumes,
        'by_id': by_id,
        'appendix': appendix,
        'pages': pages,
        'idx_vols': idx_vols,
        'total': total,
        'vol_count': vol_count,
        'group_count': group_count,
        'md_inline': lambda s: Markup(md_inline(s)),
        'render_block': lambda b: Markup(render_block(b)),
        'css': Markup('\n'.join(read('src/styles/' + f).rstrip('\n')
                                for f in CSS_ORDER)),
        'js': Markup('\n'.join(read('src/scripts/' + f).rstrip('\n')
                               for f in JS_ORDER if f != THEME_JS)),
        'theme_js': Markup(read('src/scripts/' + THEME_JS).rstrip('\n')),
    }

    env = Environment(
        loader=FileSystemLoader(TPL_DIR),
        autoescape=select_autoescape(default=True),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    # 自动转义：模板里的纯文本字段（标题、摘要、描述）一律转义，
    # 只有明确是 HTML 的地方（md 渲染、块渲染、附D 的手写 HTML）才标 safe。
    env.filters['md'] = lambda s: Markup(md_inline(s))
    # reflink 接收纯文本：先转义，再插入构建器生成的 <a>。
    # 附D 的 body_html 已是受控 HTML，走独立过滤器，避免把既有标签转义掉。
    env.filters['reflink'] = lambda s: Markup(
        reflinks.link_refs(str(escape(s or ''))))
    env.filters['reflink_html'] = lambda s: Markup(reflinks.link_refs(s or ''))
    env.globals['render_block'] = lambda b: Markup(render_block(b))

    tpl = env.get_template('page.html.j2')
    html = tpl.render(**ctx)

    # dist/ 是唯一产物目录：原子写 HTML，并复制 favicon 与分享图，
    # 避免只上传 HTML、漏传图片。
    sync_dist(html)

    print('dist/index.html  %d 行  %d KB'
          % (html.count('\n') + 1, len(html.encode('utf-8')) // 1024))


if __name__ == '__main__':
    build()
