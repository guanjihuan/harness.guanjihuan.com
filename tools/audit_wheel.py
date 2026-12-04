"""页边界翻页审计：桌面滚轮 + 手机触屏滑动。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/audit_wheel.py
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
    httpd, base = serve.start()
    try:
        await run(base)
    finally:
        httpd.shutdown()


def cur_page(pg):
    return pg.evaluate("""() => {
        const s = document.querySelector('.page[data-page]:not([hidden])');
        return s ? s.getAttribute('data-page') : null;
    }""")


async def run_touch(browser, base):
    """390px 移动视口 + 真实 CDP 触摸事件。
    page.touchscreen 只有 tap，滑动必须走 Input.dispatchTouchEvent。"""
    print('\n— 触屏（390 × 844，has_touch）—')
    ok = True
    ctx = await browser.new_context(
        viewport={'width': 390, 'height': 844},
        has_touch=True, is_mobile=True, device_scale_factor=2)
    try:
        pg = await ctx.new_page()
        await pg.goto(base + '/index.html', wait_until='networkidle')
        await pg.wait_for_timeout(300)
        cdp = await ctx.new_cdp_session(pg)

        async def swipe(x1, y1, x2, y2, steps=8, hold=0.03):
            await cdp.send('Input.dispatchTouchEvent', {
                'type': 'touchStart',
                'touchPoints': [{'x': x1, 'y': y1, 'id': 1}]})
            for i in range(1, steps + 1):
                await cdp.send('Input.dispatchTouchEvent', {
                    'type': 'touchMove',
                    'touchPoints': [{'x': x1 + (x2 - x1) * i / steps,
                                    'y': y1 + (y2 - y1) * i / steps,
                                    'id': 1}]})
                await pg.wait_for_timeout(int(hold * 1000))
            await cdp.send('Input.dispatchTouchEvent', {
                'type': 'touchEnd', 'touchPoints': []})
            await pg.wait_for_timeout(300)

        async def to_bottom():
            await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            await pg.wait_for_timeout(120)

        # 1. 从靠近页底的位置长滑到页底并带出去一截：不翻。
        #    这一滑首先是页内滚动，不能把最后的超量位移算成翻页意图。
        max_y = await pg.evaluate(
            "document.documentElement.scrollHeight - document.documentElement.clientHeight")
        await pg.evaluate("y => window.scrollTo(0, y)", max(0, max_y - 180))
        await pg.wait_for_timeout(100)
        await swipe(200, 650, 200, 250, steps=12, hold=0.02)
        await pg.wait_for_timeout(500)
        r = await cur_page(pg)
        print('长滑到页底 →', r, '(期望 pg-hero：同一次滑动不翻)')
        ok &= (r == 'pg-hero')

        # 2. 已在页底，重新一次上滑（120px）→ 下一页页顶
        await pg.wait_for_timeout(700)
        await to_bottom()
        await swipe(200, 650, 200, 530)
        r = await cur_page(pg)
        y = await pg.evaluate("window.scrollY")
        print('页底重新上滑 →', r, 'scrollY =', y, '(期望 pg-vol-dao、0)')
        ok &= (r == 'pg-vol-dao' and y == 0)

        # 3. 页顶下滑 → 上一页，并落在上一页底部
        await pg.wait_for_timeout(700)
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(120)
        await swipe(200, 220, 200, 360)
        r = await cur_page(pg)
        gap = await pg.evaluate("""() => {
            const h = document.documentElement;
            return Math.round(window.scrollY - (h.scrollHeight - h.clientHeight));
        }""")
        print('页顶下滑 →', r, '距上一页底', gap, 'px (期望 pg-hero、≈0)')
        ok &= (r == 'pg-hero' and abs(gap) < 4)

        # 4. 页底横向滑动是代码块 / 表格的意思，不翻页
        await pg.wait_for_timeout(700)
        await to_bottom()
        await swipe(120, 600, 340, 580, hold=0.02)
        r = await cur_page(pg)
        print('页底横滑 →', r, '(期望 pg-hero)')
        ok &= (r == 'pg-hero')

        # 5. 下拉刷新拦截：页顶下拖必须被 preventDefault（微信 X5 / UC / QQ
        #    等无视 overscroll-behavior 的内核靠它挡下拉刷新）；其余手势一个
        #    都不许拦——阅读滚动、页中滚动、横向滚动，以及连续视图里的下拉
        #    刷新，都要保持浏览器默认行为。
        #    记录器挂在 window 上：touchmove 冒泡到 window 时，document 上的
        #    监听（pager.js 的追踪器与后装的拦截器）都已跑完，读到的
        #    defaultPrevented 才是最终值；挂在 document 上会排在拦截器之前。
        await pg.evaluate("""() => {
            window.__tm = [];
            window.addEventListener('touchmove', e => {
                window.__tm.push(e.defaultPrevented);
            }, {passive: true});
        }""")

        async def prevented():
            """(被 preventDefault 的 touchmove 数, touchmove 总数)"""
            tm = await pg.evaluate("window.__tm.slice()")
            return sum(1 for x in tm if x), len(tm)

        # 5a. 页底上滑到下一页页顶，再页顶下拖：全部被拦 + 翻回上一页
        await pg.wait_for_timeout(700)
        await to_bottom()
        await swipe(200, 650, 200, 530)
        r0 = await cur_page(pg)
        await pg.wait_for_timeout(700)
        await pg.evaluate("window.__tm.length = 0")
        await swipe(200, 220, 200, 360)
        n_blocked, n_total = await prevented()
        r = await cur_page(pg)
        print('页顶下拖 →', r, 'touchmove 被拦', n_blocked, '/', n_total,
              '(期望 pg-hero、全部被拦：下拉刷新不触发)')
        ok &= (r0 == 'pg-vol-dao' and r == 'pg-hero'
               and n_total > 0 and n_blocked == n_total)

        # 5b. 页顶上滑（阅读滚动）：一个都不拦，页面照常滚下去
        await pg.wait_for_timeout(700)
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(150)
        await pg.evaluate("window.__tm.length = 0")
        await swipe(200, 500, 200, 250)
        n_blocked, n_total = await prevented()
        y = await pg.evaluate("window.scrollY")
        print('页顶上滑阅读 → 被拦', n_blocked, '/', n_total, 'scrollY =', y,
              '(期望 0 个被拦、y > 0)')
        ok &= (n_total > 0 and n_blocked == 0 and y > 0)

        # 5c. 页中滚动：不拦
        await pg.evaluate("window.scrollTo(0, 300)")
        await pg.wait_for_timeout(150)
        await pg.evaluate("window.__tm.length = 0")
        await swipe(200, 500, 200, 300)
        n_blocked, n_total = await prevented()
        y = await pg.evaluate("window.scrollY")
        print('页中滚动 → 被拦', n_blocked, '/', n_total, 'scrollY =', y,
              '(期望 0 个被拦、y > 300)')
        ok &= (n_total > 0 and n_blocked == 0 and y > 300)

        # 5d. 页顶横滑：不拦（代码块 / 表格的横向滚动）
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(150)
        await pg.evaluate("window.__tm.length = 0")
        await swipe(120, 400, 340, 380, hold=0.02)
        n_blocked, n_total = await prevented()
        print('页顶横滑 → 被拦', n_blocked, '/', n_total, '(期望 0 个被拦)')
        ok &= (n_total > 0 and n_blocked == 0)

        # 5e. 连续视图（?view=all / 搜索开着）：页顶下拖保持浏览器默认
        await pg.evaluate("window.__pager.setContinuous(true)")
        await pg.wait_for_timeout(200)
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(150)
        await pg.evaluate("window.__tm.length = 0")
        await swipe(200, 220, 200, 360)
        n_blocked, n_total = await prevented()
        paged = await pg.evaluate("document.body.classList.contains('paged')")
        print('连续视图页顶下拖 → 被拦', n_blocked, '/', n_total, 'paged =', paged,
              '(期望 0 个被拦：下拉刷新 / 回弹保持默认)')
        ok &= (not paged and n_total > 0 and n_blocked == 0)
        await pg.evaluate("window.__pager.setContinuous(false)")
        await pg.wait_for_timeout(200)
    finally:
        await ctx.close()
    return ok


async def run(base):
    ok = True
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1440, 'height': 900})
        await pg.goto(base + '/index.html', wait_until='networkidle')
        await pg.wait_for_timeout(300)

        async def wheel(y, n=1, gap=60):
            """发送 n 次 deltaY=y 的滚轮事件（默认间隔 60ms，模拟连续滚动）"""
            for _ in range(n):
                await pg.mouse.wheel(0, y)
                await pg.wait_for_timeout(gap)

        # --- 1. 页中间滚动不翻页 ---
        await pg.evaluate("window.scrollTo(0, 400)")
        await wheel(300)
        r = await cur_page(pg)
        print('页中间下滚 →', r, '(期望 pg-hero)')
        ok &= (r == 'pg-hero')

        # --- 2. 滚到页底，继续下滚一格（100px）不翻，两格翻 ---
        await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        await pg.wait_for_timeout(100)
        await wheel(100, 1)
        r = await cur_page(pg)
        print('页底 + 1 格(100px) →', r, '(期望 pg-hero：一格不翻)')
        ok &= (r == 'pg-hero')

        await wheel(120, 1)
        r = await cur_page(pg)
        print('页底 + 再 1 格(累计220) →', r, '(期望 pg-vol-dao)')
        ok &= (r == 'pg-vol-dao')

        # --- 3. 翻页后落在新页顶 ---
        y = await pg.evaluate("window.scrollY")
        print('翻页后 scrollY =', y, '(期望 0)')
        ok &= (y == 0)

        # --- 4. 触控板惯性尾巴（2 秒事件流）最多翻一页 ---
        await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        await pg.wait_for_timeout(50)
        await wheel(150, 20)  # 密集滚 2 秒：同一手势，惯性尾巴
        r = await cur_page(pg)
        print('惯性尾巴狂滚 2s →', r, '(期望只翻一页：pg-vol-fa)')
        ok &= (r == 'pg-vol-fa')

        # --- 5. 连续下滚走完全站 ---
        for _ in range(200):
            r = await cur_page(pg)
            if r == 'pg-apx':
                break
            await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            await pg.wait_for_timeout(120)
            await wheel(140, 2)
            await pg.wait_for_timeout(700)   # 越过 600ms 冷却
        r = await cur_page(pg)
        print('连滚到底 →', r, '(期望 pg-apx)')
        ok &= (r == 'pg-apx')

        # --- 6. 页顶续滚 = 上一页，落点在上一页底部 ---
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(700)
        await wheel(-140, 2)
        await pg.wait_for_timeout(200)
        r = await cur_page(pg)
        y = await pg.evaluate("""() => {
            const h = document.documentElement;
            return Math.round(window.scrollY - (h.scrollHeight - h.clientHeight));
        }""")
        print('页顶续滚上翻 →', r, '(期望 pg-vol-shi)，距该页底', y, 'px (期望 ≈0)')
        ok &= (r == 'pg-vol-shi' and abs(y) < 4)

        # --- 6b. 已在第一页：页顶续上滚不翻页、不报错（y 保持 0 附近）---
        for _ in range(20):
            r = await cur_page(pg)
            if r == 'pg-hero':
                break
            await pg.evaluate("window.scrollTo(0, 0)")
            await pg.wait_for_timeout(700)
            await wheel(-140, 2)
            await pg.wait_for_timeout(700)
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(800)
        await wheel(-140, 4)
        await pg.wait_for_timeout(200)
        r = await cur_page(pg)
        y = await pg.evaluate("window.scrollY")
        print('第一页页顶续上滚 →', r, 'y =', y, '(期望 pg-hero、y=0：无处可翻)')
        ok &= (r == 'pg-hero' and y == 0)

        # --- 7. 搜索开启（连续视图）滚轮不翻页 ---
        # 搜索词从产物现场取（卡片标题的连续中文片段），不写死——
        # 写死的词会在改稿后测错东西却仍显示通过。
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
        await pg.fill('#searchInput', term)
        await pg.wait_for_timeout(500)
        before = await cur_page(pg)
        await wheel(300, 3)
        r = await cur_page(pg)
        body_paged = await pg.evaluate("document.body.classList.contains('paged')")
        print('搜索中滚动 →', r, '(期望不变：', before, ')；paged =', body_paged)
        ok &= (r == before and not body_paged)

        # --- 9. 清搜索回到原页，滚轮恢复 ---
        await pg.click('#sClear')
        await pg.wait_for_timeout(300)
        body_paged = await pg.evaluate("document.body.classList.contains('paged')")
        r = await cur_page(pg)
        print('清搜索后 →', r, 'paged =', body_paged, '(期望回到搜索前页', before, '、分页恢复)')
        ok &= (body_paged and r == before)

        # --- 10. 末页页底续下滚：无事发生 ---
        await pg.evaluate("location.hash='#pg-apx'")
        await pg.wait_for_timeout(400)
        await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        await pg.wait_for_timeout(800)
        await wheel(150, 4)
        await pg.wait_for_timeout(200)
        r = await cur_page(pg)
        print('末页页底续下滚 →', r, '(期望 pg-apx：无处可翻)')
        ok &= (r == 'pg-apx')

        # --- 11. 反向滚动打断累计：下滚一格、上滚一格、再下滚一格——不翻 ---
        await pg.evaluate("location.hash='#pg-vol-dao'")
        await pg.wait_for_timeout(400)
        await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        await pg.wait_for_timeout(2300)   # 让旧累计作废
        await wheel(120, 1, 50)
        await wheel(-120, 1, 50)
        await wheel(120, 1, 50)
        await pg.wait_for_timeout(200)
        r = await cur_page(pg)
        print('反向打断后单格 →', r, '(期望 pg-vol-dao：累计被反向清零)')
        ok &= (r == 'pg-vol-dao')

        # --- 12. 侧栏上滚不翻页：侧栏滚到头继续滚，主文档不动 ---
        await pg.evaluate("document.querySelector('.sidebar').scrollTop = 1e9")
        await pg.wait_for_timeout(100)
        await pg.evaluate("window.scrollTo(0, 0)")
        await pg.wait_for_timeout(700)
        before = await cur_page(pg)
        # 把滚轮事件派发到侧栏元素上
        await pg.evaluate("""() => {
            const sb = document.querySelector('.sidebar');
            for (let i = 0; i < 3; i++)
                sb.dispatchEvent(new WheelEvent('wheel', {deltaY: 200, bubbles: true}));
        }""")
        await pg.wait_for_timeout(300)
        r = await cur_page(pg)
        print('侧栏滚到头续滚 →', r, '(期望不变：', before, ')')
        ok &= (r == before)

        ok &= await run_touch(b, base)
        await b.close()
    print()
    print('边界翻页审计：' + ('全部通过 ✓' if ok else '有失败项 ✗'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
