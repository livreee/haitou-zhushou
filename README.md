# 求职信 JD 写作助手

根据招聘 JD 和简历准备中文求职信，生成每个岗位的投递材料。支持在腾讯企业邮箱查重、保存和复核草稿。**不会发送邮件或删除旧草稿。**

[下载技能包](https://github.com/livreee/cover-letter-jd-writer/releases/latest) · [技能说明](SKILL.md) · [配置与登录](references/setup-guide.md) · [常见问题](references/pitfalls.md)

| 你想做的事 | 需要什么 | 得到什么 |
| --- | --- | --- |
| 按 JD 写信 | 支持 Skill 的助手、简历和招聘信息 | 三段式正文、邮件主题、材料建议和无邮箱岗位清单 |
| 在本地整理附件 | Python 3.10+、已填写的配置与本人材料 | 求职信、与主题同名的简历 PDF、投递信息、已确认的附加材料 |
| 存入腾讯企业邮箱 | 另需 Playwright、Chromium 和本人邮箱授权 | 只读查重、逐封保存和回读核验结果 |

## 开始使用

下载 Release 中的 `cover-letter-jd-writer-1.1.1.zip`，解压后将整个 `cover-letter-jd-writer` 文件夹放进助手的技能目录。Codex 可使用 `~/.codex/skills/`。也可以将本仓库克隆到该目录。重新打开会话后试试以下请求。

> 用 $cover-letter-jd-writer 根据我的简历和这三份 JD 写中文求职信。先整理到本地，列出每个岗位建议附上的材料。缺少投递邮箱的岗位单列。

写信由助手完成。Python 脚本读取已整理好的配置，不自行调用模型。建议先打开本地投递包审阅内容，再决定是否写入邮箱。

## 本地打包

把 [配置模板](assets/config.template.json) 复制到仓库外。例如在仓库的同级目录创建 `my-applications/`，将配置、简历和附加材料放在其中。替换示例邮箱、主题、电话及正文。配置里的相对路径以配置所在目录为准。

在本仓库根目录执行以下命令。

```sh
python scripts/check_environment.py --capability build_packages
python scripts/build_packs.py --config ../my-applications/config.json
```

每个有邮箱的岗位对应一个文件夹。附件缺失时跳过该岗位，其他岗位继续处理。已有内容完全相同会复用，发生变化请另选目录。脚本检查简历和报告的 PDF 扩展名与文件头，仍需自行打开确认内容及作者。

## 可选的邮箱操作

先按[配置与登录指南](references/setup-guide.md)完成本机扫码与登录检查。下面三条命令分别用于只读查重、保存新草稿、复核。只需查重时仅运行第一条。

```sh
python scripts/write_drafts.py --config ../my-applications/config.json dedup
python scripts/write_drafts.py --config ../my-applications/config.json write
python scripts/verify_drafts.py --config ../my-applications/config.json
```

- 按完整收件人地址查重，遇到已有草稿就跳过。旧版的 `remove_old_emails` 只做统计。
- 自动化适用于可识别的中文单页草稿列表，每封支持一位收件人和至多一位抄送。多页、控件变化或核验失败时会停止自动写入，先检查邮箱有无自动保存的草稿。
- 请将真实配置、简历、求职信、登录态和二维码留在个人设备上。勿提交到 Git，也不要在 Issue 中粘贴登录地址或浏览器日志。

## 验证

```sh
python -m unittest discover -s tests -v
```

测试使用合成资料和拦截网络请求的本地模拟邮箱，覆盖打包、查重、保存前拦截和保存后回读。缺少 Playwright 或匹配的 Chromium 时会跳过浏览器用例。当前版本未在真实腾讯企业邮箱上完成端到端验证，网页改版可能影响兼容性。
