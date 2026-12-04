"""进程输出编码：全仓唯一一份。

Windows 控制台默认 GBK，装不下「✓ ─ ≤」这类字符——校验器报错清单
自己在 print 阶段崩掉，是最不该发生的事。规则只有一条：流编码不是
UTF-8 就 reconfigure（errors='replace' 兜住残余）。

历史教训（build.py 2026-12-04）：只看 isatty() 不够，Windows 的
nul 设备（`>/dev/null`）isatty() 返回 True 而 encoding 仍是 GBK。
所以只看 encoding 本身。TTY 的 GBK 控制台也转 UTF-8：Windows 10+
的终端与常见 SSH 环境都能显示；真装不下的字符有 replace 兜底。

各入口文件首行 `from console import setup` + `setup()` 即可。
"""
import os
import sys


def setup():
    for stream in (sys.stdout, sys.stderr):
        try:
            enc = (stream.encoding or '').lower().replace('-', '')
            if enc != 'utf8':
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    return getattr(sys.stdout, 'encoding', None) or 'utf-8'


def repo_root():
    """仓库根：src/ 的上一级。路径一律锚定它，不依赖进程 cwd。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
