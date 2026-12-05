/* ============ 移动端目录 ============ */
var sidebar=document.getElementById('sidebar');
var menuBtn=document.getElementById('menuBtn');

/* 抽屉打开时，遮罩后面的内容设为 inert：它们看不见也点不到，键盘 Tab 却
   照样能走进去——焦点跑到遮罩背后，读屏用户以为还在目录里，视觉用户看到
   焦点框出现在被遮住的内容上。
   顶栏的搜索框与主题按钮不在此列：它们在遮罩之上，抽屉开着也照常可用
   （/ 快捷键仍能聚焦搜索框）。菜单按钮同样留在 Tab 序里，用来关抽屉。
   inert 自 Chrome 102 / Safari 15.5 / Firefox 112 起支持；老浏览器上
   属性被忽略，退化为现状，不影响功能。 */
var DRAWER_INERT=['.main','.skip','#backTop','.kbhint'];
function setDrawerInert(open){
  DRAWER_INERT.forEach(function(sel){
    var el=document.querySelector(sel);
    if(!el)return;
    if(open)el.setAttribute('inert','');else el.removeAttribute('inert');
  });
}

function setDrawer(open,opts){
  if(!sidebar)return;
  sidebar.classList.toggle('open',open);
  document.body.classList.toggle('drawer-open',open);
  setDrawerInert(open);
  if(menuBtn){
    menuBtn.setAttribute('aria-expanded',open?'true':'false');
    menuBtn.setAttribute('aria-label',open?t('menu_close'):t('menu_open'));
  }
  /* 打开时把焦点送进抽屉，关闭时归还给按钮——键盘用户不至于掉队 */
  if(open){
    /* 语言入口在宽于 380px 时 display:none，但仍是 DOM 里的第一个链接。
       getClientRects() 为空的元素不能 focus；找第一个真正可见的入口。 */
    var candidates=sidebar.querySelectorAll('a[href],button');
    var first=null;
    for(var i=0;i<candidates.length;i++){
      var el=candidates[i];
      if(!el.disabled&&el.getAttribute('tabindex')!=='-1'&&el.getClientRects().length){
        first=el;break;
      }
    }
    if(first)first.focus();
  }else if(!(opts&&opts.keepFocus)&&document.activeElement&&sidebar.contains(document.activeElement)){
    if(menuBtn)menuBtn.focus();
  }
}

if(menuBtn&&sidebar){
  menuBtn.addEventListener('click',function(e){
    e.stopPropagation();
    setDrawer(!sidebar.classList.contains('open'));
  });
  document.addEventListener('click',function(e){
    if(sidebar.classList.contains('open')&&!sidebar.contains(e.target))setDrawer(false);
  });
  /* 点链接时只收起抽屉，不动焦点：抢焦点会把页面滚回顶部，锚点就跳不动了 */
  sidebar.addEventListener('click',function(e){
    if(e.target.closest('a'))setDrawer(false,{keepFocus:true});
  });
  /* Esc 关闭抽屉 */
  document.addEventListener('keydown',function(e){
    if(e.key!=='Escape')return;
    if(e.isComposing||e.keyCode===229)return;
    if(sidebar.classList.contains('open'))setDrawer(false);
  });
  /* 视口变宽到桌面版式（>1020px，与 responsive.css 的断点一致）时收起抽屉：
     桌面侧栏是常驻的，open / drawer-open 两个类留着不会有人清，再把窗口
     缩回窄屏时抽屉会自己弹出来。keepFocus：菜单按钮在桌面是隐藏的，
     不必把焦点送过去。 */
  window.addEventListener('resize',function(){
    if(window.innerWidth>1020&&sidebar.classList.contains('open'))setDrawer(false,{keepFocus:true});
  },{passive:true});
}
