/* ============ 搜索 ============ */
var searchInput=document.getElementById('searchInput');
var searchBox=document.getElementById('searchBox');
var searchToggle=document.getElementById('searchToggle');
var sClear=document.getElementById('sClear');
var noHit=document.getElementById('noHit');
var sRes=document.getElementById('sRes');
var searchTimer=null;
/* 命中导航状态：navList = 本次搜索的命中单元（与「匹配 N 项」同一批
   countHit 收集、同一套去重键，所以个数与计数天然一致），navCur =
   当前停的那处（-1 = 还没跳过，pill 显示「匹配 N 项」）。 */
var navList=[];
var navCur=-1;

/* ≤860px 时输入框收在图标按钮后面。面板是否打开由 is-open 控制，
   不能再用 :focus-within：点击页面后输入框失焦，面板会突然收起，
   清除按钮和命中计数也跟着消失。 */
var searchNarrowMQ=window.matchMedia?window.matchMedia('(max-width: 860px)'):null;
function isNarrowSearch(){
  return searchNarrowMQ?searchNarrowMQ.matches:window.innerWidth<=860;
}
function setSearchOpen(open,opts){
  if(!searchBox||!searchInput)return;
  open=!!open;
  var narrow=isNarrowSearch();
  var expanded=narrow&&open;
  searchBox.classList.toggle('is-open',expanded);
  if(searchToggle){
    searchToggle.setAttribute('aria-expanded',expanded?'true':'false');
    var label=t(expanded?'search_close':'search_open');
    searchToggle.setAttribute('aria-label',label);
    searchToggle.title=label;
  }
  if(open){
    if(narrow&&typeof sidebar!=='undefined'&&sidebar&&sidebar.classList.contains('open')
       &&typeof setDrawer==='function'){
      setDrawer(false,{keepFocus:true});
    }
    if(!(opts&&opts.keepFocus))searchInput.focus();
  }else if(document.activeElement===searchInput){
    searchInput.blur();
    if(!(opts&&opts.keepFocus)&&searchToggle)searchToggle.focus();
  }
}
function focusSearchInput(){
  setSearchOpen(true);
}
if(searchToggle){
  searchToggle.addEventListener('click',function(){
    setSearchOpen(!searchBox.classList.contains('is-open'));
  });
}
document.addEventListener('click',function(e){
  if(!isNarrowSearch()||!searchBox.classList.contains('is-open'))return;
  if(!searchBox.contains(e.target))setSearchOpen(false);
});
/* 跨过断点时收起浮层，并清掉按钮上残留的展开状态。 */
function syncSearchMode(){
  setSearchOpen(false,{keepFocus:true});
}
if(searchNarrowMQ){
  if(searchNarrowMQ.addEventListener)searchNarrowMQ.addEventListener('change',syncSearchMode);
  else if(searchNarrowMQ.addListener)searchNarrowMQ.addListener(syncSearchMode);
}

/* 窄屏放不下长占位文字，显示成半截；按视口宽度换成短的 */
var PH_LONG=t('search_placeholder'), PH_SHORT=t('search_placeholder_short');
function syncPlaceholder(){
  if(!searchInput)return;
  searchInput.placeholder=window.innerWidth<=640?PH_SHORT:PH_LONG;
}
syncPlaceholder();
window.addEventListener('resize',syncPlaceholder,{passive:true});

/* 可独立判定“命中”的块：原则卡、金句、术语、提示词、依据、导语块、首屏。
   .how-card（读法三卡）与 .vrow（五卷地图行）也是各自独立的版面块：
   早先不在选择器里，搜「顺序通读」「第N问」这类只在它们身上出现的词
   会误报“没有匹配”。 */
/* 注：.plan-card 在原则卡内部，随所属卡一起显隐，不单独判定 */
var CARD_SEL='.card, .qcard, .term, .pl-item, .banner, .ref-item, .hero, .how-card, .vrow';
/* 原则总表的每一行单独判定命中，避免整卷的行全部亮起 */
var ROW_SEL='.idx-row';
/* 卷级文字块：卷描述 / 本卷逻辑 / 卷末交接 / 卷头问题与副题。
   它们不在卡片里，却同样是页面上真实存在的文字——
   以前搜不到（还会误报“没有匹配的内容”），现在算命中，并保留所在的卷。 */
var VOLTEXT_SEL='.vol-desc, .vol-logic, .vol-handoff, .vol-q, .tsub';
/* 不属于任何卡片、却各占一个版面的说明块：序章的公理 / 导读 / 尾注，
   以及附D 的经验条目说明 .ref-note。不把它们算作命中，章节会被隐藏、
   标题下面只剩孤儿正文。
   （.howto-note 曾在此列，第八十七轮随内容层整块删除。） */
