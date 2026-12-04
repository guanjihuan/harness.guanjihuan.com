"""对新产物按「元素锚点」截一组图，用于设计走查。

正文不折叠；默认按页阅读，截图只覆盖各视口当前可见区域。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/shots_new.py
    python tools/shots_new.py --base http://127.0.0.1:8917   # 用已有服务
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
OUT = os.path.join(ROOT, 'shots/current')


# 书卷模式：按「页」拍——每页一个主题，页脚导航是分页独有的版面
PAGER_VIEWS = [
    ('pg01-hero', 'pg-hero'),
    ('pg02-dao', 'pg-vol-dao'),
    ('pg03-fa', 'pg-vol-fa'),
    ('pg04-shu', 'pg-vol-shu'),
    ('pg05-qi', 'pg-vol-qi'),
    ('pg06-shi', 'pg-vol-shi'),
    ('pg07-apx', 'pg-apx'),
]
PAGER_MOBILE = [
    ('pgm01-hero', 'pg-hero'),
    ('pgm02-dao', 'pg-vol-dao'),
    ('pgm03-apx', 'pg-apx'),
]
DARK = [
    ('dk01-hero', 'pg-hero'),
    ('dk02-dao', 'pg-vol-dao'),
    ('dk03-apx', 'pg-apx'),
]
LIGHT = [
    ('lt01-hero', 'pg-hero'),
    ('lt02-dao', 'pg-vol-dao'),
    ('lt03-apx', 'pg-apx'),
]


async def shoot_pager(p, views, out, width, height, base):
    """分页模式截图：切到对应页后拍整屏。"""
    b = await p.chromium.launch()
    pg = await b.new_page(viewport={'width': width, 'height': height})
    await pg.goto(base + '/index.html', wait_until='networkidle')
    await pg.evaluate("() => localStorage.clear()")
    await pg.reload(wait_until='networkidle')
    await pg.wait_for_timeout(300)
    for name, page_id in views:
        await pg.evaluate(
            "(id) => { const el = document.getElementById(id);"
            " if (el) { el.hidden = false;"
            "   [...document.querySelectorAll('.page[data-page]')].forEach(s => { if (s !== el) s.hidden = true; });"
            "   window.scrollTo(0, 0); } }", page_id)
        await pg.wait_for_timeout(250)
        await pg.screenshot(path=os.path.join(out, name + '.png'))
    await b.close()


async def shoot_theme(p, views, out, width, height, base, theme):
    """指定主题截图（分页模式）。默认主题（不写 localStorage）即暗色。"""
    b = await p.chromium.launch()
    pg = await b.new_page(viewport={'width': width, 'height': height})
    await pg.goto(base + '/index.html', wait_until='networkidle')
    await pg.evaluate("() => localStorage.clear()")
    if theme:
        await pg.evaluate("(t) => localStorage.setItem('agent-philosophy-theme', t)", theme)
    await pg.reload(wait_until='networkidle')
    await pg.wait_for_timeout(300)
    for name, page_id in views:
        await pg.evaluate(
            "(id) => { const el = document.getElementById(id);"
            " if (el) { el.hidden = false;"
            "   [...document.querySelectorAll('.page[data-page]')].forEach(s => { if (s !== el) s.hidden = true; });"
            "   window.scrollTo(0, 0); } }", page_id)
        await pg.wait_for_timeout(250)
        await pg.screenshot(path=os.path.join(out, name + '.png'))
    await b.close()


async def main():
    os.makedirs(OUT, exist_ok=True)
    if '--base' in sys.argv:
        base = sys.argv[sys.argv.index('--base') + 1]
        httpd = None
    else:
        httpd, base = serve.start()
    try:
        async with async_playwright() as p:
            await shoot_pager(p, PAGER_VIEWS, OUT, 1440, 900, base)
            await shoot_pager(p, PAGER_MOBILE, OUT, 390, 844, base)
            await shoot_theme(p, DARK, OUT, 1440, 900, base, None)
            await shoot_theme(p, LIGHT, OUT, 1440, 900, base, 'light')
        print('done')
    finally:
        if httpd:
            httpd.shutdown()


if __name__ == '__main__':
    asyncio.run(main())
