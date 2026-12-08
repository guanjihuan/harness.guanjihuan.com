# 开发与设计约定

[返回 README](../README.md)

## 设计走查

以下探针单独运行，不在 `verify.py` 链内；输出一律用于定位问题，措辞仍需人工判断。

```bash
python tools/shots_new.py      # 桌面 / 移动 / 米纸三套截图 → shots/current/（已入 .gitignore）
python tools/probe_numbers.py  # 徽章宽度、H1 溢出定点测量
python tools/probe_wording.py  # 旧卷名 / 旧编号残留文案体检
python tools/probe_align.py    # 附A 金句 ↔ 卡片原句、附B 术语名 ↔ 正文出现
python tools/probe_flavor.py   # AI 感句式 / 绝对化 / 破折号密度 / 超长句
python tools/probe_flavor.py --dup  # 跨卡 12 字窗口重复；指路名和共用术语的重复是设计
python tools/probe_responsive.py  # 三版 × 多视口 × 逐页的横向溢出 / 裁切 / 顶栏重叠
```

`check.py` 守内容逻辑骨架：frontmatter 必填字段齐全、id/编号唯一、引用指得到、卷序与卷内编号连续、附D 挂靠双向闭合、附A 金句与原则一一对应、术语在正文出现过、图示块格数与 CSS 列数对得上等。`smoke_test.py` 的条数断言从产物现场读数互相比对，增删原则不会误报。

排版基线入库（`shots/audit-layout.json`），换机克隆后 `--compare` 才有基线可比；不带参数运行 `python tools/audit_layout.py` 则测量并刷新基线。

## 实现细节

正文散文的括号路标由 `src/render/refs.py` 剥掉、`reflinks.py` 转链，规则见文件内注释。

