"""功能冒烟测试：对构建产物跑一遍关键行为，结果应符合预期。

覆盖：搜索过滤 / 总表逐行过滤 / 清除 / 无结果提示 / 复制 / 主题 / 锚点 / 侧栏高亮。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/smoke_test.py
    python tools/smoke_test.py --base http://127.0.0.1:8917   # 用已有服务

断言里的「条数」不再写死：卡片数、总表行数、标题层级都从产物现场读出来。
写死的话，增删一条原则就会「测试失败」，久了大家会习惯性改期望值而不是修 bug。
"""
import asyncio
import os
import sys

# tools/ 下的兄弟模块（serve）与 src/ 的 console 按文件路径定位，不依赖进程 cwd
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.join(_HERE, '..', 'src'))

from console import setup

setup()

import serve

# 「唯一命中单元」的独立实现：与页面的计数口径一一对应，但独立写一遍，
# 页面改错了这里才会红。键的规则：有 DOM id 的用 id（原则卡 d01 <-> 总表行 d01
# 自动合并成「一条原则」），没有 id 的用各自独立的序号。
COUNT_JS = """(q) => {
  const ql = q.toLowerCase();
  const vis = el => getComputedStyle(el).display !== 'none';
  const hits = el => el.textContent.toLowerCase().includes(ql);
  const uniq = new Set();
  const blocks = [...document.querySelectorAll(
    '.card,.qcard,.term,.pl-item,.banner,.ref-item,.hero,.how-card,.vrow')];
  blocks.forEach((e, i) => { if (vis(e) && hits(e)) uniq.add(e.id || ('blk#' + i)); });
  [...document.querySelectorAll('.idx-row')].forEach((r, i) => {
    if (vis(r) && hits(r)) uniq.add(r.getAttribute('href').slice(1) || ('row#' + i));
  });
  [...document.querySelectorAll('.vol-desc,.vol-logic,.vol-handoff,.vol-q,.tsub')].forEach((e, i) => {
    if (vis(e) && hits(e)) uniq.add('vt#' + i);
  });
  [...document.querySelectorAll('.axioms,.chain-lead,.chain-note,.ref-note')].forEach((e, i) => {
    if (vis(e) && hits(e)) uniq.add('pr#' + i);
  });
  // 总表卷头：只有它自身命中时才算一个单元（与 search.js 的 headHit 同口径）
  [...document.querySelectorAll('.idx-vol')].forEach((v, i) => {
    const h = v.querySelector('.idx-h');
    if (h && vis(h) && hits(h)) uniq.add('idxh#' + i);
  });
  // 组标题（含组描述）：同理，自身文本命中才计数
  [...document.querySelectorAll('.group-label')].forEach((g, i) => {
    if (vis(g) && hits(g)) uniq.add('gl#' + i);
  });
  const raw = (document.getElementById('sRes').textContent.match(/\\d+/) || [])[0];
  const shown = raw === undefined ? null : Number(raw);
  return { shown: shown, uniq: uniq.size };
}"""

# 「可见的 section 必须看得见自己的标题」。结构上没有 group-label 的段跳过。
ORPHAN_JS = """() => {
  const vis = el => el && getComputedStyle(el).display !== 'none';
  const bad = [];
  for (const sel of ['#hero', '#volmap', '#howto', '#index']) {
    const sec = document.querySelector(sel);
    if (!vis(sec)) continue;
    const head = sec.querySelector(':scope > .group-label');
    if (!head) continue;
    if (!vis(head)) bad.push(sel);
  }
  return bad;
}"""



async def _wait_scroll_settled(page, timeout_ms=8000):
    """等页面滚动停稳。

    跨卷跳转会平滑滚动数千像素：动画途中任意一帧，目标都可能恰好落在
    吸顶条下的窗口内。只判「此刻在窗口内」会在动画未结束时提前返回，
    量到的是过路位置而不是落点。故这里等 scrollY 连续两帧不再变化。
    连续确认从 1 帧加到 2 帧（200ms 无位移）：高负载下 rAF 驱动的
    smooth 动画可能中途停顿超 100ms，单帧确认会把「动画还没跑」
    误判成「已经停稳」（2026-12-04 行为断言三连红即此因：
    d01top 实测 -0.03，是动画起跳帧的位置）。
    """
    deadline = timeout_ms
    step = 100
    stable = 0
    last = None
    waited = 0
    while waited < deadline:
        y = await page.evaluate("() => Math.round(window.scrollY)")
        if y == last:
            stable += 1
            if stable >= 2:
                return
        else:
            stable = 0
        last = y
        await page.wait_for_timeout(step)
        waited += step


# Dock 常驻：真的可见、真的占位、真的能点。三个条件都查——只看 display 的话，
# opacity:0 或 visibility:hidden 的「看不见」状态会漏过去。
_DOCK_VISIBLE = """(() => {
  const d = document.getElementById('dock');
  const cs = getComputedStyle(d);
  return cs.visibility === 'visible' && cs.opacity === '1'
         && cs.pointerEvents !== 'none' && d.getBoundingClientRect().height > 0;
})()"""


