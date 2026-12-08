"""构建：content/ → dist/（index.html + 图片资产）。

派生（不存内容，只算出来）：
- 侧栏（按卷 / 小节）
- 原则总表
- 所有计数（原则条数 / 各卷 / 各小节 / 附录——一律现算，不写死）
- hero 统计、五卷地图行与无结果面板的建议词
- 通读时长（howto 文案的 {read_minutes}）与「内容校订」年月
"""
import base64
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from console import setup, repo_root

setup()

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

import i18n
from derive import EXPECTED_VOL_ORDER, hero_stats, write_atomic
from render.blocks import md_inline, render_block
from render.content import load_all_principles, load_yaml, read
from render.refs import strip_refs
from render import bilingual
from render import refs
from render import reflinks

ROOT = repo_root()

TPL_DIR = os.path.join(ROOT, 'src', 'templates')
CSS_ORDER = [
    'tokens.css', 'base.css', 'topbar.css', 'layout.css', 'hero.css',
    'volume.css', 'cards.css', 'blocks.css', 'appendix.css', 'index.css',
    'search.css', 'pager.css', 'responsive.css', 'i18n.css', 'print.css',
]
JS_ORDER = [
    'i18n.js', 'theme.js', 'motion.js', 'progress.js', 'nav.js', 'toast.js',
    'clipboard.js', 'sidebar.js', 'pager.js', 'search.js',
]
# 首帧之前要在 <head> 里跑的两件：界面文案函数 t()（theme.js 绑按钮时要用）
# 与主题初始化（否则存过亮色的用户首载会闪黑屏）。排在 <style> 之后——
# applyTheme 现读 --bg 改写 theme-color meta，样式表未解析时取不到计算值，
# 改写会静默跳过；其余脚本操作 DOM，放 body 末尾。
HEAD_JS = ('i18n.js', 'theme.js')

# 卡片两层的划分：主张层（默认可见）与论证层（.detail，常显）。
# 过去论证层默认 hidden、由折叠按钮展开（VISIBLE_BLOCKS 决定归属）；
# 现在两层都渲染，归属只决定排版位置——细线之上是主张，之下是论证。
VISIBLE_BLOCKS = {'core', 'spectrum', 'formula', 'ratio', 'steps', 'plan', 'map'}
# 对照页里只取中文那份的键：计数单位（「8 条」）两版的数字一样，译出来
# 只是多印一行。
ZH_ONLY = {'unit', 'unit_one'}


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


def sync_dist(html, lang=i18n.DEFAULT_LANG):
    """把页面和它引用的本地图片收拢到 dist/，供整目录上传。

    dist/ 是唯一的构建产物目录，也是本地预览与验证的站点根；根目录
    不再保留 index.html 副本。只写 HTML 会让 favicon 与 og.png 在线上
    404，因此缺任一资产都应让构建失败，而不是生成不完整的发布目录。

    中文页是 dist/index.html，资产与它同级；英文页是 dist/en/index.html，
    对照页是 dist/zh-en/index.html。两页都在子目录里，图标按 ../icon.jpg
    引用根目录那一份，分享图用绝对地址，所以它们不复制资产——上传整个
    dist/ 时两边都在。
    """
    dist = os.path.join(ROOT, 'dist')
    assets = os.path.join(ROOT, 'src', 'assets')
    names = ('icon.jpg', 'og.png')
    for name in names:
        src = os.path.join(assets, name)
        if not os.path.isfile(src):
            raise FileNotFoundError('发布缺少资产：%s' % src)
    en_og = os.path.join(assets, 'og-en.png')
    if lang == 'en' and not os.path.isfile(en_og):
        raise FileNotFoundError('英文发布缺少分享图：%s' % en_og)
    write_atomic(os.path.join(ROOT, i18n.config(lang)['out']), html)
    # 图标由各版共用；只构建子目录里的页时也要补上根目录这一份，
    # 否则 ../icon.jpg 404。
    for name in names:
        _copy_atomic(os.path.join(assets, name), os.path.join(dist, name))
    if lang == i18n.DEFAULT_LANG:
        print('dist/  发布目录已更新：index.html + icon.jpg + og.png')
    elif lang == 'en':
        # 英文页有自己的分享图；HTML 里用绝对地址 /en/og.png。
        _copy_atomic(en_og, os.path.join(dist, 'en', 'og.png'))
        print('dist/en/  发布目录已更新：index.html + og.png（根目录图标已同步）')
    else:
        # 对照页的分享图用中文那一张的绝对地址，不另出图。
        print('dist/zh-en/  发布目录已更新：index.html（根目录图标已同步）')


