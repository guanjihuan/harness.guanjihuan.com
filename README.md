# 智能体管理原则与实践 · Agent Harness

**Harness the work, not the agent.** 给 AI 员工搭建工作台、工具与制度。

五卷原则：目标 · 边界 · 方法 · 兜底 · 趋势。全站 8 页，支持分页、连续阅读、打印和锚点深链。

中文版是默认版本。右上角的语言钮点击一次切一档，循环顺序是 **中文 → 中文/EN（中英对照）→ EN → 中文**。窄屏放不下全称，钮上的「中文/EN」缩成「中英」，钮本身始终留在右上角。切换时保留当前锚点与 `?view=all`，三版的原则 id、分组 id 和附录锚点相同。对照页沿用单语版的版式，中文之后紧跟同一段英文，不另分双栏。

## 快速开始

需要 Python 3.10+。

```bash
pip install -r requirements.txt
python -m playwright install chromium  # 全量浏览器验证需要
python build.py
```

`dist/index.html` 是中文页，`dist/en/index.html` 是英文页，`dist/zh-en/index.html` 是中英对照页；三页的 CSS/JS 全部内联。`dist/` 包含各版共用的 `icon.jpg`、中文分享图 `og.png`，`dist/en/og.png` 是英文分享图。本地预览、验证和发布都以 `dist/` 为站点根，**发布时上传整个 `dist/`**，只传 HTML 会缺图标、分享图和英文版、对照版。

`python build.py` 默认校验并构建三版；只建一版用 `python build.py --lang zh`、`--lang en` 或 `--lang both`。对照页由中英两份渲染上下文（模板拿到的数据）按结构配对生成，不另存一份内容；只建 `both` 时两边的内容都会校验。英文内容校验不过时，中文页仍会更新，英文页与对照页保留上一份产物，构建最后返回非零退出码。原则与附录条数、页序和统计由内容派生，不另行手写。设计演进大事记与跨轮教训见 [docs/CHANGELOG.md](docs/CHANGELOG.md)。

## 目录

```text
content/          中文内容：原则、卷定义、附录和站点元信息
  principles/     每条原则一个 Markdown 文件（d01.md … t09.md）
  volumes.yaml    五卷与附录：序号、卷问、描述、分组
  appendix.yaml   附录：金句 / 术语 / 提示词 / 依据
  site.yaml       首屏、五卷地图、公理、读法与末页「关于我」
  ui.yaml         两版界面文案（顶栏、按钮、提示、页脚）
  en/             英文版镜像：principles/、volumes.yaml、appendix.yaml、site.yaml
    glossary.yaml 固定译名：卷名、组名、原则名、术语名、标签与槽位
src/              代码：样式、脚本、模板、内容加载与双语构建
  assets/         icon.jpg 标签图标；og.png 社交分享图
tools/            验证工具、翻译辅助与走查探针
verify.py         一键串联全部验证
dist/             构建、预览和发布目录
docs/             改动史与开发约定
shots/            截图和审计输出；排版基线 JSON 入库
```

`tools/research/` 等过程产物只留磁盘，不提交。

## 验证

```bash
python verify.py               # 构建并依次跑完九道闸，任一失败即停
python verify.py --quick       # 中英内容、三版 HTML/锚点、各版名称路标（正文里的名称自动转成站内链接）
python verify.py --no-build    # 产物已是最新时跳过构建
```

九道闸也可单独运行：

| # | 命令 | 检查内容 |
|---|---|---|
| ① | `python build.py` | 中英内容校验与三版构建；只校验中文跑 `python src/check.py`，只校验英文跑 `python src/check_en.py` |
| ② | `python tools/check_validity.py dist/index.html dist/en/index.html dist/zh-en/index.html` | 三版 HTML 闭合、重复 id、失效页内锚点与缺失的本地资源 |
| ③ | `python tools/audit_reflinks.py` | 各版已登记名称不得残留为不可点文本；英文产物不得出现 `[[ ]]`；对照页中英各查一遍 |
| ④ | `python tools/smoke_test.py` | 中文搜索、复制、主题、锚点、分页等行为 |
| ⑤ | `python tools/smoke_en.py` | 英文搜索、翻页、语言切换、锚点延续与窄屏入口 |
| ⑥ | `python tools/smoke_both.py` | 对照页中英两行、顺序排版、循环切换、双语搜索与锚点延续 |
| ⑦ | `python tools/audit_search.py` | 搜索过滤与页面结构 |
| ⑧ | `python tools/audit_layout.py --compare` | 排版审计，对照基线且不刷新 |
| ⑨ | `python tools/audit_wheel.py` | 滚轮和触屏的页边界翻页 |

