"""审计名称路标：产物里已登记的「名称」不应残留为不可点文本。

与 check.py 的分工：
- check.py 在内容层拦住明确指向不存在条目的引用；
- 本工具在产物层检查所有展示面，防止新增模板忘了套 reflink / md。

用法：先 python build.py，再 python tools/audit_reflinks.py。
"""
import os
import re
import sys
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import setup

setup()

from render.content import load_all_principles, load_yaml, read
from render.reflinks import build_name_index


class TextOutsideLinks(HTMLParser):
    """只收集链接外的可见文本；属性、脚本与样式都不是正文路标。

    顺带记下每个 a.ref-link 的 (目标 id, 链接文字)：名称路标的处数由它
    现算，不靠一条要求属性顺序与包裹层完全一致的字符串正则——模板动一下
    正则就数不到，报告里的「N 处」静默变成 0，闸门却照样通过。
    """

    def __init__(self):
        super().__init__()
        self.anchor_depth = 0
        self.skip_depth = 0
        self.parts = []
        self.links = []      # (目标 id, 链接文字)
        self._cur = None     # 正在收集的 ref-link：[目标 id, [文字片段]]

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.anchor_depth += 1
            d = dict(attrs)
            href = d.get('href') or ''
            if 'ref-link' in (d.get('class') or '').split() and href.startswith('#'):
                self._cur = [href[1:], []]
        elif tag in ('script', 'style'):
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag == 'a':
            self.anchor_depth = max(0, self.anchor_depth - 1)
            if self._cur is not None:
                self.links.append((self._cur[0], ''.join(self._cur[1])))
                self._cur = None
        elif tag in ('script', 'style'):
            self.skip_depth = max(0, self.skip_depth - 1)
        elif tag in ('div', 'p', 'li', 'section', 'h1', 'h2', 'h3', 'h4', 'td'):
            # 块级元素结束了而 <a> 还没闭合（产物不该有，防御）：到此为止，
            # 别让后面所有文字都算进这一条链接，把「N 处」撑大。
            self._cur = None

    def handle_data(self, data):
        if self._cur is not None:
            self._cur[1].append(data)
        if not self.anchor_depth and not self.skip_depth:
            self.parts.append(data)


def main():
    principles = load_all_principles()
    appendix = load_yaml('content/appendix.yaml')
    names, conflicts = build_name_index(
        principles, appendix.get('terms') or [])
    if conflicts:
        print('名称注册表有冲突：%r' % conflicts)
        return 1

    html = read('dist/index.html')
    parser = TextOutsideLinks()
    parser.feed(html)
    text = '\n'.join(parser.parts)

    missed = []
    for name, target in sorted(names.items()):
        token = '「%s」' % name
        count = text.count(token)
        if count:
            missed.append((name, target, count))

    # 名称路标 = 文字是「…」的 ref-link（编号路标「方法01」与附录组「附D」不是）
    links = [(target, text) for target, text in parser.links
             if text.startswith('「') and text.endswith('」')]
    print('名称路标 %d 处，覆盖 %d 个目标条目'
          % (len(links), len({target for target, _ in links})))
    if missed:
        print('× 链接外仍有 %d 个已登记名称：' % len(missed))
        for name, target, count in missed:
            print('  - 「%s」→ #%s，残留 %d 处' % (name, target, count))
        return 1
    print('√ 链接外无已登记名称残留')
    return 0


if __name__ == '__main__':
    sys.exit(main())
