"""检查 HTML 闭合、重复 id、失效的页内锚点与本地资源引用。

默认检查 dist/index.html。
"""
import os
import re
import sys
from urllib.parse import unquote, urlsplit

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import repo_root, setup

setup()

VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
        'meta', 'param', 'source', 'track', 'wbr'}

# 只认 id 属性本身：\bid= 会把 data-site-id= 这类以 id 结尾的属性也当成 id
# （产物里就有 data-site-id），两处 data-card-id 撞车会被报成「重复的 id」。
_ID_RE = re.compile(r'(?<![\w-])id="([^"]+)"')


def _blank(m):
    """把注释 / script / style 整段换成等量的换行。

    换空串会让行号整体前移：产物 6400 多行，剥掉 CSS 与 JS 只剩 2600 行，
    正文里报的「第 N 行」能差出三千多行，等于没给行号。留等量换行，
    后面所有 m.start() 数出来的行号就与原文对齐。
    """
    return '\n' * m.group(0).count('\n')


def check_ids(html):
    """重复的 id：分页模式里页 id / 卷头 id 撞车，浏览器只会认第一个，
    另一处永远打不开。内容层校验看不到这个（问题出在模板渲染），
    所以在这里查产物。"""
    problems = []
    seen = {}
    for m in _ID_RE.finditer(html):
        i = m.group(1)
        if i in seen:
            line = html[:m.start()].count('\n') + 1
            problems.append('重复的 id「%s」（第 %d 行与第 %d 行）'
                            % (i, seen[i], line))
        else:
            seen[i] = html[:m.start()].count('\n') + 1
    return problems


def check_nav_anchors(html):
    """侧栏与正文的页内锚点必须指向真实存在的元素。

    侧栏一级目录（卷组标题 .nav-volhead）指向卷首 #vol-xxx，
    二级条目指向卷内小节 #g-xxx-1 —— 锚点写错时浏览器静默不跳，
    页面上什么都看不出来，所以在这里查产物。
    """
    problems = []
    ids = set(_ID_RE.findall(html))
    # 只查页内锚点（#…）：外链与脚本链接不在此列
    for m in re.finditer(r'<a\b[^>]*\bhref="#([^"]+)"[^>]*>', html):
        target = m.group(1)
        if target and target not in ids:
            line = html[:m.start()].count('\n') + 1
            problems.append('第 %d 行：锚点 #%s 没有对应的元素' % (line, target))
    return problems


def check_local_refs(html, path):
    """相对路径指向的页面、目录首页、图标和图片必须存在。

    子目录版本最容易漏算前缀：中英对照页的 favicon 若写成 icon.jpg，
    HTML 结构和页内锚点都仍然合法，只有浏览器会收到 404。语言切换使用
    en/、zh-en/ 这样的目录地址；目录下有 index.html 才算有效目标。
    """
    problems = []
    tag_re = re.compile(r'<(?:a|link|img|script)\b[^>]*>', re.I)
    attr_re = re.compile(r'(?<![\w-])(?:href|src)="([^"]*)"', re.I)
    base = os.path.dirname(os.path.abspath(path))
    for tag in tag_re.finditer(html):
        for attr in attr_re.finditer(tag.group(0)):
            value = attr.group(1)
            parsed = urlsplit(value)
            if (not value or parsed.scheme or parsed.netloc
                    or not parsed.path or parsed.path.startswith('/')):
                continue
            target = os.path.normpath(os.path.join(base, unquote(parsed.path)))
            target_exists = os.path.isfile(target) or (
                os.path.isdir(target)
                and os.path.isfile(os.path.join(target, 'index.html')))
            if not target_exists:
                line = html[:tag.start()].count('\n') + 1
                problems.append('第 %d 行：本地资源 %s 不存在（%s）'
                                % (line, value, os.path.relpath(target, base)))
    return problems


def check(path):
    html = open(path, encoding='utf-8').read()
    # 去掉注释、script、style 内容（留等量换行，行号与原文对齐）
    html = re.sub(r'<!--.*?-->', _blank, html, flags=re.S)
    html = re.sub(r'<script\b.*?</script>', _blank, html, flags=re.S | re.I)
    html = re.sub(r'<style\b.*?</style>', _blank, html, flags=re.S | re.I)

    stack = []
    problems = []
    for m in re.finditer(r'<(/?)([a-zA-Z][\w-]*)([^>]*?)(/?)>', html):
        closing, name, selfclose = m.group(1), m.group(2).lower(), m.group(4)
        if name in VOID or selfclose == '/':
            continue
        line = html[:m.start()].count('\n') + 1
        if not closing:
            stack.append((name, line))
        else:
            if not stack:
                problems.append('第 %d 行：多余的 </%s>' % (line, name))
            elif stack[-1][0] == name:
                stack.pop()
            else:
                # 找最近同名
                found = None
                for i in range(len(stack) - 1, -1, -1):
                    if stack[i][0] == name:
                        found = i
                        break
                if found is None:
                    problems.append('第 %d 行：孤立的 </%s>' % (line, name))
                else:
                    unclosed = stack[found + 1:]
                    for n, ln in unclosed:
                        problems.append('第 %d 行的 <%s> 未闭合（在第 %d 行被 </%s> 打断）'
                                        % (ln, n, line, name))
                    del stack[found:]
    for n, ln in stack:
        problems.append('第 %d 行的 <%s> 始终未闭合' % (ln, n))
    problems += check_ids(html)
    problems += check_nav_anchors(html)
    problems += check_local_refs(html, path)
    return problems


# 默认查当前产物（发布入口），不是历史上那份 legacy——legacy 自带已知未闭合标签，
# 拿它当默认目标，日复一日检的都是旧文件，等于没检。
# 退出码随结果走：有问题非零（verify.py / CI 靠退出码判闸门是否拦下）。
bad = 0
for f in sys.argv[1:] or [os.path.join(repo_root(), 'dist', 'index.html')]:
    probs = check(f)
    bad += bool(probs)
    print('=== %s：%d 处问题' % (f, len(probs)))
    for p in probs[:20]:
        print('   ', p)
sys.exit(1 if bad else 0)
