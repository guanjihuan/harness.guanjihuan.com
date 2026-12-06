"""中英对照页行为冒烟：三档语言入口、两行文字、两栏卡内块、搜索与锚点延续。

    python tools/smoke_both.py
    python tools/smoke_both.py --base http://127.0.0.1:8917

产物必须已经构建（dist/zh-en/index.html）。失败时退出码为 1。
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

# 顶栏唯一的语言钮：点一下循环到下一档
LANG_BTN = '#langToggle'

# 五类内容的条数：与中文页现场比对，不写死数字（理由见 smoke_en.py）
COUNT_JS = """() => ({
  cards: document.querySelectorAll('.card').length,
  quotes: document.querySelectorAll('.qcard').length,
  terms: document.querySelectorAll('.term').length,
  prompts: document.querySelectorAll('.pl-item').length,
  refs: document.querySelectorAll('.ref-item').length,
})"""
KEYS = ('cards', 'quotes', 'terms', 'prompts', 'refs')

# 顶栏预算：三档语言入口比原先的一枚小钮宽得多，主题钮被挤出屏幕时
# 文档的 scrollWidth 不变（顶栏是 fixed），所以量主题钮的右边缘。
TOPBAR_JS = """() => {
  const btn = document.getElementById('themeBtn');
  const lang = document.getElementById('langToggle');
  return {sw: document.documentElement.scrollWidth, iw: window.innerWidth,
          themeRight: btn.getBoundingClientRect().right,
          lang: getComputedStyle(lang).display,
          langRight: lang.getBoundingClientRect().right};
}"""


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
    if not os.path.isfile(os.path.join(serve.DIST, 'zh-en', 'index.html')):
        print('缺少 dist/zh-en/index.html，先运行 python build.py')
        return 1

    async with serve.session(base) as (browser, base):
        pg = await serve.new_page(browser, viewport={'width': 1440, 'height': 900})
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))

        await pg.goto(base + '/zh-en/index.html', wait_until='load')
        head = await pg.evaluate("""() => ({
          lang: document.documentElement.lang,
          bilingual: document.documentElement.classList.contains('bilingual'),
        })""")
        check('对照页语言标记', head['lang'] == 'zh-CN' and head['bilingual'], head)
        counts = await pg.evaluate(COUNT_JS)
        await pg.goto(base + '/index.html', wait_until='load')
        zh_counts = await pg.evaluate(COUNT_JS)
        check('五类内容条数与中文版一致',
              tuple(counts[k] for k in KEYS) == tuple(zh_counts[k] for k in KEYS)
              and all(counts[k] for k in KEYS),
              {'both': [counts[k] for k in KEYS], 'zh': [zh_counts[k] for k in KEYS]})
        await pg.goto(base + '/zh-en/index.html', wait_until='load')

        # ---- 一个按钮循环切换：中文 → 对照 → 英文 → 中文 ----
        async def lang_btn():
            return await pg.evaluate("""() => {
              const a = document.getElementById('langToggle');
              return {text: a.querySelector('.lg-full').textContent.trim(),
                      href: a.getAttribute('href'), path: location.pathname};
            }""")

        both_btn = await lang_btn()
        check('对照页的下一档是 EN',
              both_btn['text'] == 'EN' and both_btn['href'] == '../en/', both_btn)
        check('对照页地址不显示 index.html', both_btn['path'] == '/zh-en/',
              both_btn['path'])
        await pg.goto(base + '/index.html', wait_until='load')
        zh_btn = await lang_btn()
        check('中文页的下一档是「中文/EN」',
              zh_btn['text'] == '中文/EN' and zh_btn['href'] == 'zh-en/', zh_btn)
        check('中文默认地址不显示 index.html', zh_btn['path'] == '/', zh_btn['path'])
        await pg.goto(base + '/en/index.html', wait_until='load')
        en_btn = await lang_btn()
        check('英文页的下一档是「中文」（循环回起点）',
              en_btn['text'] == '中文' and en_btn['href'] == '../', en_btn)
        check('英文页地址不显示 index.html', en_btn['path'] == '/en/', en_btn['path'])
        await pg.goto(base + '/zh-en/index.html', wait_until='load')

        # ---- 两行文字 ----
        cards = await pg.evaluate("""() => {
          const out = {n: 0, title: 0, blocks: 0, pairs: 0, single: 0};
          document.querySelectorAll('.card').forEach(c => {
            out.n++;
            const h = c.querySelector('.top h4');
            if (h.querySelector('.bi-zh') && h.querySelector('.bi-en')) out.title++;
            c.querySelectorAll('.parts .bi-b').forEach(b => {
              out.blocks++;
              if (b.querySelector(':scope > .bi-zh') && b.querySelector(':scope > .bi-en')) out.pairs++;
              else out.single++;
            });
          });
          return out;
        }""")
        check('每张卡的标题都有中英两行',
              cards['n'] > 0 and cards['title'] == cards['n'], cards)
        check('卡内块成对（中文一栏、英文一栏）',
              cards['blocks'] > 0 and cards['single'] == 0, cards)

        question = await pg.evaluate("""() => {
          const row = document.querySelector('.vrow[href="#vol-dao"] .vq');
          const vol = document.querySelector('#vol-dao .vol-q');
          return {map: row ? row.querySelector('.bi-en').textContent.trim() : '',
                  vol: vol ? vol.querySelector('.bi-en').textContent.trim() : ''};
        }""")
        check('英文卷问使用英文序号（Question 1，不是「一」）',
              question['map'].startswith('Question 1')
              and 'Question 1' in question['vol'], question)

        links = await pg.evaluate("""() => {
          const all = [...document.querySelectorAll('a.ref-link')];
          const text = [...document.querySelectorAll('.page')].map(p => p.textContent).join('');
          return {zh: all.filter(a => /^「.*」$/.test(a.textContent.trim())).length,
                  en: all.filter(a => /^(Appendix [A-D]|(Goals|Boundaries|Methods|Harness|Trends) \\d)/.test(a.textContent.trim())).length,
                  stray: (text.match(/\\[\\[/g) || []).length,
                  attrs: document.querySelectorAll('[title*="[["]').length};
        }""")
        check('中英路标都已转链，正文与属性里没有残留的 [[ ]]',
              links['zh'] > 0 and links['en'] > 0
              and links['stray'] == 0 and links['attrs'] == 0, links)

        text = await pg.evaluate("""() => {
          const h = document.querySelector('#d01 .top h4');
          return {zh: zhText(h), en: h.querySelector('.bi-en').textContent.trim()};
        }""")
        check('取文字的函数只取中文那一行',
              text['zh'] and text['zh'] != text['en'], text)

        # ---- 搜索：两种语言都搜得到 ----
        await pg.fill('#searchInput', '判据')
        await pg.wait_for_timeout(350)
        pill = (await pg.inner_text('#sRes')).strip()
        check('中文搜索有计数', '项' in pill, pill)
        await pg.fill('#searchInput', 'criteria')
        await pg.wait_for_timeout(350)
        pill = (await pg.inner_text('#sRes')).strip()
        marks = await pg.evaluate("""() => ({
          en: document.querySelectorAll('.bi-en mark[data-hl]').length,
          zh: document.querySelectorAll('.bi-zh mark[data-hl]').length})""")
        check('英文搜索有计数，高亮落在英文行里',
              '项' in pill and marks['en'] > 0, {'pill': pill, 'marks': marks})
        await pg.fill('#searchInput', '')
        await pg.wait_for_timeout(350)

        # ---- 版面：与单语版同构，英文直接接在中文后面，不分成两栏 ----
        async def stacked():
            return await pg.evaluate("""() => {
              const b = document.querySelector('#d01 .bi-b');
              const zh = b.querySelector(':scope > .bi-zh');
              const en = b.querySelector(':scope > .bi-en');
              const zr = zh.getBoundingClientRect(), er = en.getBoundingClientRect();
              return {display: getComputedStyle(b).display,
                      sameLeft: Math.abs(zr.left - er.left) < 2,
                      below: er.top >= zr.bottom - 2};
            }""")
        for w in (1440, 1024, 390):
            await pg.set_viewport_size({'width': w, 'height': 900})
            await pg.wait_for_timeout(200)
            layout = await stacked()
            check('%d：英文接在中文下方、同一起点' % w,
                  layout['display'] == 'block' and layout['sameLeft'] and layout['below'],
                  layout)
        await pg.set_viewport_size({'width': 1440, 'height': 900})

        # ---- 顶栏预算：三页在各档宽度下都不溢出 ----
        for page in ('/index.html', '/en/index.html', '/zh-en/index.html'):
            bad = []
            for w in (1440, 1024, 768, 640, 560, 480, 441, 440, 390, 320):
                await pg.set_viewport_size({'width': w, 'height': 900})
                await pg.goto(base + page, wait_until='load')
                await pg.wait_for_timeout(80)
                d = await pg.evaluate(TOPBAR_JS)
                if (d['sw'] > d['iw'] + 1 or d['themeRight'] > d['iw'] + 1
                        or (d['lang'] != 'none' and d['langRight'] > d['iw'] + 1)):
                    bad.append({'w': w, **d})
            check('顶栏不溢出：%s' % page, not bad, bad)
        await pg.set_viewport_size({'width': 1440, 'height': 900})

        # ---- 锚点跨版本保留，循环两跳仍落在同一条原则 ----
        await pg.goto(base + '/zh-en/index.html#d03', wait_until='load')
        await pg.wait_for_timeout(600)
        href = await pg.get_attribute(LANG_BTN, 'href')
        check('语言切换保留当前锚点', href == '../en/#d03', href)
        await pg.click(LANG_BTN)
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        landed = await pg.evaluate("""() => {
          const el = document.getElementById('d03');
          return {url: location.pathname + location.hash,
                  top: el ? Math.round(el.getBoundingClientRect().top) : null,
                  vh: window.innerHeight};
        }""")
        check('切到英文页并落在同一原则',
              landed['url'].endswith('/en/#d03')
              and landed['top'] is not None and landed['top'] < landed['vh'], landed)
        await pg.click(LANG_BTN)
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        check('再点一下循环回中文页，锚点仍在',
              pg.url.endswith(base + '/#d03'), pg.url)
        await pg.goto(base + '/index.html#q05', wait_until='load')
        await pg.wait_for_timeout(500)
        await pg.click(LANG_BTN)
        await pg.wait_for_load_state('load')
        await pg.wait_for_timeout(600)
        landed = await pg.evaluate("""() => {
          const el = document.getElementById('q05');
          return {url: location.pathname + location.hash,
                  top: el ? Math.round(el.getBoundingClientRect().top) : null,
                  vh: window.innerHeight};
        }""")
        check('从中文页切到对照页并落在同一原则',
              landed['url'].endswith('/zh-en/#q05')
              and landed['top'] is not None and landed['top'] < landed['vh'], landed)

        # ---- 翻页：页脚页名只取中文那一行 ----
        await pg.goto(base + '/zh-en/index.html#hero', wait_until='load')
        await pg.wait_for_timeout(500)
        foot = await pg.evaluate("""() => {
          const p = [...document.querySelectorAll('.page')].find(x => !x.hasAttribute('hidden'));
          const a = p.querySelector('.page-foot a[data-goto-page="pg-vol-dao"]');
          return a ? a.querySelector('.pf-t').textContent.trim() : '';
        }""")
        check('页脚下一页的页名是中文', foot == '目标篇', foot)
        await pg.click('#pg-hero .page-foot a[data-goto-page="pg-vol-dao"]')
        await pg.wait_for_timeout(500)
        check('翻页到目标篇', await visible_page(pg) == 'pg-vol-dao',
              await visible_page(pg))

        check('无脚本错误', not errors, errors[:3])
        await pg.close()

    print('\n中英对照页冒烟：%d 项检查，%d 项失败' % (CHECKS, len(FAILURES)))
    return 1 if FAILURES else 0


def main():
    return asyncio.run(run(serve.base_arg()))


if __name__ == '__main__':
    sys.exit(main())
