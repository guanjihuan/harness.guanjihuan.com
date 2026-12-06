"""中英两版的语言配置：构建（sitebuild）、校验（check_en）与翻译辅助共用。

中文内容在 content/，英文内容在 content/en/，各出一个单语页：
dist/index.html（中文，默认）与 dist/en/index.html（英文）；另有
dist/zh-en/index.html 对照页，由 sitebuild 把两份上下文按结构配对。
界面文案（顶栏、按钮、页脚等不出现在内容层里的字）放在 content/ui.yaml。

英文版的固定译名（卷名、组名、原则名、术语名、标签词、槽位、出处类型）
只写在 content/en/glossary.yaml，这里从那里读，不另抄一份。
"""
import os
import re

from render.content import ROOT, load_yaml

LANGS = ('zh', 'en')
DEFAULT_LANG = 'zh'
# 构建目标：两个单语版之外，还有中英对照页（两版各派生一份再配对，
# 见 render/bilingual.py）。
TARGETS = LANGS + ('both',)
# 规范地址不依赖译名表：中文构建生成 hreflang 时也要能在英文内容未建全时运行。
SITE_URLS = {
    'zh': 'https://harness.guanjihuan.com/',
    'en': 'https://harness.guanjihuan.com/en/',
    'both': 'https://harness.guanjihuan.com/zh-en/',
}

# 中文卷前缀：编号「目标01」的前两字
ZH_VOL_PREFIX = {'dao': '目标', 'fa': '边界', 'shu': '方法', 'qi': '兜底', 'shi': '趋势'}

_GLOSSARY = None


def glossary():
    """英文版译名表（读一次，进程内复用）。"""
    global _GLOSSARY
    if _GLOSSARY is None:
        _GLOSSARY = load_yaml('content/en/glossary.yaml')
    return _GLOSSARY


def en_no(zh_no):
    """中文编号 → 英文编号：「目标01」→「Goals 01」。"""
    m = re.match(r'(目标|边界|方法|兜底|趋势)(\d+)$', zh_no or '')
    if not m:
        raise SystemExit('无法换算编号：%r' % zh_no)
    vol = {v: k for k, v in ZH_VOL_PREFIX.items()}[m.group(1)]
    return '%s %s' % (glossary()['volumes'][vol]['prefix'], m.group(2))


def config(lang):
    """一个语言的全部口径。界面文案不在这里（见 content/ui.yaml）。"""
    if lang == 'zh':
        return {
            'lang': 'zh',
            'content': 'content',
            'out': 'dist/index.html',
            'html_lang': 'zh-CN',
            'og_locale': 'zh_CN',
            'asset_base': '',
            # 附录的卷字（侧栏与卷头的那一枚字）
            'apx_glyph': '附',
            # 本版与另一版的规范地址（hreflang 用）
            'url': SITE_URLS['zh'],
            # 对照页才有的标记：模板据此决定要不要印两行
            'bilingual': False,
            'ordinals': {1: '一', 2: '二', 3: '三', 4: '四', 5: '五'},
            'group_ordinals': {1: '一', 2: '二', 3: '三', 4: '四', 5: '五',
                               6: '六', 7: '七'},
            'revised': lambda d: '%d 年 %d 月' % (d.year, d.month),
            'labels': ('实践', '延伸', '边界'),
            'slots': ('目标', '边界', '交付格式', '验收标准'),
            'kinds': ('同行评审研究', '元分析', '综述与专著', '研究报告', '预印本',
                      '官方政策', '厂商公告', '媒体报道', '公开演讲与访谈',
                      '轶事与史料', '实务教程', '通俗读物'),
            'as_of': r'^\d{4} 年 \d{1,2} 月$',
        }
    if lang == 'both':
        # 对照页没有自己的内容目录：两份上下文由 sitebuild 分别派生后配对。
        return {
            'lang': 'both',
            'out': 'dist/zh-en/index.html',
            'html_lang': 'zh-CN',
            'asset_base': '../',
            'url': SITE_URLS['both'],
            'bilingual': True,
        }
    if lang != 'en':
        raise SystemExit('未知语言：%s' % lang)
    g = glossary()
    return {
        'lang': 'en',
        'content': 'content/en',
        'out': 'dist/en/index.html',
        'html_lang': 'en',
        'og_locale': 'en_US',
        'asset_base': '../',
        'apx_glyph': 'A',
        'url': SITE_URLS['en'],
        'bilingual': False,
        'ordinals': {1: '1', 2: '2', 3: '3', 4: '4', 5: '5'},
        'group_ordinals': {i: str(i) for i in range(1, 8)},
        'revised': lambda d: d.strftime('%B %Y'),
        'labels': tuple(g['labels'].values()),
        'slots': tuple(g['slots'].values()),
        'kinds': tuple(g['kinds'].values()),
        'as_of': r'^[A-Z][a-z]+ \d{4}$',
    }