var PROSE_SEL='.axioms, .chain-lead, .chain-note, .ref-note';
/* 从属小标题：附录里按卷分段的 .grp-h、总表里的组标题 .idx-ghead。
   它们自身不参与命中判定，但**随内容显隐**——后面跟着的内容全被过滤时
   它们必须跟着藏，否则页面剩一排指向空的标题（孤儿标题）。 */
var SUBHEAD_SEL='.grp-h, .idx-ghead';
/* 附录四组的容器：.quotes / .terms / .prompts / .refs 包着各自的卡片，
   组内卡片全被过滤时空容器还占着 gap 与 margin，同样要跟着藏 */
var WRAP_SEL='.quotes, .terms, .prompts, .refs';

/* 索引：首次搜索时建一次，之后复用。
   每次按键都重新读全站 textContent 是输入卡顿的主因。 */
var idx=null;
/* 每轮搜索只补一次跨节点高亮；第二轮全局预算仍处理普通文本节点。 */
var crossPassed=new WeakSet();

/* 命中单元的唯一键。
   有 DOM id 的用 id（原则卡 d01、术语 term-x、首屏 hero）——
   原则总表行的键也是它的 href 目标（d01），两者天然合并成「一条原则」。
   没有 id 的（金句卡、提示词条目、依据条目、导语块）必须用各自独立的序号：
   早先一律用 className 当键，而 16 张金句卡的 className 全是 qcard，
   于是只有第一张被计数，其余全被去重逻辑吞掉——「匹配 N 项」长期少报。 */
function keyOf(el,prefix,n){
  return el.id ? el.id : prefix+'#'+n;
}

function buildIndex(){
  var blocks=[],rows=[],volTexts=[];
  document.querySelectorAll(CARD_SEL).forEach(function(el){
    blocks.push({el:el,text:(el.textContent||'').toLowerCase(),
                 key:keyOf(el,'blk',blocks.length)});
  });
  document.querySelectorAll(ROW_SEL).forEach(function(el){
    rows.push({el:el,text:(el.textContent||'').toLowerCase(),
               key:(el.getAttribute('href')||'').slice(1)||('row#'+rows.length)});
  });
  document.querySelectorAll(VOLTEXT_SEL).forEach(function(el){
    volTexts.push({el:el,text:(el.textContent||'').toLowerCase(),
                   key:keyOf(el,'vt',volTexts.length)});
  });
  var prose=[];
  document.querySelectorAll(PROSE_SEL).forEach(function(el){
    prose.push({el:el,text:(el.textContent||'').toLowerCase(),
                key:keyOf(el,'pr',prose.length)});
  });
  idx={blocks:blocks,rows:rows,volTexts:volTexts,prose:prose};
}

searchInput.addEventListener('input',function(){
  clearTimeout(searchTimer);
  searchTimer=setTimeout(function(){
    searchTimer=null;
    doSearch(searchInput.value.trim());
  },180);
});
/* 回车和步进可能比 180ms 防抖先到。先执行当前输入，避免拿着上一轮
   navList 跳到旧结果。 */
function flushPendingSearch(){
  if(searchTimer===null)return;
  clearTimeout(searchTimer);
  searchTimer=null;
  doSearch(searchInput.value.trim());
}
searchInput.addEventListener('keydown',function(e){
  if(e.key==='Escape'){
    /* 这里先清搜索并失焦；若抽屉开着，顺手关掉并把焦点还给菜单按钮，
       否则 blur 之后焦点落在 body，键盘用户会失去位置。
       事件继续冒泡：nav.js 的 Esc 仍会执行（此时抽屉已关，成为空操作）。 */
    clearSearch();
    if(isNarrowSearch())setSearchOpen(false);
    else searchInput.blur();
    if(typeof sidebar!=='undefined' && sidebar && sidebar.classList.contains('open')
       && typeof setDrawer==='function'){
      setDrawer(false);
      if(typeof menuBtn!=='undefined' && menuBtn)menuBtn.focus();
    }
  }
  /* 上一个 / 下一个：Enter/↓ 与 Shift+Enter/↑ 都要走导航。
     Shift+Enter 必须判在 Enter 之前——「Enter」不带修饰判定的话
     会连 Shift+Enter 一起吞掉（分支顺序错了，Shift+Enter 永远是
     下一个）。
     isComposing：输入法组词里的回车是「选词」，方向键在候选框里
     是「选候选」——都不是导航意图，抢了会打断打字。 */
  if(e.isComposing||e.keyCode===229)return;
  if(e.key==='Enter'&&e.shiftKey){e.preventDefault();navStep(-1)}
  else if(e.key==='ArrowUp'){e.preventDefault();navStep(-1)}
  else if(e.key==='ArrowDown'||e.key==='Enter'){e.preventDefault();navStep(1)}
});
/* 搜索框里的 ✕ */
if(sClear)sClear.addEventListener('click',function(){clearSearch();focusSearchInput()});
/* 无结果面板里的「清除搜索」 */
var noHitClear=document.getElementById('noHitClear');
if(noHitClear)noHitClear.addEventListener('click',function(){clearSearch()});
/* Esc 全局可清空（不抢其他控件的 Esc；输入法取消组词的 Esc 不算）。
   keepFocus：Esc 的语义是「取消」，不该把焦点挪进搜索框。 */
