"""一键构建：校验内容，渲染页面，并更新 dist/ 发布目录。

    python build.py                 # 校验 + 构建中英两版与中英对照页
    python build.py --no-check      # 跳过内容校验
    python build.py --lang zh       # 只建一版（zh / en / both，也写成 --lang=en）

中文版是 dist/index.html，英文版是 dist/en/index.html，中英对照页是
dist/zh-en/index.html。中文内容校验不过就中止；英文版自身校验不过时跳过
英文构建与对照页（保留上一版产物），最后以非零退出码收尾——中文版不受
影响。英文版落后于中文版只提示，不拦构建。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))

from console import setup

setup()

import check
import i18n
import sitebuild

TARGETS = ' / '.join(i18n.TARGETS)


def wanted_langs(argv):
    for i, a in enumerate(argv):
        if a.startswith('--lang='):
            value = a.split('=', 1)[1]
            if not value:
                raise ValueError('--lang 后面要跟 %s' % TARGETS)
            return [value]
        if a == '--lang':
            if i + 1 >= len(argv) or argv[i + 1].startswith('-'):
                raise ValueError('--lang 后面要跟 %s' % TARGETS)
            return [argv[i + 1]]
    return list(i18n.TARGETS)


def main():
    argv = sys.argv[1:]
    try:
        langs = wanted_langs(argv)
    except ValueError as e:
        print('参数错误：%s' % e)
        return 2
    for lang in langs:
        if lang not in i18n.TARGETS:
            print('未知语言：%s（可用：%s）' % (lang, TARGETS))
            return 2
    failed = []

    if '--no-check' not in argv:
        # 对照页由中英两份内容配对而成：只建 both 时也要先验两边。
        if 'zh' in langs or 'both' in langs:
            print('── 校验内容层（中文）──────────────────────')
            if check.main() != 0:
                print('\n校验失败，构建中止')
                return 1
            print()
        if 'en' in langs or 'both' in langs:
            print('── 校验内容层（英文）──────────────────────')
            try:
                # 延迟导入：译名表若损坏，不能在启动时拖垮中文构建
                import check_en
                en_rc = check_en.main([])
            except (Exception, SystemExit) as e:
                # 英文稿正在翻译时，解析/结构异常不能拦住已经合格的中文版
                print('英文版校验中止：%s' % e)
                en_rc = 1
            if en_rc != 0:
                print('\n英文版校验失败：跳过英文与对照页构建，dist/en/ 保留上一版')
                failed.append('en')
            print()

    if 'zh' in langs:
        print('── 构建（中文）────────────────────────────')
        sitebuild.build('zh')
    if 'en' in langs and 'en' not in failed:
        print('── 构建（英文）────────────────────────────')
        try:
            sitebuild.build('en')
        except (Exception, SystemExit) as e:
            # HTML 是整页渲染成功后才原子替换；这里失败不会留下半截英文页
            print('\n英文构建失败：%s' % e)
            print('dist/en/ 保留上一版；中文版已照常构建')
            failed.append('en')
    if 'both' in langs:
        print('── 构建（中英对照）────────────────────────')
        if 'en' in failed:
            # 对照页由中英两份配对而成，英文那份没更新就不该重出
            print('英文版未更新：跳过对照页，dist/zh-en/ 保留上一版')
            failed.append('both')
        else:
            try:
                sitebuild.build('both')
            except (Exception, SystemExit) as e:
                print('\n中英对照页构建失败：%s' % e)
                print('dist/zh-en/ 保留上一版；单语版已照常构建')
                failed.append('both')

    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
