"""按顺序运行验证闸门；任一失败即停止。

用法：
    python verify.py                # 全量：构建三版 + 全部闸门（九道）
    python verify.py --no-build     # 跳过构建（产物已是最新时）
    python verify.py --quick        # 快速检查：中英内容 / HTML 与锚点 / 名称路标

闸门序（与 README「验证」一节一致）：
    1. build.py            中英内容校验 + 构建三版（内含 check.py / check_en.py）
    2. check_validity.py   三版 HTML 闭合 + 重复 id + 页内锚点 + 本地资源
    3. audit_reflinks.py   中英名称路标无残留（对照页两种各查一遍）
    4. smoke_test.py       中文版行为断言（Playwright）
    5. smoke_en.py         英文版行为断言与语言切换
    6. smoke_both.py       对照页两行文字、循环切换、搜索与锚点
    7. audit_search.py     搜索过滤与页面结构
    8. audit_layout.py --compare  排版审计（对基线，不刷新）
    9. audit_wheel.py      边界翻页（滚轮 / 触屏）

退出码：全部通过 0，任一失败 = 该闸的退出码。
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))

from console import setup, repo_root

ENC = setup()
ROOT = repo_root()


def run(label, script, *args):
    print('── %s ──────────────────────────────' % label)
    # 子脚本路径锚定仓库根：与各入口自己的约定一致（不依赖进程 cwd）。
    # 写相对路径时，从别的目录运行 verify.py 会得到一句
    # 「can't open file .../src/check.py」，然后被报成「内容校验 未过」——
    # 闸门没跑，却以失败的样子停下。
    r = subprocess.run([sys.executable, os.path.join(ROOT, script), *args],
                       capture_output=True, text=True, encoding=ENC,
                       errors='replace')
    sys.stdout.write(r.stdout or '')
    if r.stderr:
        sys.stderr.write(r.stderr)
    if r.returncode != 0:
        print('\n× %s 未过（退出码 %d），后续闸门停跑' % (label, r.returncode))
        return r.returncode
    print()
    return 0


def main():
    argv = set(sys.argv[1:])
    gates = []
    if '--quick' in argv:
        # 内容校验不可省；快速模式跳过构建和后续浏览器闸门
        gates.append(('中文内容校验', 'src/check.py'))
        gates.append(('英文内容校验', 'src/check_en.py'))
    elif '--no-build' in argv:
        gates.append(('中文内容校验（跳过构建）', 'src/check.py'))
        gates.append(('英文内容校验（跳过构建）', 'src/check_en.py'))
    else:
        gates.append(('构建三版 + 内容校验', 'build.py'))
    gates += [
        ('三版 HTML 闭合 / 重复 id / 锚点 / 本地资源', 'tools/check_validity.py',
         'dist/index.html', 'dist/en/index.html', 'dist/zh-en/index.html'),
        ('中英名称路标审计', 'tools/audit_reflinks.py'),
    ]
    if '--quick' not in argv:
        gates += [
            ('中文行为断言', 'tools/smoke_test.py'),
            ('英文行为断言与语言切换', 'tools/smoke_en.py'),
            ('中英对照页行为断言', 'tools/smoke_both.py'),
            ('搜索审计', 'tools/audit_search.py'),
            ('排版审计（对基线）', 'tools/audit_layout.py', '--compare'),
            ('边界翻页审计（滚轮 / 触屏）', 'tools/audit_wheel.py'),
        ]

    for gate in gates:
        rc = run(*gate)
        if rc:
            return rc
    print('══ 全部 %d 道闸通过 ══' % len(gates))
    return 0


if __name__ == '__main__':
    sys.exit(main())