document.addEventListener('keydown',function(e){
  if(e.key!=='Escape')return;
  if(e.isComposing||e.keyCode===229)return;
  if(document.activeElement===searchInput)return;
  if(searchInput.value){clearSearch({keepFocus:true})}
});
document.addEventListener('keydown',function(e){
  var ae=document.activeElement;
  var inField=ae&&(['INPUT','TEXTAREA','SELECT'].includes(ae.tagName));
  /* isComposing：中文输入法组词中的按键不是快捷键意图 */
  if(e.isComposing||e.keyCode===229)return;
  /* 可编辑区域里不抢键：T 键是内容的一部分 */
  if(ae&&ae.isContentEditable)return;
  if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!inField){e.preventDefault();focusSearchInput()}
  if((e.key==='t'||e.key==='T')&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!inField){document.getElementById('themeBtn').click()}
});

function clearSearch(opts){
  /* 取消还在排队的防抖搜索：刚敲完就按 Esc，180ms 后那次 doSearch('')
     会把整套还原再做一遍（全量恢复 display + 退出连续视图 + 一次合成滚动）。 */
  if(searchTimer!==null){
    clearTimeout(searchTimer);
    searchTimer=null;
  }
  searchInput.value='';
  /* doSearch('') 在恢复全部内容之后自行退出连续视图并回到原页页首；
     这里不要再提前退一次（那时版面还是过滤后的）。 */
  doSearch('');
  if(!(opts&&opts.keepFocus))focusSearchInput();
}
/* 供 pager.js 在跨页锚点跳转前判断 / 清除搜索。
   isActive 看输入框而不是某个内部标志：防抖还没触发时也算搜索中，
   此时跳锚点同样要先取消排队中的搜索并还原内容。 */
window.__search={
  clear:clearSearch,
  isActive:function(){return !!searchInput.value.trim();}
};

/* 打印要的是全文（页脚写着「全文可打印或存为 PDF」）。过滤是靠内联
   style.display 做的，打印样式表管不到——内联样式压过一切规则——带着
   过滤状态打印，纸面上就是一本被搜残的书，「没有匹配的内容」面板也会
   印上去。打印前清掉，打完把原词恢复回去。 */
var printQuery=null;
function printEnter(){
  var q=searchInput.value.trim();
  if(!q||printQuery!==null)return;
  printQuery=q;
  clearSearch({keepFocus:true});
}
function printExit(){
  if(printQuery===null)return;
  var q=printQuery;
  printQuery=null;
  searchInput.value=q;
  doSearch(q);
}
/* 两个入口都挂，且都幂等：beforeprint / afterprint 是标准事件；个别内核
   不派发它们，matchMedia('print') 的变化是通用的兜底。重复触发由
   printQuery 这个「正在打印」标记挡住（先进来的那个已经把词存好了）。 */
window.addEventListener('beforeprint',printEnter);
window.addEventListener('afterprint',printExit);
if(window.matchMedia){
  var printMQ=window.matchMedia('print');
  var onPrintMQ=function(mq){if(mq.matches)printEnter();else printExit()};
  if(printMQ.addEventListener)printMQ.addEventListener('change',onPrintMQ);
  else if(printMQ.addListener)printMQ.addListener(onPrintMQ);
}

/* ---- 命中导航 ---- */
/* pill 里的两个步进按钮：innerHTML 每次搜索都重建，点击委托到容器——
   逐按钮挂监听会随搜索次数越挂越多。
   点击后焦点回搜索框：导航是「边搜边翻」，焦点留在输入框
   才能接着按 ↓/↑ 或继续改词。 */
if(sRes){
  sRes.addEventListener('click',function(e){
    var b=e.target.closest('button');
    if(!b)return;
    if(b.classList.contains('sp'))navStep(-1);
    else if(b.classList.contains('sn'))navStep(1);
    focusSearchInput();
  });
}

/* 跳到命中列表的第 i 个（dir：+1 下一个 / -1 上一个）。
   到头就循环：搜「验证」几十处命中时，按住 ↓ 应能一路翻完，
   「到尾了要回头改按 ↑」是打断。只有一处命中时原地不动。 */
function navStep(dir){
  flushPendingSearch();
  if(!navList.length)return;
  var i=navCur+dir;
  if(i>=navList.length)i=0;
  if(i<0)i=navList.length-1;
  navCur=i;
  gotoNav(navList[i]);
}
/* 落到某个命中单元：滚过去、把「当前」标记点亮、更新 pill。
   marks = 该单元内本次高亮的所有 mark（有预算上限，可能一处都没标上，
   那就退到单元本身当落点）。 */
