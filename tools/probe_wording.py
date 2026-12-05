"""文案体检：找改名后不通顺 / 重复 / 与新卷名不一致的表达。

用法：
    python tools/probe_wording.py
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import repo_root, setup

setup()

# 路径锚定仓库根：写成相对路径时，从别的目录运行会一个文件都扫不到，
# 打印「共 0 处」——看起来是「干净」，其实是没扫。
CONTENT = os.path.join(repo_root(), 'content')
FILES = ([os.path.join(CONTENT, f) for f in ('site.yaml', 'volumes.yaml', 'appendix.yaml')]
         + sorted(glob.glob(os.path.join(CONTENT, 'principles', '*.md'))))

# (正则, 说明)
# 注意：「方」「法」「势」「器」在正常词里到处是（方法、方式、趋势、工具），
# 只能匹配「独立成词」或「+篇/+卷」这类真正的旧单字用法。
PATS = [
    (r'第[一二三四五]卷', '「第N卷」旧说法'),
    (r'理理念|法法则|方方法|工工具|趋趋势', '单字 + 全名重复'),
    (r'(理念|法则|方法|工具|趋势)篇\1', '卷名叠字'),
    # 旧单字里，「道」「术」「器」在现卷名（目标/边界/方法/兜底/趋势）
    # 中不存在，可直接判定为残留；「法」「势」是现卷名的一部分，不能这么判。
    (r'[道术器](?:卷|篇)', '旧单字卷指代'),
    (r'见\s*[道法术器势]\s*[0-9]', '旧单字编号'),
    (r'「[道法术器势]」', '旧单字加引号'),
    (r'(五卷|五篇)(原则|公理)', '量词不一致'),
    # \b 是「\w 与 \W 之间」，而汉字全是 \w：夹在中文里的旧五字串永远不匹配，
    # 只有紧挨着 ASCII 标点或行首行尾才算。改成「两侧都不是汉字」。
    (r'(?<![一-鿿])道法术器势(?![一-鿿])', '旧五字串'),
]


def main():
    hits = 0
    for path in FILES:
        text = open(path, encoding='utf-8').read()
        for pat, desc in PATS:
            for m in re.finditer(pat, text):
                s = max(0, m.start() - 24)
                e = m.end() + 24
                line = text.count('\n', 0, m.start()) + 1
                print('%-34s :%-3d %-16s …%s…'
                      % (path, line, desc,
                         text[s:e].replace('\n', ' ')))
                hits += 1
    print('\n共 %d 处' % hits)


if __name__ == '__main__':
    main()
