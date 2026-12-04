"""临时静态服务器：供浏览器验证与走查工具共用。

以 dist/ 为站点根起 http.server，127.0.0.1 随机空闲端口，后台线程伺服。
用法：

    httpd, base = serve.start()   # base 形如 http://127.0.0.1:8917
    try:
        ...
    finally:
        httpd.shutdown()
"""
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


def start():
    if not os.path.isfile(os.path.join(DIST, 'index.html')):
        raise FileNotFoundError('dist/index.html 不存在，先运行 python build.py')
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=DIST)
    handler.log_message = lambda *a, **k: None
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d' % httpd.server_address[1]
