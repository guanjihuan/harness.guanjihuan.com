"""对新产物按「元素锚点」截一组图，用于设计走查。

正文不折叠；默认按页阅读，截图只覆盖各视口当前可见区域。
三套：桌面逐页（默认墨面）、移动三页、米纸三页。

用法（自动起一个临时静态服务，测完自动关）：
    python tools/shots_new.py
    python tools/shots_new.py --base http://127.0.0.1:8917   # 用已有服务
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from console import setup
import serve
from render.content import load_yaml

setup()
OUT = os.path.join(serve.ROOT, 'shots/current')
THEME_KEY = 'agent-philosophy-theme'   # 与 src/scripts/theme.js 一致

# 页序列从 volumes.yaml 派生（与构建、audit_layout 同一来源）：加一卷，
# 桌面那套自动多拍一页；写死页 id 时新卷会被静默漏拍。读法与内容加载器
# 一致（FrontLoader：YAML 1.1 会把未加引号的 no: 解析成 False）。
_VOL_IDS = [v['id'] for v in load_yaml('content/volumes.yaml')
            if v.get('id') and v['id'] != 'apx']


def _views(prefix, vol_ids, about=True):
    views = [('%s01-hero' % prefix, 'pg-hero')]
    for i, vid in enumerate(vol_ids):
        views.append(('%s%02d-%s' % (prefix, i + 2, vid), 'pg-vol-%s' % vid))
    views.append(('%s%02d-apx' % (prefix, len(vol_ids) + 2), 'pg-apx'))
    # 桌面那套末页「关于我」也跟着拍：末页换了内容，截图少一页就看不出改了什么。
    # 移动与米纸两套按原口径只拍「序、第一卷、附录」，末页收在其中附录之后由
    # about=False 跳过——两套各三页是走查名单，不是覆盖清单。
    if about:
        views.append(('%s%02d-about' % (prefix, len(vol_ids) + 3), 'pg-about'))
    return views


# 书卷模式：按「页」拍——每页一个主题，页脚导航是分页独有的版面
PAGER_VIEWS = _views('pg', _VOL_IDS)
# 移动与米纸两套各拍三页：序、第一卷、附录
PAGER_MOBILE = _views('pgm', _VOL_IDS[:1], about=False)
LIGHT = _views('lt', _VOL_IDS[:1], about=False)


async def shoot(b, views, width, height, base, theme=None):
    """分页模式截图：切到对应页后拍整屏。

    theme 缺省即默认主题（墨面）；要拍米纸才写 'light'。早先另有一套
    「墨面」名单，拍的页、视口与桌面那套完全相同，等于把同样的图存两遍。
    """
    pg = await serve.new_page(b, viewport={'width': width, 'height': height})
    await pg.goto(base + '/index.html', wait_until='load')
    await pg.evaluate("() => localStorage.clear()")
    if theme:
        await pg.evaluate("(t) => localStorage.setItem('%s', t)" % THEME_KEY, theme)
    await pg.reload(wait_until='load')
    await pg.wait_for_timeout(300)
    for name, page_id in views:
        await pg.evaluate(
            "(id) => { const el = document.getElementById(id);"
            " if (el) { el.hidden = false;"
            "   [...document.querySelectorAll('.page[data-page]')].forEach(s => { if (s !== el) s.hidden = true; });"
            "   window.scrollTo({top: 0, behavior: 'instant'}); } }", page_id)
        await pg.wait_for_timeout(250)
        await pg.screenshot(path=os.path.join(OUT, name + '.png'))
    await pg.close()


async def main():
    os.makedirs(OUT, exist_ok=True)
    async with serve.session(serve.base_arg()) as (b, base):
        await shoot(b, PAGER_VIEWS, 1440, 900, base)
        await shoot(b, PAGER_MOBILE, 390, 844, base)
        await shoot(b, LIGHT, 1440, 900, base, 'light')
    print('done')


if __name__ == '__main__':
    asyncio.run(main())
