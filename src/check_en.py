"""英文版内容校验（content/en/）。

    python src/check_en.py              # 全量：原则 + 卷 + 附录 + 站点
    python src/check_en.py d01 f01 …    # 只查这几张卡（翻译时自检）
    python src/check_en.py --strict     # 与中文版的差异也当错误

两类问题分开报：

- 错误：英文版自身不自洽——死引用、术语在正文里找不到、块标签不在词表、
  与译名表不符。构建前必须清零。
- 落后：与中文版不一致——块序变了、出处增减、附录措辞调整。英文页面
  本身仍然成立，所以默认只提示、不拦构建。缺卡、缺卷/组、组内漏卡、
  编号冲突等会让内容不完整或漏渲染的问题属于错误；build.py 会跳过
  英文构建并保留上一份 dist/en/index.html，中文页照常更新。
"""
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from console import setup

setup()

import yaml

import i18n
from derive import STAT_SOURCES
from render.blocks import RENDERERS
from render.content import load_all_principles, load_principle, load_yaml
from render.reflinks import PATTERNS, build_name_index

# 延迟到 run() 里加载：glossary.yaml 解析失败时由 main() 转成错误退出，
# 而不是在模块导入阶段抛出堆栈；build.py 也因此能隔离英文配置故障。
EN = None
G = None

# 名称路标（[[Why now]]）与附录组（Appendix D）；编号形状在 reflinks.Patterns
MARK_RE = re.compile(r'\[\[([^\[\]\n]{1,80})\]\]')
APX_RE = re.compile(r'\bAppendix\s+([A-Z])\b')
# 全角标点与汉字：英文正文里不该有（专有名词里的中文由人工判断）
CJK_RE = re.compile(r'[　-〿一-鿿＀-￯]')
PROSE = ('core', 'exp', 'evi', 'aside')


class Report:
    def __init__(self):
        self.errors = []
        self.drift = []

    def error(self, msg):
        self.errors.append(msg)

    def behind(self, msg):
        self.drift.append(msg)


def shape(b):
    """块的骨架：类型与结构化块的键、条目数（不含文字）。"""
    out = {'type': b['type']}
    for key in ('gap', 'cols'):
        if key in b:
            out[key] = b[key]
    if b['type'] in ('evi', 'aside'):
        out['label'] = b.get('label') or ''
    for key in ('items', 'cells', 'parts'):
        v = b.get(key)
        if not isinstance(v, list):
            continue
        out[key] = [sorted(it) if isinstance(it, dict) else type(it).__name__
                    for it in v]
        if key == 'parts':
            out['part_t'] = [it.get('t') for it in v if isinstance(it, dict)]
        if key == 'cells':
            out['colors'] = [it.get('color', '') for it in v if isinstance(it, dict)]
        if b['type'] == 'ratio':
            out['cls'] = [it.get('cls') for it in v if isinstance(it, dict)]
        if b['type'] == 'tips':
            out['marker'] = [bool(it.get('marker')) for it in v if isinstance(it, dict)]
        if b['type'] == 'steps':
            out['n'] = [it.get('n') for it in v if isinstance(it, dict)]
    if 'caption' in b:
        out['caption'] = len(b['caption'])
    if isinstance(b.get('tail'), dict):
        out['tail'] = sorted(b['tail'])
    if b['type'] in ('core', 'exp'):
        out['paras'] = len([x for x in re.split(r'\n\s*\n', (b.get('md') or '').strip())
                            if x.strip()])
    return out


def principle_text(p):
    """一条原则的全部文字（与 check.py 同一口径）。"""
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


def walk_strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from walk_strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_strings(v)
    elif isinstance(o, str):
        yield o


def scan_text(text, where, name_to_id, no_to_id, rep):
    """编号、名称路标、附录组引用是否都指得到东西。"""
    for m in MARK_RE.finditer(text):
        if m.group(1) not in name_to_id:
            rep.error('%s 的路标 [[%s]] 不在译名表里（名称须与 glossary.yaml 逐字相同）'
                      % (where, m.group(1)))
    compact_nos = {re.sub(r'\s+', '', no) for no in no_to_id}
    bad = set()

    def check_code(code):
        if code in no_to_id or re.sub(r'\s+', '', code) in compact_nos:
            return
        if code not in bad:
            bad.add(code)
            rep.error('%s 引用的编号 %s 不存在' % (where, code))

    # 连写里省略前缀的后续编号也要逐个核：只查首段会让 Methods 01–99 漏过去。
    pat = PATTERNS['en']
    for m in pat.series_re.finditer(text):
        head, rest = m.group(1), m.group(2)
        prefix = pat.prefix_of(head)
        gap = head[len(prefix):][:1]
        gap = gap if gap.isspace() else ''
        check_code(head)
        for seg in pat.seg_re.finditer(rest):
            _sep, num = seg.group(1), seg.group(2)
            full = num if not num[0].isdigit() else prefix + gap + num
            check_code(full)
    for m in pat.full_re.finditer(text):
        check_code(m.group(0))
    for m in APX_RE.finditer(text):
        if m.group(1) not in 'ABCD':
            rep.error('%s 的附录引用 %s 不在 A–D 内' % (where, m.group(0)))


