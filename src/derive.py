"""派生规则：构建与校验共用同一份口径。

以前「hero 五个统计数字」靠中文字符串匹配标签、「卷的上一卷/下一卷」写死
dao→fa→shu→qi→shi→apx。两处都会在内容一改就悄悄失真。
这里把口径抽出来，构建（src/sitebuild.py）与校验（src/check.py）引用同一份定义。

输出编码：本模块是被 import 的库，不在 import 时 reconfigure stdout——
那会污染调用方的全局流。它本身不 print；构建与校验入口用 console.setup()
装好编码，print 走那边。
"""
import os
import tempfile

# 卷的权威顺序：ord 第几问 <-> 卷 id。两边必须一致，校验会拦。
EXPECTED_VOL_ORDER = ['dao', 'fa', 'shu', 'qi', 'shi']

# hero 统计项 → 数据来源。按锚点匹配，不按中文标签匹配——
# 标签是给人看的文案，改文案不该让数字失联。
STAT_SOURCES = {
    '#index': 'principles',
    '#volmap': 'volumes',
    '#apx-quote': 'quotes',
    '#apx-term': 'terms',
    '#apx-prompt': 'prompts',
    '#apx-src': 'refs',
}


def page_ids(volumes):
    """书卷模式的页 id（按阅读顺序）。

    序页 + 五卷 + 附录页 + 末页（关于我）。排版工具与内容校验都从这一份
    取页列表：页数在几处各写一遍，加一页时就会漏掉一处——排版审计会
    拿不到那一页，校验也拦不住页 id 撞车。
    """
    return (['pg-hero']
            + ['pg-vol-%s' % v['id'] for v in volumes
               if v.get('id') and v['id'] != 'apx']
            + ['pg-apx', 'pg-about'])


def count_for(src, volumes, principles, appendix):
    """某个统计项的数字。"""
    if src == 'principles':
        return len(principles)
    if src == 'volumes':
        return len([v for v in volumes if v['id'] != 'apx'])
    if src == 'quotes':
        return len(appendix.get('quotes') or [])
    if src == 'terms':
        return len(appendix.get('terms') or [])
    if src == 'prompts':
        return len(appendix.get('prompts') or [])
    if src == 'refs':
        return len(appendix.get('refs') or [])
    return None


def hero_stats(site, volumes, principles, appendix):
    """hero 统计面板：数字一律现算，site.yaml 里不再手写 num。"""
    out = []
    for st in site['hero']['stats']:
        st = dict(st)
        src = STAT_SOURCES.get(st.get('href'))
        n = count_for(src, volumes, principles, appendix)
        if n is not None:
            st['num'] = str(n)
        out.append(st)
    return out


def write_atomic(path, text):
    """原子写：先写同目录的唯一临时文件再 os.replace。

    直接 open(path,'w') 会先把目标截断——写到一半崩溃或磁盘满，
    dist/ 里就留下一个半截的 index.html。
    临时文件名必须带随机后缀：多个会话同时构建时，固定的 path + '.tmp'
    会被两个进程以 'w' 同时打开、互相截断，替换出去的可能是 interleaved
    的坏文件。os.replace 在同分区内是原子的，故临时文件仍放在目标目录。

    newline='\\n'：文本模式默认按平台行尾翻译，Windows 上构建出的
    index.html 是 CRLF、Linux 上是 LF——同一份内容在两个平台产出两种
    字节，diff 与校验都对不上。产物行尾一律 LF。
    """
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + '.',
                               suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