async def probe(page, url):
    out = {}

    async def pg_eval_count(pg):
        return await pg.evaluate(
            "() => document.querySelectorAll('.nav-group li a.on').length")

    await page.goto(url, wait_until='load')
    await page.wait_for_selector('#d01', state='attached')
    # 清掉上次运行留下的页码、主题等偏好，让默认值可复现
    await page.evaluate("() => localStorage.clear()")
    await page.reload(wait_until='load')
    await page.wait_for_selector('#d01', state='attached')

    # ---- 0. 分页默认行为（在分页状态下测，测完切连续视图做其余断言） ----
    out['pages_total'] = await page.evaluate(
        "() => document.querySelectorAll('.page[data-page]').length")
    out['paged_one_visible'] = await page.evaluate(
        "() => [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).length")
    out['paged_first_is_hero'] = await page.evaluate(
        "() => !document.getElementById('pg-hero').hidden")

    # 首载锚点落在当前页时也必须完成分页初始化。曾经只有跨页锚点会调用
    # apply()，于是 /#index、/#hero 和无效 hash 打开后各页全部展开。
    await page.evaluate("() => history.replaceState(null, '', '#index')")
    await page.reload(wait_until='load')
    await page.wait_for_selector('#d01', state='attached')
    await page.wait_for_function("""() => {
      const el = document.getElementById('index');
      const margin = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
      return Math.abs(el.getBoundingClientRect().top - margin) < 2;
    }""", timeout=5000)
    out['paged_initial_same_page_hash'] = await page.evaluate("""() => {
      const el = document.getElementById('index');
      const margin = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
      return {
        visible: [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).length,
        paged: document.body.classList.contains('paged'),
        landed: Math.abs(el.getBoundingClientRect().top - margin) < 2
      };
    }""")
    await page.evaluate("() => history.replaceState(null, '', '#no-such-anchor')")
    await page.reload(wait_until='load')
    await page.wait_for_selector('#d01', state='attached')
    out['paged_initial_unknown_hash_one_visible'] = await page.evaluate(
        "() => [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).length")

    # 键盘 → 翻到第二页（道卷）
    await page.keyboard.press('ArrowRight')
    await page.wait_for_timeout(200)
    out['paged_second_is_dao'] = await page.evaluate(
        "() => !document.getElementById('pg-vol-dao').hidden")
    # 侧栏高亮跟随当前页
    out['paged_sidebar_on'] = await pg_eval_count(page)
    # 卷内滚动也必须切到当前小节；不能只按当前页一直点亮第一条。
    await page.evaluate("""() => {
      const target = document.getElementById('g-dao-2');
      window.scrollTo({top: target.getBoundingClientRect().top + window.scrollY - 100, behavior: 'instant'});
    }""")
    await page.wait_for_timeout(150)
    out['paged_scroll_sidebar_on'] = await page.evaluate(
        "() => [...document.querySelectorAll('.nav-group li a.on')].map(a => a.getAttribute('href'))")
    # 真实点击也要停在所点小节：锚点最终落在 scroll-margin-top 处，
    # 高亮判定不能只覆盖“手动多滚一点”的情况。
    await page.click('.nav-group li a[href="#g-dao-3"]')
    await page.wait_for_function("""() => {
      const el = document.getElementById('g-dao-3');
      const margin = parseFloat(getComputedStyle(el).scrollMarginTop);
      return Math.abs(el.getBoundingClientRect().top - margin) < 2;
    }""", timeout=5000)
    await page.wait_for_timeout(100)
    out['paged_click_sidebar_on'] = await page.evaluate(
        "() => [...document.querySelectorAll('.nav-group li a.on')].map(a => a.getAttribute('href'))")
    # 全量扫描：每个侧栏条目点一遍，高亮必须停在所点的那一条。
    # 单条断言盖不住这个 bug——分组标题是 position:sticky，浏览器的锚点
    # 滚动按「吸住之后的位置」解析，点第一组会停在上一组附近，
    # 而每卷的第一组恰好是对的（实测 28 条里 20 条错位）。
    out['sidebar_click_all'] = await page.evaluate("""async () => {
      const links = [...document.querySelectorAll('.nav-group li a')];
      const bad = [];
      for (const a of links) {
        const href = a.getAttribute('href');
        const hashBefore = location.hash;
        a.click();
        /* hashchange 是排队任务，pager 接到之后还要再等两帧才开始平滑
           滚动：立刻开始数「不动」的帧，等于在滚动启动之前就判停稳。
           先等 hash 真的变了（兜底 400ms），再等两帧，然后才数。 */
        await new Promise(r => {
          const t0 = performance.now();
          const w = () => {
            if (location.hash !== hashBefore || performance.now() - t0 > 400) r();
            else setTimeout(w, 16);
          };
          w();
        });
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        /* 等滚动停稳再量高亮：附录四组彼此相距数千像素，平滑滚动
           900ms 还没走完，量到的是过路位置而不是落点。 */
        await new Promise(r => {
          let last = null, still = 0;
          const tick = () => {
            const y = Math.round(window.scrollY);
            still = (y === last) ? still + 1 : 0;
            last = y;
            if (still >= 3) return r();
            setTimeout(tick, 60);
          };
          tick();
        });
        const on = [...document.querySelectorAll('.nav-group li a.on')]
          .map(x => x.getAttribute('href'));
        if (on.length !== 1 || on[0] !== href) bad.push({clicked: href, on: on});
      }
      return bad;
    }""")
    # 扫描把页面留在了最后一页。← 只退一页，Home 才回第一页。
    # （早先先 location.hash='#hero' 再按 ←：hash 一变就已经在首页，
    #   ← 什么都不做，那条断言永远为真——测不到任何东西。）
    await page.keyboard.press('ArrowLeft')
    await page.wait_for_timeout(200)
    # 退的是哪一页，按页序现场算：扫描停在最后一页，← 只退一页。
    # 页 id 写死在这里时，末页一换（加了「关于我」就换了）断言就得跟着改，
    # 而改的人常常只改期望值、不改断言本身——这里直接从页序列算。
    out['paged_left_is_prev'] = await page.evaluate(
        "() => { const ps = [...document.querySelectorAll('.page[data-page]')];"
        " const last = ps[ps.length - 1], prev = ps[ps.length - 2];"
        " return !!(prev && !prev.hidden && last.hidden); }")
    await page.keyboard.press('Home')
    await page.wait_for_timeout(200)
    out['paged_back_is_hero'] = await page.evaluate(
        "() => !document.getElementById('pg-hero').hidden"
        " && [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).length === 1")
    # 回第一页，开始行为断言（其余断言在连续视图里做：搜索本来就切连续，
    # 但折叠/复制这些直接断言在连续视图下更简单——连续视图所有内容可见）
    await page.evaluate("() => window.__pager.setContinuous(true)")
    await page.wait_for_timeout(200)
    out['continuous_all_visible'] = await page.evaluate(
        "() => [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).length")

    # 现场读出结构基线（不写死）
    out['card_total'] = await page.evaluate(
        "() => document.querySelectorAll('.card[id]').length")
    out['row_total'] = await page.evaluate(
        "() => document.querySelectorAll('.idx-row').length")

    # 0b. 内容全量可见（不折叠）：无折叠按钮、无收起容器，正文直接可读
    out['fold_buttons'] = await page.evaluate(
        "() => document.querySelectorAll('.fold, .gfold, #foldAllBtn').length")
    out['details_rendered'] = await page.evaluate(
        "() => document.querySelectorAll('.card .detail').length")
    out['d01_prose_visible'] = await page.evaluate(
        "() => { const e = document.querySelector('#d01 .exp');"
        " return !!e && e.offsetHeight > 0 && e.getBoundingClientRect().height > 20; }")
    out['apx_src_visible'] = await page.evaluate(
        "() => { const e = document.querySelector('.ref-item');"
        " return !!e && e.offsetHeight > 0; }")

    # 1. 搜索：过滤 + 计数 + 总表逐行过滤
    for q in ['野心', 'Token', '自我效能', '不存在的东西']:
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(400)
        out['search:' + q] = (await page.text_content('#sRes') or '').strip()
        out['cards:' + q] = await page.evaluate(
            "() => [...document.querySelectorAll('.card[id]')]"
            ".filter(c => c.style.display !== 'none').length")
        out['rows:' + q] = await page.evaluate(
            "() => [...document.querySelectorAll('.idx-row')]"
            ".filter(r => r.style.display !== 'none').length")
    out['no_hit_visible'] = await page.evaluate(
        "() => document.querySelector('#noHit').style.display === 'block'")
    # 命中落在详解的散文里（原折叠区，现常显）→ 高亮与计数照常
    await page.fill('#searchInput', 'Bandura')
    await page.wait_for_timeout(400)
    out['search_hits_deep_prose_ok'] = await page.evaluate(
        "() => document.querySelectorAll('#d08 mark[data-hl]').length") > 0
    # 卷级文字（卷描述 / 本卷逻辑 / 卷末交接）也能搜到。
    # 搜索词不写死：卷文案会被改写，写死一句旧话就会在某次改稿后
    # 无声地测不到真正的东西（断言反而还“过了”，因为它测的是
    # “有没有匹配”而不是“匹配的是不是那段卷文案”）。
    # 改为从产物现场取卷描述里的一句，再拿它去搜——
    # 句子的选法也避开易变的部分：取第一个 ≥6 字的连续中文片段。
    # 取法按**文本节点**，不按 textContent：desc 里常有一个 <strong>
    # 把句子劈成几段，textContent 拼回的“连续”句子在 highlight 的
    # TreeWalker 里跨节点，一个都标不上（2026-12-03 实测）。
    voltext_probe = await page.evaluate(
        """() => {
            const el = document.querySelector('#vol-dao .vol-desc');
            if (!el) return '';
            const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
            let n;
            while (n = w.nextNode()) {
                const m = (n.textContent || '').match(/[一-鿿]{6,}/);
                if (m) return m[0];
            }
            return '';
        }""")
    await page.fill('#searchInput', voltext_probe)
    await page.wait_for_timeout(400)
    out['voltext_hit'] = await page.evaluate(
        """() => {
            if (document.querySelector('#noHit').style.display === 'block') return false;
            return document.querySelectorAll('#vol-dao mark[data-hl]').length > 0;
        }""")

    # 序章散块命中时，承载它的 section 必须留在屏幕上。
    # 曾经：命中数照报、散块也照高亮，可承载它的 #volmap 被判「没命中」
    # 而整段隐藏——读者看到「匹配 N 项」，屏幕上却一处都找不到
    # （search.js 把散块归属记到了外层 <section class="page"> 的 pg-hero 上，
    #  与它要比对的 #volmap / #howto / #index 永远对不上）。
    # 断言用「命中处本身有高度」：祖先 display:none 时 offsetHeight 为 0。
    await page.fill('#searchInput', '可验证才可委托')
    await page.wait_for_timeout(400)
    out['prose_hit_visible'] = await page.evaluate(
        "() => { const m = document.querySelector('#volmap mark[data-hl]');"
        " if (!m) return false;"
        " const b = m.closest('.axioms') || m.parentElement;"
        " return !!b && b.offsetHeight > 0; }")

    # 计数口径：面板数字必须等于「唯一命中单元数」。
    #   一条原则命中卡片 + 总表行只算一次（卡片键是 DOM id，总表行键是 href 目标）；
    #   金句卡 / 提示词条目 / 依据条目 / 卷级文字各算各的（它们没有 id，
    #   早先一律拿 className 当去重键——16 张金句卡 className 全是 qcard，
    #   于是只有第一张被计数，「匹配 N 项」长期少报）。
    # 断言词必须能命中多张同类的卡：早先只用「智能体是员工」，
    # 恰好只命中 1 张金句卡，把这个 bug 整个绕过去了。
    out['count_vs_unique'] = {}
    for q in ['野心', '智能体', 'Token', '人', '验证', '工作']:
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(400)
        out['count_vs_unique'][q] = await page.evaluate(COUNT_JS, q)

    # 有命中的 section，其标题必须可见（不能出现「标题没了、正文还在」的孤儿）。
    # 结构上就没有 group-label 的段（如 #hero）不参与这项检查——
    # 早先的写法把「取不到标题」当成孤儿，#hero 每次都会被误报，
    # 只是恰好所有测试词都让 #hero 隐藏了，才一直没露出来。
    out['no_orphan_sections'] = []
    for q in ['自动验证', '智能体', 'Token', '野心']:
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(400)
        bad = await page.evaluate(ORPHAN_JS)
        for x in bad:
            if x not in out['no_orphan_sections']:
                out['no_orphan_sections'].append('%s@%s' % (x, q))

    # 首屏也是可搜的内容：搜首屏副标题里的词不能报「没有匹配的内容」
    # （早先首屏不在搜索索引里，搜站名直接是零结果）
    await page.fill('#searchInput', '管理原则与实践')
    await page.wait_for_timeout(400)
    out['hero_searchable'] = await page.evaluate(
        "() => document.getElementById('noHit').style.display !== 'block' "
        "&& getComputedStyle(document.getElementById('hero')).display !== 'none'")

    # 1c. 非卡片版面也必须可搜：读法卡 / 五卷地图行 / 卷头问题 /
    #     总表卷头 / 组描述 / 附D 说明。它们曾不在索引里，搜自身独有的
    #     文字会误报「没有匹配」，或显示了内容却仍弹出无结果面板。
    #     探针词现场从单个文本节点取，不写死改稿后会过期的句子。
    surface_probes = await page.evaluate("""() => {
      const sels = {
        howto: '.how-card h3', vrow: '.vrow .vq', volq: '.vol-q',
        idxhead: '.idx-vol .idx-h', group: '.group-label .gl-desc',
        refnote: '.ref-note .rn span'
      };
      const out = {};
      for (const [name, sel] of Object.entries(sels)) {
        const el = document.querySelector(sel);
        if (!el) { out[name] = null; continue; }
        const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
        let n, q = '';
        while (n = w.nextNode()) {
          const m = (n.textContent || '').match(/[一-鿿]{3,}/);
          if (m) { q = m[0]; break; }
        }
        out[name] = {q, sel};
      }
      return out;
    }""")
    out['search_surface_misses'] = []
    for name, probe in surface_probes.items():
        if not probe:
            # 选择器取不到元素：这类版面（读法卡 / 地图行 / 卷头问题 / 总表卷头 /
            # 组描述 / 附D 说明）要么被改名、要么被删掉了。探针原本会静默跳过，
            # 搜索从此不再覆盖它，却仍打印「全部通过」——改成报出来。
            out['search_surface_misses'].append('%s: 选择器取不到元素（版面改名或被删？）' % name)
            continue
        if not probe['q']:
            out['search_surface_misses'].append('%s: 取不到中文探针词（版面里没有 ≥3 字的连续中文）' % name)
            continue
        await page.fill('#searchInput', probe['q'])
        await page.wait_for_timeout(350)
        ok = await page.evaluate("""({sel}) => {
          const el = document.querySelector(sel);
          if (!el) return false;
          const vis = el.getBoundingClientRect().height > 0
                      && getComputedStyle(el).display !== 'none';
          return vis && !!el.querySelector('mark[data-hl]');
        }""", probe)
        if not ok:
            out['search_surface_misses'].append('%s:%s' % (name, probe['q']))

    # 2. 清除（用搜索框里的 ✕）
    await page.fill('#searchInput', '')
    await page.wait_for_timeout(300)
    out['cards_after_clear'] = await page.evaluate(
        "() => [...document.querySelectorAll('.card[id]')]"
        ".filter(c => c.style.display !== 'none').length")
    out['rows_after_clear'] = await page.evaluate(
        "() => [...document.querySelectorAll('.idx-row')]"
        ".filter(r => r.style.display !== 'none').length")
    out['no_hit_hidden'] = await page.evaluate(
        "() => document.querySelector('#noHit').style.display !== 'block'")
    # 清除搜索 → 回到分页模式（只有当前页可见）。单独断言：
    # 分页的「隐藏其他页」与搜索的「隐藏不命中块」是两套机制，
    # 混在一起会误判成「内容被搜索弄丢了」。
    out['after_clear_paged'] = await page.evaluate(
        "() => [...document.querySelectorAll('.page[data-page]')]"
        ".filter(s => !s.hidden).length")
    # 清除搜索后必须回到「一页可见」
    if out['after_clear_paged'] != 1:
        bad_pager = '清除搜索后应回到分页（只见一页），实测 %r' % out['after_clear_paged']
    else:
        bad_pager = None
    # 复制步骤要在连续视图里做（复制钮可能在当前页之外）——切回连续视图
    await page.evaluate("() => window.__pager.setContinuous(true)")
    await page.wait_for_timeout(200)

    # 3. 复制卡片链接（读 toast 文案）
    # 复制钮是「悬停显现」的：先悬停到卡上让按钮显形，再点它（真实用户路径）
    card = await page.query_selector('#d01')
    # hover() 自己先把卡片滚进视口。早先按 bounding_box 的坐标移动鼠标，
    # 而卡片在视口之外（连续视图下 #d01 在第二页），鼠标落在窗口外，
    # 悬停根本没发生——「真实用户路径」只走了个形式。
    await card.hover()
    await page.wait_for_timeout(150)
    btn = await page.query_selector('#d01 button.copy')
    await btn.click()
    await page.wait_for_timeout(250)
    out['toast_d01'] = (await page.text_content('#toast') or '').strip()
    out['copy_title'] = await page.get_attribute('#d01 button.copy', 'title')
    # 断言用的编号 / 场景名现场从产物读，不写死：改稿改了编号或场景名，
    # 断言测的仍是「toast 报的是这一条」而不是一句过期的文案。
    out['d01_no'] = ((await page.text_content('#d01 .top .no') or '')
                     .replace('★', '').strip())

    # 4. 复制金句 / 场景提示词
    # 点金句正文而不是整卡中心：卡底是「见 目标05」链接，中心一旦落在
    # 链接上，clipboard.js 按设计不复制，toast 留着上一条，断言因与复制
    # 无关的原因变红。
    q = await page.query_selector('.qcard .qt')
    await q.click()
    await page.wait_for_timeout(250)
    out['toast_quote'] = (await page.text_content('#toast') or '').strip()

    pl = await page.query_selector('.pl-item')
    await pl.click()
    await page.wait_for_timeout(250)
    out['toast_prompt'] = (await page.text_content('#toast') or '').strip()
    out['prompt_scene'] = (await page.text_content('.pl-item .sc') or '').strip()

    # 5. 主题切换与持久化（默认暗色：首载未存偏好落在墨面）
    out['theme_default'] = await page.evaluate(
        '() => document.documentElement.getAttribute("data-theme")')
    out['theme_meta_matches_bg'] = await page.evaluate(
        """() => {
          const meta = document.querySelector('meta[name="theme-color"]');
          const bg = getComputedStyle(document.documentElement)
                       .getPropertyValue('--bg').trim();
          return meta ? meta.getAttribute('content').toLowerCase()
                        .replace(/^#([0-9a-f])$/i, '#$1$1')
                      === bg.toLowerCase() : false;
        }""")
    await page.click('#themeBtn')
    await page.wait_for_timeout(200)
    out['theme'] = await page.evaluate(
        '() => document.documentElement.getAttribute("data-theme")')
    await page.reload(wait_until='load')
    out['theme_persisted'] = await page.evaluate(
        '() => document.documentElement.getAttribute("data-theme")')
    await page.click('#themeBtn')
    await page.wait_for_timeout(200)

    # 6. 锚点跳转（五卷地图）：从序页点地图行 → 落到对应卷页。
    #    先把地址栏定到 #hero 再刷新，确保从序页开始。
    await page.evaluate("() => history.replaceState(null, '', '#hero')")
    await page.reload(wait_until='load')
    await page.wait_for_selector('#d01', state='attached')
    await page.evaluate('window.scrollTo(0,0)')
    await page.click('.volmap-rows .vrow:first-child')
    await page.wait_for_timeout(500)
    out['orbit_anchor'] = page.url.split('#')[-1]
    out['orbit_landed_page'] = await page.evaluate(
        "() => { const s = [...document.querySelectorAll('.page[data-page]')].find(x => !x.hidden); return s ? s.id : null; }")

    # 7. 侧栏高亮（分页模式：当前页对应条目亮，且只有一条）
    out['sidebar_on'] = await page.evaluate(
        "() => document.querySelectorAll('.nav-group li a.on').length")

    # 目录层级：序页四个入口齐全；卷、组数量与正文实际卡片数一致。
    out['nav_structure'] = await page.evaluate("""() => ({
      intro: [...document.querySelectorAll('.nav-intro li a')].map(a => a.getAttribute('href')),
      units: [...document.querySelectorAll('[data-volgroup]:not([data-volgroup="apx"]) .vord')]
        .every(n => n.textContent.includes('条')),
      groupCounts: [...document.querySelectorAll('[data-volgroup]:not([data-volgroup="apx"]) li a')]
        .every(a => {
          const n = Number(a.querySelector('.nitem-count')?.textContent);
          let el = document.getElementById(a.getAttribute('href').slice(1))?.nextElementSibling;
          while (el && !el.classList.contains('cards')) el = el.nextElementSibling;
          return n > 0 && n === el?.querySelectorAll(':scope > .card').length;
        })
    })""")

    # 7a. 侧栏一级目录（卷组标题 .nav-volhead）可点：点卷名切到该卷页。
    #     标题此前是纯 div，读者点了没反应——卷是侧栏里最大的一级，
    #     却是唯一不可点的入口。
    out['volhead_click'] = await page.evaluate("""
        async () => {
          const heads = [...document.querySelectorAll('.nav-volhead')];
          const fa = heads.find(h => h.getAttribute('href') === '#vol-fa');
          if (!fa) return {err: 'no volhead for fa'};
          if (fa.tagName !== 'A') return {err: 'volhead is not a link'};
          fa.click();
          await new Promise(r => setTimeout(r, 600));
          const sec = [...document.querySelectorAll('.page[data-page]')].find(s => !s.hidden);
          const on = [...document.querySelectorAll('.nav-volhead.on')].map(h => h.getAttribute('href'));
          return {hash: location.hash, page: sec ? sec.id : null, on: on};
        }""")
    # 复原到序页，别影响后续断言（用序卷标题点回去，不重载页面）
    await page.evaluate("""() => {
        const h = document.querySelector('.nav-volhead[href="#hero"]');
        if (h) h.click();
    }""")
    await page.wait_for_timeout(600)

    # 序页新增的「阅读路径」入口必须是真跳转，不只是多一行目录文字。
    await page.click('.nav-intro a[href="#howto"]')
    await _wait_scroll_settled(page)
    out['intro_howto_click'] = await page.evaluate("""() => {
      const target = document.getElementById('howto');
      const sec = [...document.querySelectorAll('.page[data-page]')].find(s => !s.hidden);
      const top = target.getBoundingClientRect().top;
      return {hash: location.hash, page: sec?.id, landed: top >= 56 && top < 180};
    }""")
    await page.evaluate("() => document.querySelector('.nav-volhead[href=\"#hero\"]').click()")
    await page.wait_for_timeout(500)

    # 7b. 阅读进度条 + 回到顶部按钮。
    #     这两个功能曾被一个「拼接重名」bug 整体杀死（progress.js 与 sidebar.js
    #     都定义顶层 onScroll/ticking，构建把 9 个 JS 拼成一个 <script>，
    #     后者覆盖前者），而当时的测试套件对它们零覆盖——必须补上，
    #     而且要滚了之后断言「真的动了」。
    # 用与 backtop 按钮相同的平滑滚动回顶（瞬移 scrollTo 在进行中的平滑
    # 滚动动画里会被浏览器忽略——真实用户点按钮走的就是 smooth 这条路）
    await page.evaluate("() => window.scrollTo({top: 0, behavior: 'smooth'})")
    for _ in range(15):
        y1 = await page.evaluate('() => window.scrollY')
        await page.wait_for_timeout(300)
        y2 = await page.evaluate('() => window.scrollY')
        if y1 == y2 and y1 < 50:
            break
    out['dock_visible_at_top'] = await page.evaluate(_DOCK_VISIBLE)
    out['backtop_disabled_at_top'] = await page.evaluate(
        "() => document.getElementById('backTop').disabled")
    await page.evaluate(
        "() => window.scrollTo(0, document.documentElement.scrollHeight * 0.5)")
    await page.wait_for_timeout(400)
    out['progress_width_after_scroll'] = await page.evaluate(
        "() => parseFloat(document.getElementById('progressBar').style.width) || 0")
    out['dock_visible_after_scroll'] = await page.evaluate(_DOCK_VISIBLE)
    out['backtop_enabled_after_scroll'] = await page.evaluate(
        "() => !document.getElementById('backTop').disabled")
    # 回到顶部按钮点下去真的回顶。平滑滚动从页面中段滚回 0 要 1.5–2 秒
    # （页面 3 万像素高），等短了会误报——轮询直到 scrollY 稳定。
    # 分页模式下「回顶」是回到**当前页**的顶部（文档顶部属于别的页）。
    # pager 翻页后停在 scrollY=0，而 .layout 的 padding-top 会把当前页
    # 顶边放在顶栏高度处；断言要对齐全局顶栏，不能把 56px 的顶栏占位
    # 误判成「没回到页顶」。
    await page.click('#backTop')
    await page.wait_for_timeout(1500)
    for _ in range(10):
        y1 = await page.evaluate('() => window.scrollY')
        await page.wait_for_timeout(400)
        y2 = await page.evaluate('() => window.scrollY')
        if y1 == y2:
            break
    out['backtop_click_returns'] = await page.evaluate(
        "() => { const sec = document.querySelector('.page[data-page]:not([hidden])');"
        " if (!sec) return window.scrollY < 50;"
        " const topbar = document.querySelector('.topbar');"
        " const expectTop = topbar ? topbar.offsetHeight : 0;"
        " return Math.abs(sec.getBoundingClientRect().top - expectTop) < 12; }")
    out['backtop_disabled_after_click'] = await page.evaluate(
        "() => document.getElementById('backTop').disabled")
    # 侧栏高亮与进度条用的各自独立的滚动状态：滚回顶部后侧栏仍应有且只有一条高亮
    out['sidebar_on_after_cycle'] = await page.evaluate(
        "() => document.querySelectorAll('.nav-group li a.on').length")

    # 7b-2. 右下角 Dock 的翻页两格。Dock 常驻：页顶、页中段、页底都三格齐全；
    #       首页「上一页」置灰；点「下一页」切页、回页顶、焦点交给新页标题；
    #       再点「上一页」回来。连续视图（搜索）下两格收起，只剩回顶。
    _DOCK_STATE = """() => ({
      hash: location.hash,
      page: (document.querySelector('.page[data-page]:not([hidden])') || {}).id || null,
      y: Math.round(window.scrollY),
      focused: !!document.activeElement &&
               !!document.activeElement.closest('.page:not([hidden]) .vol-head h2, .page:not([hidden]) .hero h1')
    })"""
    out['dock_first_page'] = await page.evaluate("""() => ({
      visible: %s,
      prevDisabled: document.getElementById('dockPrev').disabled,
      nextDisabled: document.getElementById('dockNext').disabled
    })""" % _DOCK_VISIBLE)
    await page.click('#dockNext')
    await page.wait_for_timeout(300)
    out['dock_next_click'] = await page.evaluate(_DOCK_STATE)
    await page.click('#dockPrev')
    await page.wait_for_timeout(300)
    out['dock_prev_click'] = await page.evaluate(_DOCK_STATE)
    await page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
    await page.wait_for_timeout(400)
    out['dock_near_end'] = await page.evaluate("""() => ({
      prev: getComputedStyle(document.getElementById('dockPrev')).display,
      next: getComputedStyle(document.getElementById('dockNext')).display,
      top: getComputedStyle(document.getElementById('backTop')).display
    })""")
    await page.evaluate(
        "() => window.scrollTo(0, document.documentElement.scrollHeight * 0.5)")
    await page.wait_for_timeout(300)
    await page.fill('#searchInput', '目标')
    await page.wait_for_timeout(400)
    out['dock_continuous'] = await page.evaluate("""() => ({
      paged: document.body.classList.contains('paged'),
      next: getComputedStyle(document.getElementById('dockNext')).display
    })""")
    await page.fill('#searchInput', '')
    await page.wait_for_timeout(400)
    await page.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
    await page.wait_for_timeout(300)

    # 7c. 附D（原全站唯一默认收起的组）现在常显：搜索后只剩命中的条目可见。
    # 原先只问「有没有任意一条可见」——附D 常显，这个问法几乎恒真：过滤
    # 整体失效（条目一条都不藏）或把命中的一条也藏掉，都可能照旧通过。
    # 现在要求：可见的条目每一条都含搜索词，且至少剩一条。
    await page.fill('#searchInput', 'Bandura')
    await page.wait_for_timeout(400)
    out['apx_src_hit_visible'] = await page.evaluate(
        "() => { const vis = [...document.querySelectorAll('.ref-item')]"
        ".filter(r => r.offsetHeight > 0);"
        " return vis.length > 0 && vis.every(r => r.textContent.includes('Bandura')); }")
    await page.fill('#searchInput', '')
    await page.wait_for_timeout(400)

    # 7d. 搜索不留孤儿标题：附录的卷级小标题（.grp-h）与总表的组标题
    #     （.idx-ghead）必须随内容显隐——内容全被过滤时标题也得藏起来
    out['orphan_subheads'] = []
    for q in ['Token', '野心', '验证']:
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(400)
        bad = await page.evaluate("""() => {
          const vis = el => getComputedStyle(el).display !== 'none';
          const bad = [];
          document.querySelectorAll('.grp-h').forEach(h => {
            if (!vis(h)) return;
            let s = h.nextElementSibling, any = false;
            while (s && !s.classList.contains('grp-h')) {
              if (vis(s) && (s.classList.contains('qcard') || s.classList.contains('term'))) any = true;
              s = s.nextElementSibling;
            }
            if (!any) bad.push('grp-h:' + h.textContent.trim());
          });
          document.querySelectorAll('.idx-vol .idx-ghead').forEach(h => {
            if (!vis(h)) return;
            let s = h.nextElementSibling, any = false;
            while (s && !s.classList.contains('idx-ghead')) {
              if (vis(s) && s.classList.contains('idx-row')) any = true;
              s = s.nextElementSibling;
            }
            if (!any) bad.push('idx-ghead:' + h.textContent.trim());
          });
          return bad;
        }""")
        for x in bad:
            tag = '%s@%s' % (x, q)
            if tag not in out['orphan_subheads']:
                out['orphan_subheads'].append(tag)

    # 7e. 高亮保底：每个可见的命中单元至少有一个 <mark>——
    #     早先高亮预算按 DOM 顺序扣，排在前面的卡把 400 个名额吃光，
    #     后面的卡「命中却一处不亮」
    out['hits_without_mark'] = []
    for q in ['野心', '验证', '智能体']:
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(500)
        bad = await page.evaluate("""(q) => {
          const vis = el => getComputedStyle(el).display !== 'none';
          const bad = [];
          document.querySelectorAll('.idx-row').forEach(r => {
            if (vis(r) && r.textContent.toLowerCase().includes(q.toLowerCase())
                && !r.querySelector('mark[data-hl]')) bad.push('row:' + r.getAttribute('href'));
          });
          document.querySelectorAll('.card[id]').forEach(c => {
            if (vis(c) && c.textContent.toLowerCase().includes(q.toLowerCase())
                && !c.querySelector('mark[data-hl]')) bad.push('card:' + c.id);
          });
          return bad;
        }""", q)
        for x in bad:
            tag = '%s@%s' % (x, q)
            if tag not in out['hits_without_mark']:
                out['hits_without_mark'].append(tag)

    # 7e2. 命中导航（上一个 / 下一个）：pill 的「i / N」与步进必须真实可走。
    #      口径：N 与「匹配 N 项」同源（countHit 去重后的命中单元数）；
    #      Enter 从第 1 个开始、循环到尾；跳过的单元里恰有一处
    #      mark[data-cur]（「当前」高亮）且确实被滚到可视区。
    async def _nav_probe():
        return await page.evaluate("""() => {
          const pill = document.getElementById('sRes');
          const sc = pill.querySelector('.sc');
          const cur = document.querySelector('mark[data-hl][data-cur]');
          let inView = false;
          if (cur) {
            const r = cur.getBoundingClientRect();
            inView = r.top >= 0 && r.top < innerHeight && r.bottom > 0;
          }
          return {pos: sc ? sc.textContent.trim() : null,
                  curCount: document.querySelectorAll('mark[data-cur]').length,
                  inView: inView,
                  shown: pill.classList.contains('show')};
        }""")
    await page.fill('#searchInput', '野心')
    await page.wait_for_timeout(500)
    nav0 = await _nav_probe()                       # 搜完未跳：N 项
    await page.keyboard.press('Enter')              # 第 1 个
    await page.wait_for_timeout(300)
    nav1 = await _nav_probe()
    await page.keyboard.press('ArrowDown')          # 第 2 个
    await page.wait_for_timeout(300)
    nav2 = await _nav_probe()
    await page.keyboard.press('Shift+Enter')        # 退回第 1 个
    await page.wait_for_timeout(300)
    nav3 = await _nav_probe()
    out['search_nav'] = {'initial': nav0['pos'], 'first': nav1, 'second': nav2,
                         'back': nav3['pos']}
    # 断言（与 EXPECT 的结构化值不同：这里含动态计数，逐项手判）
    _nav_bad = None
    if not (nav0['pos'] or '').endswith('项'):
        _nav_bad = '搜索后 pill 应显示「N 项」，实测 %r' % nav0['pos']
    elif not (nav1['pos'] or '').startswith('1 /'):
        _nav_bad = 'Enter 应跳到第 1 项，pill 实测 %r' % nav1['pos']
    elif nav1['curCount'] != 1 or not nav1['inView']:
        _nav_bad = 'Enter 后应有且仅有一处「当前」高亮且在视口内，实测 %r' % nav1
    elif not (nav2['pos'] or '').startswith('2 /'):
        _nav_bad = '↓ 应跳到第 2 项，pill 实测 %r' % nav2['pos']
    elif nav3['pos'] != nav1['pos']:
        _nav_bad = 'Shift+Enter 应退回第 1 项，pill 实测 %r' % nav3['pos']
    if _nav_bad:
        out['BAD_search_nav'] = _nav_bad

    # 7e3. 无结果搜索后清除：必须回到原页页首。曾经先退出连续视图、
    #      后恢复内容，浏览器滚动锚定的是过滤后的空版面，内容一恢复
    #      就把读者拽到文档最底部（实测 scrollY 直达最大值）。
    await page.evaluate("""() => {
      const pgs = [...document.querySelectorAll('.page[data-page]')]
        .filter(p => p.id !== 'pg-hero');
      pgs.sort((a, b) => b.scrollHeight - a.scrollHeight);
      const cards = pgs[0].querySelectorAll('.card[id]');
      location.hash = '#' + cards[cards.length - 1].id;
    }""")
    await _wait_scroll_settled(page)
    #      有命中与无结果各测一次：两条路径不同（anchorSearch / 只退出
    #      连续视图）。落点要求与翻页、回顶一致：页顶停在顶栏下方，
    #      不是压在顶栏底下——原先的容差是 80px，两种落点都算过。
    out['clear_search_scroll'] = {}
    for label, q in (('none', 'zzzznotfound'), ('hits', '野心')):
        await page.fill('#searchInput', q)
        await page.wait_for_timeout(500)
        await page.fill('#searchInput', '')
        await page.wait_for_timeout(600)
        out['clear_search_scroll'][label] = await page.evaluate("""() => {
          const pg = document.querySelector('.page[data-page]:not([hidden])');
          if (!pg) return {ok: false, why: 'no visible page'};
          const tb = document.querySelector('.topbar');
          const top = Math.round(pg.getBoundingClientRect().top);
          const tbH = tb ? tb.offsetHeight : 0;
          const atBottom = Math.abs(
            scrollY - (document.documentElement.scrollHeight - innerHeight)) < 5;
          return {ok: Math.abs(top - tbH) <= 2 && !atBottom,
                  top: top, topbar: tbH, atBottom: atBottom, page: pg.id};
        }""")

    # 7f. 锚点跳转激活对应页（分页的核心行为）：
    #     从总表点一条原则 → 该原则所在的那一页被激活，并滚动到目标卡。
    await page.evaluate("() => window.__pager.setContinuous(false)")
    await page.evaluate("() => history.replaceState(null, '', '#index')")
    await page.reload(wait_until='load')
    await page.wait_for_selector('#d01', state='attached')
    await page.click('.idx-row[href="#d01"]')
    await _wait_scroll_settled(page)
    out['paged_anchor_jump'] = await page.evaluate(
        "() => ({vis: [...document.querySelectorAll('.page[data-page]')].filter(s => !s.hidden).map(s => s.id)[0],"
        " d01inpage: !document.getElementById('d01').closest('.page').hidden,"
        " d01top: Math.round(document.getElementById('d01').getBoundingClientRect().top)})")
    # 落点断言不写死像素：吸顶条高度随版式微调过，写死就要跟着改。
    # 断「落在吸顶条之下且确实落到了卡片附近」（100–300px 窗口）。
    v = out['paged_anchor_jump']
    out['paged_anchor_jump'] = {'vis': v['vis'], 'd01inpage': v['d01inpage'],
                                'd01topOK': 100 <= v['d01top'] < 300}

    # 7g. 名称路标：并列中的每一项都可点，连接词与卷名一个字也不丢；
    #     纯文本副题、阅读路径、组说明、公理与附D 注释同样过转链。
    #     group 只测「管线给组述过转链」（.gl-desc 经 reflink 过滤器），
    #     不断言它真的出了链接——那由内容决定：各组述的措辞里一个
    #     登记名都不含时（e8c702d 起恒真），没有链接是内容层的正确结果，
    #     不是管线失效。out['reflink_surfaces'] 不再收 group 键。
    out['reflink_series'] = await page.evaluate("""() => {
      const card = document.getElementById('d01');
      return {
        both: !!card.querySelector('.ref-link[href="#t04"]')
          && !!card.querySelector('.ref-link[href="#s12"]'),
        textKept: card.textContent.includes(
          '见趋势篇「一人公司」与方法篇「广度：跨领域组队」')
      };
    }""")
    out['reflink_surfaces'] = await page.evaluate("""() => ({
      role: !!document.querySelector('#f03 .role .ref-link[href="#f01"]'),
      term: !!document.querySelector('#q01 .ref-link[href="#term-ctx"]'),
      howto: !!document.querySelector('.how-card .ref-link'),
      axiom: !!document.querySelector('.ax-d .ref-link[href="#s01"]'),
      note: !!document.querySelector('.rn .ref-link[href="#d04"]')
    })""")
    # 从目标01 的第二个并列名称真正点击一次：应切到方法篇并落在目标卡。
    await page.click('#d01 .ref-link[href="#s12"]')
    # 跨卷跳转会平滑滚动数千像素：中途任意一帧都可能落在吸顶条下的窗口内，
    # 只判「此刻在窗口内」会在动画未结束时提前返回，量到的是过路位置。
    # 故先等滚动停稳（scrollY 连续两帧不变），再判落点。
    await _wait_scroll_settled(page)
    out['reflink_cross_page'] = await page.evaluate("""() => {
      const target = document.getElementById('s12');
      const sec = target.closest('.page[data-page]');
      const top = Math.round(target.getBoundingClientRect().top);
      const a = document.activeElement;
      return {page: sec.id, visible: !sec.hidden, landed: 100 <= top && top < 300,
              focused: a === target || target.contains(a),
              focusHasRing: !!a && getComputedStyle(a).outlineStyle !== 'none'};
    }""")

    # 搜索中点击同卷路标也要重新定位。clear() 会同步退出连续视图，
    # 若 pager 在 clear 后才判断状态，同卷目标会留在屏外（曾实测 1714px）。
    # 测哪一对同卷卡由产物现场决定：文案修订会增删路标，写死一对
    # （曾是目标03 → 目标04）会在内容改动后无故失败。
    pair = await page.evaluate("""() => {
      for (const a of document.querySelectorAll('.card .ref-link[href^="#"]')) {
        const src = a.closest('.card');
        const tgt = document.querySelector(a.getAttribute('href'));
        if (!src || !tgt || src === tgt || !tgt.classList.contains('card')) continue;
        const sp = src.closest('.page[data-page]');
        if (!sp || sp !== tgt.closest('.page[data-page]')) continue;
        // 目标不取该页最后一张卡：页底那一张未必滚得到「距顶 144px」的落点
        const cards = sp.querySelectorAll('.card');
        if (cards[cards.length - 1] === tgt) continue;
        return {src: src.id, tgt: tgt.id, page: sp.id};
      }
      return null;
    }""")
    if pair:
        sel = '#%s .ref-link[href="#%s"]' % (pair['src'], pair['tgt'])
        await page.goto(url + '#' + pair['src'], wait_until='load')
        await page.wait_for_selector(sel, state='attached')
        src_title = await page.text_content('#%s h4' % pair['src'])
        await page.fill('#searchInput', src_title)
        await page.wait_for_timeout(400)
        # 这个点击曾走 locator.click 死循环：旧版分栏流（card-deep 的
        # column-count:2，第七十九轮已废除）里 inline 路标跨栏断成两个
        # fragment，hit-target 预检的中点落在两栏 gap 上被 <p> 拦截。
        # 底层 mouse.click 保留：真实 hit-testing + 真实导航，
        # 不依赖 locator 的滚动/命中预检，单栏下同样稳。
        frag = await page.evaluate("""(sel) => {
          const el = document.querySelector(sel);
          document.documentElement.style.scrollBehavior = 'auto';
          window.scrollTo(0, window.scrollY + el.getBoundingClientRect().y - 300);
          const r = el.getClientRects()[0];
          document.documentElement.style.scrollBehavior = '';
          return {x: r.x + r.width / 2, y: r.y + r.height / 2};
        }""", sel)
        await page.wait_for_timeout(100)
        await page.mouse.click(frag['x'], frag['y'])
        await _wait_scroll_settled(page)
        out['reflink_same_page_search'] = await page.evaluate("""([tgt, page]) => {
          const el = document.getElementById(tgt);
          const top = el.getBoundingClientRect().top;
          return {samePage: el.closest('.page').id === page,
                  landed: 100 <= top && top < 300,
                  searchCleared: document.getElementById('searchInput').value === ''};
        }""", [pair['tgt'], pair['page']])
    else:
        out['reflink_same_page_search'] = {'samePage': False, 'landed': False,
                                           'searchCleared': False}

    # 8. 结构：标题层级 / 失效锚点 / 无名按钮 / 可访问名
    out['headings'] = await page.evaluate(
        "() => { const o={}; document.querySelectorAll('h1,h2,h3,h4,h5,h6')"
        ".forEach(h=>o[h.tagName]=(o[h.tagName]||0)+1); return o; }")
    out['broken_anchors'] = await page.evaluate(
        "() => [...document.querySelectorAll('a[href^=\"#\"]')].map(a=>a.getAttribute('href'))"
        ".filter(h=>h!=='#'&&!document.querySelector(h))")
    out['unnamed_buttons'] = await page.evaluate(
        "() => [...document.querySelectorAll('button')].filter(b=>"
        "!b.textContent.trim()&&!b.getAttribute('aria-label')&&!b.getAttribute('title')).length")
    out['duplicate_copy_labels'] = await page.evaluate(
        "() => { const l=[...document.querySelectorAll('.card .copy')]"
        ".map(b=>b.getAttribute('aria-label')); return l.length-new Set(l).size; }")
    out['unnamed_navs'] = await page.evaluate(
        "() => [...document.querySelectorAll('nav')].filter(n=>!n.getAttribute('aria-label')).length")
    # 这些字段走 reflink/纯文本输出而不是 Markdown；源文误留 ** 时会把星号
    # 原样显示给读者（附B 术语曾出现）。只扫纯文本面，避开代码/公式块。
    out['unrendered_markdown'] = await page.evaluate("""() => {
      const sel = ['.term .td', '.ref-note .rn', '.ax-d', '.gl-desc', '.role',
        '.idx-s', '.pl-item .pv', '.qcard .qt', '.how-card .exp', '.vrow .vd',
        '.vol-q', '.vol-head .tsub'];
      return [...document.querySelectorAll(sel.join(','))]
        .filter(el => el.textContent.includes('**'))
        .map(el => (el.id || el.className) + ': ' + el.textContent.trim().slice(0, 80));
    }""")
    out['hidden_focusable'] = await page.evaluate(
        "() => { const sb=document.getElementById('sidebar');"
        " return getComputedStyle(sb).visibility==='hidden'&&sb.contains(document.activeElement); }")
    if bad_pager:
        out['BAD_pager'] = bad_pager

    # 8b. 站名常驻：任何视口宽度下，左上角的站名与英文副名都要完整可见。
    #     这是一条硬约定——早前 ≤640px 直接把整块 .brand-text 藏掉，
    #     顶栏只剩一个西瓜图标，「这是哪个站」的信息全没了；后来又一度把
    #     英文副名 Agent Harness 在窄屏藏掉。逐档量：主名要么 display:none、
    #     要么被截断（scrollWidth > clientWidth，文字没排完），副名没显示或
    #     文本不对，都不算数。
    brand_states = []
    for w in [320, 360, 390, 480, 560, 600, 768, 1024, 1440, 1920]:
        await page.set_viewport_size({'width': w, 'height': 844})
        await page.wait_for_timeout(60)
        brand_states.append(await page.evaluate("""() => {
          const t = document.querySelector('.topbar .t1');
          const sub = document.querySelector('.topbar .t2');
          if (!t) return {w: innerWidth, ok: false, why: 'no .t1'};
          const cs = getComputedStyle(t);
          const r = t.getBoundingClientRect();
          if (cs.display === 'none') return {w: innerWidth, ok: false, why: 'display:none'};
          if (r.width < 1) return {w: innerWidth, ok: false, why: 'zero width'};
          if (t.scrollWidth > t.clientWidth + 1)
            return {w: innerWidth, ok: false, why: 'truncated'};
          if (r.left < 0 || r.right > innerWidth)
            return {w: innerWidth, ok: false, why: 'out of viewport'};
          if (!sub || getComputedStyle(sub).display === 'none')
            return {w: innerWidth, ok: false, why: 'sub hidden'};
          if ((sub.textContent || '').trim() !== 'Agent Harness')
            return {w: innerWidth, ok: false, why: 'sub text wrong'};
          return {w: innerWidth, ok: true, why: ''};
        }"""))
    out['brand_visible_all_widths'] = all(s['ok'] for s in brand_states)
    out['brand_bad_widths'] = [s for s in brand_states if not s['ok']]

    # 320px 下顶栏只显示搜索图标；点击后输入框在顶栏下方整行展开。
    # 站名仍留在顶栏，不被输入框遮挡。
    await page.set_viewport_size({'width': 320, 'height': 740})
    await page.wait_for_timeout(80)
    out['mobile_search_button'] = await page.evaluate("""() => {
      const button = document.getElementById('searchToggle');
      const panel = document.getElementById('searchPanel');
      const r = button.getBoundingClientRect();
      return getComputedStyle(button).display !== 'none'
        && r.width <= 44
        && button.getAttribute('aria-expanded') === 'false'
        && getComputedStyle(panel).display === 'none';
    }""")
    await page.click('#searchToggle')
    await page.wait_for_timeout(80)
    out['mobile_search_expands'] = await page.evaluate("""() => {
      const input = document.getElementById('searchInput');
      const panel = document.getElementById('searchPanel').getBoundingClientRect();
      const topbar = document.querySelector('.topbar').getBoundingClientRect();
      return document.activeElement === input
        && document.getElementById('searchToggle').getAttribute('aria-expanded') === 'true'
        && panel.width >= topbar.width - 25
        && panel.top >= topbar.bottom - 1;
    }""")
    await page.click('#searchToggle')
    out['mobile_search_closes'] = await page.evaluate(
        "() => getComputedStyle(document.getElementById('searchPanel')).display === 'none'"
        " && document.getElementById('searchToggle').getAttribute('aria-expanded') === 'false'")
    await page.set_viewport_size({'width': 1440, 'height': 900})

    # 8c. 首屏统计行：1280 视口下六项必须同一排。
    #     统计行是「地图前的书脊」，第六项折到第二行孤零零挂着，
    #     是字号轮最常见的回归面（第六十二/八十六轮两次整体 +1 都差点挤爆）。
    #     字号是派生的，这条断言在每次字号轮之后跑一遍就够——
    #     1280 档红了就说明间距 28px 与当前字号档的组合撑不住了。
    await page.set_viewport_size({'width': 1280, 'height': 900})
    await page.wait_for_timeout(80)
    out['hero_stats_single_row'] = await page.evaluate("""() => {
      const row = document.querySelector('.hero-stats');
      if (!row) return false;
      const items = [...row.querySelectorAll('.stat')]
        .map(s => Math.round(s.getBoundingClientRect().top));
      if (items.length < 2) return true;   // 统计项只剩一项时无从折行
      return new Set(items).size === 1;
    }""")
    await page.set_viewport_size({'width': 1440, 'height': 900})

    # 9. 移动端目录：打开时遮罩并锁住背景；点入口后收抽屉、解锁并抵达目标。
    await page.set_viewport_size({'width': 390, 'height': 844})
    await page.evaluate("() => history.replaceState(null, '', '#hero')")
    await page.reload(wait_until='load')
    await page.click('#menuBtn')
    await page.wait_for_timeout(300)
    out['mobile_drawer_open'] = await page.evaluate("""() => ({
      open: document.getElementById('sidebar').classList.contains('open'),
      locked: document.body.classList.contains('drawer-open'),
      scrim: getComputedStyle(document.querySelector('.drawer-scrim')).visibility === 'visible'
    })""")
    await page.click('.nav-intro a[href="#volmap"]')
    await page.wait_for_timeout(600)
    out['mobile_drawer_nav'] = await page.evaluate("""() => ({
      closed: !document.getElementById('sidebar').classList.contains('open'),
      unlocked: !document.body.classList.contains('drawer-open'),
      hash: location.hash,
      landed: document.getElementById('volmap').getBoundingClientRect().top < innerHeight
    })""")

    # 10. ?view=all 是连续阅读：点总表的锚点只滚到目标，不应被切回单页模式。
    #     搜索过滤中的跳转不在此列——那时必须先清搜索并退回分页。
    await page.set_viewport_size({'width': 1440, 'height': 900})
    await page.goto(url + '?view=all', wait_until='load')
    await page.wait_for_timeout(300)
    await page.click('a.idx-row')
    await page.wait_for_timeout(500)
    out['view_all_anchor_stays_continuous'] = await page.evaluate(
        "() => !document.body.classList.contains('paged')"
        " && [...document.querySelectorAll('.page[data-page]')].every(s => !s.hidden)")

    # 10b. ?view=all 下清除搜索仍应保持连续视图，不能偷偷切回分页；
    #      从较深位置搜索后，清除也不应把读者拽到别的卷。
    await page.evaluate("""() => {
      const y = document.getElementById('q06').getBoundingClientRect().top + scrollY - 120;
      window.__viewAllBeforeY = y;
      window.scrollTo({top: y, behavior: 'instant'});
    }""")
    await page.fill('#searchInput', '验收')
    await page.wait_for_timeout(350)
    await page.click('#sClear')
    await page.wait_for_timeout(500)
    out['view_all_clear_scroll_delta'] = await page.evaluate(
        "() => Math.round(scrollY - window.__viewAllBeforeY)")
    out['view_all_clear_stays_continuous'] = await page.evaluate(
        "() => !document.body.classList.contains('paged')"
        " && [...document.querySelectorAll('.page[data-page]')].every(s => !s.hidden)"
        " && /[?&]view=all/.test(location.search)")
    out['view_all_clear_scroll_stable'] = await page.evaluate(
        "() => Math.abs(scrollY - window.__viewAllBeforeY) <= innerHeight / 2")

    # 11. 防抖期间按 Enter：必须先执行当前输入，不能跳到上一轮结果。
    await page.goto(url, wait_until='load')
    await page.fill('#searchInput', '野心')
    await page.wait_for_timeout(350)
    out['quick_enter_current_query'] = await page.evaluate("""() => {
      const input = document.getElementById('searchInput');
      input.value = '不存在的东西';
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', bubbles: true, cancelable: true
      }));
      return (document.getElementById('sRes').textContent || '').trim();
    }""")

    # 12. 跨链接的短语：索引按 textContent 命中，高亮也要覆盖链接两侧。
    phrase = await page.evaluate("""() => {
      const a = document.querySelector('#d01 .evi a.ref-link');
      if (!a || !a.previousSibling || !a.nextSibling) return '';
      return a.previousSibling.textContent.slice(-6) + a.textContent
           + a.nextSibling.textContent.slice(0, 6);
    }""")
    await page.fill('#searchInput', phrase)
    await page.wait_for_timeout(400)
    out['cross_node_highlight'] = await page.evaluate("""() => {
      const card = document.getElementById('d01');
      return !!card && card.querySelectorAll('mark[data-hl]').length >= 2;
    }""")

    # 13. 两种复制通道都失败时，金句和提示词不能同时显示成功图标。
    out['copy_failure'] = await page.evaluate("""async () => {
      document.execCommand = () => false;
      const reject = () => Promise.reject(new Error('copy denied'));
      if (navigator.clipboard) {
        Object.defineProperty(navigator.clipboard, 'writeText',
                              {configurable: true, value: reject});
      } else {
        Object.defineProperty(navigator, 'clipboard',
                              {configurable: true, value: {writeText: reject}});
      }
      document.querySelector('#d01 button.copy').click();
      document.querySelector('.qcard').click();
      document.querySelector('.pl-item .pl-act').click();
      await new Promise(r => setTimeout(r, 250));
      const ca = document.querySelector('#d01 button.copy');
      const qa = document.querySelector('.qcard .act');
      const pa = document.querySelector('.pl-item .pl-act');
      return {
        cardSuccess: ca.classList.contains('done') || ca.title.includes('已复制'),
        quoteSuccess: qa.classList.contains('done') || qa.title.includes('已复制'),
        promptSuccess: pa.classList.contains('done') || pa.title.includes('已复制'),
        toastFailure: document.getElementById('toast').textContent.includes('复制失败')
      };
    }""")

    # 14. 页脚翻页应新增历史记录，浏览器后退能回到上一页。
    await page.goto(url + '#hero', wait_until='load')
    await page.click('.page:not([hidden]) .page-foot [data-goto-page]')
    await page.wait_for_timeout(200)
    await page.evaluate('history.back()')
    await page.wait_for_timeout(500)
    out['footer_history_back'] = await page.evaluate("""() => ({
      hash: location.hash,
      page: (document.querySelector('.page[data-page]:not([hidden])') || {}).id || null
    })""")

    await page.close()
    return out


