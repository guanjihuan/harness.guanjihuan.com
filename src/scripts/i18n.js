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
/* 对照页里一个字段印着中英两行（.bi）：取中文那一行。
   复制、页脚页名这类「拿文字去用」的地方走它，免得把两行黏成一句。 */
function zhText(el){
  if(!el)return '';
  var z=el.querySelector('.bi-zh');
  return (z||el).textContent.trim();
}
/* 线上统一用目录地址：直接打开 /index.html 时，地址栏也收成 /。
   replaceState 不重新加载页面，查询串与锚点原样保留。file:// 不改：
   本地目录不会自动打开 index.html，语言切换也要显式带上文件名。 */
(function cleanIndexUrl(){
  if(!/^https?:$/.test(location.protocol))return;
  if(!/\/index\.html$/.test(location.pathname))return;
  history.replaceState(null,'',location.pathname.replace(/index\.html$/,'')
    +location.search+location.hash);
})();

/* 语言切换：下一档的入口带上当前的查询串与锚点，读者落在同一条原则上。
   三版的锚点同名（#d03、#vol-fa、#apx-src……），hash 原样带过去即可。
   不用改写 history：点下去就是一次普通跳转。 */
function bindLangToggle(){
  var links=document.querySelectorAll('[data-lang-link]');
  if(!links.length)return;
  var http=/^https?:$/.test(location.protocol);
  function sync(){
    var tail=location.search+location.hash;
    for(var i=0;i<links.length;i++){
      var base=links[i].getAttribute('data-base');
      links[i].href=base+(http?'':'index.html')+tail;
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
