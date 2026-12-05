"""内容加载：解析 content/ 下的 Markdown（YAML frontmatter + ::: 块）。

路径全部锚定仓库根（src/render/ 的上两级），不依赖进程 cwd——
入口脚本不再需要 os.chdir。
"""
import os
import re

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONTENT_DIR = os.path.join(ROOT, 'content')
PRINCIPLES_DIR = os.path.join(CONTENT_DIR, 'principles')


def read(path):
    """以 UTF-8 读一个文件。path 相对仓库根（'content/site.yaml'）。"""
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    return open(path, encoding='utf-8').read()

# ::: <type> [label]
BLOCK_RE = re.compile(r'^:::\s+(\S+)\s*(.*)$')
CLOSE_RE = re.compile(r'^:::\s*$')


class FrontLoader(yaml.SafeLoader):
    """SafeLoader，但 bool 只认 true/false（不把 no/on/off/yes 当布尔）。

    YAML 1.1 会把 `no:` 解析成 False，而本站的 `no` 是「编号」字段。
    """


# 移除继承来的 bool 隐式解析器（no/on/off/yes/n/y 都会命中），再只认 true/false
FrontLoader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag != 'tag:yaml.org,2002:bool']
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
FrontLoader.add_implicit_resolver(
    'tag:yaml.org,2002:bool',
    re.compile(r'^(?:true|True|TRUE|false|False|FALSE)$'),
    list('tTfF'))


def parse_frontmatter(text):
    """拆出 YAML frontmatter 与正文。

    行尾先归一成 LF：Windows 编辑器存成 CRLF 时，`---` 后面跟的是 `\\r`，
    下面的 startswith 会失配，报一句与原因无关的「缺少 frontmatter」。
    """
    text = text.replace('\r\n', '\n')
    if not text.startswith('---\n'):
        raise SystemExit('缺少 frontmatter（文件须以 --- 开头）')
    end = text.index('\n---\n', 3)
    fm = yaml.load(text[4:end], Loader=FrontLoader)
    body = text[end + len('\n---\n'):]
    return fm, body


def parse_blocks(body):
    """把正文按 ::: 块切开。

    每个块：散文型（core/exp/evi/aside）正文为 Markdown；
            结构化型（duo/tips/…）正文为 YAML 载荷。
    """
    blocks = []
    cur = None
    buf = []

    def flush():
        if cur is None:
            return
        t = cur['type']
        raw = '\n'.join(buf)
        if t in ('core', 'exp', 'evi', 'aside'):
            # 块头参数：evi/aside 的标签，exp 的 margin-top
            arg = cur.get('arg', '')
            if t in ('evi', 'aside'):
                cur['label'] = arg
            elif t == 'exp' and arg.startswith('gap='):
                cur['gap'] = arg[4:]
            cur['md'] = raw.strip()
        else:
            payload = yaml.safe_load(raw) or {}
            cur.update(payload)
            cur['type'] = t
        blocks.append(cur)

    for line in body.split('\n'):
        m = BLOCK_RE.match(line)
        if m and not CLOSE_RE.match(line):
            flush()
            cur = {'type': m.group(1), 'arg': m.group(2).strip()}
            buf = []
            continue
        if CLOSE_RE.match(line):
            flush()
            cur = None
            buf = []
            continue
        if cur is not None:
            buf.append(line)
    flush()
    return blocks


def load_principle(path):
    text = open(path, encoding='utf-8').read()
    fm, body = parse_frontmatter(text)
    fm['blocks'] = parse_blocks(body)
    return fm


def load_all_principles(directory=None):
    """读一个目录下的全部原则卡。缺省是中文目录 content/principles/；
    英文版在 content/en/principles/，由调用方传目录。"""
    directory = directory or PRINCIPLES_DIR
    out = []
    for fn in sorted(os.listdir(directory)):
        if fn.endswith('.md'):
            out.append(load_principle(os.path.join(directory, fn)))
    return out


def load_yaml(path):
    """读 content/ 下的 YAML（path 相对仓库根，如 'content/site.yaml'）。

    用 FrontLoader（bool 只认 true/false）而不是 safe_load：
    YAML 1.1 会把 `no:` 这类键解析成布尔 False——site.yaml 的
    appendix.groups 里恰好有 `no: 附A`，用 safe_load 会拿到 {False: '附A'}。
    """
    return yaml.load(read(path), Loader=FrontLoader)
