"""页面审计：搜索过滤与清除、标题层级、可访问名称和失效锚点。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/audit_search.py
    python tools/audit_search.py --base http://127.0.0.1:8917   # 用已有服务
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from console import setup
from serve import ROOT
import serve

setup()



async def main():
    if '--base' in sys.argv:
        base = sys.argv[sys.argv.index('--base') + 1]
        httpd = None
    else:
        httpd, base = serve.start()
    try:
        await run(base)
    finally:
        if httpd:
            httpd.shutdown()


async def run(base):
    bad = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1440, 'height': 900})
        await pg.goto(base + '/index.html', wait_until='networkidle')

        # 搜索词不写死：写死的词会在改稿后测错东西却仍显示通过（教训表第一条）。
        # 从产物现场取一张卡片标题里的连续中文片段——标题是卡的「官方名」，
        # 改稿会跟着改，改完审计照样测的是「搜索能过滤」这件事本身。
        term = await pg.evaluate("""() => {
          const el = document.querySelector('.card .tt h4');
          if (!el) return '';
          const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
          let n;
          while (n = w.nextNode()) {
            const m = (n.textContent || '').match(/[一-鿿]{3,}/);
            if (m) return m[0];
          }
          return '';
        }""")
        if not term:
            bad.append('产物里取不到搜索探针词（.card .tt h4 为空？）')

        # --- 搜索：观察哪些块被隐藏 ---
        await pg.fill('#searchInput', term)
        await pg.wait_for_timeout(500)
        r = await pg.evaluate("""() => {
          const q = s => { const e=document.querySelector(s); return e ? e.style.display||'shown' : 'MISSING'; };
          const vis = s => Array.from(document.querySelectorAll(s)).filter(e=>e.style.display!=='none').length;
          return {
            res: document.querySelector('#sRes').textContent,
            noHit: q('#noHit'),
            volumes: vis('.volume'),
            groups: vis('.group-label'),
            cards: vis('.card'),
            idxvol: vis('.idx-vol'),
            idxrow: vis('.idx-row'),
            volmap: q('#volmap'), howto: q('#howto'), index: q('#index'),
            hiddenVolHead: Array.from(document.querySelectorAll('.volume')).filter(e=>e.style.display==='none').map(e=>e.id),
          };
        }""")
        print('搜索「%s」:' % term, r)
        # 有命中：无结果面板隐藏，卡片与总表行仍可见，结果文本含计数
        if r['noHit'] != 'none':
            bad.append('搜索「%s」时 #noHit 应隐藏，实测 %r' % (term, r['noHit']))
        if not (r['cards'] and r['idxrow']):
            bad.append('搜索「%s」应命中卡片与总表行，实测 卡%d/行%d'
                       % (term, r['cards'], r['idxrow']))
        if not any(v in r['res'] for v in ('项',)):
            bad.append('结果面板应报「N 项」，实测 %r' % r['res'])

        # --- 高亮片段是否都来自本次搜索词 ---
        r2 = await pg.evaluate("() => Array.from(document.querySelectorAll('mark')).map(m=>m.textContent).slice(0,10)")
        print('高亮片段:', r2)
        if r2 and not all(term in m for m in r2):
            bad.append('高亮片段应全含搜索词，实测 %r' % r2)

        # --- 空搜索 ---
        await pg.fill('#searchInput', 'zzzznotfound')
        await pg.wait_for_timeout(500)
        r3 = await pg.evaluate("""() => ({
          noHit: document.querySelector('#noHit').style.display,
          volumesVisible: Array.from(document.querySelectorAll('.volume')).filter(e=>e.style.display!=='none').length,
          groupsVisible: Array.from(document.querySelectorAll('.group-label')).filter(e=>e.style.display!=='none').length,
          labelVisible: Array.from(document.querySelectorAll('#index > .group-label')).filter(e=>e.style.display!=='none').length,
        })""")
        print('搜索无结果:', r3)
        if r3['noHit'] != 'block':
            bad.append('搜无结果时 #noHit 应显示，实测 %r' % r3['noHit'])
        if r3['volumesVisible'] or r3['groupsVisible']:
            bad.append('搜无结果时应藏全部卷与组，实测 卷%d/组%d'
                       % (r3['volumesVisible'], r3['groupsVisible']))

        # --- 清除 ---
        await pg.fill('#searchInput', '')
        await pg.wait_for_timeout(500)
        r4 = await pg.evaluate("""() => ({
          cardsHidden: Array.from(document.querySelectorAll('.card')).filter(e=>e.style.display==='none').length,
          volsHidden: Array.from(document.querySelectorAll('.volume')).filter(e=>e.style.display==='none').length,
          marks: document.querySelectorAll('mark').length,
        })""")
        print('清除后:', r4)
        if r4['cardsHidden'] or r4['volsHidden'] or r4['marks']:
            bad.append('清除搜索后应全部还原（卡%d/卷%d 隐藏、mark%d 残留）'
                       % (r4['cardsHidden'], r4['volsHidden'], r4['marks']))

        # --- 标题层级 ---
        r5 = await pg.evaluate("""() => {
          const hs = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6'));
          const out = {}; hs.forEach(h=>out[h.tagName]=(out[h.tagName]||0)+1);
          return out;
        }""")
        print('标题层级:', r5)
        if r5.get('H1') != 1:
            bad.append('H1 应有且只有一个，实测 %r' % r5.get('H1'))

        # --- 无障碍：可聚焦元素缺 aria-label 的图标按钮 ---
        r6 = await pg.evaluate("""() => Array.from(document.querySelectorAll('button')).filter(b=>!b.textContent.trim() && !b.getAttribute('aria-label') && !b.getAttribute('title')).length""")
        print('无名按钮数:', r6)
        if r6:
            bad.append('%d 个图标按钮缺 aria-label / title' % r6)

        # --- 链接目标是否存在 ---
        r7 = await pg.evaluate("""() => Array.from(document.querySelectorAll('a[href^="#"]')).map(a=>a.getAttribute('href')).filter(h=>h!=='#' && !document.querySelector(h))""")
        print('失效锚点:', r7)
        if r7:
            bad.append('%d 个失效锚点：%s' % (len(r7), ', '.join(r7[:5])))

        await b.close()

    if bad:
        print('\n× 搜索审计未过 %d 项：' % len(bad))
        for x in bad:
            print('   -', x)
        return 1
    print('\n√ 搜索审计通过')
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