function gotoNav(item){
  if(!item||!item.el)return;
  /* 全站只保留一个「当前」：先清旧的，再点亮新的。
     mark[data-cur] 是比普通高亮更深一档的金——「正在看的这一处」。 */
  document.querySelectorAll('mark[data-hl][data-cur]').forEach(function(m){m.removeAttribute('data-cur')});
  var marks=(item.marks||[]).filter(function(m){return m.isConnected});
  var m=marks.length?marks[0]:null;
  if(m)m.setAttribute('data-cur','1');
  scrollToEl(m||item.el,{block:'center'});
  updatePill();
}
/* pill：N 项命中 + 当前位置 + 两个步进按钮。
   没跳过时（navCur=-1）显示「N 项」，跳过之后显示「i / N」。 */
function updatePill(){
  if(!sRes)return;
  var n=navList.length;
  if(!n){sRes.innerHTML='';sRes.classList.remove('show');return}
  var pos=(navCur>=0)?(navCur+1)+' / '+n:t(n===1?'hits_one':'hits',{n:n});
  sRes.innerHTML='<button class="sp" type="button" title="'+t('hit_prev')+'" aria-label="'+t('hit_prev_label')+'">↑</button>'
    +'<span class="sc">'+pos+'</span>'
    +'<button class="sn" type="button" title="'+t('hit_next')+'" aria-label="'+t('hit_next_label')+'">↓</button>';
  sRes.classList.add('show');
}

/* 侧栏跟着搜索结果变暗：目标已被过滤掉的条目不再是有效入口。
   用内联 style 判断（搜索就是靠 style.display 过滤的），不读 computedStyle，
   免得每次按键都触发一次强制样式计算。
   卷标题（.nav-volhead）也算入口：它指向卷首，整卷被过滤掉时同样变暗。
   变暗的同时标 inert：目标已被过滤，点过去什么也看不到，键盘却照样能
   Tab 到这些死链接上。inert 让它们退出 Tab 序列与无障碍树（nav.js 的
   抽屉已经用过同一个属性）。 */
function syncSidebar(){
  var links=document.querySelectorAll('.nav-group li a,.nav-volhead');
  for(var i=0;i<links.length;i++){
    var a=links[i];
    var href=a.getAttribute('href')||'';
    if(href.charAt(0)!=='#')continue;
    var el=document.getElementById(href.slice(1));
    var off=!!el&&el.style.display==='none';
    a.classList.toggle('dim',off);
    if(off)a.setAttribute('inert','');else a.removeAttribute('inert');
  }
}
function setQuery(q){
  if(searchBox)searchBox.classList.toggle('has-q',!!q);
}

/* 清掉上一次的高亮：只清自己插入的 mark，别把内容里合法的 <mark> 抹平 */
function clearHighlights(){
  document.querySelectorAll('mark[data-hl]').forEach(function(m){
    var p=m.parentNode;
    p.replaceChild(document.createTextNode(m.textContent),m);
    p.normalize();
  });
}

