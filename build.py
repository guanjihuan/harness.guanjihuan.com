"""一键构建：校验内容，渲染页面，并更新 dist/ 发布目录。

    python build.py            # 校验 + 构建
    python build.py --no-check # 跳过内容校验
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))

from console import setup

setup()

import check
import sitebuild


def main():
    if '--no-check' not in sys.argv:
        print('── 校验内容层 ──────────────────────────────')
        if check.main() != 0:
            print('\n校验失败，构建中止')
            return 1
        print()

    print('── 构建 ────────────────────────────────────')
    sitebuild.build()
    return 0


if __name__ == '__main__':
    sys.exit(main())
