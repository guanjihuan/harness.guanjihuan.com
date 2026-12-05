"""英文版行为冒烟：条数、搜索、翻页、语言切换与窄屏入口。

    python tools/smoke_en.py
    python tools/smoke_en.py --base http://127.0.0.1:8917

产物必须已经构建（dist/en/index.html）。失败时退出码为 1。
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'src'))

from console import setup

setup()

import serve

FAILURES = []
CHECKS = 0


def check(name, ok, detail=''):
    global CHECKS
    CHECKS += 1
    if ok:
        print('  √ %s' % name)
    else:
        FAILURES.append((name, detail))
        print('  × %s%s' % (name, ('：%s' % detail) if detail else ''))


async def visible_page(pg):
    return await pg.evaluate("""() => {
      const p = [...document.querySelectorAll('.page')].find(x => !x.hasAttribute('hidden'));
      return p ? p.id : '';
    }""")


async def run(base):
    if not os.path.isfile(os.path.join(serve.DIST, 'en', 'index.html')):
        print('缺少 dist/en/index.html，先运行 python build.py')
        return 1

    async with serve.session(base) as (browser, base):
        pg = await serve.new_page(browser, viewport={'width': 1440, 'height': 900})
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))

        await pg.goto(base + '/en/index.html', wait_until='load')
        counts = await pg.evaluate("""() => ({
          cards: document.querySelectorAll('.card').length,
          quotes: document.querySelectorAll('.qcard').length,
          terms: document.querySelectorAll('.term').length,
          prompts: document.querySelectorAll('.pl-item').length,
          refs: document.querySelectorAll('.ref-item').length,
          lang: document.documentElement.lang,
        })""")
        check('英文页语言标记', counts['lang'] == 'en', counts['lang'])
        singular = await pg.evaluate("""() => {
          const el = document.querySelector('#g-shi-4 .gl-n');
          return el ? el.textContent.replace(/\\s+/g, ' ').trim() : '';
        }""")
        check('英文计数单数形式', singular == '1 item', singular)
        check('五类内容条数与中文版一致',
              tuple(counts[k] for k in ('cards', 'quotes', 'terms', 'prompts', 'refs'))
              == (51, 51, 32, 22, 29), counts)

        toggle = await pg.evaluate("""() => {
          const a = document.getElementById('langToggle');
          return {text: a.textContent.trim(), href: a.getAttribute('href')};
        }""")
        check('顶栏显示中文入口', toggle['text'] == '中文'
              and toggle['href'] == '../index.html', toggle)

        await pg.fill('#searchInput', 'criteria')
        await pg.wait_for_timeout(350)
        pill = (await pg.inner_text('#sRes')).strip()
        check('英文搜索有计数', 'hits' in pill, pill)
        await pg.fill('#searchInput', 'zzzqqq')
        await pg.wait_for_timeout(350)
        nohit = await pg.evaluate("""() => {
          const n = document.getElementById('noHit');
          return {shown: getComputedStyle(n).display !== 'none', text: n.innerText};
        }""")
        check('英文无结果面板', nohit['shown'] and 'No matches' in nohit['text']
              and 'these: criteria' in nohit['text'], nohit)
        await pg.fill('#searchInput', '')
        await pg.wait_for_timeout(350)

        # 锚点跨语言保留：#d03 在两版都是同一张卡
        await pg.evaluate("location.hash = '#d03'")
        await pg.wait_for_timeout(600)
        href = await pg.get_attribute('#langToggle', 'href')
        check('语言切换保留当前锚点', href == '../index.html#d03', href)
        await pg.click('#langToggle')
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        check('切回中文并落在同一原则', pg.url.endswith('/index.html#d03'), pg.url)
        check('中文页恢复', await pg.evaluate('document.documentElement.lang') == 'zh-CN')

        # 英文页脚翻页由 pager.js 生成，文案必须来自 ui.yaml
        await pg.goto(base + '/en/index.html#hero', wait_until='load')
        await pg.wait_for_timeout(500)
        await pg.click('#pg-hero .page-foot a[data-goto-page="pg-vol-dao"]')
        await pg.wait_for_timeout(500)
        check('英文下一页到 Goals', await visible_page(pg) == 'pg-vol-dao',
              await visible_page(pg))
        paged_hash = await pg.evaluate('location.hash')
        check('翻页后 URL hash 已更新', paged_hash == '#pg-vol-dao', paged_hash)
        await pg.click('#langToggle')
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(500)
        check('翻页后语言切换使用当前 hash',
              pg.url.endswith('/index.html#pg-vol-dao'), pg.url)
        await pg.goto(base + '/en/index.html', wait_until='load')
        await pg.wait_for_timeout(300)
        foot = await pg.evaluate("""() => {
          const p = [...document.querySelectorAll('.page')].find(x => !x.hasAttribute('hidden'));
          const n = p.querySelector('.page-foot .pf-nav');
          return n ? n.innerText : '';
        }""")
        # 序页是第一页，只有 Next；上一页在后续卷的页脚里。
        check('英文页脚有下一页', 'Next' in foot, foot)

        # 1024：英文长词不能撑破五卷大标题或统计行
        await pg.set_viewport_size({'width': 1024, 'height': 800})
        await pg.goto(base + '/en/index.html', wait_until='load')
        await pg.wait_for_timeout(350)
        overflow = await pg.evaluate("""() => ({
          sw: document.documentElement.scrollWidth, iw: window.innerWidth})""")
        check('1024px 无横向溢出', overflow['sw'] <= overflow['iw'] + 1, overflow)

        # 390：语言钮仍在顶栏，抽屉里的同名链接 display:none，不能成为焦点目标
        await pg.set_viewport_size({'width': 390, 'height': 844})
        await pg.goto(base + '/en/index.html#hero', wait_until='load')
        await pg.wait_for_timeout(300)
        await pg.click('#menuBtn')
        await pg.wait_for_timeout(350)
        focused = await pg.evaluate("""() => {
          const a = document.activeElement;
          return {inSidebar: !!a.closest && !!a.closest('#sidebar'),
                  drawerLink: a.classList && a.classList.contains('lang-drawer'),
                  visible: !!(a.getClientRects && a.getClientRects().length)};
        }""")
        check('抽屉焦点进入可见导航', focused['inSidebar'] and focused['visible']
              and not focused['drawerLink'], focused)
        await pg.click('#menuBtn')
        await pg.wait_for_timeout(300)

        # 375：顶栏已经拥挤，语言钮移到目录抽屉，仍带当前锚点
        await pg.set_viewport_size({'width': 375, 'height': 780})
        await pg.goto(base + '/en/index.html#q05', wait_until='load')
        await pg.wait_for_timeout(500)
        mobile = await pg.evaluate("""() => {
          const top = document.getElementById('langToggle');
          const drawer = document.querySelector('.lang-drawer');
          return {top: getComputedStyle(top).display,
                  drawer: getComputedStyle(drawer).display,
                  href: drawer.getAttribute('href'),
                  sw: document.documentElement.scrollWidth,
                  iw: window.innerWidth};
        }""")
        check('375px 语言入口移到抽屉',
              mobile['top'] == 'none' and mobile['drawer'] == 'flex'
              and mobile['href'] == '../index.html#q05', mobile)
        check('375px 无横向溢出', mobile['sw'] <= mobile['iw'] + 1, mobile)

        check('无脚本错误', not errors, errors[:3])
        await pg.close()

    print('\n英文版冒烟：%d 项检查，%d 项失败' % (CHECKS, len(FAILURES)))
    return 1 if FAILURES else 0


def main():
    return asyncio.run(run(serve.base_arg()))


if __name__ == '__main__':
    sys.exit(main())
