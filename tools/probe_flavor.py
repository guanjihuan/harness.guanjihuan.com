"""文风体检：AI 感句式、绝对化措辞、破折号密度、超长句。

语义层的判断（断言是否超源、复述、含混指代）靠人读；这四类有固定的
字面特征，可以机扫——机扫只负责把位置指出来，不负责判断，改稿仍要人过目。

用法：
    python tools/probe_flavor.py            # 扫原则正文
    python tools/probe_flavor.py --all      # 连卷导与附录一起扫
    python tools/probe_flavor.py --dup      # 跨卡重复措辞；可与 --all 同用
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import setup  # noqa: E402

setup()

# AI 感句式：连接词、程度堆、书面尾注、套话。
FLAVOR = {
    '连接词': r'正如|正所谓|诚如|不难看出|由此可见|综上',
    '程度堆叠': r'非常|极其|相当程度上|十分地|格外',
    '总括套话': r'归根结底|说到底|说穿了|一言蔽之|总而言之|总的说来',
    '模糊限定': r'通常而言|一般来说|整体而言|在很大程度上|某种程度上',
    '视角套话': r'从这个角度|从这个意义|换个角度|反过来说',
    '评价拔高': r'耐人寻味|引人深思|发人深省|意味深长|深刻',
    '并列表白': r'不仅仅.{0,12}而且|不只是.{0,12}更是|既.{0,12}又',
    '空转断言': r'值得关注的是|需要指出的是|毫无疑问|显而易见',
}

# 绝对化措辞：断言强度超出一张卡的正文所能支撑的范围，须逐处软化。
ABSOLUTE = r'必然|一定会|绝对|所有.{0,8}都|从来不会|唯一的办法|无一例外'

# 破折号：一卡内多处会切碎节奏（第九十八轮续口径：单卡 ≤ 1）。
DASH = re.compile(r'——')


def prose_lines(path):
    """卡片的散文行：去掉 frontmatter 与块标记，只留人读的句子。

    行号是文件里的真实行号。早先从正文起算，差一个 frontmatter 的长度；
    报告写的是「文件:行号」，读者按它跳过去看到的是别处。
    """
    with open(path, encoding='utf-8') as f:
        raw = f.read()
    all_lines = raw.splitlines()
    start = 0
    if raw.startswith('---'):
        for idx in range(1, len(all_lines)):
            if all_lines[idx].strip() == '---':
                start = idx + 1
                break
    out = []
    for i, line in enumerate(all_lines[start:], start + 1):
        s = line.strip()
        if not s or s.startswith(':::'):
            continue
        # YAML 载荷行（k: / to: / d: / items: …）不是散文
        if re.match(r'^[a-z_]+:', s):
            continue
        out.append((i, re.sub(r'[*`\[\]#>|]', '', s)))
    return out


def yaml_prose_lines(path):
    """YAML 文件的散文行：去掉键名与其引号，只留值里的句子。"""
    with open(path, encoding='utf-8') as f:
        raw = f.read()
    out = []
    for i, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        m = re.match(r'^[a-z_]+:\s*(.*)$', s)
        val = m.group(1) if m else s
        val = val.strip().strip('\'"')
        if not val or val.startswith('- ') or val.startswith('['):
            continue
        # 附D 的 body_html / ru_html 是整块 HTML（含长链接串），
        # 不是散文，长句判据对它没有意义——跳过带标签的行。
        if '<' in val or 'http' in val:
            continue
        out.append((i, re.sub(r'[*`\[\]#>|]', '', val)))
    return out


def scan_files(paths, label, yaml=False):
    hits = 0
    for path in paths:
        lines = yaml_prose_lines(path) if yaml else prose_lines(path)
        whole = '\n'.join(t for _, t in lines)

        def line_of(pos):
            """命中处在文件里的行号：whole 的第 k 行就是 lines[k]。"""
            return lines[whole.count('\n', 0, pos)][0]

        for name, pat in FLAVOR.items():
            for m in re.finditer(pat, whole):
                print('%-30s %s:%-4d [%s] …%s…'
                      % (label, os.path.basename(path), line_of(m.start()), name,
                         whole[max(0, m.start() - 18):m.end() + 18]))
                hits += 1
        for m in re.finditer(ABSOLUTE, whole):
            print('%-30s %s:%-4d [绝对化] …%s…'
                  % (label, os.path.basename(path), line_of(m.start()),
                     whole[max(0, m.start() - 18):m.end() + 18]))
            hits += 1
        # 破折号密度按卡计
        n_dash = len(DASH.findall(whole))
        if n_dash > 1:
            first = DASH.search(whole)
            print('%-30s %s:%-4d [破折号×%d] 超过单卡 1 处'
                  % (label, os.path.basename(path), line_of(first.start()), n_dash))
            hits += 1
        # 超长句：一句超过 100 字（口径来自第九十五轮：112 字长句已拆过；
        # 90 字以内是中文长句的常态，不算异常）
        for i, text in lines:
            for seg in re.split(r'[。！？]', text):
                seg = seg.strip()
                if len(seg) > 100:
                    print('%-30s %s:%-4d [长句 %d字] %s'
                          % (label, os.path.basename(path), i, len(seg),
                             seg[:90]))
                    hits += 1
    return hits


def scan_cross_card():
    """跨卡重复：整句在多张卡里出现即报。12 字滑窗在两卡同时出现
    才报，阈值取 12：短语级撞词（如「验收标准」「提示词」）不触发。
    设计里的重复不算，四类先剥掉再比：指路名与书名（「…」《…》，
    卡间引用同一张卡是路标不是撞句）、括号注（…，多是 house
    样板与免责语）、拉丁字母串（机构名/人名/术语，引同一出处
    不算撞句）、YAML 载荷行（items/spectrum 的列表键行如
    - marker: ①，键名前带「- 」）。"""
    import collections
    root = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'content', 'principles')
    texts = {}
    for path in sorted(glob.glob(os.path.join(root, '*.md'))):
        with open(path, encoding='utf-8') as f:
            raw = f.read()
        body = raw.split('---', 2)[2] if raw.startswith('---') else raw
        keep = []
        for line in body.splitlines():
            s = line.strip()
            if not s or s.startswith(':::'):
                continue
            if s.startswith('- '):
                s = s[2:].strip()
            if re.match(r'^[a-z_]+:', s):
                continue
            keep.append(s)
        t = ' '.join(keep)
        t = re.sub(r'「[^」]*」|《[^》]*》|（[^（）]*）', '', t)
        t = re.sub(r'[A-Za-z]{2,}', '', t)
        texts[os.path.basename(path)] = re.sub(
            r'\s+', '', re.sub(r'[*`\[\]#>|（）]', '', t))
    win = collections.defaultdict(set)
    N = 12
    for cid, t in texts.items():
        for i in range(len(t) - N + 1):
            win[t[i:i + N]].add(cid)
    dups = {k: v for k, v in win.items() if len(v) > 1}
    # 同一组卡的连续窗口只报一行：已出现的卡组，其子集不再单列
    # （f01/f02/t07 的长句里自然夹着 f01/t07 的短窗，是同一处呼应）。
    sigs = []
    for k, v in sorted(dups.items(), key=lambda kv: -len(kv[1])):
        sig = frozenset(v)
        if any(sig <= s for s in sigs):
            continue
        sigs.append(sig)
    for sig in sigs:
        frag = next(k for k, v in dups.items() if frozenset(v) == sig)
        print('[跨卡] %s | %s' % (' / '.join(sorted(sig)), frag))
    print('\n跨卡 12 字窗口组：%d' % len(sigs))


def main():
    # 路径锚定仓库根（与本文件的 scan_cross_card 同一口径）：写成相对路径时，
    # 从别的目录运行会一个文件都扫不到，打印「共 0 处」——看着像「干净」。
    root = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'content')
    files = sorted(glob.glob(os.path.join(root, 'principles', '*.md')))
    hits = scan_files(files, '原则')
    if '--all' in sys.argv:
        extra = [os.path.join(root, f)
                 for f in ('site.yaml', 'volumes.yaml', 'appendix.yaml')]
        hits += scan_files(extra, '卷导/附录', yaml=True)
    print('\n共 %d 处（机扫只定位，措辞仍需人判断）' % hits)
    if '--dup' in sys.argv:
        print()
        scan_cross_card()
    return 0


if __name__ == '__main__':
    sys.exit(main())
