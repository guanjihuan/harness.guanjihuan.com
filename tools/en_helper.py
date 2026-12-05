"""英文版内容辅助：翻译时查要求、生成附录骨架、合并附录分卷。

    python tools/en_helper.py brief d01 f01 …        # 逐卡打印翻译要求
    python tools/en_helper.py skeleton <part> <out> # 生成附录某一部分的骨架
    python tools/en_helper.py assemble <dir>        # 把各部分合并成 content/en/appendix.yaml

part 取 quotes / terms / prompts / refs / notes。骨架里结构字段（编号、
锚点、卷、出处链接、证据类型、时效）已经填好，翻译只改标了 TODO 的文字。
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'src'))

from console import setup

setup()

import yaml

import i18n
from render.content import PRINCIPLES_DIR, FrontLoader, load_all_principles, load_yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']


def glossary():
    return i18n.glossary()


def en_no(zh_no):
    """「目标01」→「Goals 01」。"""
    return i18n.en_no(zh_no)


def _names(gloss):
    """中文登记名 → (英文名, 是否原则)。"""
    zh = load_all_principles()
    apx = load_yaml('content/appendix.yaml')
    out = {}
    for p in zh:
        g = gloss['principles'][p['id']]
        out[p['short']] = (g['short'], True)
        out[p['title']] = (g['title'], True)
    for t in apx['terms']:
        if t['name'] not in out:
            out[t['name']] = (gloss['terms'][t['id']], False)
    return out


def brief(ids):
    gloss = glossary()
    zh = {p['id']: p for p in load_all_principles()}
    apx = load_yaml('content/appendix.yaml')
    names = _names(gloss)
    for pid in ids:
        p = zh[pid]
        g = gloss['principles'][pid]
        path = os.path.join(PRINCIPLES_DIR, pid + '.md')
        text = open(path, encoding='utf-8').read()
        print('=' * 70)
        print('%s  ←  content/principles/%s.md' % (pid, pid))
        print('  no: %s   volume: %s   group: %s%s'
              % (en_no(p['no']), p['volume'], p['group'],
                 '   star: true' if p.get('star') else ''))
        print('  title: %s' % g['title'])
        print('  short: %s' % g['short'])
        req = []
        for t in apx['terms']:
            if any(r.get('href') == '#' + pid for r in t['refs']):
                req.append(gloss['terms'][t['id']])
        if req:
            print('  必须逐字出现的术语（大小写不敏感，任一写法即可）：')
            for r in req:
                print('    · %s' % r)
        for letter in 'ABCD':
            if ('附' + letter) in text:
                print('  正文含「附%s」→ 英文必须写 "Appendix %s"（%d 处）'
                      % (letter, letter, text.count('附' + letter)))
        marks = []
        for m in re.finditer(r'「([^「」\n]{1,60})」', text):
            marks.append(m.group(1))
        if marks:
            print('  引号路标：')
            for name in marks:
                hit = names.get(name)
                if hit:
                    print('    「%s」 → [[%s]]' % (name, hit[0]))
                else:
                    print('    「%s」 → 普通引文，用 “…”' % name)
        blocks = [b['type'] for b in p['blocks']]
        print('  块序：%s' % ' → '.join(blocks))


def _dump(obj, path):
    class Dumper(yaml.SafeDumper):
        pass

    def str_representer(dumper, data):
        if '\n' in data:
            return dumper.represent_scalar('tag:yaml.org,2002:str', data, style='|')
        return dumper.represent_scalar('tag:yaml.org,2002:str', data)

    Dumper.add_representer(str, str_representer)
    text = yaml.dump(obj, Dumper=Dumper, allow_unicode=True, sort_keys=False,
                     default_flow_style=False, width=100)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# 由 tools/en_helper.py 生成：结构字段已填好，待译文字的位置留空。\n')
        f.write(text)
    print('已写出 %s' % path)


def skeleton(part, out):
    gloss = glossary()
    apx = load_yaml('content/appendix.yaml')
    if part == 'quotes':
        rows = [{'text': 'TODO', 'vol': q['vol'], 'label': 'TODO',
                 'refs': [en_no(r) for r in q['refs']]}
                for q in apx['quotes']]
    elif part == 'terms':
        rows = [{'id': t['id'], 'name': gloss['terms'][t['id']], 'vol': t['vol'],
                 'refs': [{'no': en_no(r['no']), 'href': r['href']}
                          for r in t['refs']],
                 'desc': 'TODO'} for t in apx['terms']]
    elif part == 'prompts':
        rows = [{'scene': 'TODO',
                 'rows': [{'k': gloss['slots'][r['k']], 'v': 'TODO'}
                          for r in p['rows']]} for p in apx['prompts']]
    elif part == 'refs':
        rows = []
        for r in apx['refs']:
            item = {'title': 'TODO', 'kind': gloss['kinds'][r['kind']],
                    'tags': [en_no(t) for t in r['tags']],
                    'body_html': 'TODO', 'ru_html': r['ru_html']}
            if r.get('as_of'):
                m = re.match(r'(\d{4}) 年 (\d{1,2}) 月$', r['as_of'])
                if not m:
                    raise SystemExit('附D「%s」的 as_of 是 %r，不是「YYYY 年 M 月」'
                                     % (r.get('title', ''), r['as_of']))
                item['as_of'] = '%s %s' % (MONTHS[int(m.group(2)) - 1], m.group(1))
            rows.append(item)
    elif part == 'notes':
        rows = [{'title': 'TODO', 'text': 'TODO'} for _ in apx['notes']]
    else:
        raise SystemExit('未知部分：%s' % part)
    _dump(rows, out)


def assemble(parts_dir):
    gloss = glossary()
    apx = load_yaml('content/appendix.yaml')
    out = {}
    for part in ('quotes', 'terms', 'prompts', 'refs', 'notes'):
        path = os.path.join(parts_dir, part + '.yaml')
        # 与内容加载器同口径：YAML 1.1 不能把未加引号的 no: 解析成 False
        rows = yaml.load(open(path, encoding='utf-8').read(), Loader=FrontLoader)
        want = len(apx[part])
        if len(rows) != want:
            raise SystemExit('%s 有 %d 条，中文是 %d 条' % (part, len(rows), want))
        for i, row in enumerate(rows):
            for k, v in row.items():
                if isinstance(v, str) and 'TODO' in v:
                    raise SystemExit('%s[%d] 的 %s 仍是 TODO' % (part, i, k))
                if isinstance(v, list):
                    for it in v:
                        if isinstance(it, dict):
                            for kk, vv in it.items():
                                if isinstance(vv, str) and 'TODO' in vv:
                                    raise SystemExit('%s[%d] 的 %s.%s 仍是 TODO'
                                                     % (part, i, k, kk))
        out[part] = rows
    # 术语名以译名表为准；出处类型只收译名表里的英文写法
    for t in out['terms']:
        t['name'] = gloss['terms'][t['id']]
    kinds = set(gloss['kinds'].values())
    for i, r in enumerate(out['refs']):
        if r['kind'] not in kinds:
            raise SystemExit('refs[%d] 的证据类型 %r 不在译名表内' % (i, r['kind']))
    path = os.path.join(ROOT, 'content', 'en', 'appendix.yaml')
    _dump(out, path)
    print('已合并 %d 条金句 / %d 条术语 / %d 条提示词 / %d 条出处 / %d 条说明'
          % tuple(len(out[k]) for k in ('quotes', 'terms', 'prompts', 'refs', 'notes')))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'brief':
        brief(sys.argv[2:])
    elif cmd == 'skeleton':
        skeleton(sys.argv[2], sys.argv[3])
    elif cmd == 'assemble':
        assemble(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(1)