# 行为类断言（与内容条数无关的恒定行为）。
# 页数相关的期望值在 main() 里按产物现场读出的 pages_total 参数化；
# 页序列增减时不应靠手改写死的数字让测试变绿。
EXPECT = {
    'paged_one_visible': 1,
    'paged_first_is_hero': True,
    'paged_initial_same_page_hash': {'visible': 1, 'paged': True, 'landed': True},
    'paged_initial_unknown_hash_one_visible': 1,
    'paged_sidebar_on': 1,
    'paged_scroll_sidebar_on': ['#g-dao-2'],
    'paged_click_sidebar_on': ['#g-dao-3'],
    'sidebar_click_all': [],
    'paged_second_is_dao': True,
    'paged_left_is_prev': True,
    'paged_back_is_hero': True,
    'paged_anchor_jump': {'vis': 'pg-vol-dao', 'd01inpage': True, 'd01topOK': True},
    'reflink_series': {'both': True, 'textKept': True},
    'reflink_surfaces': {'role': True, 'term': True, 'howto': True,
                         'axiom': True, 'note': True},
    # howto 断言语义：读法卡内至少有一处名称路标（读法二留白轮删掉了
    # 四链列举后，断言从「存在 #s07 转链」放宽为「存在任意转链」）。
    'reflink_cross_page': {'page': 'pg-vol-shu', 'visible': True, 'landed': True,
                            'focused': True, 'focusHasRing': True},
    'reflink_same_page_search': {'samePage': True, 'landed': True,
                                 'searchCleared': True},
    'fold_buttons': 0,
    'd01_prose_visible': True,
    'apx_src_visible': True,
    'search_hits_deep_prose_ok': True,
    'prose_hit_visible': True,
    'apx_src_hit_visible': True,
    'no_hit_hidden': True,
    'theme_default': 'dark',
    'theme_meta_matches_bg': True,
    'theme': 'light',
    'theme_persisted': 'light',
    'orbit_anchor': 'vol-dao',
    'orbit_landed_page': 'pg-vol-dao',
    'sidebar_on': 1,
    'nav_structure': {'intro': ['#hero', '#volmap', '#howto', '#index'],
                      'units': True, 'groupCounts': True},
    'intro_howto_click': {'hash': '#howto', 'page': 'pg-hero', 'landed': True},
    'volhead_click': {'hash': '#vol-fa', 'page': 'pg-vol-fa', 'on': ['#vol-fa']},
    'broken_anchors': [],
    'unnamed_buttons': 0,
    'duplicate_copy_labels': 0,
    'unnamed_navs': 0,
    'unrendered_markdown': [],
    'hidden_focusable': False,
    'brand_visible_all_widths': True,
    'brand_bad_widths': [],
    'mobile_search_button': True,
    'mobile_search_expands': True,
    'mobile_search_closes': True,
    'hero_stats_single_row': True,
    'mobile_drawer_open': {'open': True, 'locked': True, 'scrim': True},
    'mobile_drawer_nav': {'closed': True, 'unlocked': True,
                          'hash': '#volmap', 'landed': True},
    'view_all_anchor_stays_continuous': True,
    'view_all_clear_stays_continuous': True,
    'view_all_clear_scroll_stable': True,
    'quick_enter_current_query': '没有匹配的内容',
    'cross_node_highlight': True,
    'copy_failure': {'cardSuccess': False, 'quoteSuccess': False,
                     'promptSuccess': False, 'toastFailure': True},
    'footer_history_back': {'hash': '#hero', 'page': 'pg-hero'},
    'voltext_hit': True,
    'no_orphan_sections': [],
    'hero_searchable': True,
    'dock_visible_at_top': True,
    'dock_visible_after_scroll': True,
    'backtop_disabled_at_top': True,
    'backtop_enabled_after_scroll': True,
    'backtop_click_returns': True,
    'backtop_disabled_after_click': True,
    'dock_first_page': {'visible': True, 'prevDisabled': True, 'nextDisabled': False},
    'dock_next_click': {'hash': '#pg-vol-dao', 'page': 'pg-vol-dao', 'y': 0,
                        'focused': True},
    'dock_prev_click': {'hash': '#pg-hero', 'page': 'pg-hero', 'y': 0,
                        'focused': True},
    'dock_near_end': {'prev': 'grid', 'next': 'grid', 'top': 'grid'},
    'dock_continuous': {'paged': False, 'next': 'none'},
    'sidebar_on_after_cycle': 1,
    'orphan_subheads': [],
    'hits_without_mark': [],
}


