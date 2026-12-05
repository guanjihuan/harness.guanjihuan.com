"""块渲染器：把内容文件里的 ::: 块转成 HTML。

散文块（core/exp/evi/aside）走 Markdown；结构化块（duo/tips/…）走 YAML 载荷。
"""
import re

import markdown

from .reflinks import link_refs

MD = markdown.Markdown(extensions=['extra', 'sane_lists'], output_format='html')

# legacy 用 <b>/<em>，Markdown 输出 <strong>/<em>；
# CSS 选择器是 b（.aside b / .tips li b / .core em），故强标签统一还原为 b。
_STRONG_RE = re.compile(r'<strong>(.*?)</strong>', re.S)

# 内容里能进 HTML 属性 / 内联 style 的值，只放行白名单形状，
# 避免内容写错一个引号就把标签结构撑破。
# exp 的 gap 只放行间距梯度 --sp-1..4 的四个值（6/12/18/24px）：
# 全站卡内间距只取这四档（tokens.css），10px 这类档外值会造出第五种呼吸。
_GAP_RE = re.compile(r'^(?:6|12|18|24)px$')
_COLOR_RE = re.compile(r'^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$')
# 公式片段的 t 决定 class，只能取这四种；校验与渲染共用同一份白名单。
FORMULA_PART_TYPES = frozenset({'text', 'st', 'fn', 'cm'})
# md_inline 的段界保护：单个裸换行（前后都不是换行）提升成段界。
# 已是 \n\n 的不动（作者显式写的双换行）。YAML 折叠标量见 blocks.py
# md_inline 的注释。
_PARA_RE = re.compile(r'(?<!\n)\n(?!\n)')
# 内容里的①②③只是序号；显示层已有圆形底，保留圈字符会变成「圈中套圈」。
# str.translate 的键必须是 Unicode 码位（用 ord），字符键会被静默忽略。
_TIP_MARKERS = {0x2460 + i: str(i + 1) for i in range(20)}


def _normalize_tags(html):
    html = _STRONG_RE.sub(r'<b>\1</b>', html)
    return html


def _convert(text):
    """Markdown 实例是模块级单例，但 convert() 不会自动复位：
    脚注（[^1]）与引用式链接定义（[x]: url）会跨块累积，
    上一次的脚注整段重复输出到后面的每一个块里（还会产生重复 DOM id）。
    每次转换前 reset，保证块与块之间状态互不污染。"""
    MD.reset()
    return MD.convert(text)


def md_inline(text):
    """行内 Markdown → HTML（不产生 <p> 包裹）。"""
    if not text:
        return ''
    # 段界保护：YAML 的单引号标量跨行折叠会把「一个空行」压成单个 \n，
    # Markdown 眼里这就不是段落分隔（要两个连续换行才分段），于是
    # 两段文字渲染成一个 <p>——页面上段距消失，两段贴死成一块灰
    # （兜底卷 logic_md 实测）。作者多写一个空行（\n\n\n）能绕过，
    # 但这条规则没人记得住。这里把「裸单换行两侧都是文字」提升成
    # 段界：与卡内散文块（::: exp 按空行分段）的口径一致。
    text = _PARA_RE.sub(r'\n\n', text)
    html = _normalize_tags(_convert(text)).strip()
    # 去掉 markdown 生成的 <p> 包裹
    if html.startswith('<p>') and html.endswith('</p>') and html.count('<p>') == 1:
        html = html[3:-4]
    # 括号剥引用后剩下的裸编号（「那是方法01 所说的“放”」）转成站内链接：
    # 编号即锚点，散文里的编号从暗号变成能点的路标。
    return link_refs(html)


def esc(s):
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;').replace("'", '&#39;'))


# ------------------------------------------------------------------ 各块渲染
def render_core(b):
    return '<div class="core">%s</div>' % md_inline(b['md'])


def render_exp(b):
    gap = b.get('gap') or ''
    if gap and not _GAP_RE.match(str(gap)):
        gap = ''
    style = ' style="margin-top:%s"' % gap if gap else ''
    return '<div class="exp"%s>%s</div>' % (style, md_inline(b['md']))


