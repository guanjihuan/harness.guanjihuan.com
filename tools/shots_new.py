"""对新产物按「元素锚点」截一组图，用于设计走查。

正文不折叠；默认按页阅读，截图只覆盖各视口当前可见区域。
三套：桌面七页（默认墨面）、移动三页、米纸三页。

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
import serve

setup()
OUT = os.path.join(serve.ROOT, 'shots/current')
THEME_KEY = 'agent-philosophy-theme'   # 与 src/scripts/theme.js 一致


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
LIGHT = [
    ('lt01-hero', 'pg-hero'),
    ('lt02-dao', 'pg-vol-dao'),
    ('lt03-apx', 'pg-apx'),
]


async def shoot(p, views, width, height, base, theme=None):
    """分页模式截图：切到对应页后拍整屏。

    theme 缺省即默认主题（墨面）；要拍米纸才写 'light'。早先另有一套
    「墨面」名单，拍的页、视口与桌面那套完全相同，等于把同样的图存两遍。
    """
    b = await p.chromium.launch()
    pg = await b.new_page(viewport={'width': width, 'height': height})
    await pg.goto(base + '/index.html', wait_until='load')
    await pg.evaluate("() => localStorage.clear()")
    if theme:
        await pg.evaluate("(t) => localStorage.setItem('%s', t)" % THEME_KEY, theme)
    await pg.reload(wait_until='load')
    await pg.wait_for_timeout(300)
    for name, page_id in views:
        await pg.evaluate(
            "(id) => { const el = document.getElementById(id);"
            " if (el) { el.hidden = false;"
            "   [...document.querySelectorAll('.page[data-page]')].forEach(s => { if (s !== el) s.hidden = true; });"
            "   window.scrollTo({top: 0, behavior: 'instant'}); } }", page_id)
        await pg.wait_for_timeout(250)
        await pg.screenshot(path=os.path.join(OUT, name + '.png'))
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
            await shoot(p, PAGER_VIEWS, 1440, 900, base)
            await shoot(p, PAGER_MOBILE, 390, 844, base)
            await shoot(p, LIGHT, 1440, 900, base, 'light')
        print('done')
    finally:
        if httpd:
            httpd.shutdown()


if __name__ == '__main__':
    asyncio.run(main())
