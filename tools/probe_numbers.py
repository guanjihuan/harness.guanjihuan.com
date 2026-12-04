"""定点测量：编号徽章宽度、H1 溢出、卡片标题对齐。

比 audit_layout.py 更细：给出每一类徽章的具体数值与样本，
改编号宽度、卷头徽章、H1 字号时用它对照。

用法：
    python tools/probe_numbers.py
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
WIDTHS = (1920, 1440, 1024, 768, 390)



async def main():
    httpd, base = serve.start()
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch()
            for w in WIDTHS:
                pg = await b.new_page(viewport={'width': w, 'height': 900})
                await pg.goto(base + '/index.html', wait_until='networkidle')
                await pg.evaluate("() => localStorage.clear()")
                await pg.reload(wait_until='networkidle')
                # 全部页面可见：隐藏元素的 rect 是 0，量不到宽度
                await pg.evaluate("""() => {
                    [...document.querySelectorAll('.page[data-page]')].forEach(s => {
                        s.hidden = false;
                    });
                    document.body.classList.remove('paged');
                }""")
                await pg.wait_for_timeout(150)

                r = await pg.evaluate("""() => {
                    const res = {};
                    for (const sel of ['.card .no', '.idx-row .idx-no',
                                       '.vrow .vg', '.idx-h .idx-chip',
                                       '.vol-head .glyph', '.nav-volhead .chip']) {
                        const els = [...document.querySelectorAll(sel)];
                        if (!els.length) { res[sel] = null; continue; }
                        let max = 0, sample = '';
                        for (const e of els) {
                            const w = e.getBoundingClientRect().width;
                            if (w > max) { max = w; sample = e.textContent.trim(); }
                        }
                        res[sel] = {max: Math.round(max), sample: sample, n: els.length};
                    }
                    const row = document.querySelector('.idx-row');
                    if (row) res.idx_col = getComputedStyle(row).gridTemplateColumns;
                    const no = document.querySelector('.card .no');
                    if (no) {
                        res.card_no_min = getComputedStyle(no).minWidth;
                        res.card_no_font = getComputedStyle(no).fontSize;
                    }
                    return res;
                }""")
                print('--- %dpx ---' % w)
                for k, v in r.items():
                    print('   %-22s %s' % (k, v))

                h1 = await pg.evaluate("""() => {
                    const h = document.querySelector('.hero h1');
                    if (!h) return null;
                    const vw = document.documentElement.clientWidth;
                    const words = [...h.querySelectorAll('.hw')].map(e => {
                        const r = e.getBoundingClientRect();
                        return {t: e.textContent.trim(), right: Math.round(r.right),
                                w: Math.round(r.width)};
                    });
                    return {vw: vw, scrollW: h.scrollWidth, clientW: h.clientWidth,
                            words: words};
                }""")
                if h1:
                    over = [x for x in h1['words'] if x['right'] > h1['vw']]
                    print('   H1: 视口 %d / 滚动 %d / 内容 %d → %s' % (
                        h1['vw'], h1['scrollW'], h1['clientW'],
                        ('溢出: ' + ', '.join('%s(right=%d)' % (x['t'], x['right'])
                                           for x in over)) if over else '不溢出'))
                await pg.close()
            await b.close()
    finally:
        httpd.shutdown()


if __name__ == '__main__':
    asyncio.run(main())
