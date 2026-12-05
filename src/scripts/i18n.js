/* ============ 界面文案与语言切换 ============ */
/* 页面在脚本之前注入 window.UI（content/ui.yaml 的对应语言）。
   t('key') 取一句；t('key', {n: 3}) 替换其中的 {n}。缺键时返回键名本身：
   页面印出一个键名比静默印空串更容易被发现。 */
function t(k, vars){
  var s=(window.UI&&window.UI[k]);
  if(s==null)return k;
  if(vars){for(var v in vars){s=s.split('{'+v+'}').join(vars[v])}}
  return s;
}
/* 语言切换：另一版的入口带上当前的查询串与锚点，读者落在同一条原则上。
   两版的锚点同名（#d03、#vol-fa、#apx-src……），hash 原样带过去即可。
   不用改写 history：点下去就是一次普通跳转。 */
function bindLangToggle(){
  /* 两处入口：顶栏的语言钮与窄屏抽屉里的那枚（[data-lang-link]） */
  var links=document.querySelectorAll('[data-lang-link]');
  if(!links.length)return;
  function sync(){
    var tail=location.search+location.hash;
    for(var i=0;i<links.length;i++){
      links[i].href=links[i].getAttribute('data-base')+tail;
    }
  }
  sync();
  window.addEventListener('hashchange',sync);
  /* 翻页用 history.pushState 改 hash，不触发 hashchange。只在 hashchange
     时同步的话，链接里会留着打开页面时的旧锚点；点击前按当前 URL 再刷
     一次，默认跳转读到的就是新 href。 */
  document.addEventListener('click', function(e){
    var a=e.target.closest ? e.target.closest('[data-lang-link]') : null;
    if(a) sync();
  }, true);
}
if(document.readyState==='loading'){
  document.addEventListener('DOMContentLoaded',bindLangToggle);
}else{
  bindLangToggle();
}
