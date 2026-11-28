---
name: quiz-builder
description: 将试卷、录音转写或旧题库整理为 canonical bank，严格校验后生成可离线使用的单文件刷题页或刷题台，执行浏览器冒烟，并在授权时发布到 Qoder Sites。用于试卷、题库、刷题页、刷题台、quiz、exam、question bank 的收集、转录、构建、质检与交付。
---

# quiz-builder

## 适用边界

- 在收到试卷、题库、刷题页、刷题台、quiz、exam 或 question bank 相关任务时启用本技能。
- 按“确认考试信息 → 收卷/转录 → canonical bank → 严格校验 → 生成本地页 → 浏览器冒烟 → 可选云端发布 → 交付”的顺序执行，不跳过门禁。
- 将 `<技能目录>` 解析为当前 `SKILL.md` 所在目录；只通过该目录内的 `scripts/` 与 `assets/` 访问实现和资产。
- 将原始试卷、转写稿、真实题库、作答记录和生成项目放在公开仓库之外；不要在 `references/` 写入真实题目、凭据或云 ID。
- 将现有脚本和资产视为只读契约；除非任务明确要求修改实现，不复制、改写或绕过它们。

## 固定流程

### 1. 确认考试信息

- 确认考试名称、范围、题型、目标题数、考试日期、内容来源与使用授权。
- 确认交付形态为本地单文件、云端站点或两者；确认是否允许公开传播题目、答案与解析。
- 确认标题文案、笔记/速记开关、浏览器环境与验收标准。
- 将未确认项列为阻塞项，不猜测考试信息或答案。

### 2. 收卷与转录

- 保留原始试卷、图片、PDF 或录音不变，在仓库外建立工作副本。
- 逐页转录题干、选项、答案、解析与来源页码；标出模糊字、缺图、OCR 冲突和无法确认的内容。
- 不补造答案；将不确定题目加入 `pending_review`，并在对应题目的 `review_flags` 中记录原因。
- 按 [隐私边界](references/privacy.md) 清除无关个人信息和凭据。

### 3. 整理 canonical bank

- 按 [题库 schema](references/bank-schema.md) 输出一个 UTF-8 JSON 对象。
- 为每题分配稳定字符串 `id`，保留原题号 `no`，从实题计算 `counts`。
- 将旧数组或包装题库通过 `scripts/adapters.py` 适配；不要手改生成页面代替 canonical bank。
- 复核适配后的标题、来源、答案、页码和待复核映射。

### 4. 严格校验

- 执行以下命令，并检查退出码与逐字段错误：

```bash
python "<技能目录>/scripts/validate_bank.py" "<题库.json>" --strict
```

- 要求在 `--strict` 下退出码为 0 且输出 `OK`；不得忽略非零退出码。
- 修复 canonical bank 后重新校验，不通过修改模板或页面脚本绕过错误。

### 5. 生成本地页

- 按 [工作流](references/workflow.md) 准备完整 config，先以 `local` 模式生成单文件 HTML。
- 执行以下命令，将输出放在版本化路径，避免覆盖已交付文件：

```bash
python "<技能目录>/scripts/build_quiz.py" "<题库.json>" "<配置.json>" --mode local --out "<工作目录>/互动刷题页.html"
```

- 确认 HTML 无未替换占位符、无外部资源依赖，并直接以 `file:` 打开可用。
- 将 `local` 页作为浏览器验收基线；需要云端时再按发布参考重新生成 cloud 页。

### 6. 浏览器冒烟

- 准备 Node.js 22+ 与 Chrome/Edge 的 Chromium 可执行文件路径。
- 从 canonical bank 的 `counts` 和题目 `id` 生成 `--expect`，不要沿用 demo 默认期望。
- 执行以下命令：

```bash
node "<技能目录>/scripts/smoke_test.mjs" --html "<互动刷题页.html>" --chrome "<浏览器可执行文件>" --expect '<期望JSON>'
```

- 要求退出码为 0、`ok:true`、`browser_errors:[]`，且所有断言为 `true`。
- 按 [QA 清单](references/qa-checklist.md) 补充内容与人工检查；题库题型不足以运行全部功能断言时，停止验收并明确报告覆盖缺口。

### 7. 可选云端发布

- 仅在用户明确授权云端资源和发布时进入本步；本地交付不得隐式创建或发布站点。
- 按 [Qoder Sites 发布](references/sites-publishing.md) 使用 `scripts/new_project.py` 生成 cloud 页、Function 与 schema。
- 通过 `qoder_sites` 工具完成准备、发布和状态验证；将 `published:true` 作为发布成功条件。
- 保留现有站点地址与访问范围；不把私有站点改为公开，不手写或提交站点描述符。
- 在真实云端页面验证登录、同步、刷新续存与账号隔离；未验证项明确标记为未验证。

### 8. 交付

- 交付最终 HTML、config、canonical bank 的交付副本及验证摘要；仅在授权范围内附带源题库。
- 记录题数、题型、严格校验结果、浏览器断言结果、发布地址与未决项。
- 公开仓库必须包含 README，并按 [公开仓库发布](references/public-release.md) 检查命名、可见性、泄漏扫描、推送与远端 HEAD 回读。
- 按 [隐私边界](references/privacy.md) 检查交付目录和公开提交范围。
- 不将本地暂存、cloud 草稿或冒烟通过表述为云端发布成功。

## 资源入口

- 使用 [完整工作流](references/workflow.md) 执行转录、适配、构建与冒烟命令。
- 使用 [题库 schema](references/bank-schema.md) 核对字段、题型与校验边界。
- 使用 [QA 清单](references/qa-checklist.md) 完成内容和浏览器验收。
- 使用 [Qoder Sites 发布](references/sites-publishing.md) 处理可选云端交付。
- 使用 [公开仓库发布](references/public-release.md) 处理 README、GitHub 命名、可见性、安全门与远端 HEAD 回读。
- 使用 [隐私边界](references/privacy.md) 审查仓库、交付包与云端数据。
- 从 `scripts/validate_bank.py`、`scripts/build_quiz.py`、`scripts/smoke_test.mjs` 进入确定性流程；从 `scripts/new_project.py` 调用云端项目脚手架。
- 从 `assets/quiz_template.html` 与 `assets/backend/` 读取生成器和后端资产；安装技能时保留完整目录结构。