def _inject_lbl(html, lbl):
    """块标签放进正文首段内部，不放在 <p> 之前。

    多段落的 evi/aside 里 md_inline 产出 <p>…</p><p>…</p>；标签若留在
    <p> 外面（块级元素会把行内流顶开），标签就独占一行——与其余
    「标签与正文首行同行」的块排法不一致。首段是 <p> 时把标签移进去；
    纯行内内容不动（本来就在同一行）。"""
    if html.startswith('<p>') and not html.startswith('<p><span class="lbl">'):
        return html[:3] + lbl + html[3:]
    return lbl + html


def render_evi(b):
    lbl = b.get('label') or ''
    span = '<span class="lbl">%s</span>' % esc(lbl) if lbl else ''
    out = '<div class="evi">' + _inject_lbl(md_inline(b['md']), span)
    return out + '</div>'


def render_aside(b):
    lbl = b.get('label') or ''
    span = '<span class="lbl">%s</span>' % esc(lbl) if lbl else ''
    return '<div class="aside">' + _inject_lbl(md_inline(b['md']), span) + '</div>'


def render_duo(b):
    out = ['<div class="duo">']
    for it in b['items']:
        out.append('<div class="d twin">')
        if it.get('title'):
            out.append('<b class="t">%s</b>' % esc(it['title']))
        out.append(md_inline(it.get('text', '')))
        out.append('</div>')
    out.append('</div>')
    return '\n'.join(out)


def render_tips(b):
    out = ['<ul class="tips">']
    for it in b['items']:
        out.append('<li>')
        if it.get('marker'):
            marker = str(it['marker']).translate(_TIP_MARKERS)
            out.append('<span class="tn">%s</span>' % esc(marker))
        if it.get('title'):
            out.append('<b>%s</b>' % esc(it['title']))
        out.append(md_inline(it.get('text', '')))
        out.append('</li>')
    out.append('</ul>')
    return '\n'.join(out)


def render_spectrum(b):
    n = len(b['cells'])
    out = ['<div class="spectrum">']
    cap = b.get('caption') or []
    if cap:
        out.append('<div class="sp-cap">')
        for c in cap:
            out.append('<span>%s</span>' % esc(c))
        out.append('</div>')
    # 列数随格数走（上限 6）：宽屏一行排下全部格子——四格量表按旧写死
    # 的 6 列排会空出两格，看起来像渲染坏了。窄屏仍退 3 列 / 2 列折行。
    out.append('<div class="sp-track" style="--spn:%d">' % min(n, 6))
    for c in b['cells']:
        color = c.get('color') or ''
        if not _COLOR_RE.match(str(color)):
            color = ''
        style = ' style="background:%s"' % color if color else ''
        out.append('<div class="sp-cell"%s>' % style)
        out.append('<div class="a">%s</div>' % esc(c['a']))
        out.append('<div class="b">%s</div>' % esc(c['b']))
        out.append('</div>')
    out.append('</div>')
    out.append('</div>')
    return '\n'.join(out)


def render_steps(b):
    out = ['<div class="steps">']
    items = b['items']
    for i, it in enumerate(items):
        out.append('<div class="step">')
        if it.get('n'):
            out.append('<span class="sn">%s</span>' % esc(it['n']))
        if it.get('title'):
            out.append('<b>%s</b>' % esc(it['title']))
        out.append(md_inline(it.get('text', '')))
        if i < len(items) - 1:
            out.append('<span class="step-link" aria-hidden="true">→</span>')
        out.append('</div>')
    out.append('</div>')
    return '\n'.join(out)


def render_ratio(b):
    out = ['<div class="ratio">']
    for it in b['items']:
        # cls 是内容层给的 class 名（r5 / r95），与其它进属性的字段一样过 esc——
        # 写错一个引号就可能撑破标签
        out.append('<div class="%s">' % esc(it.get('cls', '')))
        out.append('<div class="pct">%s</div>' % esc(it.get('pct', '')))
        out.append('<div class="lbl2">%s</div>' % esc(it.get('label', '')))
        out.append('</div>')
    out.append('</div>')
    return '\n'.join(out)