def check_principle(p, zp, rep, name_to_id, no_to_id, term_refs, tagged):
    pid = p.get('id') or '（无 id）'
    for key in ('id', 'no', 'title', 'short', 'summary', 'role_md', 'volume', 'group'):
        if not str(p.get(key) or '').strip():
            rep.error('%s 缺少 frontmatter 字段 %s' % (pid, key))
    g = G['principles'].get(p.get('id'))
    if g:
        for key in ('title', 'short'):
            if p.get(key) != g[key]:
                rep.error('%s 的 %s 是 %r，译名表里是 %r——名称以 glossary.yaml 为准'
                          % (pid, key, p.get(key), g[key]))
    else:
        rep.error('%s 不在译名表 glossary.yaml 的 principles 里' % pid)

    if zp is None:
        rep.error('英文版多出 %s（中文版没有这张卡）' % pid)
    else:
        expected_no = i18n.en_no(zp['no'])
        if p.get('no') != expected_no:
            # 编号是 references / tags / 复制链接的键，不能只当落后提示
            rep.error('%s 的编号是 %r，应为 %r'
                      % (pid, p.get('no'), expected_no))
        for key in ('volume', 'group', 'star'):
            if (p.get(key) or None) != (zp.get(key) or None):
                rep.behind('%s 的 %s 是 %r，中文版是 %r'
                           % (pid, key, p.get(key), zp.get(key)))
        if set(p) - {'blocks'} != set(zp) - {'blocks'}:
            rep.behind('%s 的 frontmatter 字段与中文版不同：%s'
                       % (pid, sorted(set(p) ^ set(zp))))
        zb, eb = zp['blocks'], p['blocks']
        if [b['type'] for b in zb] != [b['type'] for b in eb]:
            rep.behind('%s 的块序与中文版不同：%s（中文 %s）'
                       % (pid, ' → '.join(b['type'] for b in eb),
                          ' → '.join(b['type'] for b in zb)))
        else:
            for i, (z, e) in enumerate(zip(zb, eb)):
                zs, es = shape(z), shape(e)
                if 'label' in zs:
                    zs['label'] = G['labels'].get(zs['label'], zs['label'])
                if zs != es:
                    rep.behind('%s 第 %d 个块（%s）的结构与中文版不同：%s ≠ %s'
                               % (pid, i + 1, z['type'], es, zs))

    for i, b in enumerate(p['blocks']):
        if b['type'] not in RENDERERS:
            rep.error('%s 有未知块类型 %r' % (pid, b['type']))
            continue
        if b['type'] in PROSE:
            if not (b.get('md') or '').strip():
                rep.error('%s 第 %d 个块（%s）没有正文' % (pid, i + 1, b['type']))
        elif not (b.get('items') or b.get('cells') or b.get('parts')):
            rep.error('%s 第 %d 个块（%s）没有条目' % (pid, i + 1, b['type']))
        if b['type'] in ('evi', 'aside'):
            lbl = (b.get('label') or '').strip()
            if lbl not in EN['labels']:
                rep.error('%s 的 %s 标签 %r 不在允许范围 %s 内'
                          % (pid, b['type'], lbl, ' / '.join(EN['labels'])))

    text = principle_text(p)
    low = text.lower()
    scan_text(text, '%s 的正文' % pid, name_to_id, no_to_id, rep)

    # 术语：附B 挂到这张卡的每个术语，正文里要读得到这个词
    for name, hrefs in term_refs.items():
        if '#' + p.get('id', '') not in hrefs:
            continue
        alts = [a.strip() for a in name.split(' / ') if a.strip()]
        if not any(a.lower() in low for a in alts):
            rep.error('%s 被术语「%s」引用，但正文里没有这个词（任一写法 %s 即可）'
                      % (pid, name, ' / '.join(alts)))

    # 附D 挂靠双向闭合：卡片提到 Appendix D ⇔ 附D 有条目支撑这张卡
    mentions_d = bool(APX_RE.search(text) and 'D' in APX_RE.findall(text))
    if mentions_d and p.get('no') not in tagged:
        rep.error('%s 的正文写了 Appendix D，但附D 没有一条标注支撑 %s'
                  % (pid, p.get('no')))
    if (not mentions_d) and p.get('no') in tagged:
        rep.error('附D 标注支撑 %s，但英文卡片没有写 Appendix D' % p.get('no'))
    if zp is not None:
        for letter in 'ABCD':
            n_zh = principle_text(zp).count('附' + letter)
            n_en = len(re.findall(r'\bAppendix\s+%s\b' % letter, text))
            if n_zh != n_en:
                rep.behind('%s 提到 Appendix %s %d 处，中文版「附%s」%d 处'
                           % (pid, letter, n_en, letter, n_zh))

    left = sorted(set(CJK_RE.findall(text)))
    if left:
        rep.behind('%s 的正文里有中文残留：%s' % (pid, ''.join(left)))


