/* ============ 侧栏高亮 ============ */
/* IIFE：与 progress.js 同理——除 theme.js 外的 JS 会合并成一个
   body 末尾内联 <script>，顶层 function/var 互相覆盖（两边都有
   onScroll 与 ticking），
   侧栏高亮会整体失效。IIFE 让两个模块的内部状态互不可见。 */
(function () {
  var navLinks = Array.prototype.slice.call(document.querySelectorAll('.nav-group li a'));
  /* 目标缺失时保留空位，不要 filter 掉：
     过滤会让下标和 navLinks 对不上——只要有一个锚点失效，
     从那一条起后面所有条目的高亮与 aria-current 全部错位。 */
  var sections = navLinks.map(function (a) {
    var id = (a.getAttribute('href') || '').slice(1);
    return document.getElementById(id) || null;
  });
  var ticking = false;
  var lastActive = -1;
  /* 小节在文档流里的起点缓存。anchorFlowTop 对 sticky 元素要
     「写 style.position → 读 rect（强制同步布局）→ 写回」，连续视图下
     28 个小节每个滚动帧各来一遍（实测 rAF 回调平均 1.1ms、峰值 5.9ms）。
     起点只在版面变化时才会变，所以缓存起来，版面变了再清：
     窗口尺寸变化，或 .main 的尺寸变化——切页、搜索过滤、字体加载都会
     改它，ResizeObserver 在布局之后、绘制之前回调。
     清完顺手重算一次：ResizeObserver 的回调排在同一帧的 rAF 之后，
     刚被合成 scroll 触发的那次计算用的是旧值，不重算高亮会停在错位上。
     没有 Map / ResizeObserver 的老浏览器不缓存，行为与从前一致。 */
  var flowCache = (typeof Map === 'function' && typeof ResizeObserver === 'function')
    ? new Map() : null;
  function flowTop(sec) {
    if (!flowCache) return anchorFlowTop(sec);
    var t = flowCache.get(sec);
    if (t === undefined) {
      t = anchorFlowTop(sec);
      flowCache.set(sec, t);
    }
    return t;
  }
  if (flowCache) {
    var mainEl = document.querySelector('.main');
    if (mainEl) {
      new ResizeObserver(function () {
        flowCache.clear();
        onScroll();
      }).observe(mainEl);
    }
    window.addEventListener('resize', function () { flowCache.clear(); }, { passive: true });
  }

  /* 判定线：滚动落点按 scroll-margin-top（144px）算，
     判定线取同样的 144px 加一点余量，差几像素的亚像素不会让高亮在两组之间跳。 */
  var LINE = 200;

  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      ticking = false;
      /* 分页只决定哪些页可见，页内滚动仍要更新当前小节。
         判定用 anchorFlowTop()——小节在文档流里的自然起点，与 motion.js 里
         计算滚动落点用的是同一个函数，两者坐标一致，点了哪一节就亮哪一节。
         跳过 display:none / hidden 的锚点，否则隐藏页的位置全是 0，
         会把高亮留在页首，或误选后面的隐藏小节。 */
      var y = window.scrollY + LINE;
      var curIdx = -1;
      var firstVisible = -1;
      for (var i = 0; i < sections.length; i++) {
        var sec = sections[i];
        if (!sec || !sec.getClientRects().length) continue;
        if (firstVisible < 0) firstVisible = i;
        if (flowTop(sec) <= y) curIdx = i;
      }
      /* 卷首在第一组标题之前：此时没有越过判定线的小节，
         应点亮当前可见页的第一组，而不是回退到隐藏页的第一条。 */
      if (curIdx < 0) curIdx = firstVisible;
      navLinks.forEach(function (a, i) {
        a.classList.toggle('on', i === curIdx);
        /* 屏幕阅读器：标出「当前所在小节」，未命中的链接移除标记。
           条目跳的是页内锚点（小节），用 aria-current="location"；
           卷头跳的是整页，用 "page"（与 pager.js 一致）。 */
        if (i === curIdx) a.setAttribute('aria-current', 'location');
        else a.removeAttribute('aria-current');
      });
      /* 卷标题（.nav-volhead）点一下回到卷首：连续视图里按滚动位置
         点亮「当前所在卷」，分页视图由 pager.js 按页点亮。 */
      var heads = document.querySelectorAll('.nav-volhead');
      var curGroup = curIdx >= 0 && navLinks[curIdx]
        ? navLinks[curIdx].closest('.nav-group') : null;
      heads.forEach(function (h) {
        var on = !!curGroup && h.parentElement === curGroup;
        h.classList.toggle('on', on);
        if (on) h.setAttribute('aria-current', 'page');
        else h.removeAttribute('aria-current');
      });
      /* 当前条目若在侧栏可视区之外，滚动到可见位置 */
      if (curIdx !== lastActive && curIdx >= 0) {
        lastActive = curIdx;
        var link = navLinks[curIdx];
        var sb = document.getElementById('sidebar');
        if (link && sb && sb.scrollHeight > sb.clientHeight + 4) {
          var lt = link.offsetTop, lb = lt + link.offsetHeight;
          if (lt < sb.scrollTop + 12 || lb > sb.scrollTop + sb.clientHeight - 12) {
            try {
              sb.scrollTo({ top: Math.max(0, lt - sb.clientHeight / 2), behavior: motionBehavior() });
            } catch (e) {
              sb.scrollTop = Math.max(0, lt - sb.clientHeight / 2);
            }
          }
        }
      }
    });
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
})();
