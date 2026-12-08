"""内容层校验：id 唯一、引用存在、计数自洽、编号与 id 一致。

构建前运行；任何错误都会让构建失败。
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from console import setup

setup()

import i18n
from derive import EXPECTED_VOL_ORDER, STAT_SOURCES
from derive import page_ids as derive_page_ids
from render.content import load_all_principles, load_yaml, read
from render.reflinks import (APX_ANCHORS as APX_ANCHOR_BY_LETTER, NUM,
                             SERIES_RE, VOL, build_name_index)
# 块类型表与 gap / 颜色白名单：与渲染器同一份，不在这里另抄一遍
from render.blocks import FORMULA_PART_TYPES, RENDERERS, _COLOR_RE, _GAP_RE

# 词表与卷前缀只写在 i18n 里（config('zh') 不读英文内容，中文校验不依赖
# 英文稿）：标签、提示词槽位、出处类型、时效格式原先在这里各抄一份，
# 改词表要改两处，漏一处就出现「构建认这个词、校验不认」。
ZH = i18n.config('zh')
VOL_PREFIX = i18n.ZH_VOL_PREFIX
# 卷 id → 卡片 id 的前缀字母：q01 必须挂在兜底篇（qi）
VOL_ID_PREFIX = {'dao': 'd', 'fa': 'f', 'shu': 's', 'qi': 'q', 'shi': 't'}
# 附录组的字母写法 ↔ 锚点：正文里常写「附D」，模板里是 #apx-src。
# 映射只有一份（reflinks.py）：构建转链与这里的校验用的是同一张表。
APX_GROUP_BY_LETTER = dict(APX_ANCHOR_BY_LETTER)
APX_ANCHORS = set(APX_GROUP_BY_LETTER.values())
# evi / aside 的标签词表：只允许这三种，避免标签语义漂移
EVI_LABELS = set(ZH['labels'])
# 附C 每个提示词必须包含的固定槽位
PROMPT_SLOTS = ZH['slots']


def main():
    errors = []
    warnings = []

    principles = load_all_principles()
    volumes = load_yaml('content/volumes.yaml')
    appendix = load_yaml('content/appendix.yaml')
    site = load_yaml('content/site.yaml')

    # 必填字段缺了先补空串：后面的检查都按 p['id'] / v['groups'] 直接取，
    # 缺一个字段不该让校验器自己抛 KeyError（1a / 4a 会把它报成错误）。
    for p in principles:
        for key in ('id', 'no', 'title', 'short', 'summary', 'volume', 'group'):
            if p.get(key) is None:
                p[key] = ''
    for v in volumes:
        for key in ('id', 'glyph', 'short', 'title'):
            if v.get(key) is None:
                v[key] = ''
        if v.get('groups') is None:
            v['groups'] = []

    by_id = {p['id']: p for p in principles}
    # 编号 → id：「目标01」与「d01」互转，术语表 / 附录 / 正文引用都走它
    no_to_id = {p['no']: p['id'] for p in principles}
    # 「完整名称」路标与构建共用注册表；有歧义的名字绝不猜一个目标。
    name_to_id, name_conflicts = build_name_index(
        principles, appendix.get('terms') or [])
    for name, targets in name_conflicts:
        errors.append('名称「%s」同时指向多个条目：%s——请改用唯一名称'
                      % (name, ' / '.join(targets)))

    # 1. id 唯一
    ids = [p['id'] for p in principles]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        errors.append('重复的 id: %s' % ', '.join(sorted(dup)))

    # 1a. frontmatter 必填字段。缺了不会报「哪张卡缺什么」，只会在渲染时
    #     抛 KeyError，或把空值印到页面上——这里先拦下。
    for p in principles:
        for key in ('id', 'no', 'title', 'short', 'summary', 'volume', 'group'):
            if not str(p[key]).strip():
                errors.append('%s 缺少 frontmatter 字段 %s（必填）'
                              % (p['id'] or '（无 id）', key))

    # 1b. 废除字段不再出现：nav 曾是侧栏导航名（现由 short 承担），
    #     无任何消费者——写它只会让人以为改它有效。发现即报，防回潮。
    for p in principles:
        if 'nav' in p:
            errors.append('%s 的 frontmatter 仍有 nav 字段（已废除，删掉——'
                          '侧栏与总表用 short，卡头用 title）' % p['id'])

    # 1c. 文件名 = id：d01 的卡片必须叫 d01.md。这是硬约定——check 11c/11d
    #     与 probe_align 都按 id 直读文件，文件名一漂那几处就会找错对象。
    for fn in sorted(os.listdir(os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'content', 'principles'))):
        if fn.endswith('.md') and fn[:-3] not in by_id:
            errors.append('principles/%s 的文件名不是任何卡片的 id（文件名须=id）' % fn)

    # 2. 编号与 id 一致（id 前缀 <-> 卷前缀 <-> 编号三者互相钉死）
    for p in principles:
        if len(p['id']) < 2 or p['id'][0] not in 'dfsqt':
            errors.append('%s: id 前缀非法（须为 d/f/s/q/t + 两位数字）' % p['id'])
            continue
        if not re.fullmatch(r'[dfstq]\d{2}', p['id']):
            errors.append('%s: id 须为前缀 + 两位数字（如 d01）' % p['id'])
            continue
        if not p['no'].endswith(p['id'][1:]):
            errors.append('%s: 编号 %s 与 id 不符' % (p['id'], p['no']))
        if p['volume'] != 'apx':
            want = VOL_PREFIX.get(p['volume'], '?')
            if not p['no'].startswith(want):
                errors.append('%s: 编号 %s 与卷 %s 不符' % (p['id'], p['no'], p['volume']))
            # id 前缀 <-> 卷：q01 必须挂在兜底篇（qi），不能挂在别的卷
            if (p['volume'] in VOL_ID_PREFIX
                    and p['id'][0] != VOL_ID_PREFIX[p['volume']]):
                errors.append('%s: id 前缀 %s 与卷 %s 不符（前缀须与卷一致）'
                              % (p['id'], p['id'][0], p['volume']))

    # 3. （原 related 交叉引用校验已撤除——卡片不再挂互链药丸）

    # 4. 卷/组覆盖完整
    vol_ids = {v['id'] for v in volumes}
    grouped = set()
    # 卡片实际归属：id -> (卷 id, 组 id)。用来核对原则自报的 volume/group
    # 与它在卷/组 cards 列表里的实际位置是否一致——两者一漂，
    # 计数（按 volume 统计）与渲染（按 g.cards 渲染）就会分叉。
    actual = {}
    for v in volumes:
        # 4a. 卷的必填字段：模板直接取 glyph / title，缺了会抛 KeyError
        #     （short 由 8 段检查）
        for key in ('id', 'glyph', 'title'):
            if not str(v[key]).strip():
                errors.append('卷 %s 缺少 %s（必填）' % (v['id'] or '（无 id）', key))
        if v['id'] != 'apx' and not v['groups']:
            errors.append('卷 %s 没有任何分组' % v['id'])
        for g in v['groups']:
            # 全站单列（第七十九轮起）：容器只有 cards 一种。写成 card / grid
            # 时页面不报错，只是整组没有样式。
            if g.get('container') != 'cards':
                errors.append('卷 %s 的组 %s 的 container 是 %r——全站单列，容器一律写 cards'
                              % (v['id'], g.get('id'), g.get('container')))
            for cid in g.get('cards', []):
                if cid in grouped:
                    errors.append('%s 出现在多个分组' % cid)
                grouped.add(cid)
                actual[cid] = (v['id'], g['id'])
                if cid not in by_id:
                    errors.append('卷 %s 的组 %s 引用了不存在的卡 %s' % (v['id'], g['id'], cid))
    for p in principles:
        if p['id'] not in grouped:
            errors.append('%s 未归入任何分组' % p['id'])
        if p.get('volume') not in vol_ids:
            errors.append('%s 的卷 %s 不存在' % (p['id'], p.get('volume')))
        if p.get('group') and p['group'] not in {
                g['id'] for v in volumes for g in v['groups']}:
            errors.append('%s 的组 %s 不存在' % (p['id'], p['group']))
        # 自报归属 vs 实际归属
        if p['id'] in actual:
            av, ag = actual[p['id']]
            if p.get('volume') != av:
                errors.append('%s 自报卷 %s，实际在卷 %s' % (p['id'], p.get('volume'), av))
            if p.get('group') != ag:
                errors.append('%s 自报组 %s，实际在组 %s' % (p['id'], p.get('group'), ag))

    # 5. 术语表引用：锚点必须有效；若填写编号，则编号必须与锚点吻合
    #    （一个术语可以指向多条原则，各自成链；编号与锚点对不上会点错卡）
    for t in appendix['terms']:
        refs = t.get('refs') or []
        if not refs:
            errors.append('术语 %s 没有 refs（至少要指向一条原则）' % t['id'])
        # 同一术语两次指向同一张卡：渲染出两枚一样的「目标01 ↗」，读者白点一次
        hrefs = [(r.get('href') or '') for r in refs]
        dup_href = sorted({h for h in hrefs if h and hrefs.count(h) > 1})
        if dup_href:
            errors.append('术语 %s 的 refs 重复指向 %s'
                          % (t['id'], '、'.join(dup_href)))
        for r in refs:
            href = r.get('href') or ''
            if not href.startswith('#'):
                errors.append('术语 %s 的 href %r 必须以 # 开头——模板原样输出，'
                              '省略 # 会变成相对文件链接' % (t['id'], href))
            rid = href[1:] if href.startswith('#') else href
            if href.startswith('#') and rid not in by_id and rid not in APX_ANCHORS:
                errors.append('术语 %s 指向不存在的锚点 %s' % (t['id'], rid))
            if r.get('no') and no_to_id.get(r['no']) != rid:
                errors.append('术语 %s 的编号 %s 与锚点 %s 不符'
                              % (t['id'], r.get('no'), rid))

    # 6. 提示词四要素齐全（固定槽位见 PROMPT_SLOTS）
    for p in appendix['prompts']:
        keys = [r['k'] for r in p['rows']]
        for need in PROMPT_SLOTS:
            if need not in keys:
                errors.append('提示词「%s」缺少「%s」（四要素须为 %s）'
                              % (p['scene'], need, ' / '.join(PROMPT_SLOTS)))
        for k in keys:
            if k not in PROMPT_SLOTS:
                errors.append('提示词「%s」有未知槽位「%s」' % (p['scene'], k))

    # 7. 卡片必须有 core
    for p in principles:
        if not any(b['type'] == 'core' for b in p['blocks']):
            errors.append('%s 缺少 core 块' % p['id'])

    # 7b. 图示块的「格数」与样式里的「列数」必须对得上。
    #     steps 的宽屏列数写死 6；spectrum 的列数随格数走（--spn，上限 6，
    #     下限 3——低于 3 格的量表没有「光谱」形状，退 3 列也放得下）；
    #     steps 改了步数要同步列数，否则最后一步独占一行、右边空一排。
    #     （steps 为什么不用 auto-fit：auto-fit 按容器宽度算列数，
    #      六步在中等宽度的卡里会排成 5+1，最后一步孤零零换行。）
    STEPS_COLS = 6
    MAP_COLS = 5
    for p in principles:
        for b in p['blocks']:
            # 未知块类型：parse_blocks 接受任何 `::: <词>`，只有渲染器会在
            # 构建时抛错。`verify.py --quick` 叫「内容校验」，不该在内容
            # 写错块名时照样通过。
            if b['type'] not in RENDERERS:
                errors.append(
                    '%s 有未知块类型 %r（可用：%s）'
                    % (p['id'], b['type'], ' / '.join(sorted(RENDERERS))))
            if b['type'] == 'steps' and len(b.get('items') or []) != STEPS_COLS:
                errors.append(
                    '%s 的 steps 块有 %d 步，但样式按 %d 列排（cards.css）——'
                    '步数改了要同步改列数，否则最后一步独占一行、右边空一排'
                    % (p['id'], len(b.get('items') or []), STEPS_COLS))
            if b['type'] == 'spectrum':
                n = len(b.get('cells') or [])
                if not 3 <= n <= 6:
                    errors.append(
                        '%s 的 spectrum 块有 %d 格——列数随格数走（--spn），'
                        '格数须在 3–6 之间' % (p['id'], n))
            if b['type'] == 'map':
                n = len(b.get('items') or [])
                # cols 显式给了列数（紧凑变体）就按它核；缺省 5 项五列。
                # 样式只有默认五列与 map-3 两种（cards.css），别的数字没有
                # 对应的类名，写了也白写。
                declared = b.get('cols')
                if declared is not None and str(declared) != '3':
                    errors.append(
                        '%s 的 map 块写了 cols: %r——样式只有默认五列与 cols: 3 两种'
                        '（cards.css）' % (p['id'], declared))
                cols = 3 if str(declared) == '3' else MAP_COLS
                if n != cols:
                    errors.append(
                        '%s 的 map 块有 %d 项，但样式按 %d 列排（cards.css）——'
                        '项数改了要同步改列数（或写 cols）' % (p['id'], n, cols))
            if b['type'] == 'formula':
                for j, part in enumerate(b.get('parts') or []):
                    if not isinstance(part, dict):
                        errors.append('%s 的 formula 第 %d 个片段不是键值映射'
                                      % (p['id'], j + 1))
                    elif part.get('t') not in FORMULA_PART_TYPES:
                        errors.append(
                            '%s 的 formula 第 %d 个片段类型 %r 不合法——只允许 %s'
                            % (p['id'], j + 1, part.get('t'),
                               ' / '.join(sorted(FORMULA_PART_TYPES))))
            if b['type'] == 'ratio':
                for it in (b.get('items') or []):
                    if it.get('cls') not in ('r5', 'r95'):
                        errors.append(
                            '%s 的 ratio 块有未知宽度类 %r——样式只定义了 r5 / r95'
                            '（cards.css）' % (p['id'], it.get('cls')))
            # duo 两格并排（cards.css，窄卡折单列）：三格会排成 2+1。
            if b['type'] == 'duo' and len(b.get('items') or []) != 2:
                errors.append(
                    '%s 的 duo 块有 %d 格，但样式按 2 列排（cards.css）——'
                    '格数改了要同步改列数，否则多出来的一格独占一行、右边空一排'
                    % (p['id'], len(b.get('items') or [])))
            # plan 默认 2 列、卡宽 ≥900px 时 4 列（index.css）：只有 2 项或
            # 4 项在两种宽度下都排得满，3 项在宽卡上会空一格。
            if b['type'] == 'plan' and len(b.get('items') or []) not in (2, 4):
                errors.append(
                    '%s 的 plan 块有 %d 项——样式默认 2 列、卡宽 ≥900px 时 4 列'
                    '（index.css），只接受 2 项或 4 项'
                    % (p['id'], len(b.get('items') or [])))
            # exp 的 gap：README 写明「只接受 6/12/18/24px」。渲染器对档外值
            # 是静默丢弃（blocks.py），间距悄悄没了却没有任何提示。
            gap = b.get('gap')
            if b['type'] == 'exp' and gap and not _GAP_RE.match(str(gap)):
                errors.append(
                    '%s 的 exp 写了 gap=%r——只接受 6/12/18/24px'
                    '（--sp-1..4 四档），档外值渲染时会被静默丢弃'
                    % (p['id'], gap))
            for c in (b.get('cells') or []):
                color = c.get('color')
                if color and not _COLOR_RE.match(str(color)):
                    errors.append(
                        '%s 的 spectrum 格色 %r 不是 #RGB / #RRGGBB 形状——'
                        '渲染时会被静默丢弃' % (p['id'], color))

    # 8. 逻辑骨架：每条原则都要说清自己的位置，每卷都要有问句与内部逻辑
    for p in principles:
        if not p.get('role_md'):
            errors.append('%s 缺少 role_md（这条原则在框架里的位置）' % p['id'])
    for v in volumes:
        if v['id'] == 'apx':
            continue
        if not v.get('ord'):
            errors.append('卷 %s 缺少 ord（第几问）' % v['id'])
        if not v.get('q'):
            errors.append('卷 %s 缺少 q（本卷回答的问题）' % v['id'])
        if not v.get('logic_md'):
            errors.append('卷 %s 缺少 logic_md（卷内逻辑）' % v['id'])
        if not v.get('handoff_md'):
            errors.append('卷 %s 缺少 handoff_md（交给下一卷什么）' % v['id'])
        # 卷名的主名 + 副题：title 写成「目标篇 — 为什么这样对待智能体」，
        # 构建期拆成主名（卷头大字）与副题（小字）。副题与本卷问题 q
        # 逐字相同时会被去掉——「同一句话说两遍」。这里守着不让它漂移：
        # 副题要么与 q 明确不同，要么干脆不写。
        title = (v.get('title') or '').strip()
        if '—' in title:
            main, _, sub = title.partition('—')
            sub = sub.strip()
            if not main.strip():
                errors.append('卷 %s 的 title 主名为空：%r' % (v['id'], title))
            if sub and sub == (v.get('q') or ''):
                errors.append(
                    '卷 %s 的 title 副题与本卷问题逐字相同（%r）——'
                    '卷头的「第N问 · …」已经说过一遍，重复的副题会被去掉，'
                    '不如直接不写' % (v['id'], sub))
        if not (v.get('short') or '').strip():
            errors.append('卷 %s 缺少 short（卷名，出现在侧栏与总表）' % v['id'])

    # 9. 卷序与问题必须连续（第一问…第五问，答案不重样）
    orders = [v.get('ord') for v in volumes if v['id'] != 'apx']
    if orders != list(range(1, len(orders) + 1)):
        errors.append('卷序不连续：%s' % orders)
    qs = [v.get('q') for v in volumes if v['id'] != 'apx']
    if len(set(qs)) != len(qs):
        errors.append('卷的问题有重复：%s' % qs)
    # 卷的 id 顺序必须与「第几问」一致（ord 1 就是目标篇）——
    # 卷导航条现在按 ord 现算，这里一漂，导航就会指错卷。
    ord_seq = [v['id'] for v in sorted(
        [v for v in volumes if v['id'] != 'apx'], key=lambda v: v.get('ord') or 0)]
    if ord_seq != EXPECTED_VOL_ORDER:
        errors.append('卷的 ord 顺序与约定不符：%s（约定 %s）'
                      % (' → '.join(ord_seq), ' → '.join(EXPECTED_VOL_ORDER)))

    # 10. 附A 金句与附B 术语必须按卷序排列；同卷内的编号顺序另由后续检查处理
    vol_rank = {'dao': 0, 'fa': 1, 'shu': 2, 'qi': 3, 'shi': 4, 'misc': 9}
    for key in ('quotes', 'terms'):
        for i, item in enumerate(appendix[key]):
            if item.get('vol') not in vol_rank:
                # 拼错的卷名不能静默当「末位」放行——那会让排序检查形同虚设
                errors.append('附录 %s[%d] 的卷名「%s」不在 %s 中'
                              % (key, i, item.get('vol'), ' / '.join(vol_rank)))
        seq = [vol_rank.get(t.get('vol'), 9) for t in appendix[key]]
        if seq != sorted(seq):
            errors.append('附录 %s 未按目标→边界→方法→兜底→趋势的卷序排列' % key)

    def _first_no(item, kind):
        """条目在正文里的落点编号：refs / ref_text 里的第一个原则编号。

        金句的 refs 是编号字符串（构建期解析锚点），术语的 refs 是
        「编号 + 锚点」的对象对——两者结构不同，取法也不同。
        早前这里只按 ref_text 取号，而术语根本没有 ref_text 字段，
        于是「术语卷内按编号升序」这条检查从未真正生效：附B 里
        降序与跨卷倒序的 refs 一律漏检。术语改从 refs[0]['no'] 取。
        kind 显式传参（'quotes' / 'terms'）：早先读外层循环变量 key，
        能跑但脆弱——同名隐式依赖在 motion.js 里吃过亏，这里收掉。
        """
        if kind == 'quotes':
            for r in item.get('refs', []):
                if r in no_to_id:
                    return r
            return ''
        for r in item.get('refs', []) or []:
            no = (r or {}).get('no') if isinstance(r, dict) else r
            if no in no_to_id and by_id[no_to_id[no]].get('volume') == item.get('vol'):
                return no
        for r in item.get('refs', []) or []:
            no = (r or {}).get('no') if isinstance(r, dict) else r
            if no in no_to_id:
                return no
        m = re.search(r'[道法术器势]\d\d|(?:目标|边界|方法|兜底|趋势)\d\d', item.get('ref_text') or '')
        return m.group(0) if m else ''

    for key in ('quotes', 'terms'):
        last_vol, last_no = None, ''
        for item in appendix[key]:
            vol = item.get('vol')
            no = _first_no(item, key)
            if vol == last_vol and no and last_no and no < last_no:
                errors.append('附录 %s 卷内未按编号升序：%s 排在 %s 之后'
                              % (key, no, last_no))
            if vol != last_vol:
                last_no = ''
            last_vol, last_no = vol, no or last_no

    # 11. 金句引用的原则编号必须存在（否则「见 目标05」会退化成一段死文字）
    for q in appendix['quotes']:
        for ref in q.get('refs', []):
            if ref not in no_to_id:
                errors.append('金句「%s」引用了不存在的编号 %s' % (q['text'][:16], ref))

    # 11a. 金句的多个引用必须「按卷序、卷内按编号」依次排列。
    #      跨卷引用是允许的——「智能体接管可验证的执行，研究者守住定义与验收」
    #      正是横跨目标篇与边界篇的一句，它体现的正是全站「后一问用上前一问
    #      的结论」。但顺序不能乱：卷序递增（目标→边界→方法…）、同卷内编号升序，
    #      否则「见 目标05、边界01」读起来像同一条原则的两个出处。
    VOL_RANK = {'dao': 0, 'fa': 1, 'shu': 2, 'qi': 3, 'shi': 4}
    for q in appendix['quotes']:
        refs = [r for r in q.get('refs', []) if r in no_to_id]
        keys = []
        for r in refs:
            pid = by_id[no_to_id[r]]
            keys.append((VOL_RANK.get(pid['volume'], 9), r))
        if len(keys) > 1 and keys != sorted(keys):
            errors.append('金句「%s」的引用未按卷序/编号升序：%s'
                          % (q['text'][:16], '、'.join(refs)))

    # 11b. 附D 每条 refs 的 tags 必须是真实存在的原则编号
    #      （「方法09–11」这类区间、「附B」这类锚点会让「支撑哪条原则」失真——
    #      要么拆开写，要么挂到最贴题的一条上）
    for i, r in enumerate(appendix['refs']):
        tags = r.get('tags', [])
        for tag in tags:
            if tag not in no_to_id:
                errors.append('附D[%d]「%s」的标注 %s 不是存在的原则编号'
                              % (i, (r.get('title') or '')[:16], tag))
        # 同一条出处把同一原则写两遍：渲染出两枚一样的标签，读者会以为
        # 还有另一条支撑关系。曾出现过「兜底04 / 兜底06 / 兜底06」。
        dup = sorted({t for t in tags if tags.count(t) > 1})
        if dup:
            errors.append('附D[%d]「%s」的标注重复：%s'
                          % (i, (r.get('title') or '')[:16], '、'.join(dup)))

    # 11a2. 金句与原则一一对应（appendix.yaml 头部声明的口径）。
    #       此前只查「金句引的编号存在」，不查反向：新增一条原则而忘了补金句，
    #       附A 就悄悄缺一张卡；同一原则挂两条金句也一样漏检。
    quote_nos = [r for q in appendix['quotes'] for r in q.get('refs', [])
                 if r in no_to_id]
    for no in sorted(no_to_id):
        n = quote_nos.count(no)
        if n == 0:
            errors.append('原则 %s 在附A 没有对应金句（一一对应：每条原则一张金句卡）' % no)
        elif n > 1:
            errors.append('原则 %s 在附A 有 %d 张金句卡（一一对应：只应一张）' % (no, n))

    # 11b2. 附D 每条出处必须标明证据类型（kind），且取自固定词表。
    #       附D 是「可核查清单」：读者要能一眼分出这条是同行评审、
    #       官方政策、媒体报道还是轶事——来源分量不同，混在一列里
    #       清单就没有筛选功能。类型写错比不写更糟，故用词表卡住。
    REF_KINDS = set(ZH['kinds'])
    for i, r in enumerate(appendix['refs']):
        k = r.get('kind')
        if not k:
            errors.append('附D[%d]「%s」没有标注证据类型（kind）——'
                          '读者需据此分辨来源分量' % (i, (r.get('title') or '')[:16]))
        elif k not in REF_KINDS:
            errors.append('附D[%d]「%s」的证据类型「%s」不在词表内（%s）'
                          % (i, (r.get('title') or '')[:16], k,
                             '、'.join(sorted(REF_KINDS))))

    # 11b3. 附D 的时效标注：已填写的 as_of 必须符合「YYYY 年 M 月」。
    #        是否需要标注由内容审查决定；静态文献（论文、专著、官方政策）
    #        通常不填。这里只校验格式，不推断哪些条目必须填写。
    _AS_OF_RE = re.compile(ZH['as_of'])
    for i, r in enumerate(appendix['refs']):
        a = r.get('as_of')
        if a is not None and not _AS_OF_RE.match(str(a)):
            errors.append('附D[%d]「%s」的时效标注「%s」格式不对（应为「YYYY 年 M 月」）'
                          % (i, (r.get('title') or '')[:16], a))

    # 11b4. 同一 URL 不应拆成多条出处：那会让“依据与出处”的计数虚增，
    #       tags 与摘要还可能各自漂移。一个来源支撑多条原则时，合在一条里写全 tags。
    seen_source_urls = {}
    for i, r in enumerate(appendix['refs']):
        for url in re.findall(r'href="([^"]+)"', r.get('ru_html') or ''):
            normalized = url.split('#', 1)[0].rstrip('/')
            if not normalized:
                continue
            if normalized in seen_source_urls:
                j, old_title = seen_source_urls[normalized]
                errors.append('附D[%d]「%s」与附D[%d]「%s」重复收录同一出处 URL：%s'
                              '（应合并摘要与 tags）'
                              % (i, (r.get('title') or '')[:16], j, old_title,
                                 normalized))
            else:
                seen_source_urls[normalized] = (i, (r.get('title') or '')[:16])

    # 11c. 附D 的挂靠是双向的：附D 说「这条支撑某某原则」，
    #      那条原则的卡片就得指回附D（「依据见附D」），否则读者从卡片
    #      按不到出处，附D 里的 tags 也只是作者自己看得到的备注。
    #      曾经断过五处：兜底03 / 方法04 / 方法08 / 边界05 / 边界02——
    #      附D 一边挂着，卡片一边不认。
    #      卡片原文直接读文件：内容加载器只解析 frontmatter 与 ::: 块，
    #      「附D」是散在正文里的一句话，解析后不一定还在手上。
    for i, r in enumerate(appendix['refs']):
        for tag in r.get('tags', []):
            pid = no_to_id.get(tag)
            if not pid:
                continue
            # 卡片原文直接读文件：内容加载器只解析 frontmatter 与 ::: 块，
            # 「附D」是散在正文里的一句话，解析后不一定还在手上。
            # 文件名=id 由 1c 闸把守，这里直接读、不兜缺失。
            if '附D' not in read('content/principles/%s.md' % pid):
                errors.append(
                    '附D[%d]「%s」标注支撑 %s，但该原则的卡片没有指回附D'
                    '（卡片里补一句「（依据见附D）」）'
                    % (i, (r.get('title') or '')[:16], tag))

    # 11d. 附D 挂靠的反向：卡片说了「依据见附D」，附D 就必须有一条
    #      真的支撑这条原则——否则读者从卡片按到附D，翻遍出处清单也找不到
    #      哪一条在讲他刚读的那张卡。11c 查的是「附D 挂了 X → X 认」，
    #      这一条查的是「X 认了附D → 附D 挂了 X」，两个方向合起来才算
    #      挂靠闭合。
    #      断过的：兜底03（卡片引 Anthropic 的 harness/git 惯例，附D 里
    #      那条「Agent Harness 一词的来源」讲的正是这件事，却没挂兜底03）。
    tagged_principles = set()
    for r in appendix['refs']:
        for tag in r.get('tags', []):
            tagged_principles.add(tag)
    for p in principles:
        if not p['id']:
            continue          # 缺 id 的卡由 1a 报，这里读不了文件
        txt = read('content/principles/%s.md' % p['id'])
        if '附D' not in txt:
            continue
        if p['no'] not in tagged_principles:
            errors.append(
                '%s 的卡片写了「依据见附D」，但附D 没有一条标注支撑 %s'
                '（附D 里给最贴题的那条补上 %s 标签）'
                % (p['no'], p['no'], p['no']))

    # 12. 编号 no 唯一（构建里是字典，撞号会静默丢掉一条）
    nos = [p['no'] for p in principles]
    dup_no = {n for n in nos if nos.count(n) > 1}
    if dup_no:
        errors.append('重复的编号：%s' % ', '.join(sorted(dup_no)))

    # 13. 全站 DOM id 唯一（原则 id / 组 id / 术语 id / 附录锚点互不冲突）
    all_ids = []
    all_ids += [p['id'] for p in principles]
    all_ids += [g['id'] for v in volumes for g in v['groups']]
    all_ids += [t['id'] for t in appendix['terms']]
    all_ids += list(APX_ANCHORS)
    all_ids += ['hero', 'volmap', 'howto', 'index', 'main', 'top', 'sidebar']
    dup_id = {i for i in all_ids if all_ids.count(i) > 1}
    if dup_id:
        errors.append('重复的 DOM id：%s' % ', '.join(sorted(dup_id)))

    # 13b. 书卷模式的页锚点必须唯一。
    #     页 id 是「pg-vol-」+ 卷 id，序页 / 附录页 / 末页固定；
    #     页序与排版工具同源（derive.page_ids），加页只改一处。
    page_ids = derive_page_ids(volumes)
    dup_page = {i for i in page_ids if page_ids.count(i) > 1}
    if dup_page:
        errors.append('重复的页 id：%s' % ', '.join(sorted(dup_page)))
    # 页 id 与其他 DOM id 也不能撞
    cross = set(page_ids) & set(all_ids)
    if cross:
        errors.append('页 id 与其他 DOM id 冲突：%s' % ', '.join(sorted(cross)))
    # 卷头 id（#vol-xxx）每卷只有一个：卷头在卷的第一页渲染一次。
    # 模板里若用「已渲染过」标记而不是 loop.first，标记会在 for 循环里
    # 每轮重新绑定 → 每组都渲染一遍卷头 → 重复 DOM id + 卷头刷屏。
    vol_head_ids = ['vol-' + v['id'] for v in volumes]
    dup_head = {i for i in vol_head_ids if vol_head_ids.count(i) > 1}
    if dup_head:
        errors.append('重复的卷头 id：%s' % ', '.join(sorted(dup_head)))

    # 14. 侧栏序列的锚点必须存在（书卷模式侧栏由构建派生，只校验
    #     附录组的锚点对齐 site.yaml 与模板——模板里渲染成 id，两处须同源）
    apx_groups = site.get('appendix', {}).get('groups') or []
    for g in apx_groups:
        href = g.get('href') or ''
        rid = href[1:] if href.startswith('#') else href
        no = str(g.get('no') or '')
        if not href.startswith('#'):
            errors.append('附录侧栏组「%s」的 href %r 必须以 # 开头' % (no, href))
        elif rid not in APX_ANCHORS:
            errors.append('附录侧栏组「%s」的锚点 %s 不在已知附录锚点中'
                          % (no, g.get('href')))
        # 组名「附A」与锚点必须对上：写成 附A → #apx-term 时，侧栏与正文里
        # 「见附A」的转链都指到术语表去了。
        letter = no[-1:] if no.startswith('附') else ''
        if letter in APX_GROUP_BY_LETTER and APX_GROUP_BY_LETTER[letter] != rid:
            errors.append('附录侧栏组「%s」的锚点 %s 与字母不符（附%s 应为 #%s）'
                          % (no, g.get('href'), letter, APX_GROUP_BY_LETTER[letter]))
    # 四个附录组一个都不能少：少了侧栏缺一条，模板也会少渲染一节
    listed = {(g.get('href') or '').lstrip('#') for g in apx_groups}
    labels = site.get('appendix', {}).get('labels') or {}
    for letter, anchor in sorted(APX_GROUP_BY_LETTER.items()):
        if anchor not in listed:
            errors.append('附录组 附%s（#%s）没有出现在 site.yaml 的 appendix.groups 里'
                          % (letter, anchor))
        if not (labels.get(anchor) or {}).get('text'):
            errors.append('site.yaml 的 appendix.labels 缺少 %s 的标题' % anchor)

    # 14b. 末页「关于我」：内容层缺字段，页面会印出空的卡。
    #     组 id 是侧栏条目与组标题共用的锚点，两处必须指得到同一个。
    about = site.get('about') or {}
    if not about:
        errors.append('site.yaml 缺少 about（末页「关于我」）')
    else:
        for key in ('group_id', 'name'):
            if not (about.get(key) or '').strip():
                errors.append('site.yaml 的 about 缺少 %s' % key)
        about_cards = about.get('cards') or []
        if not about_cards:
            errors.append('site.yaml 的 about.cards 为空——末页没有内容')
        for c in about_cards:
            for key in ('id', 'title', 'role_md', 'bio_md', 'link_text', 'url'):
                if not (c.get(key) or '').strip():
                    errors.append('site.yaml 的 about 卡片 %s 缺少 %s'
                                  % (c.get('id') or '?', key))
            if not str(c.get('url') or '').startswith('http'):
                errors.append('site.yaml 的 about 卡片 %s 的 url 不是网址'
                              % (c.get('id') or '?'))
        ids = [c.get('id') for c in about_cards]
        if len(set(ids)) != len(ids):
            errors.append('site.yaml 的 about.cards 有重复的 id：%s' % ids)

    # 15. evi / aside 的标签只能取三种，避免标签语义漂移
    for p in principles:
        for b in p['blocks']:
            if b['type'] in ('evi', 'aside'):
                # 缺标签不能默认成「实践」：渲染器对空标签是整枚标签不渲染，
                # 块首就少了一个词。写法是「::: evi 实践」。
                lbl = (b.get('label') or '').strip()
                if not lbl:
                    errors.append('%s 的 %s 块没有标签——写成「::: %s 实践」，'
                                  '标签只允许 %s'
                                  % (p['id'], b['type'], b['type'],
                                     '/'.join(sorted(EVI_LABELS))))
                elif lbl not in EVI_LABELS:
                    errors.append('%s 的 %s 标签「%s」不在允许范围 %s'
                                  % (p['id'], b['type'], lbl, '/'.join(sorted(EVI_LABELS))))

    # 16. （原 related 互链数量校验已撤除——卡片不再挂互链药丸）

    # 17. hero 统计：数字一律派生，site.yaml 里不应再手写 num
    for st in site['hero']['stats']:
        if 'num' in st:
            errors.append('site.yaml 的 hero 统计「%s」仍手写了 num（应由构建派生）'
                          % st.get('label'))
        if st.get('href') not in STAT_SOURCES:
            errors.append('hero 统计「%s」的 href %s 未登记派生来源'
                          % (st.get('label'), st.get('href')))

    # 18. 站点文案不应手写原则/附录条数——增删条目后文案会悄悄失真。
    # 文案里写「N 条」这种具体数字的诱惑很大，但它是计数，只允许构建期派生。
    for path, val in (
            ('meta.title', site['meta'].get('title')),
            ('meta.description', site['meta'].get('description')),
            ('meta.og_description', site['meta'].get('og_description')),
            ('hero.sub_md', site['hero'].get('sub_md')),
            ('index.label', site.get('index', {}).get('label')),
    ):
        if val and re.search(r'\d+\s*(条|张)', str(val)):
            errors.append('site.yaml 的 %s 手写了条数（「%s」）——计数应由构建派生'
                          % (path, val))
    # 18b. site.yaml 里不该再出现「会被构建覆盖」的字面量。
    #      五卷地图的行（vrows）由 volumes.yaml 派生，
    #      留在配置里只会让人以为改它有效——改了不报错也不生效。
    if 'vrows' in site.get('volmap', {}):
        errors.append('site.yaml 的 volmap.vrows 不应手写（五卷地图由 volumes.yaml 的 '
                      'q / chain_desc / short 与卷内条数派生）')
    if 'sidebar_seq' in site:
        errors.append('site.yaml 的 sidebar_seq 不应再手写（书卷模式侧栏由构建派生）')
    if 'vol_titles' in site.get('index', {}):
        errors.append('site.yaml 的 index.vol_titles 不应手写（总表卷标题由 '
                      'volumes.yaml 的 short + tag 派生）')

    # 18c. 模板里也不许手写条数——JSON-LD 这类结构化数据同样会被搜索引擎读，
    #      数字过期比页面文案过期更难发现。
    tpl_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')
    for fn in sorted(os.listdir(tpl_dir)):
        if not fn.endswith('.j2'):
            continue
        text = open(os.path.join(tpl_dir, fn), encoding='utf-8').read()
        for m in re.finditer(r'\d+\s*(?:条|张)', text):
            errors.append('模板 %s 手写了条数「%s」——计数应由构建派生'
                          % (fn, m.group(0)))

    # 18e. 手写的时长估算同理：howto 文案里的「约 N 分钟」会随内容增删过期，
    #      只允许写 {read_minutes} 占位符（构建按 条数 × minutes_per_card 派生）。
    #      占位符只允许出现在 howto.cards[].exp 里；出现在 site.yaml 任何别处
    #      都算错（那意味着构建不会替换它，页面会直接把占位符印出来）。
    #      字面「N 分钟」在 site.yaml 与模板里一律报错。
    def _walk_pairs(o, path=''):
        """遍历 (路径, 字符串) 对：占位符的合法性取决于它所在的键。"""
        if isinstance(o, dict):
            for k, v in o.items():
                yield from _walk_pairs(v, path + '.' + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                yield from _walk_pairs(v, path + '[]')
        elif isinstance(o, str):
            yield path, o

    allowed_ph = re.compile(r'^\.howto\.cards\[\]\.exp$')
    for path, s in _walk_pairs(site):
        if '{read_minutes}' in s and not allowed_ph.match(path):
            errors.append('site.yaml 的 %s 出现 {read_minutes} 占位符——'
                          '它只允许写在 howto.cards 的 exp 里（构建只替换那里）' % path)
        for m in re.finditer(r'约?\s*\d+\s*分钟', s):
            errors.append('site.yaml 的 %s 手写了时长「%s」——通读分钟数应由构建派生'
                          '（用 {read_minutes} 占位符 + howto.minutes_per_card）'
                          % (path, m.group(0)))
    for fn in sorted(os.listdir(tpl_dir)):
        if not fn.endswith('.j2'):
            continue
        text = open(os.path.join(tpl_dir, fn), encoding='utf-8').read()
        for m in re.finditer(r'\d+\s*分钟', text):
            errors.append('模板 %s 手写了时长「%s」——通读分钟数应由构建派生' % (fn, m.group(0)))

    # 18d. 卷的派生字段必须齐全：tag / chain_name / chain_desc
    #      ——总表卷标题与框架总览链卡都由它们拼出来，缺一个页面就少一块。
    for v in volumes:
        if v['id'] == 'apx':
            continue
        for key in ('tag', 'chain_name', 'chain_desc'):
            if not v.get(key):
                errors.append('卷 %s 缺少 %s（总表标题 / 框架总览链卡由它派生）'
                              % (v['id'], key))

    # 19. 卷内编号必须连续且与分组顺序一致。
    #     删掉一条 d05.md，剩下 d04/d06 依然「都存在」——不校验连续性，
    #     编号出现空洞也没人知道；把 d03 挪到 d01 前面，渲染顺序跟着变，
    #     编号显示乱序，同样没人报错。
    for v in volumes:
        if v['id'] == 'apx':
            continue
        seq = []
        for g in v['groups']:
            for cid in g.get('cards', []):
                p = by_id.get(cid)
                if not p:
                    continue
                m = re.search(r'(\d+)$', p['no'])
                seq.append(int(m.group(1)) if m else -1)
        if seq != sorted(seq):
            errors.append('卷 %s 的卡片顺序与编号不一致（应按编号升序）：%s'
                          % (v['id'], seq))
        if seq and seq != list(range(1, len(seq) + 1)):
            errors.append('卷 %s 的编号不连续（应为 1..%d）：%s'
                          % (v['id'], len(seq), seq))

    # 19b. 组名全站唯一：组名出现在侧栏、卷内组标题与总表分组列——
    #      两个组重名时目录里同一词出现两次（「野心 / 放大野心」曾撞车），
    #      读者分不清跳转落点。组 id 重复另有 13 段兜着，这里只看名字。
    gnames = [g.get('name', '') for v in volumes for g in v['groups']]
    dup_gn = {n for n in gnames if n and gnames.count(n) > 1}
    if dup_gn:
        errors.append('重复的组名（目录里同一词出现两次）：%s' % '、'.join(sorted(dup_gn)))

    # 20. 正文里的交叉引用必须指得到东西。
    #     卡片散文里写着「详见 方法09–11」「见附D」——这些是读者真会顺着走的
    #     指引。删了一条原则、或改了附录分组名，它们不会报错，只会变成死路。
    #     这里把正文（卡片散文 / 卷文案 / 附录文字）里的编号与附录组引用
    #     逐个解析出来，对不上就报错。
    def _scan_refs(text, where):
        # 「目标01」「方法09–11」「方法09、10、11」「兜底01/02/05」：首段必须
        # 带卷前缀，后续段可省略前缀（沿用首段）。连写的形状与转链共用
        # reflinks 的 SERIES_RE——校验认得的写法必须正好是转链会展开的写法，
        # 否则删掉中间一条之后，转链整体放弃（死路），校验却只认首段（放行）。
        seen_bad = set()

        def _bad(no):
            if no not in no_to_id and no not in seen_bad:
                seen_bad.add(no)
                errors.append('%s 引用的编号 %s 不存在' % (where, no))

        for m in SERIES_RE.finditer(text):
            head, rest = m.group(1), m.group(2)
            prefix = head[:2]
            _bad(head)
            for pfx, digits in re.findall(r'(%s)?(%s)' % (VOL, NUM), rest):
                _bad((pfx or prefix) + digits)
        # 单个完整编号：前缀后紧跟两位数。带空格的写法（「方法 09」）只交给
        # 转链——它查得到才成链，查不到就留作普通文字，不会变成死链；校验
        # 若也认空格，「趋势 20 年」「方法 3 步」这类行文会被误报成死引用，
        # 把构建拦下。宁可漏报也不能误报。
        for m in re.finditer(r'%s\d{2}(?!\d)' % VOL, text):
            _bad(m.group(0))
        # 「附D」「附录 C」只认 A–D 四个组（与 reflinks 转链同一张表），字母
        # 与锚点的对应由 14 段守着。正文里若写了「附E」，转链与这里都当普通
        # 文字——新增附录组时三处要一起改：appendix.yaml 的 groups、模板里的
        # 小节 id、reflinks.APX_ANCHORS。
        # 明确的名称指引也要闭合：包括「见甲篇『A』与乙篇『B』」整串。
        # 普通引文（「实践」「高度」）不在这里报错；只有作者明确写了
        # 「见 / 参照 / 由……推出」，查不到名称才说明改名留下了死路。
        vol = r'(?:目标|边界|方法|兜底|趋势)篇\s*'
        pointer = re.compile(
            r'(?:详见|参见|参照|见|依)\s*(?:%s)?「[^」]+」'
            r'(?:(?:\s*(?:与|和|及|、)\s*(?:%s)?「[^」]+」)*)'
            % (vol, vol))
        for m in pointer.finditer(text):
            for name in re.findall(r'「([^」]+)」', m.group(0)):
                if name not in name_to_id:
                    errors.append('%s 引用的名称「%s」不存在' % (where, name))
        for m in re.finditer(r'由「([^」]+)」推出', text):
            if m.group(1) not in name_to_id:
                errors.append('%s 引用的名称「%s」不存在' % (where, m.group(1)))

    def _principle_text(p):
        """一条原则的全部文字（交叉引用与术语落点校验用）。

        结构化块的每个字符串字段都要进来：items（duo / tips / steps / plan /
        map）、cells 与 caption（spectrum）、parts（formula）、tail（map）。
        漏掉任何一个，藏在图示格里的死编号、改名后的旧名称就没人查得到
        （audit_reflinks 只认已登记的名称）；反过来，术语名只出现在图示格里
        时，21 / 21b 会误报「那条正文里没有这个词」。

        这些字段里有一部分（图示格的 a / b、公式的 v、条目标题）渲染时只做
        转义、不过转链：那里写了编号，20 段照查它指不指得到东西，但页面上
        不会变成可点的链接。
        """
        out = [p.get('summary') or '', p.get('role_md') or '']
        for b in p['blocks']:
            if b.get('md'):
                out.append(b['md'])
            for key in ('items', 'cells', 'parts'):
                for it in (b.get(key) or []):
                    if isinstance(it, dict):
                        out.extend(str(v) for v in it.values() if isinstance(v, str))
            out.extend(str(v) for v in (b.get('caption') or []) if isinstance(v, str))
            tail = b.get('tail')
            if isinstance(tail, dict):
                out.extend(str(v) for v in tail.values() if isinstance(v, str))
        return '\n'.join(out)

    for p in principles:
        _scan_refs(_principle_text(p), '%s 的正文' % p['no'])

    # volumes.yaml / site.yaml / appendix.yaml 里的**每一个字符串**都扫——
    # 阅读路径卡写着「方法07 + 兜底03」、组横幅写着「见 方法04 与 趋势03」，
    # 这些文案散落在任意嵌套的键里，按白名单逐键扫迟早漏掉一处。
    def _walk(o, where):
        if isinstance(o, dict):
            for v in o.values():
                _walk(v, where)
        elif isinstance(o, list):
            for v in o:
                _walk(v, where)
        elif isinstance(o, str):
            _scan_refs(o, where)

    _walk(volumes, 'volumes.yaml')
    _walk(site, 'site.yaml')
    _walk(appendix, 'appendix.yaml')

    # 21. 附B 的术语名必须在正文里出现过。
    #     读者在附B 看到「上下文工程」，回正文却找不到这个词——这条术语
    #     就悬在半空，速查表反而成了迷宫。要么在正文点名，要么它不该
    #     进术语表。复合名（「智能体 / AI Agent」「氛围编程 / vibe coding」）
    #     取其中任一写法在正文出现即算通过——读者按任一个词都能找回来。
    #     分两级：全站都没有这个词 = 悬空（构建失败）；只在卷文案里出现、
    #     卡片正文里没有 = 读者按编号跳过去仍读不到那个词（提示，不拦）。
    body_text = '\n'.join(_principle_text(p) for p in principles)
    corpus_text = [body_text]

    def _collect(o):
        if isinstance(o, dict):
            for v in o.values():
                _collect(v)
        elif isinstance(o, list):
            for v in o:
                _collect(v)
        elif isinstance(o, str):
            corpus_text.append(o)

    _collect(volumes)
    _collect(site)
    corpus_text = '\n'.join(corpus_text)
    for t in appendix['terms']:
        name = (t.get('name') or '').strip()
        alts = [a.strip() for a in name.split(' / ') if a.strip()] or [name]
        if not any(a and a in body_text for a in alts):
            if not any(a and a in corpus_text for a in alts):
                errors.append('术语「%s」全站从未出现（读者回正文找不到它）' % name)
            else:
                warnings.append('术语「%s」只出现在卷文案里，卡片正文没有——'
                                '读者在附B 看到它，按编号跳过去仍读不到这个词' % name)

    # 21c. 无结果面板的入手词：site.yaml 里手写的每个词都要在卡片正文里
    #     搜得到。读者搜不到东西时照着这几个词再搜一次，词本身不能再
    #     指向空结果。派生词（site.yaml 没写时由构建从首卡标题取）不会
    #     落到这里，所以这一条只管手写的。
    for w in (site.get('no_hit') or {}).get('suggestions') or []:
        if not w or not isinstance(w, str):
            errors.append('site.yaml 的 no_hit.suggestions 里有空词或非字符串：%r' % (w,))
        elif w not in body_text:
            errors.append('无结果面板的入手词「%s」在卡片正文里搜不到——'
                          '换一个正文里有的词，或删掉' % w)

    # 21b. 附B 术语的每一个引用点，正文里必须真的出现这个术语名。
    #     21 条只问「这个词全站有没有出现过」；这一条问得更严：
    #     附B 给出的每一条编号，读者点过去都得读得到这个词。否则附B
    #     就是一张指错路的索引——「回归比对」挂着边界01，而边界01 正文
    #     写的是「复算比对」，读者按过去扑空；「数据与保密边界」挂着
    #     兜底01，可兜底01 讲的是权限边界，那词只出现在兜底04。
    #     修法二选一：在正文点名，或把引用改到真正讲到它的那一条。
    by_no_text = {p['no']: _principle_text(p) for p in principles}
    for t in appendix['terms']:
        name = (t.get('name') or '').strip()
        alts = [a.strip() for a in name.split(' / ') if a.strip()] or [name]
        for r in (t.get('refs') or []):
            no = r.get('no') if isinstance(r, dict) else None
            if not no:
                continue
            txt = by_no_text.get(no)
            if txt is None:
                errors.append('术语「%s」引用了不存在的原则 %s' % (name, no))
            elif not any(a and a in txt for a in alts):
                errors.append('术语「%s」挂着 %s，但那条正文里没有这个词——'
                              '读者按编号跳过去读不到它' % (name, no))

    print('原则 %d 条（目标 %d · 边界 %d · 方法 %d · 兜底 %d · 趋势 %d），附录：金句 %d / 术语 %d / 提示词 %d / 出处 %d'
          % (len(principles),
             sum(1 for p in principles if p['volume'] == 'dao'),
             sum(1 for p in principles if p['volume'] == 'fa'),
             sum(1 for p in principles if p['volume'] == 'shu'),
             sum(1 for p in principles if p['volume'] == 'qi'),
             sum(1 for p in principles if p['volume'] == 'shi'),
             len(appendix['quotes']), len(appendix['terms']),
             len(appendix['prompts']), len(appendix['refs'])))

    if warnings:
        print('\n提示 %d 条：' % len(warnings))
        for w in warnings:
            print('  ·', w)

    if errors:
        print('\n错误 %d 条：' % len(errors))
        for e in errors:
            print('  ×', e)
        return 1

    print('\n校验通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