def check_volumes(zv, ev, rep, name_to_id, no_to_id):
    zmap = {v['id']: v for v in zv}
    emap = {v['id']: v for v in ev}
    gnames = []
    for vid in sorted(set(zmap) | set(emap)):
        z, e = zmap.get(vid), emap.get(vid)
        if z is None:
            rep.error('英文版多出卷 %s（中文版没有这一卷）' % vid)
            continue
        if e is None:
            # 缺一卷会让该卷所有卡片都不渲染，不是可以保留的旧版差异
            rep.error('中文有卷 %s，英文版没有' % vid)
            continue
        g = G['volumes'].get(vid)
        if g is None:
            rep.error('卷 %s 不在译名表 glossary.yaml 的 volumes 里' % vid)
            continue
        # 附录卷没有 chain_name（中文版也没有），写了才核
        for key in ('short', 'title', 'en') + (() if vid == 'apx' else ('chain_name',)):
            if e.get(key) != g[key]:
                rep.error('卷 %s 的 %s 是 %r，译名表里是 %r'
                          % (vid, key, e.get(key), g[key]))
        if vid != 'apx':
            for key in ('tag', 'q'):
                if e.get(key) != g[key]:
                    rep.error('卷 %s 的 %s 是 %r，译名表里是 %r'
                              % (vid, key, e.get(key), g[key]))
        for key in ('id', 'glyph', 'title', 'short', 'desc'):
            if not str(e.get(key) or '').strip():
                rep.error('卷 %s 缺少 %s' % (vid, key))
        if vid != 'apx':
            for key in ('ord', 'q', 'logic_md', 'handoff_md', 'tag', 'chain_name',
                        'chain_desc'):
                if not str(e.get(key) or '').strip():
                    rep.error('卷 %s 缺少 %s' % (vid, key))
            title = (e.get('title') or '').strip()
            if '—' in title and title.partition('—')[2].strip() == (e.get('q') or ''):
                rep.error('卷 %s 的 title 副题与本卷问题逐字相同' % vid)
        for key in ('ord', 'glyph'):
            # 附录的卷字跟着语言走（中文「附」，英文 A），不比中文
            if key == 'glyph' and vid == 'apx':
                if e.get(key) != EN['apx_glyph']:
                    rep.error('附录的 glyph 是 %r，应为 %r' % (e.get(key), EN['apx_glyph']))
                continue
            if e.get(key) != z.get(key):
                rep.behind('卷 %s 的 %s 是 %r，中文版是 %r' % (vid, key, e.get(key), z.get(key)))
        zg, eg = z.get('groups') or [], e.get('groups') or []
        zgroups = {x['id']: x for x in zg}
        egroups = {x['id']: x for x in eg}
        if [x['id'] for x in zg] != [x['id'] for x in eg]:
            rep.error('卷 %s 的分组及顺序与中文版不同：%s'
                      % (vid, [x['id'] for x in eg]))
        for gid in sorted(set(egroups) - set(zgroups)):
            rep.error('卷 %s 的英文版多出组 %s' % (vid, gid))
        for gid, zgr in zgroups.items():
            egr = egroups.get(gid)
            if egr is None:
                rep.error('卷 %s 缺少组 %s；该组卡片不会渲染' % (vid, gid))
                continue
            gname = G['groups'].get(egr['id'])
            if gname is None:
                rep.error('组 %s 不在译名表 glossary.yaml 的 groups 里' % egr['id'])
            elif egr.get('name') != gname:
                rep.error('组 %s 的 name 是 %r，译名表里是 %r'
                          % (egr['id'], egr.get('name'), gname))
            if not str(egr.get('desc') or '').strip():
                rep.error('组 %s 缺少 desc' % egr['id'])
            if egr.get('container') != 'cards':
                rep.error('组 %s 的 container 是 %r——全站单列，一律写 cards'
                          % (egr['id'], egr.get('container')))
            if egr.get('cards') != zgr.get('cards'):
                # 组的 cards 是渲染顺序与收录范围的权威定义；漏一张就少一张卡
                rep.error('组 %s 的卡片列表与中文版不同：%s（中文 %s）'
                          % (gid, egr.get('cards'), zgr.get('cards')))
            gnames.append(egr.get('name'))
        text = '\n'.join(walk_strings(e))
        scan_text(text, 'volumes.yaml 的卷 %s' % vid, name_to_id, no_to_id, rep)
        for letter in 'ABCD':
            n_zh = '\n'.join(walk_strings(z)).count('附' + letter)
            n_en = len(re.findall(r'\bAppendix\s+%s\b' % letter, text))
            if n_zh != n_en:
                rep.behind('卷 %s 提到 Appendix %s %d 处，中文版「附%s」%d 处'
                           % (vid, letter, n_en, letter, n_zh))
    dup = sorted({n for n in gnames if n and gnames.count(n) > 1})
    if dup:
        rep.error('英文版组名重复：%s' % ', '.join(dup))