_UI = None


# 三档的循环顺序：中文 → 中英对照 → 英文 → 中文
CYCLE = ('zh', 'both', 'en')


def lang_next(current):
    """语言切换钮指向的下一档。

    切换只有一个按钮，点一下到下一档；按钮上写的是「点下去是哪一版」，
    用对方的语言写（中文 / 中文/EN / EN）。地址按当前页所在目录算：中文
    页在根目录，另两版各在子目录里。

    short 是窄屏用的短称：顶栏在 440px 以下放不下「中文/EN」这个全称，
    缩成「中英」（即「中英对照」的前两字；其余两档本来就只有两个字，
    短称与全称相同）。
    """
    pages = {
        # 全称, 窄屏短称, 相对目录, 标签的语言, 目标页的语言（对照页两种都有，不写）
        # 线上地址不显示 index.html；file:// 双击打开时由 i18n.js 补回文件名。
        'zh': ('中文', '中文', '', 'zh-CN', 'zh-CN'),
        'both': ('中文/EN', '中英', 'zh-en/', 'zh-CN', ''),
        'en': ('EN', 'EN', 'en/', 'en', 'en'),
    }
    key = CYCLE[(CYCLE.index(current) + 1) % len(CYCLE)]
    label, short, href, lang, hreflang = pages[key]
    base = '' if current == 'zh' else '../'
    return {'key': key, 'label': label, 'short': short, 'href': base + href,
            'lang': lang, 'hreflang': hreflang}


def ui_strings(lang):
    """界面文案。英文版与中文版的键和 {占位符} 必须一致。

    只在读取英文时做配对校验：中文构建不依赖英文内容，不能因为英文侧
    少了一个键就阻止中文页发布。
    """
    global _UI
    if _UI is None:
        _UI = load_yaml('content/ui.yaml')
    if lang == 'en':
        zh, en = _UI['zh'], _UI['en']
        missing = sorted(set(zh) - set(en))
        extra = sorted(set(en) - set(zh))
        if missing or extra:
            raise ValueError('ui.yaml 中英文键不一致（缺少：%s；多出：%s）'
                             % (', '.join(missing) or '无', ', '.join(extra) or '无'))
        for key in sorted(set(zh) & set(en)):
            pz = sorted(re.findall(r'\{(\w+)\}', str(zh[key])))
            pe = sorted(re.findall(r'\{(\w+)\}', str(en[key])))
            if pz != pe:
                raise ValueError('ui.yaml 的 %s 占位符不一致：中文 %s，英文 %s'
                                 % (key, pz, pe))
    return _UI[lang]


def ui_json(lang):
    """给页面脚本用的界面文案（JSON 字符串，模板里按 safe 插入）。"""
    import json
    return json.dumps(ui_strings(lang), ensure_ascii=False)


def principles_dir(lang):
    return os.path.join(ROOT, config(lang)['content'], 'principles')


__all__ = ['LANGS', 'TARGETS', 'DEFAULT_LANG', 'SITE_URLS', 'ZH_VOL_PREFIX', 'glossary',
           'en_no', 'config', 'lang_next', 'ui_strings', 'ui_json', 'principles_dir']