def content_revised(paths='content'):
    """「内容校订」日期：该版内容最后一次改动的那天，不是构建那天。

    用构建时刻当校订日期有个漏洞：内容一个字没动，只是重新构建或重新
    发布一次，页脚与 JSON-LD 的 dateModified 就跟着往前走，页面等于
    谎报了一次校订。这里取该版内容路径最近一次提交的日期；工作区里它
    还有没提交的改动（正在改稿）时取当天；拿不到 git（导出的源码包、
    没装 git）时退回当天。

    paths 可以是单个路径或路径规格列表。中文页必须排除 content/en/：
    否则只改英文稿，中文页的校订日期也会跟着走。
    """
    if isinstance(paths, str):
        paths = [paths]
    today = datetime.date.today()

    def git(*args):
        return subprocess.run(['git', *args], cwd=ROOT, capture_output=True,
                              text=True, encoding='utf-8', errors='replace',
                              timeout=10)

    try:
        # 有未提交改动（含新加的卡）：这次构建就是校订
        if git('status', '--porcelain', '--', *paths).stdout.strip():
            return today
        out = git('log', '-1', '--format=%cs', '--', *paths).stdout.strip()
        if out:
            return datetime.date.fromisoformat(out.splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return today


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


def prepare(lang):
    """派生一版页面的全部数据（渲染上下文），不写文件。

    中文读 content/，英文读 content/en/；界面文案取自 content/ui.yaml。
    对照页由 build() 把中、英两份上下文配成一份（pair_contexts）。
    """
    cfg = i18n.config(lang)
    ui = i18n.ui_strings(lang)
    cdir = cfg['content']

    def unit_text(n, key):
        """计数单位的单复数：英文 1 item / 2 items；中文两种同形。"""
        try:
            singular = int(n) == 1
        except (TypeError, ValueError):
            singular = False
        return (ui.get(key + '_one') if singular else None) or ui[key]

    # 名称表在剥号之前装好：原则是 short / 完整 title，附B 是术语名。
    # 内容层用「完整名称」显式标记路标；构建与校验共用同一份注册表。
    raw_principles = load_all_principles(i18n.principles_dir(lang))
    raw_appendix = load_yaml(cdir + '/appendix.yaml')
    name2id, name_conflicts = reflinks.build_name_index(
        raw_principles, raw_appendix.get('terms') or [])
    if name_conflicts:
        raise SystemExit('同一名称指向多个条目：%s' % name_conflicts)
    refs.init_names(name2id.keys())

    # 正文里的编号引用在显示层剥掉：读者记不住「方法07」，
    # 括号里只剩编号的整段消失，只剩文字的只留文字。
    # content/ 里的原文不动——check.py 仍按原文校验「编号指得到东西」。
    site = strip_refs(load_yaml(cdir + '/site.yaml'), lang)
    volumes = strip_refs(load_yaml(cdir + '/volumes.yaml'), lang)
    appendix = strip_refs(raw_appendix, lang)
    principles = strip_refs(raw_principles, lang)

    by_id = {p['id']: p for p in principles}

    # 裸编号 → 站内链接（reflinks）：括号剥不掉的散文编号（「那是方法01
    # 所说的“放”」）转成可点的路标。装入编号映射后 md_inline 才会生效。
    reflinks.init_refs({p['no']: p['id'] for p in principles}, name2id, lang)

    # 每卷的序号（第几问）——侧栏与五卷地图共用
    for v in volumes:
        v['cn'] = cfg['ordinals'].get(v.get('ord'), '')
        # 卷描述以「**第N问：本卷的问题**。…」开头（内容层以此自检），
        # 但卷头的「—— 问题」已经说过一遍——渲染时剥掉这个前缀，
        # 否则同一句话在 40px 内出现两次。
        # 用「相似度」而非全等来判定：卷导语里那句问题常与 q 有几个字的
        # 出入（趋势篇的导语写「个人该投向什么」，q 写「我该投向什么」），
        # 全等匹配会漏剥，同一句话仍在卷头出现两次。
        # 英文卷描述不带这个前缀，不走这一段。
        desc = v.get('desc') or ''
        q = v.get('q') or ''
        m = re.match(r'^\*\*(第[一二三四五]问：.{2,40}?)\*\*', desc) if lang == 'zh' else None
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
                    item += '<i class="hs">%s</i>' % escape(seps[wi - 1])
                # 词来自 site.yaml 的 h1，要进 HTML：一律转义，
                # 免得标题里出现 & 或 < 时把标签结构撑破。
                item += ('<i class="hw" style="--hc:var(--vol-%s)">%s</i>'
                         % (vol_ids[wi], escape(word)))
                spans.append('<span class="hitem">%s</span>' % item)
            # Markup：它是要原样进 HTML 的片段（模板里 {{ … | safe }}），
            # 标成受控 HTML 之后，对照页的配对才不会把里面的标签转义掉。
            site['hero']['h1_spans'] = Markup(''.join(spans))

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
            'cn': cfg['ordinals'].get(v.get('ord'), ''),
            'q': v.get('q', ''),
            'desc': v.get('chain_desc', ''),
            'count': vol_count.get(v['id'], 0),
        })
    site['volmap']['vrows'] = vrows

    # ---- 无结果面板的建议词 ----
    # site.yaml 写了就用手写的那份（check.py 保证每个词都搜得到）；
    # 没写才从各卷第一张卡的标题派生——标题词搜索必命中，永远跟着
    # 内容走。每卷取首卡标题里第一个 ≥2 字的连续中文段，五卷各一，取前四。
    suggestions = [w for w in (site.get('no_hit') or {}).get('suggestions') or []
                   if w]
    if not suggestions:
        for v in sorted([v for v in volumes if v['id'] != 'apx'],
                        key=lambda v: v.get('ord') or 0):
            first_card_id = (v['groups'][0].get('cards') or [None])[0] if v['groups'] else None
            p = by_id.get(first_card_id) if first_card_id else None
            if not p:
                continue
            m = re.search(r'[一-鿿]{2,}', p.get('title') or '')
            if m and m.group(0) not in suggestions:
                suggestions.append(m.group(0))
    site['no_hit'] = {'suggestions': suggestions[:6]}

    # ---- 侧栏 ----
    # 序 + 五卷 + 附录，每卷一条页链接；子项是卷内各组的锚点（页内跳转）。
    CN_GRP = cfg['group_ordinals']
    sidebar = []
    sidebar.append({'href': '#hero', 'text': ui['core_claim'], 'nc': None,
                    'page': 'pg-hero', 'total': total})
    # 总表是序页内的一节
    sidebar.append({'href': '#index', 'text': ui['index_title'], 'nc': None,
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
            'ord': cfg['ordinals'].get(v.get('ord'), ''),
            'name': v['glyph'],
            'title': v['short'],
            'q': v.get('q', ''),
            'count': vol_count.get(v['id'], 0),
            'unit': unit_text(vol_count.get(v['id'], 0), 'unit_items'),
            'page': pg_id,
            # 卷首锚点：一级标题用它跳转（点卷名回到该卷开头）
            'head_href': '#vol-%s' % v['id'],
            'items': items,
        })
    apx_items = site.get('appendix', {}).get('groups') or []
    # 侧栏的编号格只有 24px 宽：中文写「附A」，英文的 Appendix A 放不下，只放字母
    apx_no = (lambda s: s[-1]) if lang == 'en' else (lambda s: s)
    apx_counts = {s['href']: s['num'] for s in site['hero']['stats'] if s.get('href')}
    sidebar.append({
        'group': True,
        'id': 'apx',
        'glyph': cfg['apx_glyph'],
        'ord': '',
        'name': ui['apx_name'],
        'title': ui['apx_title'],
        'q': ui['apx_q'],
        'count': len(apx_items),
        'unit': unit_text(len(apx_items), 'unit_groups'),
        'page': 'pg-apx',
        'head_href': '#vol-apx',
        'items': [{'href': g['href'], 'no': apx_no(g['no']), 'text': g['text'],
                   'count': apx_counts.get(g['href'], ''), 'page': 'pg-apx'}
                  for g in apx_items],
    })
    # ---- 侧栏：末页「关于我」 ----
    # 一组一条：组标题（关于我）跳到该页开头，组内条目（作者）跳到那张卡。
    # 条目上的计数是这一组里的卡片数——侧栏与正文的条数对不上是读者
    # 最早发现的错，所以计数一律由内容层派生，不在这里写死。
    about = site.get('about') or {}
    about_cards = about.get('cards') or []
    if about_cards:
        sidebar.append({
            'group': True,
            'id': 'about',
            'glyph': ui['about_glyph'],
            'ord': '',
            'name': ui['about_name'],
            'title': ui['about_name'],
            'q': ui['about_q'],
            'count': len(about_cards),
            'unit': unit_text(len(about_cards), 'unit_items'),
            'page': 'pg-about',
            'head_href': '#vol-about',
            'items': [{'href': '#' + (about.get('group_id') or 'about-group'),
                       'no': ui['about_glyph'],
                       'text': about.get('name', ''),
                       'count': len(about_cards),
                       'page': 'pg-about'}],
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
            # Markup：同 h1_spans，这段是手写 HTML，模板里按 safe 输出。
            r['ru_html'] = Markup(_bind_ru_sep(r['ru_html']))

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
    # 「内容校订」年月 = 内容层最后一次改动的时间（模板里的 {revised} 占位符）。
    # ui.yaml 同时含两种语言，不计入任一版的「内容校订」日期；
    # 否则只改英文界面文案也会刷新中文页脚，反之亦然。
    revised_paths = (['content/en', ':(exclude)content/ui.yaml'] if lang == 'en'
                     else ['content', ':(exclude)content/en',
                           ':(exclude)content/ui.yaml'])
    today = content_revised(revised_paths)
    revised = cfg['revised'](today)
    # JSON-LD 的 dateModified 要 ISO 形状（schema.org 校验器与搜索引擎都按它解析）
    revised_iso = today.isoformat()
    ctx = {
        'revised': revised,
        'revised_iso': revised_iso,
        'revised_date': today,
        'icon': _icon_uri(),
        # 语言相关：界面文案、语言口径、三档语言入口
        'ui': ui,
        # 正文与目录里给人读的字：单语版就是 ui 本身，对照页换成中英
        # 两行的那份（模板里写作 bi_ui）。
        'bi_ui': ui,
        'L': cfg,
        'alt': i18n.lang_next(lang),
        'asset_base': cfg['asset_base'],
        'ui_json': Markup(i18n.ui_json(lang)),
        'about': ui['jsonld_about'].replace('{total}', str(total)),
        'hreflang': [('zh-CN', i18n.SITE_URLS['zh']),
                     ('en', i18n.SITE_URLS['en'])],
        'site': site,
        'volumes': volumes,
        'by_id': by_id,
        'appendix': appendix,
        # 卷 id → 卷定义：附录分组标题与页脚导航按它派生，
        # 模板里不再各抄一份「目标/边界/方法/兜底/趋势」的对照表。
        'vol_meta': {v['id']: v for v in volumes},
        'idx_vols': idx_vols,
        'total': total,
        'vol_count': vol_count,
        'group_count': group_count,
        'render_block': lambda b: Markup(render_block(b)),
        'unit': unit_text,
        # 转链表的快照：对照页渲染时要在中英两份之间来回切。
        'ref_state': reflinks.snapshot(),
        'css': Markup('\n'.join(read('src/styles/' + f).rstrip('\n')
                                for f in CSS_ORDER)),
        'js': Markup('\n'.join(read('src/scripts/' + f).rstrip('\n')
                               for f in JS_ORDER if f not in HEAD_JS)),
        'theme_js': Markup('\n'.join(read('src/scripts/' + f).rstrip('\n')
                                     for f in HEAD_JS)),
    }
    return ctx


def _render_block_pair(unit, langs):
    """对照页的一个卡内块：中文一栏、英文一栏（见 render/bilingual.py）。"""
    def column(blocks, lang):
        if not blocks:
            return ''
        if isinstance(blocks, dict):
            blocks = [blocks]
        with langs.use(lang):
            return ''.join(render_block(b) for b in blocks)

    cols = []
    for cls, lang, blocks in (('bi-zh', 'zh-CN', unit.zh), ('bi-en', 'en', unit.en)):
        html = column(blocks, 'zh' if lang == 'zh-CN' else 'en')
        if html:
            cols.append('<div class="%s" lang="%s">%s</div>' % (cls, lang, html))
    return Markup('<div class="bi bi-b">%s</div>' % ''.join(cols))


def pair_contexts(zh, en):
    """把中、英两份上下文合成对照页的一份。

    模板、样式、脚本都只写一套：两版结构相同，逐层配对后同一位置的
    文字变成一个 Bi（中英两行），模板照常 {{ x }}。界面文案分两份：
    顶栏、按钮、属性与脚本提示用中文那份（ui），正文与目录里给人读的
    字用中英两行的那份（bi_ui）。
    """
    langs = bilingual.Langs(zh['ref_state'], en['ref_state'])
    ctx = dict(zh)
    ctx['L'] = dict(zh['L'], bilingual=True)
    # 对照页与英文页同在子目录，不能沿用中文上下文的空 asset_base；
    # 否则 favicon 会指向 zh-en/icon.jpg。
    ctx['asset_base'] = i18n.config('both')['asset_base']
    ctx['bi_ui'] = bilingual.pair(zh['ui'], en['ui'])
    ctx['alt'] = i18n.lang_next('both')
    ctx['bi_langs'] = langs
    ctx['render_block'] = lambda unit: _render_block_pair(unit, langs)

    site = bilingual.pair(zh['site'], en['site'], zh_only=ZH_ONLY)
    # 页头元信息用中文那份：对照页是中文为主、英文并列，描述与分享卡
    # 只报中文；规范地址指向它自己，分享图沿用中文那一张。
    meta = dict(zh['site']['meta'])
    meta['og_url'] = i18n.SITE_URLS['both']
    meta['og_image'] = i18n.SITE_URLS['zh'] + 'og.png'
    # JSON-LD 的 inLanguage：这一页两种语言都有
    meta['in_language'] = ['zh-CN', 'en']
    site['meta'] = meta
    ctx['site'] = site

    volumes = bilingual.pair(zh['volumes'], en['volumes'])
    ctx['volumes'] = volumes
    ctx['vol_meta'] = {v['id']: v for v in volumes}
    ctx['by_id'] = {pid: bilingual.pair_principle(p, en['by_id'].get(pid), VISIBLE_BLOCKS)
                    for pid, p in zh['by_id'].items()}
    ctx['appendix'] = bilingual.pair(zh['appendix'], en['appendix'])
    ctx['idx_vols'] = bilingual.pair(zh['idx_vols'], en['idx_vols'])

    # 「内容校订」取两版里较新的那个日期
    today = max(zh['revised_date'], en['revised_date'])
    ctx['revised_date'] = today
    ctx['revised'] = zh['L']['revised'](today)
    ctx['revised_iso'] = today.isoformat()
    return ctx


def render(ctx):
    """把一份上下文渲染成整页 HTML。"""
    env = Environment(
        loader=FileSystemLoader(TPL_DIR),
        autoescape=select_autoescape(default=True),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    # 自动转义：模板里的纯文本字段（标题、摘要、描述）一律转义，
    # 只有明确是 HTML 的地方（md 渲染、块渲染、附D 的手写 HTML）才标 safe。
    def md(s):
        return Markup(md_inline(s))

    # reflink 接收纯文本：先转义，再插入构建器生成的 <a>。
    # 附D 的 body_html 已是受控 HTML，走独立过滤器，避免把既有标签转义掉。
    def reflink(s):
        return Markup(reflinks.link_refs(str(escape(s or ''))))

    def reflink_html(s):
        return Markup(reflinks.link_refs(s or ''))

    # 放进 title 属性等纯文本位置的路标：去掉 [[ ]]，只留名称（中文的「」原样保留）
    def plain(s):
        return re.sub(r'\[\[([^\[\]\n]{1,80})\]\]', r'\1', s or '')

    env.filters['md'] = md
    env.filters['reflink'] = reflink
    env.filters['reflink_html'] = reflink_html
    env.filters['plain'] = plain
    env.filters['cat'] = bilingual.cat
    env.filters['pick'] = bilingual.pick
    langs = ctx.get('bi_langs')
    if langs:
        # 对照页：两行各按本语言的转链表算；属性位置取「中文 / English」，
        # 但 [[Name]] 这类路标语法仍要先去掉，不能把方括号带进 title。
        env.filters['md'] = langs.each(md)
        env.filters['reflink'] = langs.each(reflink)
        env.filters['reflink_html'] = langs.each(reflink_html)

        def plain_bi(s):
            if isinstance(s, bilingual.Bi):
                return ' / '.join(plain(p) for p in (s.zh, s.en) if p)
            return plain(s)

        env.filters['plain'] = plain_bi
        env.filters['replace'] = bilingual.replace
    env.globals['render_block'] = ctx['render_block']
    env.globals['unit'] = ctx['unit']

    return env.get_template('page.html.j2').render(**ctx)


def build(lang=i18n.DEFAULT_LANG):
    """渲染一版页面：中文（缺省）→ dist/index.html，英文 → dist/en/index.html，
    中英对照 → dist/zh-en/index.html。

    三版走同一条管线：单语版直接渲染 prepare() 的结果；对照页把中、英
    两份配成一份（pair_contexts）再渲染。
    """
    if lang == 'both':
        # 英文先派生、中文后派生：全局的转链表最后停在中文那份上，对照页
        # 里两版相同的普通字符串（卷的英文标签等）按中文的形状转链。
        en_ctx = prepare('en')
        zh_ctx = prepare('zh')
        ctx = pair_contexts(zh_ctx, en_ctx)
    else:
        ctx = prepare(lang)
    html = render(ctx)

    # dist/ 是唯一产物目录：原子写 HTML，并复制 favicon 与分享图，
    # 避免只上传 HTML、漏传图片。
    sync_dist(html, lang)

    print('%s  %d 行  %d KB'
          % (i18n.config(lang)['out'], html.count('\n') + 1,
             len(html.encode('utf-8')) // 1024))


if __name__ == '__main__':
    if '--both' in sys.argv:
        build('both')
    else:
        build('en' if '--en' in sys.argv else i18n.DEFAULT_LANG)
