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
# 顶栏语言钮：英文页的下一档是中文
ZH_LINK = '#langToggle'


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

        # 五类内容的条数。两版用同一份脚本现场数，不写死数字：写死
        # 「51/51/32/22/29」时，按 README 新增一条原则会让这道闸以「两版
        # 不一致」的名义变红——两版其实都加了。
        COUNT_JS = """() => ({
          cards: document.querySelectorAll('.card').length,
          quotes: document.querySelectorAll('.qcard').length,
          terms: document.querySelectorAll('.term').length,
          prompts: document.querySelectorAll('.pl-item').length,
          refs: document.querySelectorAll('.ref-item').length,
          lang: document.documentElement.lang,
        })"""
        KEYS = ('cards', 'quotes', 'terms', 'prompts', 'refs')

        await pg.goto(base + '/en/index.html', wait_until='load')
        counts = await pg.evaluate(COUNT_JS)
        check('英文页语言标记', counts['lang'] == 'en', counts['lang'])
        await pg.goto(base + '/index.html', wait_until='load')
        zh_counts = await pg.evaluate(COUNT_JS)
        check('五类内容条数与中文版一致',
              tuple(counts[k] for k in KEYS) == tuple(zh_counts[k] for k in KEYS)
              and all(counts[k] for k in KEYS),
              {'en': [counts[k] for k in KEYS], 'zh': [zh_counts[k] for k in KEYS]})
        await pg.goto(base + '/en/index.html', wait_until='load')
        # 单数形式：找出只有一张卡的组，不钉死某个组 id——钉死之后，那个组
        # 增一张卡，检查会因为与英文无关的原因变红。
        singular = await pg.evaluate("""() => {
          const out = [];
          document.querySelectorAll('.group-label').forEach(gl => {
            let box = gl.nextElementSibling;
            while (box && !box.classList.contains('cards')) box = box.nextElementSibling;
            if (!box || box.querySelectorAll('.card').length !== 1) return;
            const n = gl.querySelector('.gl-n');
            if (n) out.push(n.textContent.replace(/\\s+/g, ' ').trim());
          });
          return out;
        }""")
        if singular:
            check('英文计数单数形式', all(s == '1 item' for s in singular), singular)
        else:
            print('  · 英文计数单数形式：当前没有只有一张卡的组，无从检查')

        # 一个语言钮循环切换：英文页的下一档是中文页
        toggle = await pg.evaluate("""() => {
          const a = document.getElementById('langToggle');
          return {text: a.querySelector('.lg-full').textContent.trim(),
                  href: a.getAttribute('href')};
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

        # 锚点跨语言保留：#d03 在三版都是同一张卡
        await pg.evaluate("location.hash = '#d03'")
        await pg.wait_for_timeout(600)
        href = await pg.get_attribute(ZH_LINK, 'href')
        check('语言切换保留当前锚点', href == '../index.html#d03', href)
        await pg.click(ZH_LINK)
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        check('切回中文并落在同一原则', pg.url.endswith('/index.html#d03'), pg.url)
        check('中文页恢复', await pg.evaluate('document.documentElement.lang') == 'zh-CN')

        # 连续视图也要跟着走：README 写明切换时保留当前锚点与 ?view=all。
        # 只测锚点时，切换链接里漏掉 location.search 不会有任何一道闸变红。
        await pg.goto(base + '/en/index.html?view=all#d03', wait_until='load')
        await pg.wait_for_timeout(600)
        href = await pg.get_attribute(ZH_LINK, 'href')
        check('语言切换保留 ?view=all 与锚点',
              href == '../index.html?view=all#d03', href)
        await pg.click(ZH_LINK)
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        visible = await pg.evaluate(
            "() => [...document.querySelectorAll('.page[data-page]')]"
            ".filter(s => !s.hidden).length")
        check('切回中文后仍是连续视图',
              pg.url.endswith('/index.html?view=all#d03') and visible > 1,
              {'url': pg.url, 'visiblePages': visible})

        # 英文页脚翻页由 pager.js 生成，文案必须来自 ui.yaml
        await pg.goto(base + '/en/index.html#hero', wait_until='load')
        await pg.wait_for_timeout(500)
        await pg.click('#pg-hero .page-foot a[data-goto-page="pg-vol-dao"]')
        await pg.wait_for_timeout(500)
        check('英文下一页到 Goals', await visible_page(pg) == 'pg-vol-dao',
              await visible_page(pg))
        paged_hash = await pg.evaluate('location.hash')
        check('翻页后 URL hash 已更新', paged_hash == '#pg-vol-dao', paged_hash)
        await pg.click(ZH_LINK)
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

        # 390：语言钮留在顶栏（不再进抽屉）；打开抽屉后焦点落在第一个可见链接上
        await pg.set_viewport_size({'width': 390, 'height': 844})
        await pg.goto(base + '/en/index.html#hero', wait_until='load')
        await pg.wait_for_timeout(300)
        await pg.click('#menuBtn')
        await pg.wait_for_timeout(350)
        focused = await pg.evaluate("""() => {
          const a = document.activeElement;
          return {inSidebar: !!a.closest && !!a.closest('#sidebar'),
                  isLink: !!a.closest && !!a.closest('a[href]'),
                  visible: !!(a.getClientRects && a.getClientRects().length)};
        }""")
        check('抽屉焦点进入可见导航', focused['inSidebar'] and focused['visible']
              and focused['isLink'], focused)
        await pg.click('#menuBtn')
        await pg.wait_for_timeout(300)

        # 375：顶栏放不下全称，语言钮换成短称留在顶栏，仍带当前锚点
        await pg.set_viewport_size({'width': 375, 'height': 780})
        await pg.goto(base + '/en/index.html#q05', wait_until='load')
        await pg.wait_for_timeout(500)
        mobile = await pg.evaluate("""() => {
          const top = document.getElementById('langToggle');
          const short = top.querySelector('.lg-short');
          return {top: getComputedStyle(top).display,
                  shortShown: getComputedStyle(short).display !== 'none',
                  href: top.getAttribute('href'),
                  sw: document.documentElement.scrollWidth,
                  iw: window.innerWidth};
        }""")
        check('375px 语言钮留在顶栏、显示短称',
              mobile['top'] == 'grid' and mobile['shortShown']
              and mobile['href'] == '../index.html#q05', mobile)
        check('375px 无横向溢出', mobile['sw'] <= mobile['iw'] + 1, mobile)

        # 375：英文主名与副名 Agent Harness 都要显示全，不退回短名、
        # 不截断；窄屏下主名折行、副名叠在下面。
        en_title = await pg.evaluate("""() => {
          const t1 = document.querySelector('.topbar .t1');
          const t2 = document.querySelector('.topbar .t2');
          return {t1: t1.textContent.trim(),
                  t1shown: getComputedStyle(t1).display !== 'none',
                  t2: t2.textContent.trim(),
                  t2shown: getComputedStyle(t2).display !== 'none',
                  truncated: t1.scrollWidth > t1.clientWidth + 1};
        }""")
        check('375px 完整英文主名与副名都显示',
              en_title['t1'] == 'Principles and Practice of Agent Management'
              and en_title['t1shown']
              and en_title['t2'] == 'Agent Harness' and en_title['t2shown']
              and not en_title['truncated'], en_title)

        check('无脚本错误', not errors, errors[:3])
        await pg.close()

    print('\n英文版冒烟：%d 项检查，%d 项失败' % (CHECKS, len(FAILURES)))
    return 1 if FAILURES else 0


def main():
    return asyncio.run(run(serve.base_arg()))


if __name__ == '__main__':
    sys.exit(main())