def check_rendered_coverage(en_by_id, ev, rep):
    """每张英文卡必须恰好被某个英文组收录一次。

    站点按 volumes.yaml 的 g.cards 渲染，而不是遍历全部原则文件。
    只检查「卡片文件存在」不足以发现整卷或整组漏渲染。
    """
    seen = {}
    vol_ids = {v.get('id') for v in ev}
    group_vol = {}
    for v in ev:
        for g in v.get('groups') or []:
            group_vol[g.get('id')] = v.get('id')
            for cid in g.get('cards') or []:
                if cid not in en_by_id:
                    rep.error('英文卷 %s 的组 %s 引用了不存在的卡 %s'
                              % (v.get('id'), g.get('id'), cid))
                if cid in seen:
                    rep.error('英文卡 %s 同时出现在 %s/%s 与 %s/%s'
                              % (cid, seen[cid][0], seen[cid][1], v.get('id'), g.get('id')))
                seen[cid] = (v.get('id'), g.get('id'))
    for pid, p in sorted(en_by_id.items()):
        if not pid:
            continue
        if pid not in seen:
            rep.error('英文卡 %s 没有被任何英文组收录，构建后不会出现在页面上' % pid)
            continue
        actual_vol, actual_group = seen[pid]
        if p.get('volume') not in vol_ids:
            rep.error('%s 的 volume %r 不是英文卷 id' % (pid, p.get('volume')))
        if p.get('group') not in group_vol:
            rep.error('%s 的 group %r 不是英文组 id' % (pid, p.get('group')))
        if p.get('volume') != actual_vol or p.get('group') != actual_group:
            rep.error('%s 自报 %s/%s，实际收录在 %s/%s'
                      % (pid, p.get('volume'), p.get('group'), actual_vol, actual_group))


