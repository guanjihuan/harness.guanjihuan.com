"""生成中文版社交分享图 src/assets/og.png（1200×630）。

    python tools/make_og_zh.py

条数从中文原则卡现算；版式与英文版 tools/make_og_en.py 同一套模板，
主标题与主张是分享图专用的精简文案，改了首屏主张后要顺手检查这里。

中文字形取决于本机字体：字体栈里没有 Noto / 思源时退回微软雅黑，
字面宽度和换行位置会与别处生成的略有出入。生成后过一眼图再提交。
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'src'))

from console import repo_root, setup

setup()

from render.content import load_all_principles

ROOT = repo_root()
OUT = os.path.join(ROOT, 'src', 'assets', 'og.png')

HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
  *{box-sizing:border-box}
  html,body{margin:0;width:1200px;height:630px;overflow:hidden}
  body{
    background:#16140F;color:#ECE7DC;
    font-family:"Noto Sans SC","Source Han Sans SC","Microsoft YaHei","PingFang SC",
      "Hiragino Sans GB",sans-serif;
    padding:58px 76px 42px;position:relative;
  }
  .chips{position:absolute;right:68px;top:54px;display:flex;gap:10px}
  .chip{
    padding:9px 17px;border-radius:10px;color:#fff;
    font-size:19px;font-weight:700;letter-spacing:.02em;
  }
  .dao{background:#2E4568}.fa{background:#8E3A24}.shu{background:#7A5D18}
  .qi{background:#2A5B3C}.shi{background:#55407A}
  .eyebrow{
    margin-top:96px;color:#E08A6E;font-size:25px;font-weight:800;
    letter-spacing:.16em;
  }
  h1{
    margin:24px 0 20px;font-size:68px;line-height:1.13;
    font-weight:800;letter-spacing:-.025em;
  }
  h1 .dot{color:#6F685C;font-weight:400;padding:0 .16em}
  .dao-t{color:#7899CA}.fa-t{color:#E08A6E}.shu-t{color:#CBA459}
  .qi-t{color:#7CB98F}.shi-t{color:#AE95D8}
  .sub{font-size:28px;font-weight:700;color:#ECE7DC;margin-bottom:18px}
  .rule{border-top:1px solid #302B22;width:1050px;margin:0 0 20px}
  .thesis{
    font-size:27px;line-height:1.45;color:#BAB4A7;max-width:720px;
    font-weight:500;
  }
  .url{
    position:absolute;left:76px;bottom:38px;
    font-size:22px;color:#968F80;font-weight:600;
  }
</style></head><body>
  <div class="chips">
    <span class="chip dao">目标</span><span class="chip fa">边界</span>
    <span class="chip shu">方法</span><span class="chip qi">兜底</span>
    <span class="chip shi">趋势</span>
  </div>
  <div class="eyebrow">AGENT HARNESS</div>
  <h1>
    <span class="dao-t">目标</span><span class="dot">·</span><span class="fa-t">边界</span><span class="dot">·</span><span class="shu-t">方法</span><span class="dot">·</span><span class="qi-t">兜底</span><span class="dot">·</span><span class="shi-t">趋势</span>
  </h1>
  <div class="sub">智能体管理原则与实践 · @@N@@ 条原则</div>
  <div class="rule"></div>
  <div class="thesis">把智能体当作 AI 员工来管理：人守住目标、判断、责任，能验证的执行交给智能体。</div>
  <div class="url">https://harness.guanjihuan.com</div>
</body></html>"""


async def main():
    from playwright.async_api import async_playwright

    n = len(load_all_principles(os.path.join(ROOT, 'content', 'principles')))
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={'width': 1200, 'height': 630},
                                      device_scale_factor=1)
        await page.set_content(HTML.replace('@@N@@', str(n)), wait_until='load')
        await page.evaluate('document.fonts.ready')
        await page.screenshot(path=OUT, type='png')
        await browser.close()
    print('已生成 %s（1200×630，%d 条原则）' % (OUT, n))
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
