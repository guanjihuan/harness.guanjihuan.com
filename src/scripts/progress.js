/* ============ 阅读进度 + 回到顶部 ============ */
/* 整个模块包在 IIFE 里：除 theme.js 外的 JS 会被拼成一个 body 末尾内联
   <script>（theme.js 单独在 head 中执行），顶层 function 声明与 var
   会被提升到同一段作用域——
   sidebar.js 也定义了 onScroll 与 ticking，谁在后谁生效，
   先注册的监听器引用的却是后定义的函数，进度条与「回到顶部」整体失效。
   IIFE 是唯一稳妥的隔离。 */
(function () {
  var progressBar = document.getElementById('progressBar');
  var backTop = document.getElementById('backTop');
  var kbhint = document.querySelector('.kbhint');
  /* 页面高度会变（搜索过滤会改文档流），缓存一份高度并用
     ResizeObserver 失效，比每次 scroll 都读 scrollHeight
     （强制同步布局）便宜得多。 */
  var docHeight = 0;
  var ticking = false;

  function measure() {
    var h = document.documentElement;
    docHeight = h.scrollHeight - h.clientHeight;
  }

  /* 当前可见的页（分页模式）。连续视图下返回 null。 */
  function currentPage() {
    if (!document.body.classList.contains('paged')) return null;
    var sec = document.querySelector('.page[data-page]:not([hidden])');
    if (!sec) return null;
    var all = document.querySelectorAll('.page[data-page]');
    for (var i = 0; i < all.length; i++) {
      if (all[i] === sec) return { el: sec, index: i, total: all.length };
    }
    return null;
  }

  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      ticking = false;
      var h = document.documentElement;
      var pct = 0;
      var page = currentPage();
      if (page) {
        /* 分页模式：进度 = 「读完的页 + 当前页滚过的比例」。
           只按页算太粗（每页内容长短不一），只按滚动算则换页就归零——
           两者合起来才是「读到全书哪儿了」。 */
        var within = page.el.offsetHeight - h.clientHeight;
        var frac = within > 0 ? Math.min(1, Math.max(0, h.scrollTop / within)) : 0;
        pct = ((page.index + frac) / page.total) * 100;
      } else if (docHeight > 0) {
        pct = (h.scrollTop / docHeight) * 100;
      }
      if (progressBar) progressBar.style.width = pct + '%';
      /* 回顶按钮的出现阈值：分页模式下短页可能够不着 600px
         ——按当前页的高度取，两者取小的那个 */
      var threshold = 600;
      if (page) {
        threshold = Math.min(600, Math.max(80, page.el.offsetHeight - h.clientHeight + 80));
      }
      if (backTop) backTop.classList.toggle('show', h.scrollTop > threshold);
      /* 翻页提示条在页底让位：距页底 <120px（≈一格滚轮）时，
         「滚到页底续滚翻页」这句话已经过时，且页脚「下一页 →」
         与回顶按钮都在右下角，三个浮动件叠在一起——淡出，把角落
         还给页脚导航。连续视图没有页边界，提示条本来就不显示。 */
      if (kbhint) {
        var remain = docHeight - h.scrollTop;
        kbhint.classList.toggle('near-end', remain < 120);
      }
    });
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', function () { measure(); onScroll(); }, { passive: true });
  if (window.ResizeObserver) {
    new ResizeObserver(function () { measure(); onScroll(); }).observe(document.body);
  }
  measure(); onScroll();

  if (backTop) backTop.addEventListener('click', function () {
    /* 分页模式：回到「当前页」的顶部，不是整份文档的顶部——
       点回顶后停在别的页的开头，看着像没动。
       落点与翻页/侧栏跳卷（pager.js show() 的 scrollTo(0,0)）对齐：
       都让页顶停在顶栏下方。页面元素挂在 .layout 的 padding-top
       （= --topbar-h）之下，它的文档坐标自带这 56px，直接滚过去
       会把页顶压进顶栏底下、卷头贴住上沿——与翻页落点差了一个
       顶栏高度（2026-12-04 实测 y=56 vs y=0，卷头顶栏两种位置）。
       减掉顶栏高度归零，两种「回页顶」落成同一格。连续视图没有
       页的概念，回文档 0。 */
    var top = 0;
    var page = currentPage();
    if (page) {
      top = page.el.getBoundingClientRect().top + window.scrollY;
      var tb = document.querySelector('.topbar');
      if (tb) top -= tb.offsetHeight;
    }
    try {
      window.scrollTo({ top: Math.max(0, top), behavior: motionBehavior() });
    } catch (e) {
      window.scrollTo(0, Math.max(0, top));
    }
  });
})();
