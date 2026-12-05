/* ============ 复制（卡片链接 / 场景提示词 / 金句） ============ */
function fallbackCopy(text){
  /* readonly：防 iOS Safari 弹软键盘；execCommand 虽已废弃，仍是
     非安全上下文（file:// 等）里唯一可用的复制通道 */
  var ta=document.createElement('textarea');
  ta.value=text;ta.setAttribute('readonly','');
  ta.style.position='fixed';ta.style.opacity='0';
  document.body.appendChild(ta);ta.select();
  var ok=false;
  try{ok=document.execCommand('copy')}catch(e){}
  document.body.removeChild(ta);
  return ok;
}
function writeClip(text){
  if(navigator.clipboard&&navigator.clipboard.writeText){
    return navigator.clipboard.writeText(text).catch(function(){return fallbackCopy(text)});
  }
  return Promise.resolve(fallbackCopy(text));
}

/* 卡片链接复制：编号与标题从卡片 DOM 读取，不在 HTML 里重复存一份 */
function copyCard(btn){
  var card=btn.closest('.card');
  if(!card)return;
  /* 目标 id 以按钮上的 data-copy 为准（显式），退回卡片自身的 id */
  var id=btn.getAttribute('data-copy')||card.id;
  if(!document.getElementById(id))id=card.id;
  var no=card.querySelector('.top .no');
  /* 原则卡标题是 h4（h3 是卷内分组标题），别再向上越级找 */
  var title=card.querySelector('.top h4');
  /* 徽章可能带 ★ 装饰（边界01 ★），复制用编号本身 */
  var noText=no?no.textContent.replace(/★/g,'').trim():'';
  var titleText=title?title.textContent.trim():'';
  var link=location.href.split('#')[0]+'#'+id;
  var text=t('copy_card_fmt',{no:noText,title:titleText,link:link});
  /* 先toast成功再等复制完成是不诚实的：真失败了用户手里什么都没有。
     等 writeClip 的 promise 落定（含 fallback 的结果）再报状态。 */
  writeClip(text).then(function(ok){
    toast(ok===false?t('copy_failed'):t('copy_link_ok',{no:noText}));
    /* 图标短促变色，与金句卡、场景提示词卡同一套反馈。
       卡片复制钮默认 opacity:0（只在悬停时显形），.done 会把它点着——
       复制之后指针已经移开，没有这一下就没有任何就地反馈。 */
    if(ok!==false)flashCopied(btn);
  });
}
document.addEventListener('click',function(e){
  var btn=e.target.closest('button.copy');
  if(btn)copyCard(btn);
});

/* 场景提示词复制 */
document.querySelectorAll('.pl-item').forEach(function(item){
  var act=function(){
    var lines=[];
    item.querySelectorAll('.pr').forEach(function(r){
      var k=r.querySelector('.pk').textContent.trim();
      var v=r.querySelector('.pv').textContent.trim();
      if(k&&v)lines.push(k+t('prompt_kv_sep')+v);
    });
    var scene=item.querySelector('.sc').textContent.trim();
    writeClip(scene+'\n'+lines.join('\n')).then(function(ok){
      toast(ok===false?t('copy_failed'):t('copy_prompt_ok',{scene:scene}));
      if(ok!==false)flashCopied(item.querySelector('.pl-act'));
    });
  };
  item.addEventListener('click',function(e){
    /* 卡内按钮自己处理，别复制两遍 */
    if(e.target.closest('button'))return;
    act();
  });
  var btn=item.querySelector('.pl-act');
  if(btn)btn.addEventListener('click',function(e){e.stopPropagation();act()});
});

/* 金句复制 */
document.querySelectorAll('.qcard').forEach(function(card){
  var act=function(){
    var text=card.querySelector('.qt').textContent.trim();
    writeClip(text).then(function(ok){
      toast(ok===false?t('copy_failed'):t('copy_quote_ok'));
      if(ok!==false)flashCopied(card.querySelector('.act'));
    });
  };
  card.addEventListener('click',function(e){
    /* 卡内的「见 目标05」链接照常跳转，不触发复制 */
    if(e.target.closest('a'))return;
    /* 卡内按钮自己处理，别复制两遍 */
    if(e.target.closest('button'))return;
    act();
  });
  var btn=card.querySelector('.act');
  if(btn)btn.addEventListener('click',function(e){e.stopPropagation();act()});
});
