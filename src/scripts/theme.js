/* ============ 主题 ============ */
/* applyTheme 同时改 data-theme 与 theme-color meta：
   页面默认暗色（墨面）、主题只由用户的切换操作改变，浏览器工具栏色就该跟页面走——
   否则亮色系统的访客首屏是「亮色工具栏 + 墨面页面」的错配。
   meta 只有一枚、初始暗色（page.html.j2）；切亮色时改写它的 content。
   亮色色值从 CSS 变量现场读：data-theme 设好后取 --bg 的计算值
   （亮色主题的 --bg 就是亮色 meta 该用的值），单一来源在 tokens.css，
   这里不硬编码。注意 --bg 对 --bg-soft 的混色（顶栏是 88% 透明）——
   工具栏要的是实底 --bg，正是全局底色的值。
   本脚本内联在 <head> 的 <style> 之后：取 --bg 计算值要求样式表
   已解析，排在样式前 meta 改写会静默跳过（取不到值就不改）。 */
var applyTheme = (function(){
  var meta = document.querySelector('meta[name="theme-color"]');
  return function(m){
    if(m==='dark') document.documentElement.setAttribute('data-theme','dark');
    else document.documentElement.setAttribute('data-theme','light');
    if(meta){
      var col = getComputedStyle(document.documentElement)
                  .getPropertyValue('--bg').trim();
      if(col) meta.setAttribute('content', col);
    }
  };
})();
/* 首载：localStorage 里存过主题就用它；没存过一律暗色——默认态
   （2026-12-04 第九十六轮定，反转七十九轮的默认亮色），亮色系统的
   访客首屏也是墨面，主题只由按钮或 T 键改变并存进 localStorage。
   本脚本内联在 <head> 的 <style> 之后、首帧之前，存过亮色的用户
   不闪黑屏。 */
(function(){
  var m = null;
  try { m = localStorage.getItem('agent-philosophy-theme'); } catch (e) {}
  applyTheme(m === 'light' ? 'light' : 'dark');
})();
/* 主题脚本在 <head> 里执行（抢在首帧前定主题），此时主题按钮还不存在——
   绑定推迟到 DOM 就绪；本文件也兼容被放到 body 末尾的情形。 */
function bindThemeControls(){
  var btn=document.getElementById('themeBtn');
  if(!btn)return;
  /* 按钮说明下一步动作，而不是只写「切换主题」：读屏器用户据此知道
     现在是什么主题、按下去会变成什么。 */
  function syncLabel(){
    var dark=document.documentElement.getAttribute('data-theme')==='dark';
    var label=dark?t('theme_to_light'):t('theme_to_dark');
    btn.setAttribute('aria-label',label);
    btn.setAttribute('title',label+' (T)');
  }
  syncLabel();
  btn.addEventListener('click',function(){
    var m=document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark';
    applyTheme(m);
    syncLabel();
    try{localStorage.setItem('agent-philosophy-theme',m)}catch(e){}
  });
}
if(document.readyState==='loading'){
  document.addEventListener('DOMContentLoaded',bindThemeControls);
}else{
  bindThemeControls();
}