走查探针、`check.py` 的完整职责和排版基线说明见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

## 写内容

一条原则就是 `content/principles/*.md` 中的一个文件：YAML frontmatter + `:::` 块。

```markdown
---
id: d01
no: 目标01
title: 智能体是工具，也是员工
short: 智能体是工具，也是员工
summary: 一句话摘要
role_md: 这条原则在框架里的位置
volume: dao
group: g-dao-1
---
::: core
卡片首句，加粗、卷色高亮。
:::
::: exp
释义段落。
:::
::: evi 实践
证据块，标签只允许 实践 / 延伸 / 边界。
:::
```

块类型：`core` `exp` `evi` `aside` `tips` `duo` `spectrum` `steps` `ratio` `formula` `plan` `map`。散文型写 Markdown，结构化型写 YAML 载荷。`exp` 可带 `gap=`，只接受 6/12/18/24px。

### 内容约定

- **编号只在徽章、复制链接和附录索引里**：正文写到原则的完整 `short` / `title` 或附B 完整术语名时，置于「」内会自动转成站内路标；手写 `<a>`、用标题片段充当条目名，都不会转链。
- **`title` 与 `short` 同步对读**：卡头用完整 `title`，总表、侧栏和复制链接用紧凑 `short`。两者都进路标注册表，改一个时要检查另一个。
- **`summary` 写给首读者**：说明这条原则回答什么，供总表和搜索使用；整句复述 `core`、生造站内才懂的压缩词，都会让摘要失去作用。
- **单一来源**：卷标题、总表和侧栏都由 `volumes.yaml` 派生；五卷 `ord` 必须为 1–5 连续整数。
- **主张与出处分开**：卡片只放主张，外部依据放附D。附D 条目与卡片互相指向，两边必须都挂上，「挂了但卡不认」和「卡认了但没挂」都会导致构建失败。
- **术语必须能在正文找到**：附B 术语名要在正文出现，否则速查链接会成为死路。
- **分享图需手工核对**：分享图里的条数由内容现算，但卷名与首屏主张是分享图专用的文案，改了不会自动更新；增删原则、改卷名或首屏主张后要检查。中文图运行 `python tools/make_og_zh.py`、英文图运行 `python tools/make_og_en.py` 重新生成，再构建。

### 新增一条原则

1. 在 `content/principles/` 新建卡片，`no` 与文件名 id 对应，卷内编号连续。
2. 在 `content/volumes.yaml` 把它加入某组，组内顺序与编号升序一致。
3. 在 `content/appendix.yaml` 的附A 补一张金句卡，`refs` 指向新编号；附A 与原则一一对应。
4. 若引用外部依据，在附D 补出处，把编号写入其 `tags`，并在卡片正文写「依据见附D」。
5. 在 `content/en/glossary.yaml` 登记英文 `title` / `short`，并翻译 `content/en/principles/<id>.md`；否则英文构建会跳过该版并提示缺卡。

### 维护英文版

中文内容是底稿，英文镜像（`content/en/` 下的同名文件）保持相同的 id、块序、结构化条目数、`refs` / `tags` 和附录锚点。英文编号写 `Goals 01`、`Boundaries 02`、`Methods 03`、`Harness 04`、`Trends 05`；术语、卷名、组名、原则名、块标签、提示词槽位与出处类型以 `content/en/glossary.yaml` 为准。

英文正文里的名称路标写成 `[[英文名称]]`，名称与译名表逐字相同；附录组写 `Appendix D`。普通引号用 “…”，未登记的名称不写进 `[[ ]]`。`summary`、`role_md` 和各块字段都要翻译，只译标题不算完成。

```bash
python tools/en_helper.py brief d01 f01   # 查看固定译名、必现术语、附录提及与路标
python src/check_en.py d01 f01            # 只检查正在翻译的卡
python src/check_en.py                    # 全量检查，并列出落后于中文的结构
python src/check_en.py --strict           # 差异也按失败处理
```

`check_en.py` 的 `×` 是英文版自身的错误；`·` 是与中文版的差异提示。中文新增分组、调整块序或增删出处后，按提示同步英文即可。界面上的按钮、提示语和页脚文字都在 `content/ui.yaml`，模板与脚本不另写一份。英文页的排版差异集中在 `src/styles/i18n.css`，包括拉丁字体、较长的计数单位、五词标题和窄屏语言入口。

样式、模板、主题和排版的实现注意事项见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。
