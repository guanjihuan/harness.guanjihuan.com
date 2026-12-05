/* ============ 分页：一卷一页，卷内滚动 ============ */
/* 模板把内容切成 <section class="page" data-page="pg-…">（序 → 五卷各一页
   → 附录一页），这里只管切换与状态。
   三种模式：
   - 分页（默认）：同一时刻只显示一页；侧栏 + 键盘 ←/→ + 每页页脚 + 滚轮
     或触屏滑动（滚到页边界继续同向操作即翻页，见下方「边界续滚」）负责翻页。
   - 连续（搜索 / ?view=all）：所有页面全部显示，滚动位置语义回到单页站。
     搜索需要跨全站过滤，分页会把「别页的命中」藏掉，所以搜索时强制连续，
     清除后回到原页。
   - 打印 / 无 JS：CSS 兜底显示全部（.page{display:block}），本模块不掺和。 */
(function () {
  var pages = [].slice.call(document.querySelectorAll('.page[data-page]'));
  if (!pages.length) return;
  /* 入场动画结束自摘类：类残留会让下一次切页的强制 reflow 白做。
     动画若因页面被 hidden 取消，animationend 不触发、类会留下；
     无害——show() 重入时先 remove 再 reflow，下次播放不受影响。 */
  document.addEventListener('animationend', function (e) {
    if (e.target.classList && e.target.classList.contains('entering')) {
      e.target.classList.remove('entering');
    }
  });
  var cur = 0;            // 当前页下标
  var viewAll = /[?&]view=all/.test(location.search); // URL 指定的连续阅读
  var continuous = false; // 连续视图开着（搜索中 / ?view=all）
  /* 进入连续视图时正在看的那一页。等搜索过滤完成、版面稳定后由
     anchorSearch() 落位——马上滚的话，过滤还会再改变一次版面。 */
  var pendingAnchor = null;
  /* ?view=all 下开始搜索那一刻的滚动位置，清除搜索后原样滚回。
     分页模式回到原页页首（pendingAnchor），连续视图没有「页」可回，
     只能记位置。 */
  var pendingY = null;

  /* ---- 显示状态 ---- */
  function apply() {
    pages.forEach(function (sec, i) {
      var show = continuous || i === cur;
      sec.hidden = !show;
    });
    document.body.classList.toggle('paged', !continuous);
    /* 切页时先点亮当前页的第一条；随后 sidebar.js 按页内滚动位置
       更新到具体小节，连续视图也走同一套滚动判定。 */
    syncSidebar();
    syncDock();
    /* 切页后进度条要立刻跟上（切页本身不产生 scroll 事件） */
    window.dispatchEvent(new Event('scroll'));
  }

  /* 立刻回到文档顶。
     必须 instant：html{scroll-behavior:smooth} 会把 window.scrollTo(0, 0)
     变成动画——新页比旧页高时，浏览器先按旧 scrollY 摆位（不夹），
     再花半秒从那个不相干的位置滚回页首（实测 dao→fa：1500 → 0）。 */
  function scrollTopNow() {
    try {
      window.scrollTo({ top: 0, behavior: 'instant' });
    } catch (err) {
      window.scrollTo(0, 0);
    }
  }

  function show(i, opts) {
    i = Math.max(0, Math.min(pages.length - 1, i));
    var changed = i !== cur || continuous;
    continuous = false;
    pendingAnchor = null;
    pendingY = null;
    cur = i;
    apply();
    /* 切页即回到页首：分页的意义就是「每页从干净的一屏开始」。
       落点由 scrollTopNow() 负责（必须 instant 的原因见那里）。 */
    if (changed && !(opts && opts.keepScroll)) {
      scrollTopNow();
    }
    /* 切页落位提示：给刚亮起的页挂一个一次性入场类，CSS 播一段
       短促的淡入（仅 opacity，不用 transform——transform 会让页内的
       吸顶组标题在动画期间失去吸附）。animationend 自摘；
       若 animation 被系统动效偏好压成 0.01ms，animationend 照常触发，
       类不会残留。连续视图切换（搜索开合）不给提示——那里页没有换，
       只是视图形态变了。 */
    if (changed && !(opts && opts.keepScroll) && document.body.classList.contains('paged')) {
      var pg = pages[cur];
      if (pg) {
        pg.classList.remove('entering');
        /* 强制 reflow 让同类重启：连按 → 快速翻页时动画要从头播 */
        void pg.offsetWidth;
        pg.classList.add('entering');
      }
    }
  }

  function pageIdxById(id) {
    for (var i = 0; i < pages.length; i++) {
      if (pages[i].getAttribute('data-page') === id) return i;
    }
    return -1;
  }

  /* ---- 进入连续视图：搜索开启时、或 URL 带 ?view=all ---- */
  function setContinuous(on, keepPos) {
    if (!!on === continuous) {
      /* 已是连续视图（?view=all）下开始搜索：记下此刻的滚动位置。
         keepPos 只由搜索传入，?view=all 的初始化不带它。 */
      if (on && keepPos && pendingY === null) pendingY = window.scrollY;
      return;
    }
    /* ?view=all 是 URL 指定的阅读方式。清除搜索只是结束过滤，
       不能把用户明确选择的连续视图关掉。 */
    if (!on && viewAll) {
      /* 但位置要回来。过滤把文档变短，浏览器按滚动锚定改写了 scrollY；
         内容一恢复，锚定又把读者推到文档底部（实测从趋势篇被拽到八万
         像素处）。doSearch('') 是先还原 display 再调到这里，中间没有读
         布局，锚定还没来得及插一脚——这里先关掉它，滚回原位，下一帧
         渲染完再打开。 */
      if (pendingY !== null) {
        var y = pendingY;
        var root = document.documentElement;
        pendingY = null;
        root.style.overflowAnchor = 'none';
        try {
          window.scrollTo({ top: y, behavior: 'instant' });
        } catch (err) {
          window.scrollTo(0, y);
        }
        requestAnimationFrame(function () {
          requestAnimationFrame(function () { root.style.overflowAnchor = ''; });
        });
      }
      return;
    }
    if (on) {
      /* 记住进入连续视图时正在看的那一页：清完搜索回到它。
         keepPos 只由搜索传入；?view=all 是打开新视图，不需要页内锚点。 */
      pendingAnchor = keepPos ? pages[cur] : null;
      continuous = true;
      apply();
      return;
    }
    continuous = false;
    pendingAnchor = null;
    apply();
    /* 退出连续视图：回到当前页的顶部。
       只滚到当前页的位置，不是文档 0——连续视图下用户可能已经
       滚到别的页去了，回 0 会跳到第一页，看着像「搜索完丢了位置」。 */
    var pg = pages[cur];
    if (pg) scrollPageTop(pg);
  }
  /* 搜索过滤完成后调用：回到进入搜索前那一页的页首。
     前面的页展开后，文档坐标整体变了，继续用原 scrollY 会落到别的卷；
     也不保留页内偏移——原位置的卡片若已被过滤掉，按旧偏移会停在
     该卷剩下的半截内容里，不如从卷首看本卷有哪些命中。 */
  function anchorSearch(hasHits) {
    var pg = pendingAnchor;
    pendingAnchor = null;
    if (!pg || !continuous || !hasHits || pg.hidden) return;
    scrollPageTop(pg);
  }
  /* 滚到某一页的页顶：页顶停在顶栏下方，与翻页、回顶按钮落在同一格。
     页面元素挂在 .layout 的 padding-top（= --topbar-h）之下，文档坐标
     自带这 56px；直接滚到它的 top 会把页顶压进顶栏底下、卷头贴住上沿
     （2026-12-06 实测：清完搜索 y=56，翻页与回顶 y=0）。progress.js 的
     回顶早已减掉顶栏高度，这里原先漏了。 */
  function scrollPageTop(pg) {
    var top = pg.getBoundingClientRect().top + window.scrollY;
    var tb = document.querySelector('.topbar');
    if (tb) top -= tb.offsetHeight;
    window.scrollTo({ top: Math.max(0, top), behavior: 'instant' });
  }
  window.__pager = { setContinuous: setContinuous, anchorSearch: anchorSearch };

  /* ---- 侧栏：当前页对应的条目点亮（data-page 由模板写好） ----
     同一页可能对应多条侧栏目（序页：核心主张 + 原则总表）：
     只点亮第一条，避免一排「全亮」的假当前态。
     卷组标题（.nav-volhead）是另一层：每页恰有一条，单独点亮，
     表示「你在这一卷里」。 */
  function syncSidebar() {
    var links = document.querySelectorAll('.nav-group li a[data-page]');
    var heads = document.querySelectorAll('.nav-volhead[data-page]');
    var curPage = pages[cur].getAttribute('data-page');
    var lit = !continuous;
    for (var i = 0; i < links.length; i++) {
      var on = lit && links[i].getAttribute('data-page') === curPage;
      if (on) lit = false;   // 只亮第一条
      links[i].classList.toggle('on', on);
      /* 这里不写 aria-current：apply() 随后派发的合成 scroll 会让
         sidebar.js 在下一帧按滚动位置重算一遍，那时它给当前小节写
         "location"、把其余条目上的标记全清掉——在这里写 "page" 必然被
         覆盖，是一行永远不生效的代码。页级语义由卷头（.nav-volhead）
         的 aria-current="page" 承担，条目级语义归 sidebar.js。 */
    }
    for (var j = 0; j < heads.length; j++) {
      var hon = !continuous && heads[j].getAttribute('data-page') === curPage;
      heads[j].classList.toggle('on', hon);
      /* 卷头也是「当前页」的入口，与页链接同一种角色，用 aria-current="page"；
         同一批链接上混着 "page" 与 "true" 两种取值，读屏器报读不一致。 */
      if (hon) heads[j].setAttribute('aria-current', 'page');
      else heads[j].removeAttribute('aria-current');
    }
  }

  /* ---- 右下角 Dock 的翻页两格：目标页与首末页的禁用态 ----
     两格是 <button>，没有 href；目标页写在 data-goto-page 上，与页脚卡走
     同一个点击委托。首页没有上一页、末页没有下一页时置灰（disabled）——
     格子留着，位置不跳。连续视图与页底处两格由 pager.css 收起。 */
  var dockPrev = document.getElementById('dockPrev');
  var dockNext = document.getElementById('dockNext');

  function syncDock() {
    if (!dockPrev || !dockNext) return;
    var prev = cur > 0 ? pages[cur - 1] : null;
    var next = cur + 1 < pages.length ? pages[cur + 1] : null;
    dockPrev.disabled = !prev;
    dockNext.disabled = !next;
    if (prev) dockPrev.setAttribute('data-goto-page', prev.getAttribute('data-page'));
    else dockPrev.removeAttribute('data-goto-page');
    if (next) dockNext.setAttribute('data-goto-page', next.getAttribute('data-page'));
    else dockNext.removeAttribute('data-goto-page');
  }

  /* ---- 事件 ---- */
  /* 键盘翻页：←/→。输入框里不抢；搜索开着时交给搜索（连续视图不需要翻页）。
     isComposing：中文输入法组词里的方向键不是翻页意图。
     代码块（.formula 有 overflow-x:auto）里方向键是「左右滚动代码」的意思，
     Home/End 也是块内定位——不抢，否则读者想看代码右边那截，一按就翻页了。 */
  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.isComposing || e.keyCode === 229) return;
    var ae = document.activeElement;
    if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) return;
    var t = e.target;
    if (t && t.closest && t.closest('.formula, pre, code')) return;
    if (t && t.isContentEditable) return;
    if (continuous) return;
    if (e.key === 'ArrowLeft') { flip(cur - 1); }
    else if (e.key === 'ArrowRight') { flip(cur + 1); }
    /* 已经在首页 / 末页时 Home / End 不拦：preventDefault 之后 show() 发现
       页面没换就不滚，Home / End 在这两页成了哑键（页脚却写着「Home/End
       首末页」）。不拦时浏览器按原生行为滚到当前页的顶 / 底。 */
    else if (e.key === 'Home') { if (cur !== 0) { e.preventDefault(); flip(0); } }
    else if (e.key === 'End') { if (cur !== pages.length - 1) { e.preventDefault(); flip(pages.length - 1); } }
  });

  /* 键盘翻页：切页后把焦点交给新页的标题。
     焦点原先落在 body 上：读屏器不知道换了页，Tab 也从文档最前面重新开始。
     滚轮 / 触屏翻页不走这里——鼠标用户不需要焦点跟着跑。 */
  function flip(i) {
    i = Math.max(0, Math.min(pages.length - 1, i));
    if (i === cur) return;
    show(i);
    focusPageHead();
  }

  /* 把焦点交给当前页的标题。翻页后焦点若留在旧页的控件上，旧页一隐藏
     焦点就掉到 body：读屏器不知道换了页，Tab 也从文档最前面重新开始。 */
  function focusPageHead() {
    var pg = pages[cur];
    var h = pg ? pg.querySelector('.vol-head h2, .hero h1') : null;
    if (h) focusLanding(h);
  }

  /* ---- 连续滚轮：页底续滚 = 下一页，页顶续滚 = 上一页 ----
     分页把文档切成一页一屏后，滚轮滚到页边界就「哑火」——想读下一卷
     必须改用侧栏 / 键盘 / 页脚卡，滚动这个最顺手的动作反而在页与页
     之间断掉。这里把它接回去：在边界上继续同向滚一小段（阈值 160px，
     归一成像素），就翻到相邻页——整站读起来接近一份连续长文档。

     翻页落点跟着滚动方向走，动量不断：
     - 向下翻：落到下一页顶部，残余惯性顺势滚入正文；
     - 向上翻：落到上一页**底部**（不是顶部——向上翻读的是上一页的
       结尾），残余惯性继续向上穿过上一页。

     三道闸门，防止「想滚没翻成」和「不想滚翻个不停」：
     1. 阈值 160px（按 deltaMode 归一：Firefox 按行、其余按像素）——
        滚轮一格 100–120px 不翻，两格内累计到就翻。累计跨手势存活
        （2 秒内不清）：慢速逐格滚到页底的读者，两格间隔超过手势
        窗口也能翻；超过 2 秒视为没这回事，重新计。
     2. 一次手势最多翻一页。翻页即上锁，解锁条件：事件流安静 300ms
        （触控板一次甩动的惯性尾巴能持续一两秒、每秒几十个事件，
        「翻页后冷却几百毫秒」挡不住它——冷却一过残余动量又在新页底
        凑够阈值，实测 dao→fa→shu 连翻），或反方向滚（往回读不算
        延续）。关键陷阱：惯性尾巴的大半事件发生在**页中间**（把新页
        从页顶推回页底），它们也必须推进手势时钟——只给边界事件记账，
        时钟停在翻页那帧，600ms 后尾巴第一次摸到页底就被误判成
        新手势，锁形同虚设。
     3. 翻页后冷却 600ms：手势锁之外的保险——刚翻完就甩第二下
        （事件流没安静够 300ms 不解锁，但用户可能只停了 350ms 就
        再甩），冷却保证两次翻页至少隔半秒。

     两处让位：
     - 连续视图（搜索 / ?view=all）不参与——那是单页滚动语义；
     - 事件目标在侧栏里不参与——滚轮在侧栏上滚的是目录列表，就算
       目录已滚到头链到文档，也不该带着正文翻页。

     实现细节：监听必须 passive（非 passive 的 document 级 wheel 会
     拖累整站滚轮的合成器加速），于是不能 preventDefault，拦不住本次
     事件自带的默认滚动。若同步翻页，默认滚动会落在「翻完之后」的
     文档上——新页顶再往下 dy，落点歪掉。所以翻页延到 rAF：本帧里
     默认滚动已在页边界空转（滚不动），rAF 再 instant 定位到落点；
     排队期间的后续事件用 wheelPending 挡住，不会一帧翻两次。 */
  var lastFlip = 0;      // 上次滚轮翻页的时刻（冷却计时）
  var wheelPending = 0;  // 0 = 无待翻页；1 = 待下一页；-1 = 待上一页
  var wa = { dir: 0, amt: 0, t: 0, locked: false };

  function doBoundaryFlip(dir) {
    wheelPending = 0;
    if (continuous) return;
    var target = cur + dir;
    if (target < 0 || target >= pages.length) return;
    lastFlip = Date.now();
    /* keepScroll：落点由下面的 instant 滚动决定（show 默认回页顶，
       会跟向上翻「落在上一页底部」打架） */
    show(target, { keepScroll: true });
    var h = document.documentElement;
    var top = dir > 0 ? 0 : h.scrollHeight;   // 向上翻：钳到上一页底部
    try {
      window.scrollTo({ top: top, behavior: 'instant' });
    } catch (err) {
      window.scrollTo(0, top);
    }
  }

  document.addEventListener('wheel', function (e) {
    if (continuous || wheelPending) return;
    if (e.ctrlKey) return;                                // Ctrl+滚轮 = 缩放
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;  // 横向轻扫不是翻页
    if (e.target.closest && e.target.closest('.sidebar')) return;
    var now = Date.now();
    var goingDown = e.deltaY > 0;
    /* deltaMode 归一：1 = 行（Firefox 一格 3 行），2 = 页，0 = 像素 */
    var dy = Math.abs(e.deltaY);
    if (e.deltaMode === 1) dy *= 40;
    else if (e.deltaMode === 2) dy *= document.documentElement.clientHeight;
    /* 手势时钟推进：每个事件都要记，页中间的也不例外（见上第 2 条） */
    if (!wa.dir || (goingDown ? wa.dir < 0 : wa.dir > 0)) {
      wa.dir = goingDown ? 1 : -1;
      wa.amt = 0;
      wa.locked = false;
    } else if (now - wa.t > 300) {
      wa.locked = false;                 // 事件流安静过 300ms：手势结束
      if (now - wa.t > 2000) wa.amt = 0; // 安静超 2 秒：累计也作废
    }
    wa.t = now;
    if (wa.locked) return;               // 这股手势流已经翻过一页
    var h = document.documentElement;
    var atTop = window.scrollY <= 0;
    var atBottom = window.scrollY >= h.scrollHeight - h.clientHeight - 1;
    /* 页中间不掺和：那里滚轮的语义就是页内滚动 */
    if (goingDown ? !atBottom : !atTop) return;
    var target = cur + (goingDown ? 1 : -1);
    if (target < 0 || target >= pages.length) return;
    if (now - lastFlip < 600) return;    // 冷却：翻页至少隔半秒
    wa.amt += dy;
    if (wa.amt < 160) return;
    wa.amt = 0;
    wa.locked = true;
    wheelPending = goingDown ? 1 : -1;
    requestAnimationFrame(function () { doBoundaryFlip(wheelPending); });
  }, { passive: true });

  /* ---- 触屏：页底继续上滑 = 下一页，页顶继续下滑 = 上一页 ----
     触摸滚动不发 wheel 事件，上面那套接不到手机。这里监听同一份
     「在边界上继续往页外拖」的意图，抬手时翻页。落点与滚轮一致：
     向下翻到下一页顶部，向上翻到上一页底部。

     判定：
     1. 只有手指落下时就已经在对应边界上，这次滑动才计翻页距离。
        从页中一路拖到页底、最后多带出去的一截是滚动惯性，不是
        「读完还要翻」的独立意图；到边界后抬手再滑一次才翻。
     2. 累计拖过 72px，或快速一甩（≥24px 且整段平均速度 ≥0.45px/ms）。
        慢拖给足距离，快甩不必拖满；
     3. 一次触摸最多翻一页；反向拖动清零；横向滑动（代码块 / 表格）
        不参与；双指缩放、侧栏抽屉、输入框与文字选择不参与。
     追踪器全部 passive：不阻止原生滚动与回弹，只在抬手后接管落点；
     唯一的例外是下面按需挂上的下拉刷新拦截器。 */
  var touch = {
    active: false, id: null, y: 0, sx: 0, sy: 0,
    axis: '', dir: 0, amt: 0, speed: 0, t0: 0,
    startTop: false, startBottom: false
  };

  function touchAtEdge(dir) {
    var h = document.documentElement;
    if (dir > 0) {
      /* iOS 地址栏收放时 clientHeight（布局视口）与 innerHeight（视觉视口）
         可能不一致；取较大的高度算底边，实际滚到底时一定满足。 */
      var vh = Math.max(h.clientHeight, window.innerHeight || 0);
      return window.scrollY >= h.scrollHeight - vh - 2;
    }
    return window.scrollY <= 2;
  }

  function resetTouch() {
    disarmPtrBlocker();
    touch.active = false;
    touch.id = null;
    touch.axis = '';
    touch.dir = 0;
    touch.amt = 0;
    touch.speed = 0;
    touch.t0 = 0;
  }

  /* ---- 下拉刷新拦截：页顶下拖的手势归「翻上一页」 ----
     同一个手势在浏览器眼里还是下拉刷新。pager.css 的
     overscroll-behavior-y:none 在 Chrome / Firefox / Safari 16+ 已经
     把它关掉，但微信 X5、UC、QQ 等国内内核与部分 iOS 浏览器无视该
     属性——下拖被抢去刷新页面，「翻上一页」根本轮不到执行。这里用
     preventDefault 兜底，把页顶下拖的默认滚动 / 回弹 / 刷新逐帧掐掉。

     拦截器按需安装、用完即摘（resetTouch 统一摘：touchend /
     touchcancel / 中途改双指 / 下一个 touchstart 开头的兜底）：
     - 落指时已在页顶（touchstart 装）：此时滚动还没开始，touchmove
       的 cancelable 仍为 true，本手势第一帧下拖就掐得住——这是主路径；
     - 页内滚动途中到顶仍继续下拖（touchmove 装）：覆盖「一滑到顶
       还往下拽」。Chrome 里滚动一旦开始，后续 touchmove 的 cancelable
       就是 false，preventDefault 会被忽略（只留一条控制台警告），
       但 Chrome 本来就认 overscroll-behavior，用不着这条；它是给
       「无视 CSS、且 touchmove 仍可取消」的内核准备的。
     非 passive 监听会让合成器在每个 touchmove 前等主线程，所以它只在
     可能下拖的那几帧挂着：手势第一帧是上滑（阅读滚动）或横向滑动就摘，
     回到合成器 fast path；人在页顶下拖才留着。连续视图（搜索 /
     ?view=all）下 touchstart 直接 return，页顶下拖保持浏览器默认的
     下拉刷新与回弹。

     拦截条件全部取自追踪器同帧写好的状态（document 上的监听按注册
     顺序执行，拦截器永远排在 passive 追踪器后面）：轴向已锁纵、当前
     帧在下拖、人还在页顶——横向滚动、阅读上滑、页中间的滚动都不拦。
     长按划词、拖选择柄改选区也是 touchmove 的默认行为，有选区时让路。 */
  var ptrArmed = false;
  function ptrBlocker(e) {
    if (!touch.active || touch.axis !== 'y' || touch.dir !== -1 || !touchAtEdge(-1)) return;
    if (!e.cancelable) return;            // 滚动已开始：拦不住，也别留警告
    var sel = window.getSelection && window.getSelection();
    if (sel && !sel.isCollapsed) return;
    e.preventDefault();
  }
  function armPtrBlocker() {
    if (ptrArmed) return;
    ptrArmed = true;
    document.addEventListener('touchmove', ptrBlocker, { passive: false });
  }
  function disarmPtrBlocker() {
    if (!ptrArmed) return;
    ptrArmed = false;
    document.removeEventListener('touchmove', ptrBlocker);
  }

  document.addEventListener('touchstart', function (e) {
    resetTouch();
    if (continuous || e.touches.length !== 1) return;
    if (document.body.classList.contains('drawer-open')) return;
    var t = e.target;
    if (t && t.closest && t.closest('.sidebar, input, textarea, select, [contenteditable="true"]')) return;
    var p = e.touches[0];
    touch.active = true;
    touch.id = p.identifier;
    touch.sx = p.clientX;
    touch.y = touch.sy = p.clientY;
    touch.startTop = touchAtEdge(-1);
    touch.startBottom = touchAtEdge(1);
    /* 落指即在页顶：预装拦截器。滚动还没开始，本手势第一帧下拖的
       touchmove 仍可取消，preventDefault 立刻生效 */
    if (touch.startTop) armPtrBlocker();
  }, { passive: true });

  document.addEventListener('touchmove', function (e) {
    if (!touch.active) return;
    if (continuous || e.touches.length !== 1 || e.touches[0].identifier !== touch.id) {
      resetTouch();
      return;
    }
    var p = e.touches[0];
    var now = Date.now();
    var dy = p.clientY - touch.y;
    var totalX = p.clientX - touch.sx;
    var totalY = p.clientY - touch.sy;
    touch.y = p.clientY;

    /* 轴向锁定：横向占主导的手势留给代码块 / 表格的横向滚动 */
    if (!touch.axis) {
      if (Math.abs(totalX) > 12 && Math.abs(totalX) > Math.abs(totalY)) touch.axis = 'x';
      else if (Math.abs(totalY) > 12 && Math.abs(totalY) >= Math.abs(totalX)) touch.axis = 'y';
    }
    if (touch.axis !== 'y') {
      if (touch.axis === 'x') disarmPtrBlocker();   // 横向滚动：用不着拦截器
      return;
    }

    /* 正在划选文字时不翻页 */
    var sel = window.getSelection && window.getSelection();
    if (sel && !sel.isCollapsed && String(sel).length) {
      touch.amt = 0;
      touch.speed = 0;
      touch.t0 = 0;
      return;
    }

    var dir = dy < 0 ? 1 : (dy > 0 ? -1 : 0);  // 手指上移 = 向下滚
    if (!dir) return;
    /* 拦截器跟着这一帧的方向走：上滑是阅读滚动，摘掉；下拖且人在页顶，装上 */
    if (dir > 0) disarmPtrBlocker();
    else if (touchAtEdge(-1)) armPtrBlocker();
    if (dir !== touch.dir) {
      touch.dir = dir;
      touch.amt = 0;
      touch.speed = 0;
      touch.t0 = 0;
    }
    /* 这次滑动不是从对应边界开始的：它首先是页内滚动，哪怕中途
       到达边界也不翻——避免长滑拖过页底时被当成翻页。
       当前已离开边界同样不计数。 */
    var startedAtEdge = dir > 0 ? touch.startBottom : touch.startTop;
    if (!startedAtEdge || !touchAtEdge(dir)) {
      touch.amt = 0;
      touch.speed = 0;
      touch.t0 = 0;
      return;
    }
    if (!touch.t0) touch.t0 = now;
    touch.amt += Math.abs(dy);
    touch.speed = touch.amt / Math.max(1, now - touch.t0);
  }, { passive: true });

  document.addEventListener('touchend', function (e) {
    if (!touch.active) return;
    var dir = touch.dir;
    var amt = touch.amt;
    var speed = touch.speed;
    var axis = touch.axis;
    var now = Date.now();
    resetTouch();
    if (continuous || axis !== 'y' || !dir) return;
    if (now - lastFlip < 600) return;
    if (amt < 72 && !(amt >= 24 && speed >= 0.45)) return;
    if (!touchAtEdge(dir)) return;
    var target = cur + dir;
    if (target < 0 || target >= pages.length) return;
    doBoundaryFlip(dir);
  }, { passive: true });

  document.addEventListener('touchcancel', resetTouch, { passive: true });

  /* ---- 锚点跳转落到对应页：#d05 要激活 d05 所在的那一页 ---- */
  /* byUser：由 hashchange（点链接 / 地址栏跳转）触发时，把焦点送到落点，
     读屏器才会播报「跳到了哪张卡」。首次载入不抢焦点——那会把浏览器
     恢复的滚动位置和焦点一起打乱。
     firstLoad：首载带 #（刷新 / 从外链进来）时传真——落锚走 instant。
     smooth 在这里是「刷新即滑动」的元凶：浏览器先按七页全展开的旧布局
     把视口摆到锚点的旧坐标，切页后 smooth 再拖回真实落点，两股叠加
     播成一整屏的动画（实测 #d03 刷新 5460→1467，历时一秒余）。
     用户点路标（hashchange）不传，保持 smooth——那里有「从哪来」的
     语义，动画是反馈。 */
  function openFromHash(byUser, firstLoad) {
    var id = (location.hash || '').slice(1);
    if (!id) {
      /* 链接不带 #：回到全站最上面（序页 + 文档顶），不接着上次读。
         搜索开着时先清搜索——否则过滤后的内容配上分页，会跳到一片空白。
         只是 ?view=all 的连续阅读则保持连续，不因为地址栏少了 # 就被
         切回单页模式。 */
      var searching0 = !!(window.__search && window.__search.isActive
                          && window.__search.isActive());
      if (continuous && searching0 && window.__search.clear) {
        window.__search.clear({ keepFocus: true });
      }
      /* ?view=all 的连续阅读：地址栏少了 # 就是回到文档顶，不切回单页
         模式（与 setContinuous 的 viewAll 守卫同一口径）。 */
      if (viewAll && continuous) {
        scrollTopNow();
        return;
      }
      if (!continuous || searching0) show(0);
      return;
    }
    var el = document.getElementById(id);
    if (!el) return;
    /* 搜索中点了带锚点的链接：先清搜索。搜索开着时其他页是「被过滤」
       而不是「被分页藏起来」，不清搜索就切页，跳过去的是一片空白。
       wasContinuous 必须先记下：clear() 会同步退出连续视图；若事后再读
       continuous，同卷目标会掉进「既没切页、也不重滚」的分支，清完搜索
       后目标仍在屏外。 */
    var wasContinuous = continuous;
    /* ?view=all 的连续视图没有搜索过滤：所有页本来就显示着，跳锚点只需
       滚过去，不必退出连续视图。搜索中则必须先 clear——它会还原全部块并
       同步退出连续视图，否则目标可能还被过滤着。 */
    var searching = !!(window.__search && window.__search.isActive
                       && window.__search.isActive());
    if (continuous && searching && window.__search.clear) {
      window.__search.clear({ keepFocus: true });
    }
    var sec = el.closest ? el.closest('.page[data-page]') : null;
    if (!sec) return;
    var i = pageIdxById(sec.getAttribute('data-page'));
    if (i < 0) return;
    /* 目标不在当前页（或处于连续视图）：先切页再滚过去。
       浏览器原生的锚点滚动只此一回、且发生在目标还被 hidden 挡着的
       时候——切页改变了文档流（其余页收起），必须自己重新滚一次。
       内容层无折叠，切页本身不再引起二次布局变化，一次就位。
       跨页跳转用 instant：旧 scrollY 属于另一页，新页比旧页高时浏览器
       不夹它，smooth 会从那个不相干的位置滑到落点（与 show() 同一问题）。
       同一页内的跳转保持 smooth——那里才有「从哪来」的语义。 */
    var pageChanged = i !== cur;
    /* 判据用 clear 之后的 continuous，不是 wasContinuous：?view=all 下
       清除搜索并不退出连续视图（setContinuous 的 viewAll 守卫），此时
       所有页都显示着，跳锚点只需滚过去；按 wasContinuous 判会掉进下面
       那个分支，把 URL 指定的连续视图切回单页。 */
    if (continuous && !firstLoad) {
      afterNativeAnchorScroll(function () { scrollToAnchor(el); });
    } else if (wasContinuous || pageChanged || firstLoad) {
      continuous = false;
      pendingY = null;
      cur = i;
      apply();
      afterNativeAnchorScroll(function () {
        scrollToAnchor(el, { instant: !!firstLoad || pageChanged });
      });
    } else if (byUser) {
      /* 同一页内的锚点跳转：浏览器自己会滚，但分组标题是 position:sticky，
         原生锚点滚动把目标解析成「吸住之后的位置」——点第一组却停在上一组
         附近（实测点「立场」落到 scrollY 1916，正是第二组的区间）。
         这里按元素在文档流里的自然位置自己滚一次（见 motion.js 的
         scrollToAnchor），并排在原生那次之后，让它落准。 */
      afterNativeAnchorScroll(function () { scrollToAnchor(el); });
    }
    if (byUser) focusLanding(el);
  }

  /* 把焦点送到落点，供读屏器播报。
     焦点放在落点本身（卡片 / 小节 / 卷头），读屏器会从它的标题开始念；
     若只聚焦卡内第一个按钮，念到的是「复制…链接」，读者还不知道落在哪。
     tabindex=-1 只加一次，且只影响程序聚焦，不进入 Tab 序列。

     聚焦必须不动滚动位置：focus() 即便带 preventScroll，对刚被 focus 的
     元素仍可能触发一次「把它滚进视口」，实测分组标题的落点被挪了 20px
     （scroll-margin-top 是 144，落点变成 124，读者看到标题压在吸顶条下）。
     故聚焦前后记下 scrollY，若被改动就滚回去。 */
  function focusLanding(el) {
    var target = el;
    if (!target.matches('a,button,input') && !target.hasAttribute('tabindex')) {
      target.setAttribute('tabindex', '-1');
    }
    var before = window.scrollY;
    try {
      target.focus({ preventScroll: true });
    } catch (e) {
      target.focus();
    }
    if (window.scrollY !== before) {
      window.scrollTo(0, before);
    }
  }

  window.addEventListener('hashchange', function () { openFromHash(true); });

  /* 浏览器的滚动恢复（前进 / 后退 / 刷新把 scrollY 摆回「旧布局的同一
     数值」）在分页站上必落错位：恢复值是按上次会话的文档算的，这里
     刷新后只显示一页，位置全错。设 manual 关掉它，滚动位置一律归零重读；
     首载带 # 的落位交给 openFromHash 的 instant 定锚（见上），不带 # 的
     由初始化末尾的 scrollTopNow() 显式回到文档顶——manual 是标准行为，
     不认它的内核（部分国内浏览器）也有一道兜底。 */
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';

  /* ---- 每页页脚导航：下一站（卷名 + 一句提要） ---- */
  /* 页名与提要从页内读：卷页读卷头的 h2 与「本卷问题」，序/附录用固定文案。
     直接从 DOM 读，避免构建期再写一份。 */
  function pageMeta(sec) {
    /* 序页 / 附录页用模板写好的 data-page-title。必须先读它：附录页也有
       .vol-head h2，不先读就会落进下面的卷页分支，靠「—」截断才碰巧得到
       「附录」；标题哪天没有破折号，英文标签会整个印进上一页的页脚。 */
    var dt = sec.getAttribute('data-page-title');
    if (dt) return { name: dt.trim(), sub: '' };
    var t = sec.querySelector('.vol-head h2');
    var q = sec.querySelector('.vol-q');
    if (t) {
      /* 卷名与副题分在两个元素里（.tmain / .tsub），取 .tmain 作页名；
         没有分拆时退回按「—」切。zhText：对照页里这两处印着中英两行，
         页脚只取中文那一行。 */
      var tm = sec.querySelector('.vol-head h2 .tmain');
      var name = zhText(tm || t);
      var em = name.indexOf('—');
      if (em > 0) name = name.slice(0, em).trim();
      return {
        name: name,
        sub: zhText(q)
      };
    }
    /* 没有 data-page-title 的页兜底到第一个 .gl-txt。 */
    var gl = sec.querySelector('.gl-txt');
    if (gl) return { name: gl.textContent.trim(), sub: '' };
    return { name: t('page_fallback', { n: pages.indexOf(sec) + 1 }), sub: '' };
  }
  pages.forEach(function (sec, i) {
    var foot = sec.querySelector('.page-foot');
    if (!foot) return;
    var prev = i > 0 ? pages[i - 1] : null;
    var next = i + 1 < pages.length ? pages[i + 1] : null;
    var html = '<nav class="pf-nav" aria-label="' + t('pf_nav_label') + '">';
    /* href 用 section 自身的 id（pg-…）——它一定存在；无 JS 时也能落到那一页 */
    html += prev
      ? '<a class="pf" href="#' + prev.getAttribute('data-page') + '" data-goto-page="' + prev.getAttribute('data-page') + '"><span class="pf-dir">' + t('pf_prev') + '</span><span class="pf-t">' + pageMeta(prev).name + '</span></a>'
      : '<span class="pf pf-empty"></span>';
    html += next
      ? '<a class="pf" href="#' + next.getAttribute('data-page') + '" data-goto-page="' + next.getAttribute('data-page') + '"><span class="pf-dir">' + t('pf_next') + '</span><span class="pf-t">' + pageMeta(next).name + '</span><span class="pf-s">' + pageMeta(next).sub + '</span></a>'
      : '<span class="pf pf-empty"></span>';
    html += '</nav>';
    foot.innerHTML = html;
  });
  /* 页脚导航与 Dock 翻页格的点击：滚回页首并切页（页脚卡的 href 只是无 JS 兜底） */
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('[data-goto-page]') : null;
    if (!a || a.disabled) return;
    var id = a.getAttribute('data-goto-page');
    var i = pageIdxById(id);
    if (i < 0) return;
    e.preventDefault();
    /* 与侧栏和正文锚点一样新增一条历史记录。replaceState 会让浏览器
       后退无法回到上一页；pushState 不触发 hashchange，仍需手动 show。
       锚点取 data-goto-page：页脚卡是 <a>，href 与它同值；Dock 的两格是
       <button>，没有 href。 */
    history.pushState(null, '', '#' + id);
    show(i);
    /* 用键盘（Tab 到页脚链接按回车）翻页时焦点不能掉回 body：
       与 ←/→ 翻页（flip）同一处置，把焦点交给新页的标题。 */
    focusPageHead();
  });

  /* ---- 初始页：URL 锚点 > 第一页 ----
     不带 # 的链接一律从全站最上面开始：这里不读任何「上次读到哪」的
     记录——早先会把上次的卷存进 localStorage（harness:page），下次
     打开站点直接落在那一卷。地址栏里没有锚点就是「从头看」，读者
     要接着读，点的会是带 # 的那条链接。 */
  apply();
  if (location.hash) {
    openFromHash(false, true);
  } else {
    scrollTopNow();
  }
  if (viewAll) setContinuous(true);
})();
