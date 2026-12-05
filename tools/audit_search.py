"""页面审计：搜索过滤与清除、标题层级、可访问名称和失效锚点。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/audit_search.py
    python tools/audit_search.py --base http://127.0.0.1:8917   # 用已有服务
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from console import setup
import serve

setup()



async def main():
    # 退出码必须传出去：verify.py 只看退出码判闸门是否拦下。
    async with serve.session(serve.base_arg()) as (b, base):
        return await run(b, base)


async def run(b, base):
    bad = []
    pg = await serve.new_page(b, viewport={'width': 1440, 'height': 900})
    await pg.goto(base + '/index.html', wait_until='load')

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
    r = await pg.evaluate("""(term) => {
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
        /* 命中的卡片所在卷被整卷隐藏：屏幕上就找不到这处命中 */
        orphanCards: Array.from(document.querySelectorAll('.card')).filter(e =>
          e.style.display !== 'none' && e.closest('.volume')
          && e.closest('.volume').style.display === 'none').length,
        /* 序章三节各自留不留：节内被过滤标为可见的命中块数、标题是否命中 */
        hero: ['#volmap', '#howto', '#index'].map(sel => {
          const s = document.querySelector(sel);
          if (!s) return {sel, missing: true};
          const label = s.querySelector(':scope > .group-label');
          const blocks = Array.from(s.querySelectorAll(
            '.card, .qcard, .term, .pl-item, .banner, .ref-item, .hero, .how-card,' +
            ' .vrow, .idx-row, .axioms, .chain-lead, .chain-note, .ref-note'));
          return {sel, shown: s.style.display !== 'none',
                  vis: blocks.filter(e => e.style.display !== 'none').length,
                  labelHit: !!label && label.textContent.toLowerCase().includes(term.toLowerCase())};
        }),
      };
    }""", term)
    print('搜索「%s」:' % term, r)
    # 有命中：无结果面板隐藏，卡片与总表行仍可见，结果文本含计数
    if r['noHit'] != 'none':
        bad.append('搜索「%s」时 #noHit 应隐藏，实测 %r' % (term, r['noHit']))
    if not (r['cards'] and r['idxrow']):
        bad.append('搜索「%s」应命中卡片与总表行，实测 卡%d/行%d'
                   % (term, r['cards'], r['idxrow']))
    if '项' not in r['res']:
        bad.append('结果面板应报「N 项」，实测 %r' % r['res'])
    # 命中的卡片必须真的在屏幕上：它所在的卷、组和总表所在的 section
    # 都要留着。这几项原先只打印不断言——「命中卡片却整卷隐藏」这类
    # 事故（计数照报、屏幕上一处都找不到）正好是这道闸该拦的。
    if not (r['volumes'] and r['groups'] and r['idxvol']):
        bad.append('搜索「%s」命中卡片时卷/组/总表卷头应留着，实测 卷%d/组%d/总表卷%d'
                   % (term, r['volumes'], r['groups'], r['idxvol']))
    if r['index'] != 'shown':
        bad.append('搜索「%s」命中总表行时 #index 应留着，实测 %r' % (term, r['index']))
    if r['orphanCards']:
        bad.append('搜索「%s」有 %d 张命中的卡片所在的卷被整卷隐藏'
                   % (term, r['orphanCards']))
    # 序章三节（#volmap / #howto / #index）的去留必须与命中一致：
    # 藏着却含可见命中块 = 计数照报、屏幕上一处都找不到；留着却什么都不剩
    # = 空标题。这两节原先只打印不断言，只核了 #index。
    for h in r['hero']:
        if h.get('missing'):
            bad.append('产物里找不到 %s' % h['sel'])
            continue
        want = h['vis'] > 0 or h['labelHit']
        if h['shown'] != want:
            bad.append('搜索「%s」时 %s %s，但节内可见命中块 %d 个、标题%s命中'
                       % (term, h['sel'], '显示' if h['shown'] else '隐藏',
                          h['vis'], '有' if h['labelHit'] else '无'))

    # --- 高亮片段是否都来自本次搜索词 ---
    # 探针词取自卡片标题，命中时必然有高亮；mark 为 0 说明高亮整体失效，
    # 不能因为「没有片段可查」就跳过（那正是这条断言最该拦的事故）。
    r2 = await pg.evaluate("() => Array.from(document.querySelectorAll('mark')).map(m=>m.textContent).slice(0,10)")
    print('高亮片段:', r2)
    if not r2:
        bad.append('搜索「%s」命中了卡片却没有任何高亮（mark 为 0）' % term)
    elif not all(term in m for m in r2):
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
    if r3['volumesVisible'] or r3['groupsVisible'] or r3['labelVisible']:
        bad.append('搜无结果时应藏全部卷、组与总表标题，实测 卷%d/组%d/总表标题%d'
                   % (r3['volumesVisible'], r3['groupsVisible'], r3['labelVisible']))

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
    r6 = await pg.evaluate("() => Array.from(document.querySelectorAll('button')).filter(b=>!b.textContent.trim() && !b.getAttribute('aria-label') && !b.getAttribute('title')).length")
    print('无名按钮数:', r6)
    if r6:
        bad.append('%d 个图标按钮缺 aria-label / title' % r6)

    # --- 链接目标是否存在 ---
    r7 = await pg.evaluate("""() => Array.from(document.querySelectorAll('a[href^="#"]')).map(a=>a.getAttribute('href')).filter(h=>h!=='#' && !document.querySelector(h))""")
    print('失效锚点:', r7)
    if r7:
        bad.append('%d 个失效锚点：%s' % (len(r7), ', '.join(r7[:5])))

    if bad:
        print('\n× 搜索审计未过 %d 项：' % len(bad))
        for x in bad:
            print('   -', x)
        return 1
    print('\n√ 搜索审计通过')
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