def render_formula(b):
    """公式块：把「键 = 值  # 注释」合成一行。

    原始 parts 是扁平数组（cm / text / st / fn 交替），
    若每个 part 各占一行，读出来是「注释在值前面、键和值被拆成两行」的坏伪代码。
    这里按行重组：text 开一行，其后的 st/fn 接在同行，cm 作为行尾注释。
    """
    lines = []
    cur = []
    last = None
    commented = False

    def flush():
        if cur:
            lines.append(''.join(cur))
            del cur[:]

    for p in b['parts']:
        t = p.get('t')
        # 非法值在内容校验阶段会报错；渲染器仍退到 cm，避免把 t 拼进 class。
        if t not in FORMULA_PART_TYPES:
            t = 'cm'
        v = p.get('v', '')
        if t == 'text':
            # 函数名后面跟的参数列表属于同一行（prompt (a, b, c)）
            if last == 'fn':
                cur.append(' ' + esc(v))
            else:
                flush()
                cur.append(esc(v))
            last = 'text'
            commented = False
        elif t in ('st', 'fn'):
            if t == 'fn' and (not cur or commented):
                # 函数名另起一行：上一行已经带行尾注释了
                flush()
                cur.append('<span class="%s">%s</span>' % (t, esc(v)))
                last = 'fn'
                commented = False
            else:
                if not cur:
                    cur.append('')
                cur.append(' <span class="%s">%s</span>' % (t, esc(v)))
                last = t
        else:
            if cur:
                cur.append('  <span class="%s">%s</span>' % (t, esc(v)))
                commented = True
            else:
                cur.append('<span class="%s">%s</span>' % (t, esc(v)))
            last = t
    flush()

    return '<div class="formula">\n%s\n</div>' % '\n'.join(lines)


def render_plan(b):
    out = ['<div class="plan">']
    for it in b['items']:
        out.append('<div class="plan-card">')
        out.append('<div class="ph">%s</div>' % esc(it['head']))
        out.append('<div class="pb">%s</div>' % md_inline(it.get('body', '')))
        out.append('</div>')
    out.append('</div>')
    return '\n'.join(out)


def render_map(b):
    """能力地图：若干「能力 → 落点」一格一项，tail（担责）单独收尾。

    k（能力名）与 to（落点）是短词，esc 后直出；d（一句解释）走
    md_inline——解释里带「见『某原则』」的路标时才点得动。
    cols 覆盖默认列数（五项能力清单的 5）：三锚点一类紧凑图写 3。
    """
    def _chip(it, cls):
        out = ['<div class="mi%s">' % ((' ' + cls) if cls else '')]
        out.append('<div class="mrow"><span class="mk">%s</span>' % esc(it.get('k', '')))
        if it.get('to'):
            out.append('<span class="ma" aria-hidden="true">→</span>'
                       '<span class="mv">%s</span>' % esc(it['to']))
        out.append('</div>')
        d = it.get('d') or ''
        if d:
            out.append('<div class="mn">%s</div>' % md_inline(d))
        out.append('</div>')
        return '\n'.join(out)

    cols = b.get('cols')
    # cols 是内容层给的列数：样式只有默认五列与 map-3 两种（cards.css），
    # 其它数字没有对应的类名，渲染出来仍是五列——只认 3，其余按默认走。
    cls = ' map-3' if str(cols) == '3' else ''
    out = ['<div class="map%s">' % cls]
    for it in b['items']:
        out.append(_chip(it, ''))
    tail = b.get('tail') or {}
    if tail:
        out.append(_chip(tail, 'tail'))
    out.append('</div>')
    return '\n'.join(out)


RENDERERS = {
    'core': render_core,
    'exp': render_exp,
    'evi': render_evi,
    'aside': render_aside,
    'duo': render_duo,
    'tips': render_tips,
    'spectrum': render_spectrum,
    'steps': render_steps,
    'ratio': render_ratio,
    'formula': render_formula,
    'plan': render_plan,
    'map': render_map,
}


def render_block(b):
    fn = RENDERERS.get(b['type'])
    if fn is None:
        raise SystemExit('未知块类型: %s' % b['type'])
    return fn(b)
