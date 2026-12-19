# 本地配置与登录

需要 Python 3.10 或以上。将 [配置模板](../assets/config.template.json) 复制到仓库外的个人目录。以下命令假设从技能根目录执行，`config.json` 和 `probe-results.json` 请替换成私人目录下的实际路径，含空格时给路径加引号。

## 配置

- `resume_pdf` 是简历，`own_report_pdf` 仅用于已确认由本人撰写的报告，`pack_root` 是投递包输出目录。配置文件中的相对路径均相对于配置文件目录。
- `sender_phone` 必须填写，落款中须包含相同号码。每个 `jobs[]` 条目需要稳定且唯一的岗位编号 `key`、唯一目录名 `folder`、收件人 `to`、主题 `subject`、段落数组 `paras` 或 UTF-8 文本路径 `body_file`。`cc` 可留空。收件人和抄送各支持一个普通邮箱地址。
- 勾选 `attach_report` 前确认作者和授权。`github_link` 非空时应与正文中的 GitHub 地址一致。`suggested_materials` 仅供记录，`attach_materials` 为用户已确认的文件路径数组。
- 无邮箱岗位在 `no_email_jobs` 记录。默认核验所有有收件人的岗位。旧版可选的 `verify_targets` 按 `sh` 对应唯一岗位，仅核验选中项。旧版 `remove_old_emails` 仅用于查重统计。
- `MAIL_STATE_FILE` 优先于 `state_file`。使用单独的私人 JSON 文件，限制为当前用户可读写。`MAIL_PROXY` 优先于 `proxy`，均未设置时直连。相对环境变量路径也以配置所在目录为基准。

## 启用可选的邮箱功能

```sh
python -m pip install playwright
python -m playwright install chromium
python scripts/check_environment.py --config config.json --capability login_mailbox
```

首次使用时运行下列命令，在打开的腾讯企业邮箱浏览器窗口自行扫码。默认等待 300 秒。已有可用会话可直接运行下一节的只读检查。

```sh
python scripts/login_mail.py --config config.json
```

无法显示窗口时可增加 `--qr 私有目录/qr.png`，用全新文件临时保存登录页截图。仅在本机查看，正常结束会清理，异常中断后请检查并移除残留截图。登录成功后的私有地址与登录态放在同一文件，勿上传、粘贴或共享。旧版配置含会话参数时，重新登录并移除配置中的 `home_url`。如需撤销会话，在邮箱账号安全设置中管理登录设备。

## 只读检查

```sh
python scripts/login_mail.py --config config.json --check > probe-results.json
python scripts/check_environment.py --config config.json --capability write_drafts --capability verify_drafts --probe-results probe-results.json
```

使用 UTF-8 重定向（如 PowerShell 7）。结果仅含状态、原因、目标和检查时间，超过 15 分钟请重新生成。只核验时可只指定 `--capability verify_drafts`。未提供检查结果时不会判定会话有效。环境检查不保证线上页面结构可用。

## 改写已有草稿

只在用户要求更新已存邮件时操作。改写和核验共用上面的 `write_drafts` 与 `verify_drafts` 环境检查。脚本沿用原配置的邮箱会话。执行前确认原稿和新版来自同一批次，操作期间避免在其他窗口编辑。

1. 保留原配置 `original.json`、原正文文件和原投递包。复制配置为同一私人目录下的 `revised.json`。用[写作规范](writing-conventions.md)改写正文，将新版 `pack_root` 指向新的输出目录。使用 `body_file` 时另存新文件并更新路径，清除优先级更高的 `paras`。岗位编号、收件人、抄送、主题和附件均保持不变。
2. 先生成新版投递包并只读比对。以下示例仅处理 `J01`，实际运行时替换成相应的私人文件路径和编号。

```sh
python scripts/build_packs.py --config revised.json
python scripts/revise_drafts.py --before original.json --config revised.json --key J01
```

3. `ready_to_revise` 表示原稿与预期一致，可以更新。`already_current` 表示草稿已是新版，会跳过。脚本先对比本地两份投递包的附件名和内容，再跨页定位唯一收件人，核对原稿正文、主题、地址、电话和附件名。
4. 仅在用户已要求写回时追加 `--apply`。指定多个岗位时两次命令都重复传入 `--key`，如 `--key J01 --key J03`。省略编号会处理新版配置中所有有收件人的岗位。

```sh
python scripts/revise_drafts.py --before original.json --config revised.json --key J01 --apply
```

`revised` 表示已保存并重新打开核验。遇到异常时后续岗位停止，之前保存的修改会保留。先用不带 `--apply` 的命令逐项查看状态，再决定后续操作。原稿已被手动改过、附件变化、收件人重复或原稿含复杂富文本时，请按[异常处理](pitfalls.md)核对，不要另建同名草稿。

[Python 下载](https://www.python.org/downloads/) · [Playwright 文档](https://playwright.dev/python/docs/intro) · [腾讯企业邮箱](https://exmail.qq.com/)
