# 开发与设计约定

[返回 README](../README.md)

## 设计走查

以下探针不进 `verify.py` 链，输出主要用于定位问题，措辞仍需人工判断。

```bash
python tools/shots_new.py      # 桌面 / 移动 / 米纸三套截图 → shots/current/（已入 .gitignore）
python tools/probe_numbers.py  # 徽章宽度、H1 溢出定点测量
python tools/probe_wording.py  # 旧卷名 / 旧编号残留文案体检
python tools/probe_align.py    # 附A 金句 ↔ 卡片原句、附B 术语名 ↔ 正文出现
python tools/probe_flavor.py   # AI 感句式 / 绝对化 / 破折号密度 / 超长句
python tools/probe_flavor.py --dup  # 跨卡 12 字窗口重复；指路名和共用术语的重复是设计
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
| 浏览器工具用 `wait_until='load'`，冒烟测试把访客统计脚本换成空脚本 | `networkidle` 要等第三方统计请求落地；断网或对方不可达时，审计与测试会因与产物无关的原因失败 |
| 翻页与跨页锚点跳转一律 instant | `html{scroll-behavior:smooth}` 会把 `scrollTo(0, 0)` 变成动画：新页比旧页高时先按旧位置摆位，再花半秒滚回页首 |
| 卷内原则卡保持单列；短并列内容才用网格 | 同排长卡容易产生高差和大片空洞，不要恢复组级两栏 |
| 散文不设行宽上限，行高走 `--lh-*` 阶梯、间距走 `--sp-1..4` 梯度 | 同一字号必须落在同一档行高上 |
| 打印是独立版面（`print.css`） | 深底代码块上纸是一块墨，链接要加下划线 |