def check_appendix(za, ea, rep, name_to_id, no_to_id, zh_no_to_id):
    def ids_of(nos, table):
        return [table.get(n) for n in (nos or [])]

    for key in ('quotes', 'terms', 'prompts', 'refs', 'notes'):
        if len(ea.get(key) or []) != len(za.get(key) or []):
            rep.behind('附录 %s 英文 %d 条，中文 %d 条'
                       % (key, len(ea.get(key) or []), len(za.get(key) or [])))
    for i, (z, e) in enumerate(zip(za['quotes'], ea['quotes'])):
        if not (e.get('text') or '').strip() or not (e.get('label') or '').strip():
            rep.error('quotes[%d] 的 text 或 label 是空的' % i)
        if e.get('vol') not in ('dao', 'fa', 'shu', 'qi', 'shi'):
            rep.error('quotes[%d] 的 vol %r 不是有效卷 id' % (i, e.get('vol')))
        elif e.get('vol') != z.get('vol'):
            rep.behind('quotes[%d] 的卷是 %r，中文版是 %r' % (i, e.get('vol'), z.get('vol')))
        bad_refs = [r for r in e.get('refs') or [] if r not in no_to_id]
        if bad_refs:
            rep.error('quotes[%d] 引用了不存在的英文编号：%s' % (i, bad_refs))
        if ids_of(e.get('refs'), no_to_id) != ids_of(z.get('refs'), zh_no_to_id):
            rep.behind('quotes[%d] 的引用与中文版不同：%s' % (i, e.get('refs')))
    for i, (z, e) in enumerate(zip(za['terms'], ea['terms'])):
        if e.get('id') != z.get('id'):
            rep.error('terms[%d] 的 id 是 %r，中文版是 %r' % (i, e.get('id'), z.get('id')))
        gname = G['terms'].get(e.get('id'))
        if gname is None or e.get('name') != gname:
            rep.error('terms[%d] 的 name 是 %r，译名表里是 %r'
                      % (i, e.get('name'), gname))
        if not (e.get('desc') or '').strip():
            rep.error('terms[%d] 的 desc 是空的' % i)
        if e.get('vol') not in ('dao', 'fa', 'shu', 'qi', 'shi', 'misc'):
            rep.error('terms[%d] 的 vol %r 不是有效卷 id' % (i, e.get('vol')))
        elif e.get('vol') != z.get('vol'):
            rep.behind('terms[%d] 的卷是 %r，中文版是 %r' % (i, e.get('vol'), z.get('vol')))
        zrefs, erefs = z.get('refs') or [], e.get('refs') or []
        if len(zrefs) != len(erefs):
            rep.error('terms[%d] 的 refs 数量与中文版不同' % i)
        for j, (zr, er) in enumerate(zip(zrefs, erefs)):
            if er.get('href') != zr.get('href'):
                rep.error('terms[%d] 的第 %d 个 href 是 %r，应为 %r'
                          % (i, j + 1, er.get('href'), zr.get('href')))
            expected_no = i18n.en_no(zr['no']) if zr.get('no') else ''
            if expected_no and er.get('no') != expected_no:
                rep.error('terms[%d] 的第 %d 个编号是 %r，应为 %r'
                          % (i, j + 1, er.get('no'), expected_no))
    for i, (z, e) in enumerate(zip(za['prompts'], ea['prompts'])):
        if not (e.get('scene') or '').strip():
            rep.error('prompts[%d] 的 scene 是空的' % i)
        keys = [r.get('k') for r in e.get('rows') or []]
        if keys != list(EN['slots']):
            rep.error('prompts[%d] 的槽位是 %s，四要素须依次为 %s'
                      % (i, keys, ' / '.join(EN['slots'])))
        for r in e.get('rows') or []:
            if not (r.get('v') or '').strip():
                rep.error('prompts[%d] 的槽位「%s」是空的' % (i, r.get('k')))
    for i, (z, e) in enumerate(zip(za['refs'], ea['refs'])):
        if not (e.get('title') or '').strip() or not (e.get('body_html') or '').strip():
            rep.error('refs[%d] 的 title 或 body_html 是空的' % i)
        if e.get('kind') not in EN['kinds']:
            rep.error('refs[%d] 的证据类型 %r 不在词表内（%s）'
                      % (i, e.get('kind'), ' / '.join(EN['kinds'])))
        if e.get('as_of') is not None and not re.match(EN['as_of'], str(e['as_of'])):
            rep.error('refs[%d] 的时效标注 %r 格式不对（应为「Month YYYY」）'
                      % (i, e.get('as_of')))
        bad_tags = [t for t in e.get('tags') or [] if t not in no_to_id]
        if bad_tags:
            rep.error('refs[%d] 的 tags 含不存在的英文编号：%s' % (i, bad_tags))
        if ids_of(e.get('tags'), no_to_id) != ids_of(z.get('tags'), zh_no_to_id):
            rep.behind('refs[%d] 的 tags 与中文版不同：%s' % (i, e.get('tags')))
        hrefs = re.findall(r'href="([^"]+)"', e.get('ru_html') or '')
        if hrefs != re.findall(r'href="([^"]+)"', z.get('ru_html') or ''):
            rep.behind('refs[%d] 的出处链接与中文版不同' % i)
        if not (e.get('ru_html') or '').strip():
            rep.error('refs[%d] 的 ru_html 是空的' % i)
    for i, (z, e) in enumerate(zip(za['notes'], ea['notes'])):
        if not (e.get('title') or '').strip() or not (e.get('text') or '').strip():
            rep.error('notes[%d] 的 title 或 text 是空的' % i)
    text = '\n'.join(walk_strings({k: v for k, v in ea.items()}))
    scan_text(text, 'appendix.yaml', name_to_id, no_to_id, rep)
    for letter in 'ABCD':
        n_zh = '\n'.join(walk_strings(za)).count('附' + letter)
        n_en = len(re.findall(r'\bAppendix\s+%s\b' % letter, text))
        if n_zh != n_en:
            rep.behind('appendix.yaml 提到 Appendix %s %d 处，中文版「附%s」%d 处'
                       % (letter, n_en, letter, n_zh))