function doSearch(q){
  clearHighlights();
  crossPassed=new WeakSet();
  /* 新一轮搜索重置导航：列表重建、游标归位（Enter 从第一个开始） */
  navList=[];
  navCur=-1;
  setQuery(q);
  /* 有词时先切连续视图，highlight 才看得到其他页。空词的退出放在
     本函数末尾：必须先还原 display、藏起 noHit，再算回退位置——
     早先先退出连续视图、后恢复内容，浏览器滚动锚定的是过滤后的空版面，
     内容一恢复就把读者拽到文档最底部（实测清除后直达最大 scrollY）。 */
  if(q && window.__pager)window.__pager.setContinuous(true,true);
  if(!idx)buildIndex();

  var cards=document.querySelectorAll(CARD_SEL);
  var rows=document.querySelectorAll(ROW_SEL);
  var idxVols=document.querySelectorAll('.idx-vol');
  var volHeads=document.querySelectorAll('.volume');
  var groups=document.querySelectorAll('.group-label');
  /* 首屏不是「序章散块」：它本身就是一段完整内容，命中时要留着并高亮。
     以前它不在任何选择器里，于是每次搜索都被整块隐藏——
     搜「AI 员工」时，首屏那句「把智能体当作 AI 员工来管理」直接消失，
     搜「管理原则与实践」甚至报「没有匹配的内容」（那正是首屏的副标题）。
     现在首屏按 .hero 进 CARD_SEL，与其他块同样判定。
     #index 也在这里：总表整段没有命中时它该跟着收起来，
     否则侧栏里「原则总表」这一条永远亮着，指向一个空壳。 */
  var heroSec=document.querySelectorAll('#volmap, #howto, #index');

  if(!q){
    cards.forEach(function(p){p.style.display=''});
    rows.forEach(function(p){p.style.display=''});
    idxVols.forEach(function(p){p.style.display=''});
    volHeads.forEach(function(v){v.style.display=''});
    groups.forEach(function(g){g.style.display=''});
    heroSec.forEach(function(s){s.style.display=''});
    document.querySelectorAll(PROSE_SEL).forEach(function(e){e.style.display=''});
    document.querySelectorAll(SUBHEAD_SEL).forEach(function(e){e.style.display=''});
    document.querySelectorAll(WRAP_SEL).forEach(function(e){e.style.display=''});
    document.querySelectorAll(VOLTEXT_SEL).forEach(function(e){e.style.display=''});
    noHit.style.display='none';
    sRes.innerHTML='';
    sRes.classList.remove('show');
    /* 版面恢复之后再退出连续视图：此时 pg.getBoundingClientRect()
       反映的是完整内容，回退落点才是当前页页首。 */
    if(window.__pager)window.__pager.setContinuous(false);
    syncSidebar();
    return;
  }

  var qq=q.toLowerCase();
  var any=false;
  /* 计数口径：按「命中单元」去重，不做跨块相加——
     一条原则常常同时命中卡片与总表行，两个视图各算一次会虚报。
     键来自 buildIndex 的 key：有 DOM id 的用 id（卡片 d01 ↔ 总表行 d01
     自动合并成「一条原则」），没有 id 的用各自独立的序号。
     navMap 同时收集各命中单元的 DOM 位置（el）——导航列表与计数
     同源，pill 里的「i / N」与「匹配 N 项」永远同一个 N。 */
  var hitSet={};
  var navMap={};   // key -> {el: 命中单元的 DOM 节点, marks: [mark…]}
  function countHit(key,el){
    if(key&&hitSet[key])return;
    if(key){hitSet[key]=true;navMap[key]={el:el||null,marks:[]}}
  }
  /* 高亮预算：全站高亮节点上限，避免长词把 DOM 撑爆。
     不做单一池子按 DOM 顺序扣——那样排在文档前面的卡把预算吃光，
     总表行一行都亮不了（搜「的」：106 项命中，17 行总表 10 行无高亮）。
     也做不进单一「先卡后行」的两段池——卡内部同样是按 DOM 顺序，
     趋势篇的 t 卡仍会排在队尾吃零。
     改为**每块保底 + 全局封顶**：每个命中块先用保底额度标前 PER_BLOCK
     处（这段不占全局预算；保底总量 = PER_BLOCK × 命中块数，随条数走），
     超出保底的部分才从全局预算扣，扣完为止。预算耗尽后每个后来的块
     至少各亮 PER_BLOCK 处，不会出现「命中却一处不亮」。
     两段调用不会重复标：markNode 把文本节点换成 mark 片段后，
     第二次 TreeWalker 看到的已不是文本节点。 */
  var BUDGET=400;
  var PER_BLOCK=3;
  var budget=BUDGET;

  idx.blocks.forEach(function(b){
    var hit=b.text.indexOf(qq)>=0;
    b.el.style.display=hit?'':'none';
    if(hit){
      any=true;
      countHit(b.key,b.el);
      /* 两段式：先用「保底额度」标前 PER_BLOCK 处（有硬上限、永不枯竭），
         再从全局预算把该块其余命中标完。预算耗尽后，后来的块
         至少各亮 PER_BLOCK 处，不会出现「命中却一处不亮」。 */
      highlight(b.el,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(b.el,qq,budget);
    }
  });

  /* 原则总表：逐行判定，行内命中即保留该行（同样先保底后补足）。
     卡片与总表行同一键（id）——总表行后判，键已存在时 navMap 里
     保留先到的卡片位置（卡片标题比总表行更适合当落点）。 */
  idx.rows.forEach(function(r){
    var hit=r.text.indexOf(qq)>=0;
    r.el.style.display=hit?'':'none';
    if(hit){
      any=true;
      countHit(r.key,r.el);
      highlight(r.el,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(r.el,qq,budget);
    }
  });
  idxVols.forEach(function(vol,vi){
    var rows_=vol.querySelectorAll(ROW_SEL);
    var anyRow=false;
    rows_.forEach(function(r){if(r.style.display!=='none')anyRow=true});
    var head=vol.querySelector('.idx-h');
    var headHit=!!head && head.textContent.toLowerCase().indexOf(qq)>=0;
    vol.style.display=(anyRow||headHit)?'':'none';
    if(headHit){
      /* 卷头自身命中也是一处结果：只把 idx-vol 留着而不计数，会出现
         any=false、「没有匹配」与屏幕上的卷头同时存在。 */
      any=true;
      countHit(keyOf(head,'idxh',vi),head);
      highlight(head,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(head,qq,budget);
    }
    if(anyRow)any=true;
  });

  /* 序章三个 section：有任意可见子块即保留（标题在 section 外的 group-label 里，
     由下面的 group-label 逻辑统一管；section 只随内容显隐） */
  var proseHitSections={};
  idx.prose.forEach(function(pr){
    if(pr.text.indexOf(qq)>=0){
      any=true;
      countHit(pr.key,pr.el);
      highlight(pr.el,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(pr.el,qq,budget);
      pr.el.style.display='';
      /* 归属要落到真正承载这块散块的 section（#volmap / #howto / #index），
         不是外层的 <section class="page">——那记下的是 pg-hero，
         永远对不上下面 heroSec 的三个 id。于是命中「公理」这类只在
         .axioms 里出现的散块时：命中数照报、散块也照高亮，
         可承载它的 #volmap 仍被判为「没命中」而整段隐藏——
         读者看到「匹配 3 处」，屏幕上却一处都找不到。 */
      var sec=pr.el.closest?pr.el.closest('#volmap,#howto,#index'):null;
      if(sec)proseHitSections[sec.id]=true;
    }else{
      pr.el.style.display='none';
    }
  });
  heroSec.forEach(function(s){
    /* 自己的 group-label 命中、本节的散块命中、或有可见子块，才保住整个 section
       （prose 命中按 section 归属：#volmap 的公理命中不该把空空如也的 #howto 也留着） */
    var label=s.querySelector('.group-label');
    var labelHit=label?label.textContent.toLowerCase().indexOf(qq)>=0:false;
    var kidVisible=false;
    /* 散块也算「子块」：序章三节里的散块（.axioms/.chain-lead/.chain-note）
       不是卡片也不是总表行，只看 CARD_SEL/ROW_SEL 会漏掉它们——
       上面的 proseHitSections 负责精确归属，这一条兜底：
       散块可见 ⇒ 承载它的 section 该留着。 */
    s.querySelectorAll(CARD_SEL+','+ROW_SEL+','+PROSE_SEL+',.idx-vol').forEach(function(c){
      if(c.style.display!=='none')kidVisible=true;
    });
    var hit=labelHit||proseHitSections[s.id]||kidVisible;
    s.style.display=hit?'':'none';
    if(hit)any=true;
  });

  /* 卷级文字块：命中就高亮，并保住所在的卷（卷本身不隐藏） */
  var volHit={};
  idx.volTexts.forEach(function(v){
    if(v.text.indexOf(qq)>=0){
      any=true;countHit(v.key,v.el);
      highlight(v.el,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(v.el,qq,budget);
      var vol=v.el.closest?v.el.closest('.volume'):null;
      /* 卷末交接（.vol-handoff）不在 .volume 里，是 section.page 的直接子元素：
         closest('.volume') 取不到，卷头会被判为「无命中」而隐藏，
         屏幕上只剩一段交接语。改从所在页里找卷头。 */
      if(!vol&&v.el.closest){
        var pg=v.el.closest('.page');
        vol=pg?pg.querySelector('.volume'):null;
      }
      if(vol)volHit[vol.id]=true;
    }
  });


  /* group-label 自身文本命中，或其后有可见条目（卡片 / 总表行 / 序章散块）才显示。
     自身命中也要计入 any / navMap 并高亮，否则会出现「没有匹配」面板与
     仍留在屏幕上的组描述并存。 */
  groups.forEach(function(g,gi){
    var ownHit=g.textContent.toLowerCase().indexOf(qq)>=0;
    var vis=ownHit;
    if(ownHit){
      any=true;
      countHit(keyOf(g,'gl',gi),g);
      highlight(g,qq,PER_BLOCK);
      if(budget>0)budget-=highlight(g,qq,budget);
    }
    if(!vis){
      var sib=g.nextElementSibling;
      while(sib&&!sib.classList.contains('group-label')&&!sib.classList.contains('volume')){
        if(sib.matches&&sib.matches(CARD_SEL+','+ROW_SEL+','+PROSE_SEL)&&sib.style.display!=='none'){vis=true;break}
        /* 条目常包在 .cards / .howto-cards / .volmap-rows 等容器里：
           看容器内部有没有未被过滤的命中块。统一走选择器，新增块类型
           时不必再维护一份 :not([style*="none"]) 硬编码清单。 */
        if(sib.querySelector){
          var inner=sib.querySelectorAll(CARD_SEL+','+ROW_SEL+','+PROSE_SEL);
          for(var k=0;k<inner.length;k++){
            if(inner[k].style.display!=='none'){vis=true;break}
          }
          if(vis)break;
        }
        sib=sib.nextElementSibling;
      }
    }
    g.style.display=vis?'':'none';
  });

  /* 卷头：卷内还有可见条目、可见组标题（组描述自身命中时没有卡片）、
     或卷级文字命中，才保留 */
  volHeads.forEach(function(v){
    var has=false;
    v.querySelectorAll(CARD_SEL+','+ROW_SEL).forEach(function(c){if(c.style.display!=='none')has=true});
    if(volHit[v.id])has=true;
    var pgSec=v.closest?v.closest('.page'):null;
    if(pgSec){
      pgSec.querySelectorAll('.group-label').forEach(function(g){
        if(g.style.display!=='none')has=true;
      });
    }
    v.style.display=has?'':'none';
  });

  /* 卷末交接（.vol-handoff）是 section.page 的直接子元素，不在 .volume 里：
     卷头被过滤掉时它不会跟着藏，整卷就只剩一段「交给下一卷的是……」悬在
     页面上。卷头留着时它照常留着（与卷描述同一口径）；自己命中也留着。 */
  document.querySelectorAll('.vol-handoff').forEach(function(h){
    var pg=h.closest('.page');
    var vol=pg?pg.querySelector('.volume'):null;
    var own=h.textContent.toLowerCase().indexOf(qq)>=0;
    h.style.display=(own||(vol&&vol.style.display!=='none'))?'':'none';
  });

  /* 从属小标题与容器：它们自己不判定命中，只随内容显隐——
     到这里所有命中单元的显隐已定，看它们身后（或包裹）的内容即可。
     .grp-h 只管同容器的后续兄弟（直到下一个 .grp-h 或容器结束）；
     .idx-ghead 同理（直到下一个 .idx-ghead）；.quotes/.terms/.prompts/.refs
     包着各自的卡片，容器内一张卡都不剩就整个藏掉。
     不这样做的后果：搜「Token」时附A 留下 7 个没有任何卡片的
     「目标」式小标题，总表留下 13 个空组标题。 */
  document.querySelectorAll('.quotes .grp-h, .terms .grp-h').forEach(function(h){
    var vis=false;
    var sib=h.nextElementSibling;
    while(sib&&!sib.classList.contains('grp-h')){
      if(sib.matches&&sib.matches('.qcard,.term')&&sib.style.display!=='none'){vis=true;break}
      sib=sib.nextElementSibling;
    }
    h.style.display=vis?'':'none';
  });
  document.querySelectorAll('.idx-vol .idx-ghead').forEach(function(h){
    var vis=false;
    var sib=h.nextElementSibling;
    while(sib&&!sib.classList.contains('idx-ghead')){
      if(sib.matches&&sib.matches(ROW_SEL)&&sib.style.display!=='none'){vis=true;break}
      sib=sib.nextElementSibling;
    }
    h.style.display=vis?'':'none';
  });
  document.querySelectorAll(WRAP_SEL).forEach(function(w){
    var vis=false;
    w.querySelectorAll('.qcard,.term,.pl-item,.ref-item,.ref-note').forEach(function(c){
      if(c.style.display!=='none')vis=true;
    });
    w.style.display=vis?'':'none';
  });

  syncSidebar();

  noHit.style.display=any?'none':'block';
  /* 第一次进入连续视图时，回到进入搜索前那一页的页首，不保留页内偏移；
     否则前面的页展开后会把同一 scrollY 推到另一卷去。
     无结果时不锚定：下面要把 noHit 滚到眼前。 */
  if(window.__pager)window.__pager.anchorSearch(any);
  if(!any){
    /* 一条都没命中时，把「没有匹配的内容」带到眼前——此时它是页面上唯一可见的东西 */
    var r=noHit.getBoundingClientRect();
    if(r.top>window.innerHeight||r.bottom<0){
      scrollToEl(noHit,{block:'center'});
    }
  }
  if(any){
    /* 导航列表按命中单元的文档顺序排：从上往下翻页时，↑/↓ 的移动
       方向与页面内容的物理顺序一致。navMap 无序（对象键），按 el 在
       文档里的位置排序；无 el 的键（防御性，正常都有）排最后。 */
    navList=Object.keys(navMap).map(function(k){return navMap[k]})
      .filter(function(it){return it.el})
      .sort(function(a,b){
        var pa=a.el.compareDocumentPosition(b.el);
        return (pa&Node.DOCUMENT_POSITION_FOLLOWING)?-1:1;
      });
    /* marks 在高亮之后统一收：每个命中单元里属于它的 mark[data-hl]。
       高亮有预算上限，单元可能一处都没标上——落点退到单元本身。 */
    navList.forEach(function(it){
      it.marks=[].slice.call(it.el.querySelectorAll('mark[data-hl]'));
    });
    updatePill();
  }else{
    navList=[];
    updatePill();
    sRes.innerHTML=t('no_hit_title');
    sRes.classList.add('show');
  }
}

/* 高亮：把块内所有匹配都标出来（原来每个文本节点只标第一处，
   同一个词在一张卡里出现多次时只亮一个，读者会以为只有一处命中）。
   返回本次实际高亮的节点数，供预算控制。
   先收集后替换：替换会改变 DOM，遍历与替换必须分成两轮，
   否则 TreeWalker 会在被替换的片段里继续打转。 */
function highlight(root,q,budget){
  if(budget<=0)return 0;
  var walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null);
  var nodes=[];var n;
  while(n=walker.nextNode()){
    if(n.parentNode.closest('.copy'))continue;
    if(n.parentNode.tagName==='SCRIPT'||n.parentNode.tagName==='STYLE')continue;
    /* 已经是高亮（上一轮的两段式已处理过）：mark 里的文字节点就是
       q 本身，再走一遍会 mark 套 mark——必须跳过。 */
    if(n.parentNode.closest('mark[data-hl]'))continue;
    /* 藏起来的子树（分页模式下不可见的页 / 被本次搜索过滤掉的兄弟块）
       不标也不占预算：用户根本看不见，标了是白烧预算。
       不跳过的后果：预算被排在文档后面、当前不可见的页吃光。 */
    if(n.parentNode.closest&&n.parentNode.closest('[hidden]'))continue;
    if(n.textContent.toLowerCase().indexOf(q)>=0)nodes.push(n);
  }
  var used=0;
  for(var i=0;i<nodes.length&&used<budget;i++){
    used+=markNode(nodes[i],q,budget-used);
  }
  /* 短语跨链接、加粗等内联元素时，单个文本节点里没有完整的 q。
     按节点分段补高亮；每个块每轮只做一次，避免第二段预算重复标记。 */
  if(used<budget&&!crossPassed.has(root)){
    crossPassed.add(root);
    used+=highlightAcrossNodes(root,q,budget-used);
  }
  return used;
}

/* markNode 一次吃掉一个文本节点里的**所有**匹配（上限 remain）。
   返回实际生成的 mark 数。 */
function markNode(node,q,remain){
  var text=node.textContent;
  var low=text.toLowerCase();
  var idx=low.indexOf(q);
  if(idx<0)return 0;
  var frag=document.createDocumentFragment();
  var pos=0,made=0;
  while(idx>=0&&made<remain){
    frag.appendChild(document.createTextNode(text.slice(pos,idx)));
    var mk=document.createElement('mark');
    mk.setAttribute('data-hl','1');
    mk.textContent=text.slice(idx,idx+q.length);
    frag.appendChild(mk);
    made++;
    pos=idx+q.length;
    idx=low.indexOf(q,pos);
  }
  frag.appendChild(document.createTextNode(text.slice(pos)));
  node.parentNode.replaceChild(frag,node);
  return made;
}

/* 跨节点匹配：只标记真正跨过两个及以上文本节点的短语。完整落在一个
   节点里的匹配由 markNode 处理，避免重复。已有 mark 的文字仍参与定位，
   但不再包裹第二层 mark。 */
function highlightAcrossNodes(root,q,remain){
  if(remain<=0)return 0;
  var walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null);
  var entries=[],all='',n;
  while(n=walker.nextNode()){
    var parent=n.parentNode;
    if(parent.closest('.copy'))continue;
    if(parent.tagName==='SCRIPT'||parent.tagName==='STYLE')continue;
    if(parent.closest&&parent.closest('[hidden]'))continue;
    if(!n.textContent)continue;
    entries.push({
      node:n,start:all.length,end:all.length+n.textContent.length,
      locked:!!parent.closest('mark[data-hl]'),ranges:[]
    });
    all+=n.textContent.toLowerCase();
  }
  var made=0,from=0,entryPos=0,idx;
  while(made<remain&&(idx=all.indexOf(q,from))>=0){
    var end=idx+q.length;
    while(entryPos<entries.length&&entries[entryPos].end<=idx)entryPos++;
    var involved=[],locked=false,j=entryPos;
    while(j<entries.length&&entries[j].start<end){
      if(entries[j].end>idx){
        involved.push(entries[j]);
        if(entries[j].locked)locked=true;
      }
      j++;
    }
    /* 单节点匹配已经由普通高亮处理；穿过已有 mark 的匹配本轮跳过。 */
    if(involved.length>1&&!locked){
      for(j=0;j<involved.length&&made<remain;j++){
        var e=involved[j];
        var s=Math.max(idx,e.start)-e.start;
        var t=Math.min(end,e.end)-e.start;
        if(s<t){
          e.ranges.push([s,t]);
          made++;
        }
      }
    }
    from=end;
  }
  var applied=0;
  entries.forEach(function(e){
    if(e.ranges.length)applied+=markRanges(e.node,e.ranges);
  });
  return applied;
}

/* 按预先算好的区间替换一个文本节点。ranges 来自同一次扫描，互不重叠。 */
function markRanges(node,ranges){
  var text=node.textContent;
  var frag=document.createDocumentFragment();
  var pos=0,made=0;
  ranges.forEach(function(r){
    var s=r[0],e=r[1];
    if(s<pos||e<=s)return;
    frag.appendChild(document.createTextNode(text.slice(pos,s)));
    var mk=document.createElement('mark');
    mk.setAttribute('data-hl','1');
    mk.textContent=text.slice(s,e);
    frag.appendChild(mk);
    pos=e;
    made++;
  });
  if(!made)return 0;
  frag.appendChild(document.createTextNode(text.slice(pos)));
  node.parentNode.replaceChild(frag,node);
  return made;
}
