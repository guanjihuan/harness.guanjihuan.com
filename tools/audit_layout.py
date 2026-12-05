"""排版审计：把「看起来不对」的地方量出来，不靠肉眼。

一次跑完五个断点 × 七个页面，输出可比较的数字：横向溢出、被裁掉的文字、
编号徽章宽度、卡片标题相对卡片的偏移（徽章列宽是否整齐）、
同排卡片高度差（等高拉伸是否生效）。

用法：
    python tools/audit_layout.py            # 审计 + 存基线
    python tools/audit_layout.py --compare  # 与上次基线对比
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))

from console import setup

setup()

from derive import write_atomic
import serve

ROOT = serve.ROOT
BASE_JSON = os.path.join(ROOT, 'shots', 'audit-layout.json')

# 页序列从 volumes.yaml 派生（与构建的 pages 同一来源）：加卷后这里自动跟上，
# 不再手改工具。
import yaml as _yaml
with open(os.path.join(ROOT, 'content', 'volumes.yaml'), encoding='utf-8') as _f:
    _volumes = _yaml.load(_f, Loader=_yaml.SafeLoader)
PAGES = ['pg-hero'] + ['pg-vol-%s' % v['id'] for v in _volumes
                       if v.get('id') and v['id'] != 'apx'] + ['pg-apx']
WIDTHS = [1920, 1440, 1024, 768, 390]

# 同排卡高差的门槛：并排两卡高差超过它，矮的那张下方就空出一整块，
# 版面像没排完。全站单列后（第七十九轮）卷内已无并排卡，这条保留为
# 哨兵——附录网格与将来任何恢复并排的尝试仍由它拦。
TALL_DIFF_MAX = 250


PROBE = r"""
() => {
  const out = {overflow: [], clipped: [], badge: [], offsets: [], tall: [],
               lines: {}, hole: [], colgap: [], order: [], detailCols: 0};
  const de = document.documentElement;
  const vw = de.clientWidth;

  // 横向溢出：谁比视口宽
  //    跳过「移出屏幕但没造成滚动条」的元素：关闭态的侧栏抽屉
  //    （translateX(-105%) + visibility:hidden）是设计如此，它挂在视口
  //    左边之外，不产生横向滚动——把它算成溢出，每次审计都是 98 条
  //    误报，真问题反而被淹没。
  const offCanvas = el => {
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (cs.visibility === 'hidden' || cs.display === 'none') return true;
      if (cs.position === 'fixed' && cs.transform !== 'none') {
        const m = new DOMMatrixReadOnly(cs.transform);
        if (Math.abs(m.m41) > 2) return true;
      }
    }
    // 整块在视口外的也算（抽屉内部的子元素各自 rect 也不在视口里）
    const r = el.getBoundingClientRect();
    return r.right <= 0 || r.left >= vw;
  };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.right > vw + 1.5 || r.left < -1.5) {
      if (offCanvas(el)) continue;
      const sel = el.tagName.toLowerCase() +
        (el.id ? '#' + el.id : '') +
        (el.className && typeof el.className === 'string'
          ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
      out.overflow.push({sel: sel, w: Math.round(r.width),
                         right: Math.round(r.right), vw: vw});
    }
  }

  // 文字被裁掉（ellipsis / hidden overflow 却还有内容）
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.overflow === 'visible' && cs.textOverflow !== 'ellipsis') continue;
    if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0) {
      const txt = (el.textContent || '').trim().slice(0, 40);
      if (!txt) continue;
      out.clipped.push({sel: el.tagName.toLowerCase() +
        (el.className && typeof el.className === 'string'
          ? '.' + el.className.trim().split(/\s+/)[0] : ''),
        need: el.scrollWidth, have: el.clientWidth, txt: txt});
    }
  }

  // 编号徽章宽度：卡片编号与总表编号分开记——两种东西的宽度基准不同，
  // 混在一起算最小值会拿「8 条」的 26px 当成编号宽度
  for (const el of document.querySelectorAll('.card .no')) {
    const r = el.getBoundingClientRect();
    if (r.width > 0) out.badge.push({kind: 'card', w: Math.round(r.width),
                                     txt: el.textContent.trim()});
  }
  for (const el of document.querySelectorAll('.idx-row .idx-no')) {
    const r = el.getBoundingClientRect();
    if (r.width > 0) out.badge.push({kind: 'idx', w: Math.round(r.width),
                                     txt: el.textContent.trim()});
  }

  // 卡片标题相对卡片左边缘的偏移：徽章列宽固定 ⇒ 同一档字号里所有卡
  // 必须相同。（比「标题的绝对 x」可靠：多列网格里不同列本就在不同 x。）
  // 徽章宽度随字号档变化——按「当前视口的 vw」分组记录，比对时
  // 同档内必须一致，跨档的差是字号阶梯的设计结果，不算错位。
  for (const card of document.querySelectorAll('.card')) {
    const tt = card.querySelector('.tt');
    if (!tt) continue;
    const cr = card.getBoundingClientRect();
    const tr = tt.getBoundingClientRect();
    if (cr.width === 0) continue;
    out.offsets.push({vw: vw, d: Math.round(tr.left - cr.left)});
  }

  // 同排卡片高度差：只比较**同一行**的卡片。网格里上下不同行的卡片高度
  // 本就可以不同（单列布局下全部纵向堆叠，「最高差」等于内容长度差，
  // 不是排版问题）。同一行（top 相同）高度不齐才是真问题——等高没生效。
  for (const grid of document.querySelectorAll('.cards, .quotes, .terms')) {
    const kids = [...grid.children]
      .map(k => ({top: Math.round(k.getBoundingClientRect().top),
                  h: k.getBoundingClientRect().height}))
      .filter(k => k.h > 0);
    const byRow = {};
    for (const k of kids) {
      const key = Math.round(k.top / 4) * 4;   // 容 4px 的排版抖动
      (byRow[key] = byRow[key] || []).push(k.h);
    }
    for (const key of Object.keys(byRow)) {
      const hs = byRow[key];
      if (hs.length < 2) continue;   // 单列：一行一个卡片，无从比较
      out.tall.push({n: hs.length, min: Math.round(Math.min(...hs)),
                     max: Math.round(Math.max(...hs)),
                     diff: Math.round(Math.max(...hs) - Math.min(...hs))});
    }
  }
  // 6) 每行字数：中文一行按「字」算（行宽 ÷ 字号，1 汉字 = 1em）。
  //    全站没有行宽上限令牌，行长由版心与栏宽决定；这项只把最长的
  //    几行报出来供人判断。行盒越出版心也会单独列出，但不参与失败判定；
  //    版心宽度由 Python 侧现场读取 .main 的 content-box，不写死数值。
  //
  //    量法用 Range 的行盒（getClientRects），不用元素的盒子宽：
  //    分栏流里一个块可能拆成多栏，getBoundingClientRect 是碎片并集，
  //    按盒子宽量会误判行长。当前详解区为单列，此法也保留给将来的分栏。
  const PROSE = ['.chain-note', '.ax-d', '.vol-desc', '.vl-text', '.evi', '.aside',
                 '.qcard .qt', '.term .td', '.rb', '.ru', '.pv', '.how-card .exp',
                 '.banner', '.vol-handoff', '.duo .d', '.step', '.idx-s', '.core', '.exp',
                 '.tips li', '.detail .exp', '.detail .evi', '.formula', '.pv',
                 '.ref-note .rn'];
  // 版心内容宽：.main 的 clientWidth 减去左右 padding（判「越出版心」的基准）
  const mainEl = document.querySelector('.main');
  const mainCS = mainEl ? getComputedStyle(mainEl) : null;
  const mainInner = mainEl
    ? mainEl.clientWidth - (parseFloat(mainCS.paddingLeft) || 0)
                        - (parseFloat(mainCS.paddingRight) || 0)
    : 0;
  out.mainw = mainInner;
  const lineWidth = el => {
    const r = document.createRange();
    r.selectNodeContents(el);
    const rects = [...r.getClientRects()].filter(x => x.width > 0 && x.height > 0);
    if (!rects.length) return 0;
    return Math.max(...rects.map(x => x.width));
  };
  for (const s of PROSE) {
    for (const el of document.querySelectorAll(s)) {
      const w = lineWidth(el);
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (!w || !fs) continue;
      const chars = Math.round(w / fs);
      const prev = out.lines[s];
      if (!prev || chars > prev.chars) {
        out.lines[s] = {chars, w: Math.round(w), fs};
      }
    }
  }
  // 7) 行尾空洞：网格里同一行的条目按行高拉伸，短的那条下面空出一片。
  //    只量「内容顶对齐、尾部无 margin-top:auto 撑底」的容器——
  //    金句卡（.qcard）与原则卡（.card）刻意把来源行/折叠行压到卡底，
  //    那不是空洞，是设计。
  for (const grid of document.querySelectorAll('.terms, .prompts, .refs')) {
    for (const item of grid.children) {
      const ir = item.getBoundingClientRect();
      if (ir.height === 0) continue;
      // 组小标题（.grp-h）的末尾是一条伪元素画的分隔线，
      // 量不到内容底，量出来的「空洞」是假的
      if (item.classList.contains('grp-h')) continue;
      const cs = getComputedStyle(item);
      const padB = parseFloat(cs.paddingBottom) || 0;
      let bottom = ir.top;
      for (const c of item.children) {
        const r = c.getBoundingClientRect();
        if (r.height > 0) bottom = Math.max(bottom, r.bottom);
      }
      const hole = Math.round((ir.bottom - padB) - bottom);
      if (hole > 24) {
        out.hole.push({sel: item.className.split(/\s+/)[0], hole: hole,
                       txt: (item.textContent || '').trim().slice(0, 24)});
      }
    }
  }
  // 8) 详解区两栏的栏高差：释义长、实践短时，右栏下面空一大片。
  //    （详解区现已恒为单栏，此探测仅存档——若将来恢复并排仍有据可查。）
  for (const d of document.querySelectorAll('.detail')) {
    const cs = getComputedStyle(d);
    const card = d.closest('.card');
    const id = card ? card.id : '?';
    if (cs.display.indexOf('grid') >= 0) {
      const kids = [...d.children].map(k => k.getBoundingClientRect().height);
      if (kids.length < 2) continue;
      out.detailCols++;
      const diff = Math.round(Math.max(...kids) - Math.min(...kids));
      if (diff > 40) out.colgap.push({id: id, diff: diff});
      continue;
    }
    // 分栏流（整行宽卡的论证层）：两栏各量「实际占高」——
    // 直接比子元素的 bounding rect 会把跨栏的块算重。
    const nCols = parseInt(cs.columnCount) || 0;
    if (nCols < 2) continue;
    out.detailCols++;
    const r = d.getBoundingClientRect();
    const gap = parseFloat(cs.columnGap) || 40;
    const colW = (r.width - gap * (nCols - 1)) / nCols;
    const frags = [];
    for (const k of d.children) {
      for (const rr of k.getClientRects()) {
        frags.push({x: rr.x, y: rr.y, h: rr.height});
      }
    }
    const heights = [];
    for (let i = 0; i < nCols; i++) {
      const x0 = r.x + i * (colW + gap);
      const inCol = frags.filter(f => f.x >= x0 - 2 && f.x < x0 + colW + 2 && f.h > 0);
      if (!inCol.length) { heights.push(0); continue; }
      const top = Math.min(...inCol.map(f => f.y));
      const bot = Math.max(...inCol.map(f => f.y + f.h));
      heights.push(Math.round(bot - top));
    }
    const diff = Math.round(Math.max(...heights) - Math.min(...heights));
    if (diff > 40) out.colgap.push({id: id, diff: diff});

    // 9) 分栏流的阅读顺序：内容必须按 DOM 顺序从左栏流到右栏。
    //    分栏流是「先填满左栏再进右栏」，块可以跨栏断开——
    //    但块的**起始栏**不能倒着来（先出现在右栏、后出现在左栏）。
    //    一旦倒序，读者按「左栏读完接右栏」的直觉就会读错。
    //    这条由 CSS 规范保证，但版式一改就可能破，量一遍才算数。
    let lastCol = -1;
    for (const k of d.children) {
      const rects = [...k.getClientRects()].filter(x => x.width > 0 && x.height > 0);
      if (!rects.length) continue;
      // 起始位置 = 最靠上（再最靠左）的那块碎片
      const first = rects.reduce((a, b) =>
        (b.y < a.y - 2 || (Math.abs(b.y - a.y) <= 2 && b.x < a.x)) ? b : a);
      let col = 0;
      for (let i = 0; i < nCols; i++) {
        const x0 = r.x + i * (colW + gap);
        if (first.x >= x0 - 2 && first.x < x0 + colW + 2) { col = i; break; }
      }
      if (col < lastCol) {
        out.order.push({id: id, cls: k.className.split(/\s+/)[0],
                        from: lastCol, to: col});
      }
      lastCol = Math.max(lastCol, col);
    }
  }
  return out;
}
"""


async def audit(p, base):
    res = {}
    for w in WIDTHS:
        pg = await serve.new_page(p, viewport={'width': w, 'height': 900})
        await pg.goto(base + '/index.html', wait_until='load')
        await pg.evaluate("() => localStorage.clear()")
        await pg.reload(wait_until='load')
        for pid in PAGES:
            # 页 id 不存在时不能静默过去：下面会把所有页都藏起来，量到的
            # 全是 0，overflow / clipped 计数为 0，闸门打印「通过」。
            if await pg.evaluate("(pid) => !document.getElementById(pid)", pid):
                raise SystemExit('排版审计：产物里没有页 %s——PAGES 与 volumes.yaml 不同步，'
                                 '本次测量无效' % pid)
            # 量之前先显示该页：隐藏元素 rect 全是 0，拿它做偏移差会得到假数据
            await pg.evaluate(
                """(pid) => {
                    [...document.querySelectorAll('.page[data-page]')].forEach(s => {
                        s.hidden = (s.id !== pid);
                    });
                    window.scrollTo(0, 0);
                }""", pid)
            await pg.wait_for_timeout(150)
            res['%d/%s' % (w, pid)] = await pg.evaluate(PROBE)
        await pg.close()
    return res


async def main():
    compare = '--compare' in sys.argv
    failed = []
    async with serve.session() as (b, base):
        res = await audit(b, base)

    # 基线：--compare 时必须存在且可解析。原先「--compare 且基线不存在」
    # 会落进「写基线」的 else 分支——不比对，反而把这次结果存成新基线，
    # 然后打印「排版审计通过」。基线一丢（换机、git clean、路径改名），
    # 这道闸门就等于没拦任何东西，而且没人看得出来。
    def load_base():
        with open(BASE_JSON, encoding='utf-8') as f:
            data = json.load(f)
        # 形状不对（不是 {页键: {overflow, clipped, …}}）按「读不到」处理：
        # 否则后面的 old.values() / r['overflow'] 会抛 AttributeError 或
        # KeyError，闸门以一堆堆栈收场，而不是一句「基线读不到」。
        if not isinstance(data, dict) or not all(
                isinstance(r, dict) and 'overflow' in r and 'clipped' in r
                for r in data.values()):
            raise ValueError('结构不是 {页键: {overflow, clipped, …}}')
        return data

    old = None
    if compare:
        try:
            old = load_base()
        except (OSError, ValueError) as e:
            print('\n× 排版审计未过：--compare 需要基线 %s，但读不到（%s）——'
                  '先不带参数跑一次 python tools/audit_layout.py 生成基线并入库'
                  % (BASE_JSON, e))
            return 1

    n_ov = n_cl = 0
    for key, r in sorted(res.items()):
        if r['overflow']:
            n_ov += len(r['overflow'])
            print('溢出 %-20s %d 项：%s' % (key, len(r['overflow']),
                  '; '.join('%s w=%d right=%d' % (o['sel'], o['w'], o['right'])
                            for o in r['overflow'][:4])))
        if r['clipped']:
            n_cl += len(r['clipped'])
            print('截断 %-20s %d 项：%s' % (key, len(r['clipped']),
                  '; '.join('%s need=%d have=%d "%s"' % (c['sel'], c['need'], c['have'], c['txt'])
                            for c in r['clipped'][:4])))
    print('\n溢出合计 %d 项，截断合计 %d 项' % (n_ov, n_cl))

    # 编号徽章宽度：卡片编号与总表编号分开报
    by_kind = {}
    for r in res.values():
        for x in r['badge']:
            by_kind.setdefault(x.get('kind', '?'), []).append(x['w'])
    if by_kind:
        print('\n=== 编号徽章宽度 ===')
        label = {'card': '卡片编号 .no（随字号档变化）',
                 'idx': '总表编号 .idx-no（随内容）'}
        for kind, ws in sorted(by_kind.items()):
            print('%-28s 最大 %dpx / 最小 %dpx / 共 %d 个'
                  % (label.get(kind, kind), max(ws), min(ws), len(ws)))

    # 卡片标题相对卡片的偏移：同一视口档内必须全部相同（徽章列宽一致的
    # 证据）。跨视口档允许不同——徽章宽度随字号档变化，不是错位。
    by_vw = {}
    for r in res.values():
        for o in r['offsets']:
            by_vw.setdefault(o['vw'], set()).add(o['d'])
    bad_vw = {vw: sorted(ds) for vw, ds in by_vw.items() if len(ds) > 1}
    if bad_vw:
        print('\n=== 卡片标题偏移不一致（徽章列宽不齐）===')
        for vw in sorted(bad_vw):
            print('  %dpx 档出现过的偏移：%s' % (vw, bad_vw[vw]))
        failed.append('title-offset')
    elif by_vw:
        parts = ['%dpx 档 %dpx' % (vw, next(iter(ds)))
                 for vw, ds in sorted(by_vw.items())]
        print('卡片标题相对卡片的偏移：各档内全部一致（%s）' % '；'.join(parts))

    # 同排卡片高度差
    diffs = []
    for key, r in res.items():
        for t in r['tall']:
            diffs.append((t['diff'], key, t['n']))
    if diffs:
        diffs.sort(reverse=True)
        print('\n=== 同排卡片高度差（top 5）===')
        for d, key, n in diffs[:5]:
            print('%-22s %d 张，最高差 %dpx' % (key, n, d))
        # 门槛：并排两卡高差超过 250px，左栏（或右栏）下方空出一整块，
        # 版面像没排完。当前原则卡与附录条目均为单列，这条保留作哨兵：
        # 将来恢复并排或新增多列网格时，它仍能拦住过大的同排高差。
        over = [d for d in diffs if d[0] > TALL_DIFF_MAX]
        if over:
            print('\n× 同排卡高差超门槛（>%dpx）：%d 处——并排卡高差过大，'
                  '考虑改单列' % (TALL_DIFF_MAX, len(over)))
            for d, key, n in over[:8]:
                print('   %-22s 最高差 %dpx' % (key, d))
            # 基线里已有的超门槛存量（如 d03 行的 308px，多轮确认接受）不算失败——
            # 闸门拦的是「新出现的」：与基线同键同值（容 ±2px 抖动）即视为既有。
            # 存量豁免只在有基线时生效；读不到就当基线为空，超门槛的全都算新增。
            try:
                old_tall = load_base()
            except (OSError, ValueError):
                old_tall = {}
            old_over = {(key, t['diff']) for key, r in old_tall.items()
                        for t in (r.get('tall') or []) if t['diff'] > TALL_DIFF_MAX}
            new_over = [(d, key) for d, key, _ in over
                        if (key, d) not in old_over
                        and not any(k == key and abs(dd - d) <= 2 for k, dd in old_over)]
            if new_over:
                print('   （其中 %d 处是基线外新增）' % len(new_over))
                failed.append('tall-diff')
            else:
                print('   （全部为基线既有存量，未新增）')

    # 每行字数：中文一行按「字」算。行宽上限令牌已撤（见 tokens.css），
    # 行长由版心/栏宽决定——这项改成信息项：报出最长的几行给人看。
    # 行盒宽越出该档版心内容宽时单独列出，仍然只报不拦；版心宽度现场读取。
    worst = {}
    for key, r in res.items():
        for s, v in (r.get('lines') or {}).items():
            prev = worst.get(s)
            if not prev or v['chars'] > prev['chars']:
                worst[s] = dict(v, key=key)
    # 各档版心内容宽（PROBE 量出的 mainw）：按档取对应值判越界
    over = []
    for s, v in worst.items():
        key = v.get('key')
        mainw = (res.get(key) or {}).get('mainw') or 0
        if mainw and v['w'] > mainw + 1:
            over.append((s, v, mainw))
    if over:
        over.sort(key=lambda x: -x[1]['chars'])
        print('\n=== 行盒越出版心（行宽 > 版心内容宽 +1px）===')
        for s, v, mw in over:
            print('%-20s %3d 字（%dpx / %.1fpx，版心 %dpx）@ %s'
                  % (s, v['chars'], v['w'], v['fs'], mw, v['key']))
    elif worst:
        longest = max(worst.items(), key=lambda x: x[1]['chars'])
        print('\n每行字数（信息项，无上限）：最长 %d 字（%s，%dpx / %.1fpx）'
              % (longest[1]['chars'], longest[0], longest[1]['w'], longest[1]['fs']))
        top = sorted(worst.items(), key=lambda x: -x[1]['chars'])[:6]
        for s, v in top:
            print('   %-20s %3d 字（%dpx / %.1fpx）@ %s'
                  % (s, v['chars'], v['w'], v['fs'], v['key']))

    # 行尾空洞：网格同一行里，短条下面空出的一片
    holes = []
    for key, r in sorted(res.items()):
        for h in (r.get('hole') or []):
            holes.append((h['hole'], key, h))
    if holes:
        holes.sort(key=lambda x: -x[0])
        print('\n=== 行尾空洞（top 8）===')
        for h, key, x in holes[:8]:
            print('%-22s %-8s 空 %dpx  "%s"' % (key, x['sel'], h, x['txt']))
    else:
        print('\n行尾空洞：无（>24px 的空档 0 处）')

    # 详解区两栏栏高差（释义长、实践短时右栏空一大片）与分栏流的阅读顺序
    # （块的起始栏必须单调不减）。两项都只在详解区是网格或分栏流时才量得到：
    # 全站单列时探测一条也走不到，印「无」「正确」会被读成「量过没问题」，
    # 所以单列时明说「不适用」。
    n_detail_cols = sum(r.get('detailCols') or 0 for r in res.values())
    gaps = []
    for key, r in sorted(res.items()):
        for c in (r.get('colgap') or []):
            gaps.append((c['diff'], key, c['id']))
    orders = []
    for key, r in sorted(res.items()):
        for o in (r.get('order') or []):
            orders.append((key, o))
    if not n_detail_cols:
        print('\n详解区为单列：两栏栏高差与分栏阅读顺序不适用（未探测）')
    else:
        if gaps:
            gaps.sort(key=lambda x: -x[0])
            print('\n=== 详解区两栏栏高差（top 8）===')
            for d, key, cid in gaps[:8]:
                print('%-22s 卡 %-6s 两栏差 %dpx' % (key, cid, d))
        else:
            print('详解区两栏栏高差：无（>40px 的差 0 处）')
        if orders:
            print('\n=== 分栏流阅读顺序倒序 ===')
            for key, o in orders[:8]:
                print('%-22s 卡 %-6s 块 %-8s 从第 %d 栏跳回第 %d 栏'
                      % (key, o['id'], o['cls'], o['from'], o['to']))
            failed.append('column-order')
        else:
            print('分栏流阅读顺序：正确（无倒序）')

    # 硬报：溢出与截断（版面坏了）、同排卡高差超门槛、卡片标题偏移不齐、
    # 分栏流阅读顺序倒序。每行字数、栏高差、行尾空洞是信息项，只报不拦。
    if n_ov or n_cl:
        failed.append('overflow/clipped')
    if compare:
        # 对比只报数：溢出与截断的判定是绝对的（有一项就失败），不依赖基线，
        # 所以这里不再重复追加失败原因——原先的 baseline-regression 与
        # overflow/clipped 是同一个条件，失败清单里出现两次。
        print('\n=== 与基线对比 ===')
        o_ov = sum(len(r['overflow']) for r in old.values())
        n_ov = sum(len(r['overflow']) for r in res.values())
        o_cl = sum(len(r['clipped']) for r in old.values())
        n_cl = sum(len(r['clipped']) for r in res.values())
        print('溢出项 %d → %d；截断项 %d → %d' % (o_ov, n_ov, o_cl, n_cl))
        # 同排卡高差也进对比：它是「版面像没排完」最直接的量化，
        # 只报 top 5 的话，改稿后最大的那处不见了也不会有人知道。
        def _max_tall(rs):
            vals = [t['diff'] for r in rs.values() for t in r.get('tall') or []]
            return max(vals) if vals else 0
        # 单列布局下「同排」只有一张卡，量不到高差：印「0px → 0px」会被读成
        # 「并排的卡一样高」，其实是没得比。明说。
        if not _max_tall(old) and not _max_tall(res):
            print('同排卡高差：全站单列，无从比较（哨兵待命）')
        else:
            print('同排卡最大高差 %dpx → %dpx' % (_max_tall(old), _max_tall(res)))
    else:
        os.makedirs(os.path.dirname(BASE_JSON), exist_ok=True)
        if failed:
            # 有失败项时不刷新基线：--compare 现在硬性依赖这个文件，
            # 把一次失败的测量写进去，等于替下一次比对把问题洗成「既有存量」。
            print('\n× 有失败项（%s），不写基线——先修版面，再刷新基线'
                  % '、'.join(failed))
        else:
            # 原子写：直接 open(..., 'w') 会先截断旧基线，写到一半崩了就只剩
            # 半截 JSON，下一次 --compare 直接读不出来。
            write_atomic(BASE_JSON, json.dumps(res, ensure_ascii=False))
            print('\n基线已存：%s' % BASE_JSON)

    if failed:
        print('\n× 排版审计未过：%s' % '、'.join(failed))
        return 1
    print('\n√ 排版审计通过')
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