def check_invariants(got, bad):
    """条数类断言：从产物现场读出的基线互相比对，不写死数字。"""
    cards = got.get('card_total')
    rows = got.get('row_total')
    if not cards:
        bad.append('产物里没有卡片')
        return
    if got.get('details_rendered') != cards:
        bad.append('详解区（.detail）应与卡片一一对应（%d），实测 %r'
                   % (cards, got.get('details_rendered')))
    if got.get('cards_after_clear') != cards:
        bad.append('清除搜索后应恢复 %d 张卡，实测 %r' % (cards, got.get('cards_after_clear')))
    if got.get('rows_after_clear') != rows:
        bad.append('清除搜索后应恢复 %d 行总表，实测 %r' % (rows, got.get('rows_after_clear')))
    h = got.get('headings') or {}
    if h.get('H1') != 1:
        bad.append('H1 应有且只有一个，实测 %r' % h.get('H1'))
    if h.get('H4') != cards:
        bad.append('H4（原则卡标题）应有 %d 个，实测 %r' % (cards, h.get('H4')))
    # 标题层级不跳级
    order = ['H1', 'H2', 'H3', 'H4']
    for i in range(len(order) - 1):
        if h.get(order[i + 1], 0) and not h.get(order[i], 0):
            bad.append('标题层级缺 %s' % order[i])
    # 阅读进度条必须真的随滚动增长（>0% 且 <100%——滚到页面中段）
    pw = got.get('progress_width_after_scroll')
    if not isinstance(pw, (int, float)) or not (0 < pw < 100):
        bad.append('滚动到页面中段后进度条宽度应为 0–100 之间的数，实测 %r'
                   '（多半是 progress.js 的滚动监听没在跑）' % pw)


