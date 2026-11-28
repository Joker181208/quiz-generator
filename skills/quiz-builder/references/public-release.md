# 公开仓库发布

## 进入条件

- 用户明确要求公开仓库、开源发布或 GitHub 同步。
- 已按 [隐私边界](privacy.md) 完成暂存文件和历史 blob 扫描，真实题库、凭据、作答记录、云 ID 和描述符均未进入公开范围。
- 仓库根目录已有 README，不能只提交代码。

## README 最低内容

公开仓库的 README 至少说明：

1. 项目解决什么问题；
2. 环境要求与快速开始；
3. 核心输入/配置契约；
4. 目录结构与唯一源；
5. 测试命令与验收范围；
6. 云端发布方式（如适用）；
7. 隐私、安全与已知限制。

README 只写用户需要知道的使用方法，不写内部施工过程、云 ID、恢复记录或个人路径。

## GitHub 命名

- GitHub repository slug 使用 ASCII 小写连字符；中文项目名放在 description。
- 中文 slug 可能被 GitHub 自动归一化成无效名称。提交前 fail-closed 校验 owner、name、visibility。
- 建库页可见性默认可能是 Public；必须明确断言目标可见性后再提交。
- 需要改名时优先用 Settings 表单；若 UI 返回 `You can’t perform that action at this time.`，检查表单 action 与 CSRF 后，可用同源表单 POST 提交一次，然后读取最终 URL。不要循环重试。

## 推送前安全门

- 按 `security-scan` 技能解析 L2/L3 可用性；L3 关闭时保持静默并继续，开启时先提交、再询问是否运行 L3，不能把提交和推送合并成一条命令。
- 公开提交前重新扫描当前 tracked 文件与可达历史 blob；每条“零命中”规则先用 canary 验证扫描器可见。
- `.gitignore` 必须覆盖 `.qoder.site` 和 `.*.qoder.site`，但忽略规则不能替代扫描。

## 推送与回读

```bash
git remote add origin "<repo-url>"
git push -u origin main
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

本地 HEAD 与远端 `main` HEAD 必须一致。推送成功不等于公开可见性正确；再读取仓库页面确认 Public，并通过 GitHub API 或页面文件列表确认内容存在。

## 交付证据

- 仓库 URL、可见性、默认分支；
- 本地 HEAD 与远端 HEAD；
- README 链接与快速开始命令；
- 测试结果、泄漏扫描结果；
- 未验证项与已知限制。
