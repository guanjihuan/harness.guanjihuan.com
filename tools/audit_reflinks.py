"""审计名称路标：产物里已登记的名称不应残留为不可点文本。

与 check.py / check_en.py 的分工：
- 校验器在内容层拦住明确指向不存在条目的引用；
- 本工具在产物层检查所有展示面，防止新增模板忘了套 reflink / md。

两版都查：中文看「名称」，英文看 [[名称]]，并额外要求英文产物里不出现
任何 [[ ]]（它是显式路标语法，漏转链就是 bug）。英文页此前不在审计
范围内——英文转链一旦回退，页面上印出 [[Why now]] 也没有一道闸会红。
中英对照页两种文字都有，两个名称表各查一遍。

用法：先 python build.py，再 python tools/audit_reflinks.py。
"""
import os
import re
import sys
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import setup, repo_root

setup()

from render.content import load_all_principles, load_yaml, read
from render.reflinks import build_name_index

ROOT = repo_root()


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


MARK_EN = re.compile(r'\[\[[^\[\]\n]{1,80}\]\]')


def audit(lang, out_path):
    """审计一版产物里的一种语言；返回 (是否通过, 报告行)。

    lang 决定名称表与路标形状（中文「名称」/ 英文 [[名称]]），out_path
    是产物路径——对照页两种语言都有，两个名称表各查一遍。
    """
    en = lang == 'en'
    principles = load_all_principles(
        os.path.join(ROOT, 'content', 'en', 'principles') if en else None)
    appendix = load_yaml('content/en/appendix.yaml' if en else 'content/appendix.yaml')
    names, conflicts = build_name_index(
        principles, appendix.get('terms') or [])
    if conflicts:
        return False, ['名称注册表有冲突：%r' % conflicts]

    if not os.path.isfile(os.path.join(ROOT, out_path)):
        return False, ['缺少 %s，先运行 python build.py' % out_path]
    parser = TextOutsideLinks()
    parser.feed(read(out_path))
    text = '\n'.join(parser.parts)

    def token(name):
        return ('[[%s]]' if en else '「%s」') % name

    lines = []
    missed = [(name, target, text.count(token(name)))
              for name, target in sorted(names.items()) if text.count(token(name))]
    if en:
        # [[ ]] 是英文的显式路标语法，读者不该在任何地方看到它——不管
        # 名称登没登记。中文的「」同时是普通引号，不能这样一刀切。
        stray = sorted(set(MARK_EN.findall(text)))
        if stray:
            lines.append('× 产物里残留 %d 个未转链的 [[ ]] 路标：%s'
                         % (len(stray), '、'.join(stray[:8])))
        links = [(target, txt) for target, txt in parser.links if txt in names]
        lines.append('英文：名称路标 %d 处，覆盖 %d 个目标条目'
                     % (len(links), len({target for target, _ in links})))
    else:
        # 名称路标 = 文字是「…」的 ref-link（编号路标「方法01」与附录组「附D」不是）
        links = [(target, txt) for target, txt in parser.links
                 if txt.startswith('「') and txt.endswith('」')]
        lines.append('中文：名称路标 %d 处，覆盖 %d 个目标条目'
                     % (len(links), len({target for target, _ in links})))
    if missed:
        lines.append('× 链接外仍有 %d 个已登记名称：' % len(missed))
        for name, target, count in missed:
            lines.append('  - %s→ #%s，残留 %d 处' % (token(name), target, count))
    ok = not missed and not any(l.startswith('×') for l in lines)
    if ok:
        lines.append('√ 链接外无已登记名称残留')
    return ok, lines


def main():
    ok = True
    # 对照页（dist/zh-en/）中英两种文字都有，两个名称表都要查
    for out_path, langs in (('dist/index.html', ('zh',)),
                            ('dist/en/index.html', ('en',)),
                            ('dist/zh-en/index.html', ('zh', 'en'))):
        for lang in langs:
            passed, lines = audit(lang, out_path)
            if len(langs) > 1:
                print('── %s（%s）' % (out_path, lang))
            for line in lines:
                print(line)
            ok = ok and passed
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