| 约定 | 原因 |
|---|---|
| 模板默认自动转义（`select_autoescape(default=True)`） | `select_autoescape(['html'])` 对 `*.html.j2` 不生效，等于全站不转义 |
| 内联的 CSS/JS 用 `Markup` 包一层 | 否则 `&&`、`"` 被转成实体，脚本语法报错 |
| Markdown 实例每次转换前 `reset()` | 模块级单例会跨块累积脚注与链接定义 |
| 读取含 `no:` 的 YAML 用 `FrontLoader` | YAML 1.1 会把 `no` 解析成 `False`，附录编号校验可能静默失效 |
| 卷色分 `--vol-*`（文字）与 `--volbg-*`（实心底色）两组 token | 一个颜色兼两职必有一边对比度不达标 |
| 排版令牌（`--sp`/`--lh`/`--topbar-h`）必须留在 `:root` 块内 | 主题反转时连令牌一起挪走，间距与 scroll-margin 全站静默失效 |
| 两套主题都要过 AA | 默认墨面（暗），亮色米纸是覆盖态；亮色最容易漏（卷色当 11.5–13.5px 小字） |
| 吸顶/fixed 元素的响应式用视口宽度 | fixed 元素不在 `.main` 内，`@container main` 查不到 |
| 产物原子写（唯一临时文件 → `os.replace`） | 直接写会先截断目标；固定临时文件名还会在并行构建时相撞 |
| 「内容校订」日期取 `content/` 最近一次提交（工作区有未提交改动时取当天） | 用构建时刻当校订日期，内容没动、只是重新构建一次，页脚与 `dateModified` 就跟着往前走 |
| 浏览器工具用 `wait_until='load'`，页面一律屏蔽访客统计（`serve.new_page()`；自建上下文里用 `serve.stub_stats()`） | `networkidle` 要等第三方统计请求落地；`load` 也要等 async 脚本——断网或对方不可达时，审计与测试会因与产物无关的原因超时或失败 |
| 六个浏览器工具的启动样板只有一份：`tools/serve.py` 的 `session()`；`main()` 里写 `return await run(...)` | 样板各抄一遍时，`audit_search` 与 `audit_wheel` 把 `run()` 的返回值丢在了 `try/finally` 里，`sys.exit(None)` 的退出码是 0——闸门在浏览器里量出了一堆失败，却向 `verify.py` 报「通过」（2026-12-05 查出） |
| 连写编号（`方法09、10、11` / `方法09–11` / `方法01/02/03`）的形状只有一份：`reflinks.SERIES_RE`，校验（`check.py` 20 段）与转链共用 | 校验认得的连写写法必须正好是转链会展开的写法。两处各写各的时，「方法09、10、11」校验只认首段、「方法09至11」转链不认：删掉中间那条之后，转链整体放弃（读者拿到一段死文本），校验却放行。校验还会扫图示格、公式注释这些不转链的字段：那里写了编号就必须指得到东西 |
| 产物行尾固定 LF（`write_atomic` 用 `newline='\n'`） | 文本模式默认按平台翻译行尾：同一份内容在 Windows 上构建出 CRLF、在 Linux 上构建出 LF |
| 分页模式下的翻页与跨页锚点跳转一律 instant | `html{scroll-behavior:smooth}` 会把 `scrollTo(0, 0)` 变成动画：新页比旧页高时先按旧位置摆位，再花半秒滚回页首。`?view=all` 的连续视图里所有页本就显示，点锚点保持连续并按通常的 smooth 滚到目标 |
| 卷内原则卡保持单列；短并列内容才用网格 | 同排长卡容易产生高差和大片空洞，组级两栏因此停用 |
| 散文不设行宽上限，行高走 `--lh-*` 阶梯、间距走 `--sp-1..4` 梯度 | 同一字号必须落在同一档行高上 |
| 打印是独立版面（`print.css`） | 深底代码块上纸是一块墨，链接要加下划线 |
| 两版共用 id、锚点与内容结构，语言只换显示层 | 语言切换才能带着 `#d03`、`#apx-src` 或 `?view=all` 落到同一位置；英文版因此不另编一套锚点 |
| 中英对照页不另存内容：`render/bilingual.py` 按结构配对中英两份派生上下文 | 改内容只改 `content/` 与 `content/en/` 两处；对照页的 id、计数、链接与分页沿用中文结构。文字字段变成 `Bi`（中文一行、英文下一行），相同的结构字段保持单值；属性与复制文本用 `plain` / `zhText` 收成一种语言 |
| 对照页的转链表按行切换（`reflinks.snapshot/restore` + `Langs.use`） | 中文认「名称」、英文认 `[[Name]]`，编号表也各是各的；渲染哪一行就装哪一版的表，否则英文路标不会转链，或把中文编号规则套到英文上 |
| 语言切换只有一个按钮，按 中文 → 对照 → 英文 循环（`i18n.lang_next`） | 三档共用同一处锚点 / 查询串同步逻辑；按钮显示「下一档」的名字，不显示当前档 |
| 中文编号是 `目标01`，英文是 `Goals 01`；引用正则按语言各建一份 | 英文前缀与数字之间有空格，中文没有；`reflinks.Patterns` 同时供转链和校验使用，编号形状因此只在这一处定义 |
| 英文名称路标用 `[[Name]]`，中文用「名称」 | 英文没有与「」等同的专有引号；双引号仍是普通引文。`[[ ]]` 转链后只显示名称，不带方括号 |
| 英文界面文案只取自 `content/ui.yaml` 的 `en`，脚本通过 `t(key, vars)` 读取 | 模板和 JS 不再各写一份英文提示；`window.UI` 在 `<head>` 注入，先于 `theme.js` |
| 英文排版覆盖集中在 `i18n.css`，并排在 `responsive.css` 之后 | 拉丁字体、较长计数单位、英文五词标题和窄屏语言入口都需要覆盖；散进各基础文件会让中文排版基线难以判断 |
| 英文校验收 `×` 错误与 `·` 落后两类 | 块序、出处数量等不影响英文独立成立的差异只提示；缺整张卡、缺卷/组、组内漏卡、编号重复或与中文不符、译名不一致、死引用、术语落点缺失会使英文构建跳过。中文构建不受影响，英文保留上一份产物 |
| 英文卡在组内的收录要单独做覆盖检查 | 页面按 `volumes.yaml` 的 `g.cards` 渲染，不是遍历原则目录；文件存在但漏进组、同卡重复收录、整卷或整组缺失，都不能只靠逐卡检查发现 |
| 英文编号连写逐个展开校验 | `Methods 01–99` 不能只查首段；省略前缀的后续编号与转链 `reflinks.Patterns['en']` 共用形状，查不到的编号会在页面上留下死文本 |
| 翻页后语言切换在点击时按当前 URL 再同步 | `pushState` 改 hash 不触发 `hashchange`；只在 `hashchange` 同步会让切换链接停在旧锚点 |
| `ui.yaml` 英文键与占位符由 `i18n.ui_strings('en')` 对照中文校验 | 模板里缺失的键会被 Jinja 渲染成空串；少一个按钮名或 `{scene}` 不会自己报错。中文构建不读取这项配对，避免英文界面缺键拖住中文发布 |
| 英文计数走 `unit(n, 'unit_items')` 与 `*_one` 单数键 | `1 items`、`1 hits` 这类错误来自把中文量词直接套到英文；hero 统计的 `unit_one` 在 `site.yaml` 里单独配置 |
| 英文页分享图使用绝对地址 `https://harness.guanjihuan.com/en/og.png` | 英文图由 `tools/make_og_en.py` 生成、构建时复制到 `dist/en/og.png`；相对地址或根目录的中文图都会让英文分享卡片文不对题 |
| 英文通读时长按英文词数估算（约 230 词/分钟），仍由 `howto.minutes_per_card` 派生 | 英文约 2.66 万词，不能沿用中文的 1.8 分钟/条；改稿后按实际词数重估 |
