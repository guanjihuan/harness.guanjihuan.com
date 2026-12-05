"""临时静态服务器：供浏览器验证与走查工具共用。

以 dist/ 为站点根起 http.server，127.0.0.1 随机空闲端口，后台线程伺服。
用法：

    httpd, base = serve.start()   # base 形如 http://127.0.0.1:8917
    try:
        ...
    finally:
        httpd.shutdown()
        httpd.server_close()

浏览器工具（冒烟测试 / 三道审计 / 截图 / 定点测量）用下面两个入口，
不要再各自抄一遍启动与关闭：

    async with serve.session() as (b, base):       # 不带参数＝自起临时服务
        pg = await serve.new_page(b, viewport=...)
    async with serve.session(serve.base_arg()) as (b, base):   # --base 复用已有服务
"""
import contextlib
import functools
import http.server
import os
import socketserver
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/src')
from console import repo_root

ROOT = repo_root()
DIST = os.path.join(ROOT, 'dist')

# 产物内联了第三方访客统计脚本（stats.guanjihuan.com）。浏览器工具一律
# wait_until='load'，而 load 事件要等这个 async 脚本落地：对方不可达或
# 断网时，审计会因与产物无关的原因超时或报错。各工具的页面统一把它换成
# 空脚本，测试结果只取决于产物本身（原先只有冒烟测试做了这件事）。
_STATS_ROUTE = '**/stats.guanjihuan.com/**'


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    """不往控制台刷请求日志：审计工具的输出要干净。"""

    def log_message(self, *args, **kwargs):
        pass


def start():
    if not os.path.isfile(os.path.join(DIST, 'index.html')):
        raise FileNotFoundError('dist/index.html 不存在，先运行 python build.py')
    handler = functools.partial(QuietHandler, directory=DIST)
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d' % httpd.server_address[1]


def base_arg():
    """命令行里的 --base URL（给了就复用已有服务）；没有则 None。"""
    if '--base' not in sys.argv:
        return None
    i = sys.argv.index('--base')
    if i + 1 >= len(sys.argv):
        raise SystemExit('--base 后面要跟服务地址')
    return sys.argv[i + 1]


async def _stub_stats(route):
    await route.fulfill(status=200, content_type='application/javascript', body='')


async def stub_stats(pg):
    """把访客统计脚本换成空脚本（页面已开好、或页面在自建的上下文里时用）。"""
    await pg.route(_STATS_ROUTE, _stub_stats)


async def new_page(browser, **kwargs):
    """开一个已把访客统计换成空脚本的页面。"""
    pg = await browser.new_page(**kwargs)
    await stub_stats(pg)
    return pg


@contextlib.asynccontextmanager
async def session(base=None):
    """临时服务 + Chromium：yield (browser, base)，退出时两者都关。

    base 给了就复用已有服务（--base），否则自己起一个随机端口的。

    六个浏览器工具原先各自抄了一遍这套启动/关闭样板，其中两份把 run()
    的返回值丢在了 try/finally 里——main() 返回 None，sys.exit(None) 的
    退出码是 0，闸门永远通过（audit_search / audit_wheel，2026-12-05 查出）。
    样板收在这里一份：退出码由调用方 `return await run(...)` 直接传出去，
    浏览器与服务的关闭在 finally 里，异常路径也不漏。
    """
    httpd = None
    if base is None:
        httpd, base = start()
    try:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            b = await p.chromium.launch()
            try:
                yield b, base
            finally:
                await b.close()
    finally:
        if httpd:
            httpd.shutdown()
            # shutdown 只停 serve_forever 循环，不关监听套接字；少了这一句，
            # 端口要等到进程退出才释放。
            httpd.server_close()
