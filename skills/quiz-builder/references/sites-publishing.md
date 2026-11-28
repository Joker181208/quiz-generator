# Qoder Sites 发布

## 授权与目录

- 仅在用户明确授权云端资源与发布时执行；本地交付不创建云资源。
- 使用 `qoder_sites` MCP 工具，不虚构 CLI、API 端点或凭据参数。
- 先调用 `get_context`，读取当前会话目录、已验证站点和 `runtime.host`；不要自造 session、账号或 API origin。
- 保留现有 Project/Site ID、地址和访问范围；空列表、权限错误或账户变化不等于可以新建替代站点。
- 将新站点保持为私有；公开访问需要单独明确授权。

## 准备发布目录

- 将静态单文件页复制到原项目内专用 `dist/index.html`，发布时使用 `webDirectory:"dist"`，不要使用项目根目录。
- 将云端项目放入新版本目录，避免覆盖既有交付。
- 调用 `<技能目录>/scripts/new_project.py` 的 `scaffold` 生成 cloud 页和后端：

```bash
python - "<项目目录>" "<题库>" "<配置>" "<技能目录>/scripts" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[4])
from new_project import scaffold

target = Path(sys.argv[1])
bank = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig"))
config = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8-sig"))
paths = scaffold(target, bank, config, with_backend=True)
for path in paths:
    print(path)
PY
```

- 将 `<项目目录>/site` 作为 Sites 的 `projectRoot`，将 `web` 作为 `webDirectory`，将 `function` 作为 `functionDirectory`。
- 将 `site/schema.sql` 留在 Function 包外；保留 `site/function/index.ts`、`site/function/routes.mjs` 与平台提供的 `_qoder/backend.mjs` 导入契约。
- 确认发布包不包含 `bank.json`、`config.json`、原始转写稿、本地记录、`.env`、私钥或站点描述符。
- 注意 cloud HTML 已嵌入题目、答案与解析；上传前确认允许该内容进入云端页面。

## 新站点的数据库与 Function

- 为已完成并验证的前端准备一个静态 bootstrap 草稿：传入新 `actionId`、`projectRoot`、`webDirectory`、`displayName`、`slug`，省略 Function、数据库和 Secret 字段。
- 读取 bootstrap 状态，记录返回的 Project/Site ID；不要发布或把 bootstrap 当作成品。
- 调用 `get_site` 并包含 `backend`，确认新分配的 `function_backend` 模型。
- 在授权覆盖数据库与 Function 时调用 `ensure_backend`，传入 `siteId`、稳定 `requestId`、`capabilities:["database","functions"]` 和 `databaseAccessModel:"function_backend"`。
- 用 `get_operation` 轮询返回的 Operation，遵守 `retryAfterMs`；成功后再用 `get_site` 和 `get_database_schema` 独立确认能力。
- 读取当前 `schemaRef`，将审核后的 `site/schema.sql` 作为 `sql` 调用 `create_database_migration`，并使用 `accessPolicies:[]`。
- 审核返回的 SQL、变更和策略；仅在授权覆盖该变更时调用 `apply_database_migration`，传入 `migrationId`、稳定 `requestId`、精确 `planRef` 和 `confirm:true`。
- 轮询迁移 Operation；成功后刷新数据库 schema 目录并读取新的 `schemaRef`，不重复应用已成功迁移。
- 为完整站点使用新的 `actionId` 和同一 `projectId`，不发布 bootstrap action。

## 准备完整草稿

- 为新草稿生成新的 UUID `actionId`；同一意图的超时恢复必须复用原 action 和原输入。
- 为新站点传入 `projectRoot`、`webDirectory:"web"`、`functionDirectory:"function"`、`projectId`、`databaseAccess:"read_write"` 和当前 `schemaRef`。
- 为现有站点先读取当前 `get_database_schema`，确认 `app.quiz_state` 存在，再为更新准备新 action。
- 保留既有后端模型；不要擅自重建、迁移或删除数据。
- 不需要普通应用 Secret 时省略 `secretNames`；需要时只传 Secret 名称，值仅通过 Sites Settings 输入。
- 将 Function 后端视为完整发布的一部分；即使只改前端，也在每次更新中带上 `functionDirectory` 和数据库依赖，省略会发布不含原 Function 的版本。
- 不手写 `.站点名称.qoder.site`；将生成描述符及其中的云 ID 排除在公开仓库之外。

## 发布与恢复

- 调用 `get_publish_status` 读取同一 `actionId` 的 `artifactReady`、`dependenciesReady`、`blockers`、`canPublish` 和 `published`。
- 仅在 `canPublish:true` 且无待处理发布时调用 `publish_site`；准备完成或上传成功不等于发布。
- 发布后继续读取同一 action，直到 `published:true`；等待时遵守 `retryAfterMs`。
- 发布响应丢失时先读状态，不创建新 action 或新站点。
- 遇到 `readiness:"publication_completed"` 且 `published:false` 时，将该 action 报告为历史发布；重新上线需验证源文件后为同一 `projectId` 创建新 action。
- 将失败、阻塞和未知状态如实报告；不把超时当作失败，也不绕过平台重试。

## 云端运行验收

- 确认当前 active Release 对应用户请求的版本，再测试正式地址。
- 使用合成数据执行实际页面操作：登录、作答、等待同步、刷新、恢复与退出。
- 确认页面显示云端已同步，不把本地缓存或离线横幅误报为云端成功。
- 使用第二个合成账号验证 `quiz_state` 按 owner 隔离；无法执行时标记未验证。
- 将控制台、Function 请求和数据库结构证据与前端行为分开记录。
- 不读取或导出真实用户作答记录，不在日志或交付摘要中写 Cookie、Token 或 Secret 值。

## 交付

- 在 CLI/Wake 返回 `get_publish_status` 验证的 `site.url` 和发布摘要。
- 在 Desktop 完成必要验证后，用同一 `actionId` 调用 `show_publish_confirmation`，并原样使用返回的 `deliveryMarkdown`。
- 将本地冒烟、发布状态和云端运行验收分开报告；未执行的检查明确标记未验证。
- 保留源项目、action 恢复信息和现有 live 版本；不在未知结果下重复发布。