def check_site(zs, es, rep, name_to_id, no_to_id, body_text):
    meta = es.get('meta') or {}
    if meta.get('lang') != 'en':
        rep.error('site.yaml 的 meta.lang 是 %r，应为 en' % meta.get('lang'))
    if meta.get('og_locale') != 'en_US':
        rep.error('site.yaml 的 meta.og_locale 是 %r，应为 en_US' % meta.get('og_locale'))
    if not (meta.get('og_url') or '').endswith('/en/'):
        rep.error('site.yaml 的 meta.og_url 应以 /en/ 结尾（现为 %r）' % meta.get('og_url'))
    for key in ('title', 'description', 'og_title', 'og_description'):
        if not (meta.get(key) or '').strip():
            rep.error('site.yaml 的 meta.%s 是空的' % key)
    hero = es.get('hero') or {}
    words = [w.strip() for w in re.split(r'[·・•]', hero.get('h1') or '') if w.strip()]
    if len(words) != 5:
        rep.error('hero.h1 按「·」拆开应是五段（对应五卷），现为 %d 段' % len(words))
    if not (hero.get('thesis_md') or '').strip():
        rep.error('hero.thesis_md 是空的')
    zstats = [s.get('href') for s in zs['hero']['stats']]
    estats = [s.get('href') for s in hero.get('stats') or []]
    if zstats != estats:
        rep.behind('hero.stats 的 href 与中文版不同：%s' % estats)
    for st in hero.get('stats') or []:
        if not (st.get('unit') or '').strip() or not (st.get('label') or '').strip():
            rep.error('hero.stats 有一项缺 unit 或 label')
        if st.get('href') not in STAT_SOURCES:
            rep.error('hero 统计「%s」的 href %s 未登记派生来源' % (st.get('label'), st.get('href')))
    vm = es.get('volmap') or {}
    for key in ('label', 'nav'):
        if not (vm.get(key) or '').strip():
            rep.error('volmap.%s 是空的' % key)
    zax = (zs.get('volmap') or {}).get('axioms') or {}
    eax = vm.get('axioms') or {}
    if len(eax.get('items') or []) != len(zax.get('items') or []):
        rep.behind('volmap.axioms 英文 %d 条，中文 %d 条'
                   % (len(eax.get('items') or []), len(zax.get('items') or [])))
    for a in eax.get('items') or []:
        if not (a.get('title') or '').strip() or not (a.get('text') or '').strip():
            rep.error('volmap.axioms 有一项缺 title 或 text')
    howto = es.get('howto') or {}
    zc, ec = zs['howto']['cards'], howto.get('cards') or []
    if len(ec) != len(zc):
        rep.behind('howto.cards 英文 %d 张，中文 %d 张' % (len(ec), len(zc)))
    for i, (z, e) in enumerate(zip(zc, ec)):
        for key in ('vol', 'no', 'title', 'exp'):
            if not str(e.get(key) or '').strip():
                rep.error('howto.cards[%d] 缺 %s' % (i, key))
        for key in ('vol',):
            if e.get(key) != z.get(key):
                rep.behind('howto.cards[%d] 的 vol 与中文版不同' % i)
        if (e.get('go') or {}).get('href') != (z.get('go') or {}).get('href'):
            rep.behind('howto.cards[%d] 的 go.href 与中文版不同' % i)
        if not (e.get('go') or {}).get('text'):
            rep.error('howto.cards[%d] 的 go.text 是空的' % i)
    for path, s in _pairs(es):
        if '{read_minutes}' in s and path != '.howto.cards[].exp':
            rep.error('site.yaml 的 %s 出现 {read_minutes}——只允许写在 howto.cards 的 exp 里' % path)
        if re.search(r'\b\d+\s*(?:minutes|min)\b', s, re.I):
            rep.error('site.yaml 的 %s 手写了时长「%s」——用 {read_minutes} 占位符' % (path, s))
    if not (es.get('index') or {}).get('label'):
        rep.error('index.label 是空的')
    low = body_text.lower()
    for w in (es.get('no_hit') or {}).get('suggestions') or []:
        if not w or w.lower() not in low:
            rep.error('无结果面板的入手词「%s」在卡片正文里搜不到' % w)
    apx = es.get('appendix') or {}
    zg = [g.get('href') for g in zs['appendix']['groups']]
    eg = [g.get('href') for g in apx.get('groups') or []]
    if zg != eg:
        rep.behind('appendix.groups 的 href 与中文版不同：%s' % eg)
    for g in apx.get('groups') or []:
        letter = {'#apx-quote': 'A', '#apx-term': 'B', '#apx-prompt': 'C',
                  '#apx-src': 'D'}.get(g.get('href') or '')
        ga = G['appendix'].get(letter)
        if ga is None:
            rep.error('appendix.groups 的 href %r 不在 #apx-quote/term/prompt/src 内' % g.get('href'))
            continue
        for key in ('no', 'text'):
            if g.get(key) != ga[key]:
                rep.error('appendix.groups 的 %s 是 %r，译名表里是 %r'
                          % (key, g.get(key), ga[key]))
        lbl = ((apx.get('labels') or {}).get(g['href'][1:]) or {}).get('text')
        if lbl != ga['label']:
            rep.error('appendix.labels[%s] 是 %r，译名表里是 %r'
                      % (g['href'], lbl, ga['label']))
    if not (apx.get('banner_md') or '').strip():
        rep.error('appendix.banner_md 是空的')
    # 末页「关于我」：中英两份必须同构。组 id 与卡片 id 不一致时，对照页
    # 的侧栏条目会指到一处不存在的地方——这是错，不是「英文落后」。
    zab = zs.get('about') or {}
    eab = es.get('about') or {}
    if not eab:
        rep.error('site.yaml 缺少 about（末页「关于我」）')
    else:
        for key in ('group_id', 'name'):
            if not (eab.get(key) or '').strip():
                rep.error('about.%s 是空的' % key)
        if eab.get('group_id') != zab.get('group_id'):
            rep.error('about.group_id 与中文版不同（%r / %r）'
                      % (eab.get('group_id'), zab.get('group_id')))
        zc = zab.get('cards') or []
        ec = eab.get('cards') or []
        if len(ec) != len(zc):
            rep.behind('about.cards 英文 %d 张，中文 %d 张' % (len(ec), len(zc)))
        for i, (z, e) in enumerate(zip(zc, ec)):
            for key in ('id', 'title', 'role_md', 'bio_md', 'link_text', 'url'):
                if not str(e.get(key) or '').strip():
                    rep.error('about.cards[%d] 缺 %s' % (i, key))
            if e.get('id') != z.get('id'):
                rep.error('about.cards[%d] 的 id 与中文版不同' % i)
            if e.get('url') != z.get('url'):
                rep.behind('about.cards[%d] 的 url 与中文版不同' % i)
            for key in ('title', 'role_md', 'bio_md', 'link_text'):
                if re.search(r'[一-鿿]', str(e.get(key) or '')):
                    rep.error('about.cards[%d].%s 里还有中文' % (i, key))
    text = '\n'.join(walk_strings(es))
    scan_text(text, 'site.yaml', name_to_id, no_to_id, rep)
    for letter in 'ABCD':
        n_zh = '\n'.join(walk_strings(zs)).count('附' + letter)
        n_en = len(re.findall(r'\bAppendix\s+%s\b' % letter, text))
        if n_zh != n_en:
            rep.behind('site.yaml 提到 Appendix %s %d 处，中文版「附%s」%d 处'
                       % (letter, n_en, letter, n_zh))


