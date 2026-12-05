"""生成英文版社交分享图 src/assets/og-en.png（1200×630）。

    python tools/make_og_en.py

条数从英文原则卡现算；主标题与主张是分享图专用的精简文案，改了首屏
主张后要顺手检查这里。中文版 og.png 仍按 README 的说明手工核对。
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
OUT = os.path.join(ROOT, 'src', 'assets', 'og-en.png')

HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><style>
  *{box-sizing:border-box}
  html,body{margin:0;width:1200px;height:630px;overflow:hidden}
  body{
    background:#16140F;color:#ECE7DC;
    font-family:"Segoe UI",-apple-system,BlinkMacSystemFont,Arial,sans-serif;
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
    margin-top:84px;color:#E08A6E;font-size:25px;font-weight:800;
    letter-spacing:.16em;
  }
  h1{
    margin:24px 0 20px;font-size:67px;line-height:1.13;
    font-weight:800;letter-spacing:-.025em;
  }
  h1 .dot{color:#6F685C;font-weight:400;padding:0 .16em}
  .dao-t{color:#7899CA}.fa-t{color:#E08A6E}.shu-t{color:#CBA459}
  .qi-t{color:#7CB98F}.shi-t{color:#AE95D8}
  .sub{font-size:27px;font-weight:700;color:#ECE7DC;margin-bottom:18px}
  .rule{border-top:1px solid #302B22;width:1050px;margin:0 0 20px}
  .thesis{
    font-size:23px;line-height:1.52;color:#BAB4A7;max-width:1010px;
    font-weight:500;
  }
  .url{
    position:absolute;left:76px;bottom:38px;
    font-size:22px;color:#968F80;font-weight:600;
  }
</style></head><body>
  <div class="chips">
    <span class="chip dao">Goals</span><span class="chip fa">Boundaries</span>
    <span class="chip shu">Methods</span><span class="chip qi">Harness</span>
    <span class="chip shi">Trends</span>
  </div>
  <div class="eyebrow">AGENT HARNESS</div>
  <h1>
    <span class="dao-t">Goals</span><span class="dot">·</span><span class="fa-t">Boundaries</span><span class="dot">·</span><span class="shu-t">Methods</span><br>
    <span class="qi-t">Harness</span><span class="dot">·</span><span class="shi-t">Trends</span>
  </h1>
  <div class="sub">Principles and Practice of Agent Management · @@N@@ principles</div>
  <div class="rule"></div>
  <div class="thesis">Manage agents as AI employees: hand over execution that can be verified, and keep goals, judgment and responsibility with people.</div>
  <div class="url">https://harness.guanjihuan.com/en/</div>
</body></html>"""


async def main():
    from playwright.async_api import async_playwright

    n = len(load_all_principles(os.path.join(ROOT, 'content', 'en', 'principles')))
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
