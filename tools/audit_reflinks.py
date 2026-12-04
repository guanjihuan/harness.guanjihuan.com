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
    """只收集链接外的可见文本；属性、脚本与样式都不是正文路标。"""

    def __init__(self):
        super().__init__()
        self.anchor_depth = 0
        self.skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.anchor_depth += 1
        elif tag in ('script', 'style'):
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag == 'a':
            self.anchor_depth = max(0, self.anchor_depth - 1)
        elif tag in ('script', 'style'):
            self.skip_depth = max(0, self.skip_depth - 1)

    def handle_data(self, data):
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

    links = re.findall(
        r'<a class="ref-link" href="#([^"]+)">「([^」]+)」</a>', html)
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