def _pairs(o, path=''):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _pairs(v, path + '.' + str(k))
    elif isinstance(o, list):
        for v in o:
            yield from _pairs(v, path + '[]')
    elif isinstance(o, str):
        yield path, o


def load_en(name):
    """读 content/en/ 下的 YAML；写错缩进或引号时给一句人话，不甩堆栈。"""
    path = 'content/en/' + name
    try:
        return load_yaml(path)
    except yaml.YAMLError as e:
        mark = getattr(e, 'problem_mark', None)
        where = '（第 %d 行）' % (mark.line + 1) if mark else ''
        raise SystemExit('%s 解析失败%s：%s\n（值里有「: 」或以特殊字符开头时要加引号）'
                         % (path, where, getattr(e, 'problem', e)))


def run(argv):
    global EN, G
    EN = i18n.config('en')
    G = i18n.glossary()
    i18n.ui_strings('en')   # 键与占位符配对；出错由 main() 转成校验失败
    strict = '--strict' in argv
    ids = [a for a in argv if not a.startswith('--')]
    rep = Report()

    zh = load_all_principles()
    zh_by_id = {p['id']: p for p in zh}
    za = load_yaml('content/appendix.yaml')
    if not ids:
        # 英文版还没建全时给一句人话，而不是 FileNotFoundError 的堆栈
        missing = [n for n in ('volumes.yaml', 'appendix.yaml', 'site.yaml')
                   if not os.path.isfile(os.path.join(i18n.ROOT, 'content', 'en', n))]
        if missing:
            print('缺少 content/en/%s——英文版尚未建全' % '、'.join(missing))
            return 1
    d = i18n.principles_dir('en')
    if ids:
        candidates = list(ids)
    else:
        # 并集：中文缺的英文卡要报，英文目录里多出的 z99.md 也不能漏检
        extra = {fn[:-3] for fn in os.listdir(d) if fn.endswith('.md')}
        candidates = sorted(set(zh_by_id) | extra)
    en = []
    for pid in candidates:
        path = os.path.join(d, pid + '.md')
        if not os.path.isfile(path):
            rep.error('缺少英文卡片 %s（用 tools/en_helper.py brief %s 开始翻译）'
                      % (pid, pid))
            continue
        try:
            p = load_principle(path)
        except (Exception, SystemExit) as e:
            rep.error('英文卡片 %s 解析失败：%s' % (pid, e))
            continue
        if p.get('id') and p['id'] != pid:
            rep.error('principles/%s.md 的 id 是 %r（文件名须等于 id）'
                      % (pid, p['id']))
        en.append(p)
    en_by_id = {p['id']: p for p in en if p.get('id')}
    no_to_id = {}
    for p in en:
        no = p.get('no')
        if not no:
            continue
        if no in no_to_id:
            rep.error('英文编号 %s 同时属于 %s 与 %s——编号必须唯一'
                      % (no, no_to_id[no], p.get('id')))
        else:
            no_to_id[no] = p.get('id')
    zh_no_to_id = {p['no']: p['id'] for p in zh}
    expected_no_to_id = {}
    for zp in zh:
        try:
            expected_no_to_id[i18n.en_no(zp['no'])] = zp['id']
        except SystemExit:
            pass

    if ids:
        # 只查几张卡时，名称与编号表都按中文版/译名表补全；否则卡里引用
        # 另一张未选中的卡会被误报为不存在。只限制「检查哪些卡的正文」。
        no_to_id = expected_no_to_id
        allp = [{'id': pid, 'short': G['principles'][pid]['short'],
                 'title': G['principles'][pid]['title']} for pid in zh_by_id
                if pid in G['principles']]
        allterms = []
        for t in za['terms']:
            name = G['terms'].get(t['id'])
            if name:
                allterms.append({'id': t['id'], 'name': name})
        name_to_id, conflicts = build_name_index(allp, allterms)
    else:
        name_to_id, conflicts = build_name_index(en, load_en('appendix.yaml')['terms'])
    for name, targets in conflicts:
        rep.error('名称「%s」同时指向多个条目：%s' % (name, ' / '.join(targets)))

    term_refs = {}
    for t in za['terms']:
        name = G['terms'].get(t['id'])
        if not name:
            rep.error('glossary.yaml 缺少术语 %s 的英文名' % t['id'])
            continue
        term_refs[name] = [r.get('href') for r in t['refs']]
    # 附D 的 tags 是中文编号；这里换成英文编号，才和英文卡片的 no 对得上
    tagged = set()
    for r in za['refs']:
        for tag in r.get('tags') or []:
            try:
                tagged.add(i18n.en_no(tag))
            except SystemExit:
                rep.error('附D 条目 %r 的编号 %s 无法换算成英文'
                          % (r.get('title', '')[:20], tag))

    for p in en:
        check_principle(p, zh_by_id.get(p.get('id')), rep, name_to_id, no_to_id,
                        term_refs, tagged)

    if not ids:
        zv, zs = load_yaml('content/volumes.yaml'), load_yaml('content/site.yaml')
        ev = load_en('volumes.yaml')
        ea = load_en('appendix.yaml')
        es = load_en('site.yaml')
        check_volumes(zv, ev, rep, name_to_id, no_to_id)
        check_rendered_coverage(en_by_id, ev, rep)
        check_appendix(za, ea, rep, name_to_id, no_to_id, zh_no_to_id)
        check_site(zs, es, rep, name_to_id, no_to_id,
                   '\n'.join(principle_text(p) for p in en))
        print('英文版：原则 %d 条，附录：金句 %d / 术语 %d / 提示词 %d / 出处 %d'
              % (len(en), len(ea['quotes']), len(ea['terms']),
                 len(ea['prompts']), len(ea['refs'])))
    else:
        print('已查 %d 张卡：%s' % (len(en), ' '.join(ids)))

    if rep.drift:
        print('\n落后于中文版 %d 条%s：' % (len(rep.drift), '（--strict 下算错误）' if not strict else ''))
        for m in rep.drift:
            print('  ·', m)
    if rep.errors:
        print('\n错误 %d 条：' % len(rep.errors))
        for m in rep.errors:
            print('  ×', m)
        return 1
    if strict and rep.drift:
        return 1
    print('\n校验通过' if not rep.drift else '\n英文版自身校验通过（与中文版有差异，见上）')
    return 0


def main(argv):
    """命令行入口：任何英文内容异常都转成非零退出码，不甩堆栈。

    build.py 还会再兜一层；这里先给出可读原因。需要定位校验器自身的
    异常时加 --debug 打印完整 traceback。
    """
    try:
        return run(argv)
    except SystemExit as e:
        print('\n× 英文内容校验中止：%s' % (e or '进程提前退出'))
        return 1
    except Exception as e:
        print('\n× 英文内容校验异常：%s: %s' % (type(e).__name__, e))
        if '--debug' in argv:
            traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
