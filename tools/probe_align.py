"""对位体检：附A 金句 ↔ 卡片原句、附B 术语名 ↔ 正文出现。

用法：
    python tools/probe_align.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from console import setup

setup()

from render.content import load_all_principles, load_yaml, read  # noqa: E402


def plain(s):
    s = re.sub(r'\*\*|\*|`', '', s)
    s = re.sub(r'^\s*#+\s*', '', s, flags=re.M)
    s = re.sub(r'\[(.+?)\]\([^)]*\)', r'\1', s)
    return s


def body_text(p):
    """卡片在页面上出现的全部散文（core/exp/evi/aside + 结构块的标题与正文）。"""
    out = []
    for k in ('summary', 'title', 'short'):
        if p.get(k):
            out.append(str(p[k]))
    for b in p['blocks']:
        for k in ('md', 'title', 'text', 'label', 'caption'):
            if b.get(k):
                out.append(str(b[k]))
        for item in b.get('items', []) or []:
            for k in ('md', 'title', 'text', 'd'):
                if item.get(k):
                    out.append(str(item[k]))
    return plain('\n'.join(out))


def main():
    prin = load_all_principles()
    by_no = {p['no']: p for p in prin}
    app = load_yaml('content/appendix.yaml')

    print('=== 附A 金句 ↔ 卡片原句（子串匹配） ===')
    for q in app['quotes']:
        for no in q['refs']:
            p = by_no.get(no)
            if not p:
                print(f'[悬空] {no}')
                continue
            txt = body_text(p)
            qt = q['text'].strip()
            key = qt.rstrip('。！？')
            if key and key in txt:
                continue
            # 拼接型金句（core 半句 + exp 半句，或 duo 两格拼一句）：
            # 整句子串不命中，退回「按句切分、每段都在正文」判定——
            # 段段有据即视为逐字引用（标点/跨段差异不算漂移）。
            segs = [s.strip() for s in re.split(r'[。；？！]', qt) if s.strip()]
            if segs and all(s in txt for s in segs):
                continue
            # 二级兜底：段仍不命中时，切成更小的逗号/破折号分句再查——
            # 金句常把 summary 的短句与 duo/正文的长句接在一起，或在
            # 拼接点压掉一段列举（如趋势06「人补五项——这是…」）；
            # 分句可以跨块，但每个分句自身仍须逐字命中，措辞不逐字
            # 有据才算漂移。
            parts = [p.strip() for s in segs
                     for p in re.split(r'[，：；,]|——', s) if p.strip()]
            if parts and all(p in txt or p.rstrip('。') in txt for p in parts):
                continue
            print(f'[非逐字] {no} | 金句「{qt}」')

    print()
    print('=== 附B 术语名 ↔ 所指原则的整篇原文 ===')
    for t in app['terms']:
        alts = [a.strip() for a in t['name'].split(' / ') if a.strip()] or [t['name']]
        for r in t['refs']:
            p = by_no.get(r['no'])
            if not p:
                print('[悬空]', r['no'])
                continue
            raw = read('content/principles/%s.md' % p['id'])
            if not any(a in raw for a in alts):
                print(f'[缺] {t["name"]} @ {r["no"]}  alt={alts}')


if __name__ == '__main__':
    main()
