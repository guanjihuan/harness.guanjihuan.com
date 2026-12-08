/* ============ 动效偏好 ============ */
/* CSS 的 prefers-reduced-motion 只管得到样式；
   JS 里写死的 scrollIntoView({behavior:'smooth'}) 是「显式请求」，
   不看系统偏好——动效敏感的用户仍会看到几千像素的动画滚动。
   这里统一收口 scrollIntoView 的动效；其他滚动场景按需要选择即时或平滑。 */
var reduceMotionQuery = window.matchMedia
  ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

function motionBehavior() {
  return (reduceMotionQuery && reduceMotionQuery.matches) ? 'auto' : 'smooth';
}

function scrollToEl(el, opts) {
  if (!el) return;
  var o = opts || {};
  try {
    el.scrollIntoView({
      behavior: motionBehavior(),
      block: o.block || 'start',
      inline: 'nearest'
    });
  } catch (e) {
    el.scrollIntoView();
  }
}

/* 按元素在文档流里的自然位置滚动（sticky 安全）。
   分组标题（.group-label）是 position:sticky。吸住之后：
   - getBoundingClientRect().top 恒为吸顶位置，不再是它的起点；
   - 原生锚点滚动也按吸住后的位置解析，落点会产生偏移。

   办法是临时取消吸顶量一次真实位置：sticky 不改变元素在文档流里的
   盒子位置，取消吸顶后量到的就是它的起点。样式改动要到下一帧才
   绘制，而这里在同一个任务里就还原了，读者看不到跳动。 */
function anchorFlowTop(el) {
  if (!el) return 0;
  var cs = getComputedStyle(el);
  if (cs.position !== 'sticky') {
    return el.getBoundingClientRect().top + window.scrollY;
  }
  var prev = el.style.position;
  el.style.position = 'static';
  var top = el.getBoundingClientRect().top + window.scrollY;
  el.style.position = prev;
  return top;
}

/* sidebar.js 判定「当前小节」时也用 anchorFlowTop，两处坐标同源——
   侧栏亮的那一节与锚点落到的位置才会一致。名字只有这一个：
   早前调用方写 anchorTop、这里叫 anchorFlowTop，每滚一下就抛
   「anchorTop is not defined」，锚点跳转与侧栏高亮一起失效。 */

/* 滚到锚点目标。落点与 CSS 的 scroll-margin-top 对齐（顶栏 + 88px = 144px），
   让目标停在吸顶条之下，和浏览器原生锚点落点一致，但不受 sticky 干扰。
   opts.instant：首载定锚专用。带 # 刷新 / 打开时，浏览器先按「各页全展开」
   的旧布局把视口摆到锚点的旧坐标（实测差几千像素），pager 切页后再用
   smooth 修正，就播成一整屏一秒余的滑动动画——首载没有「从 A 到 B」
   的导航语义，一步切到位才对（2026-12-03 实测 #d03 刷新轨迹
   5460→…→1467，历时约一秒）。用户点路标的 hashchange 路径不传
   instant，保持 smooth。 */
function scrollToAnchor(el, opts) {
  if (!el) return;
  /* 目标所在页已被隐藏时（分页切换与锚点跳转撞在同一帧）rect 全是 0，
     算出来的 top 就是 0：会把读者甩到页首，而不是锚点处。量不到就不滚，
     留给切页自己的页首落位。 */
  if (!el.getClientRects().length) return;
  var o = opts || {};
  var margin = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
  var top = Math.max(0, anchorFlowTop(el) - margin);
  try {
    window.scrollTo({ top: top, behavior: o.instant ? 'instant' : motionBehavior() });
  } catch (e) {
    window.scrollTo(0, top);
  }
}

/* 浏览器在 hashchange 的默认动作里会自己再滚一次锚点，
   而且 html{scroll-behavior:smooth} 让那次原生滚动也是动画——
   它在监听器之后启动，会把我们的滚动取消掉（实测落点因此差 20px）。
   把自己的滚动排到下一帧，就排在原生那次之后，原生动画被取消，
   落点由我们说了算。 */
function afterNativeAnchorScroll(fn) {
  requestAnimationFrame(function () {
    requestAnimationFrame(fn);
  });
}

/* 说明：本文件里 scrollToAnchor 只有上面一个定义。
   早前曾并存过一个旧版（用「吸顶元素后面那个兄弟节点的位置」估算落点），
   后定义的会覆盖先定义的，旧版实际生效、落点因此差一个下外边距。
   两个同名定义已经合并到这里，勿再追加第二个。 */
