/* ============ 移动端目录 ============ */
var sidebar=document.getElementById('sidebar');
var menuBtn=document.getElementById('menuBtn');

function setDrawer(open,opts){
  if(!sidebar)return;
  sidebar.classList.toggle('open',open);
  document.body.classList.toggle('drawer-open',open);
  if(menuBtn){
    menuBtn.setAttribute('aria-expanded',open?'true':'false');
    menuBtn.setAttribute('aria-label',open?'关闭目录':'打开目录');
  }
  /* 打开时把焦点送进抽屉，关闭时归还给按钮——键盘用户不至于掉队 */
  if(open){
    var first=sidebar.querySelector('a,button');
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
}
