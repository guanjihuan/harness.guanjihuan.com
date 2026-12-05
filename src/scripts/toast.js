/* ============ 复制提示浮层 ============ */
var toastEl=document.getElementById('toast');
var toastTimer=null;
function toast(msg){
  if(!toastEl)return;
  toastEl.textContent=msg;
  toastEl.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer=setTimeout(function(){toastEl.classList.remove('show')},1600);
}
/* 一次性把按钮标成「已复制」：复制钮是图标（无文字可换），
   改 title 提示 + 打上 .done 类让图标短促变色，状态由 toast 正文兜底播报。
   原 title 存进 data-title 再恢复：直接读 title 会在连点两次时把上一次的
   「已复制 ✓」当成原值，提示文案就此永久留在按钮上。 */
function flashCopied(el){
  if(!el)return;
  var saved=el.getAttribute('data-title');
  if(saved===null){
    saved=el.getAttribute('title')||'';
    el.setAttribute('data-title',saved);
  }
  el.setAttribute('title',t('copied'));
  el.classList.add('done');
  clearTimeout(el.__flashTimer);
  el.__flashTimer=setTimeout(function(){
    el.classList.remove('done');
    el.setAttribute('title',saved);
    el.removeAttribute('data-title');
  },1200);
}