async def main():
    async with serve.session(serve.base_arg()) as (b, base):
        errs = []
        # 页面带一个第三方访客统计脚本，与被测行为无关：断网或对方不可达时
        # 它会在控制台留下一条加载失败，「页面报错」断言就红了。serve.new_page
        # 统一把它换成空脚本（各浏览器工具同一份），测试结果只取决于产物本身。
        pg = await serve.new_page(b, viewport={'width': 1440, 'height': 900})
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        got = await probe(pg, base + '/index.html')

    bad = []
    # 页数相关期望值按现场读出的总页数参数化（页序列改了测试自动跟随）
    total_pages = got.get('pages_total')
    if isinstance(total_pages, int) and total_pages > 0:
        EXPECT['continuous_all_visible'] = total_pages
    print('实测：')
    for k in sorted(got):
        print('   ', k, '=', got[k])
    print()
    for k, want in EXPECT.items():
        if got.get(k) != want:
            bad.append('%s：期望 %r，实测 %r' % (k, want, got.get(k)))
    check_invariants(got, bad)
    # 搜索必须有结果、有结果时不得出现「没有匹配」
    if not got.get('no_hit_visible'):
        bad.append('搜「不存在的东西」时没有出现无结果提示')
    if got.get('cards:不存在的东西') not in (0, None):
        bad.append('搜「不存在的东西」时仍有卡片可见')
    # 总表逐行过滤：README 说这道闸覆盖它，而 rows:* 原先只打印不断言——
    # 总表行从不过滤、一直全亮，这道闸也照样全绿。
    if got.get('rows:不存在的东西') not in (0, None):
        bad.append('搜「不存在的东西」时仍有总表行可见')
    for q in ('野心', 'Token', '自我效能'):
        rows = got.get('rows:' + q)
        total = got.get('row_total') or 0
        if not isinstance(rows, int) or not (0 < rows <= total):
            bad.append('搜「%s」时总表应留下 1–%d 行，实测 %r' % (q, total, rows))
    # 计数口径：面板数字应等于唯一命中单元数（去重后）
    cu = got.get('count_vs_unique') or {}
    for q, r in cu.items():
        if not r.get('shown'):
            bad.append('搜「%s」时面板没有给出数字：%r' % (q, r))
        elif r['shown'] != r.get('uniq'):
            bad.append('搜「%s」时计数与唯一命中单元不符：面板 %r，去重 %r'
                       '（一条原则命中卡片+总表行只算一次；'
                       '同类卡片各算各的）' % (q, r['shown'], r.get('uniq')))
    if got.get('BAD_pager'):
        bad.append(got['BAD_pager'])
    if got.get('BAD_search_nav'):
        bad.append(got['BAD_search_nav'])
    if got.get('search_surface_misses'):
        bad.append('以下非卡片版面未被搜索覆盖（选择器取不到元素 / 取不到探针词），'
                   '或自身文本命中后不可见或未高亮：%s'
                   % '；'.join(got['search_surface_misses']))
    # 复制：三处 toast 必须报「已复制」并带上现场读出的编号 / 场景名。
    # 原先这三项只打印不断言——复制功能整体坏掉（toast 空了、文案错了、
    # 复制失败），冒烟测试照样全绿，而 README 说这道闸覆盖「复制」。
    no = got.get('d01_no') or ''
    t1 = got.get('toast_d01') or ''
    if not t1.startswith('链接已复制') or not no or no not in t1:
        bad.append('复制卡片链接后 toast 应为「链接已复制 · %s」，实测 %r' % (no, t1))
    if got.get('toast_quote') != '金句已复制':
        bad.append('复制金句后 toast 应为「金句已复制」，实测 %r' % got.get('toast_quote'))
    scene = got.get('prompt_scene') or ''
    t3 = got.get('toast_prompt') or ''
    if not t3.startswith('提示词已复制') or not scene or scene not in t3:
        bad.append('复制场景提示词后 toast 应为「提示词已复制 · %s」，实测 %r' % (scene, t3))
    cs = got.get('clear_search_scroll') or {}
    for label, r in cs.items():
        if not r.get('ok'):
            bad.append('清除搜索（%s）后未回到原页页首（页顶应在顶栏下方）：%r'
                       % (label, r))
    if errs:
        bad.append('页面报错：%s' % errs)

    if bad:
        print('× 未通过 %d 项：' % len(bad))
        for x in bad:
            print('   -', x)
        return 1
    print('√ 全部通过（%d 项断言 + 条数不变量 + 搜索行为检查）'
          % (len(EXPECT) + 6))
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
