# 海投助手

**用一份简历，为不同岗位分别写求职信、整理投递材料。**

海投助手是一款适用于 Codex 等 AI 助手的求职技能。它从简历中挑选与岗位相关的经历，按招聘要求拟好邮件主题，把求职信、简历和确认过的附件分岗位整理好。

你可以只在本地准备材料，也可以让它在腾讯企业邮箱查重并保存草稿。**邮件由你审核后手动发送，已有草稿不会被删除或覆盖。**

[下载海投助手](https://github.com/livreee/haitou-zhushou/releases/latest) · [配置与登录](references/setup-guide.md) · [常见问题](references/pitfalls.md) · [技能说明](SKILL.md)

## 一次准备三个岗位，会得到什么？

假设你设计过问卷、分析过调研数据，还写过一份行业报告。把简历和三条招聘信息交给海投助手，它会根据各自的要求分别处理。

| 招聘信息 | 海投助手会怎么做 |
| --- | --- |
| 用户研究实习生，要求有问卷调研经验 | 在求职信中突出你如何设计问卷、分析结果，按招聘方指定的格式拟定邮件主题 |
| 行业研究助理，欢迎附研究作品 | 在信中说明你的研究方法。经你确认作者身份并同意附上后，再把报告放入这个岗位的文件夹 |
| 运营实习生，只接受官网申请 | 单独列出公司、岗位和网申入口，提醒你去官网申请，不猜测收件地址 |

选择本地打包后，每个有投递邮箱且材料齐全的岗位都会有独立的文件夹，里面包含求职信、投递信息、按邮件主题命名的简历 PDF，以及你确认附上的材料。

## 第一次使用

1. 在 [发布页](https://github.com/livreee/haitou-zhushou/releases/latest) 下载 `haitou-zhushou-1.1.2.zip` 并解压。
2. 将解压后的 `cover-letter-jd-writer` 文件夹放进助手的技能目录。Codex 用户可放到 `~/.codex/skills/`。为兼容旧版，安装目录和调用名保留不变。
3. 打开新会话，附上简历和招聘信息，试试下面这段话。

> 用海投助手帮我准备这三个岗位的申请。每封信选一段最相关的经历，邮件主题按招聘要求写。先把材料整理到本地，需要补充的附件先问我。没有投递邮箱的岗位单独列出来。

也可以直接输入 `$cover-letter-jd-writer` 调用。仅写信无需登录邮箱。本地打包需要 Python 3.10 或更高版本。

## 保存到腾讯企业邮箱（可选）

按[配置与登录指南](references/setup-guide.md)安装 Playwright 和 Chromium，在本机扫码登录。确认本地材料后，可以这样说。

> 把我确认过的申请存进腾讯企业邮箱草稿箱。已有草稿的收件人跳过，保存后逐封核对主题、收件人、正文和附件，列出需要我处理的岗位。

查重按完整邮箱地址匹配。同一收件人对应多个岗位时，后续岗位会跳过。当前支持可识别的中文单页草稿箱，每封邮件可填写一位收件人和至多一位抄送。遇到分页或无法确认保存结果时，请先人工检查草稿箱。

请将简历、个人配置、登录态和二维码保存在私人目录，勿上传到 GitHub。

<details>
<summary>手动运行脚本与测试</summary>

写信由 AI 助手完成。脚本读取已填好的配置，负责整理文件和操作草稿。将[配置模板](assets/config.template.json)复制到仓库外的 `../my-applications/config.json`，填好本人资料和岗位信息。相对路径以配置文件所在目录为准。

在技能根目录运行以下命令，检查环境并生成本地投递包。

```sh
python scripts/check_environment.py --capability build_packages
python scripts/build_packs.py --config ../my-applications/config.json
```

附件缺失时会跳过该岗位，继续处理其余岗位。已有文件完全相同时会复用，内容变化时请另选目录。请自行打开 PDF 核对内容和作者。

完成邮箱配置后，以下三条命令依次用于只读查重、保存新草稿和复核草稿。只想查重时仅运行第一条。

```sh
python scripts/write_drafts.py --config ../my-applications/config.json dedup
python scripts/write_drafts.py --config ../my-applications/config.json write
python scripts/verify_drafts.py --config ../my-applications/config.json
```

运行离线测试。

```sh
python -m unittest discover -s tests -v
```

测试使用合成资料和本地模拟邮箱。缺少 Playwright 或匹配的 Chromium 时会跳过浏览器用例。

</details>

邮箱功能已在模拟页面测试，尚未在真实腾讯企业邮箱中完成端到端验证。网页改版可能影响兼容性。
