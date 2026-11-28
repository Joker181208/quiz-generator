# 刷题生成器

把一份试卷、图片转写稿或旧题库，变成可离线打开的单文件刷题页；需要跨设备同步时，再生成带账号隔离后端的云端刷题台。

项目同时提供 Qoder 技能 **`quiz-builder`**。安装技能后，可以让 AI 按“收卷 → 转录 → 校验 → 构建 → 冒烟 → 可选发布 → 交付”的固定流程完成整套工作。

仓库地址：<https://github.com/Joker181208/quiz-generator>

## 它能做什么

- 统一四种题型：单选、多选、判断、简答/场景题。
- 将旧数组、旧包装题库适配成统一 canonical bank。
- 严格校验题号、题型、选项、答案、统计和待复核引用。
- 生成完全自包含的 HTML，直接用 `file:` 打开，离线可用。
- 支持练习模式、考试模式、错题重练、间隔重复教练、修复笔记和简答速记三关。
- 支持按章节筛选、记录中心、JSON 导入导出和移动端布局。
- 可选生成 Qoder Sites Function、owner 隔离状态接口和数据库迁移源。
- 用真实 Chromium 跑浏览器冒烟，覆盖判分、考试静默、刷新续存和 390px 横向溢出。

## 快速开始

环境要求：

- Python 3.10+
- Node.js 22+（仅浏览器冒烟需要）
- Chrome/Edge Chromium（仅浏览器冒烟需要）

仓库不依赖第三方 Python 或 Node 包。

### 1. 校验脱敏示例题库

```bash
python skills/quiz-builder/scripts/validate_bank.py examples/demo-bank.json --strict
```

成功输出：

```text
OK: 6 questions
```

### 2. 生成本地刷题页

```bash
python skills/quiz-builder/scripts/build_quiz.py \
  examples/demo-bank.json \
  examples/demo-config.json \
  --mode local \
  --out output/demo/互动刷题页.html
```

直接双击生成的 HTML 即可使用。

### 3. 跑浏览器冒烟

```bash
node skills/quiz-builder/scripts/smoke_test.mjs \
  --html output/demo/互动刷题页.html \
  --chrome "C:/Program Files/Google/Chrome/Application/chrome.exe"
```

不传 `--expect` 时使用仓库内置的 6 题 demo 期望。接入自己的题库时，必须从当前 bank 计算期望，例如：

```bash
node skills/quiz-builder/scripts/smoke_test.mjs \
  --html output/my-quiz.html \
  --chrome "C:/Program Files/Google/Chrome/Application/chrome.exe" \
  --expect '{"total":127,"types":{"single":63,"multi":0,"judge":64,"subject":0}}'
```

完整功能冒烟要求至少 2 道单选、1 道多选、1 道判断题；题型不足时应明确报告覆盖缺口，不能删断言伪造通过。

### 4. 运行全部单元测试

```bash
python -m unittest discover -s tests -v
```

## 题库契约

 canonical bank 是一个 UTF-8 JSON 对象：

```json
{
  "title": "示例认证",
  "subtitle": "共 6 题",
  "source": "虚构脱敏示例",
  "exam_date": null,
  "counts": {
    "single": 2,
    "multi": 1,
    "judge": 2,
    "subject": 1,
    "total": 6
  },
  "questions": [
    {
      "id": "demo-single-001",
      "no": 1,
      "type": "single",
      "stem": "示例题干",
      "options": [
        {"key": "A", "text": "选项 A"},
        {"key": "B", "text": "选项 B"}
      ],
      "answer": ["A"],
      "answerText": "A",
      "explanation": "示例解析",
      "source_page": 1,
      "review_flags": []
    }
  ],
  "pending_review": []
}
```

关键规则：

- `id` 是稳定字符串，`no` 是原题号。
- `type` 只能是 `single`、`multi`、`judge`、`subject`。
- `answer` 是选项 key 数组；判断题使用 `T/F`；简答题使用 `answerText`。
- `counts` 必须从实题计算，不能手填。
- `pending_review` 是待复核题目 id 数组；每个 id 必须存在且不能重复。
- 不确定内容写入 `review_flags`，不要补造答案。

旧数组和旧包装格式可以先经过适配器，但 canonical bank 应原样通过严格校验。完整字段说明见 [题库 schema](skills/quiz-builder/references/bank-schema.md)。

## 构建配置

```json
{
  "app_title": "示例认证 · 刷题台",
  "mob_title": "示例认证 · 刷题",
  "brand_h1": "刷题台 · 示例认证",
  "brand_p": "6 道虚构题 · 考试日期待定",
  "ls_key": "demo_quiz_v1",
  "exam_iso": "",
  "exam_label": "考试日期待定",
  "site_url": "",
  "notes": true,
  "enable_memo": true
}
```

- `exam_iso` 为空时不显示倒计时。
- `ls_key` 必须因题库而异，避免不同题库互相覆盖进度。
- `notes` 控制修复笔记；`enable_memo` 控制简答速记。
- `site_url` 仅在 cloud 模式需要。

## 目录结构

```text
quiz-generator/
├── examples/                     # 脱敏 demo 与配置
├── skills/quiz-builder/           # 技能唯一源
│   ├── SKILL.md                  # 固定流程与资源入口
│   ├── references/               # schema、QA、发布、隐私
│   ├── scripts/                  # 校验、适配、构建、脚手架、冒烟
│   └── assets/
│       ├── quiz_template.html    # 单文件刷题页模板
│       └── backend/              # Qoder Sites Function 与 schema
└── tests/                        # Python 单元测试与浏览器断言
```

## 生成完整项目

`new_project.py` 是 Python 库，不是 CLI。它可以一次写出本地页、bank/config 和可选云端工程：

```python
import json
import sys
from pathlib import Path

sys.path.insert(0, "skills/quiz-builder/scripts")
from new_project import scaffold

bank = json.loads(Path("examples/demo-bank.json").read_text(encoding="utf-8"))
config = json.loads(Path("examples/demo-config.json").read_text(encoding="utf-8"))
scaffold("output/my-project", bank, config, with_backend=True)
```

输出结构：

```text
output/my-project/
├── bank.json
├── config.json
├── 互动刷题页.html
└── site/
    ├── web/index.html
    ├── function/index.ts
    ├── function/routes.mjs
    └── schema.sql
```

## 云端同步

云端模式使用同源 Function API：

- `GET /functions/v1/app/api/state`
- `PUT /functions/v1/app/api/state`

后端按登录用户隔离 `owner_id`，用版本号实现乐观并发控制；冲突时重新拉取并合并。localStorage 只作为离线缓存。

Qoder Sites 的创建、后端分配、迁移和发布必须在明确授权后进行。步骤见 [Qoder Sites 发布](skills/quiz-builder/references/sites-publishing.md)。

## 测试覆盖

当前测试包括：

- canonical schema 与旧格式适配；
- 严格校验 CLI 的红灯/绿灯行为；
- local/cloud 构建、占位符、转义与配置门控；
- 保留字 id 的原型安全；
- 多选集合判分与碰撞反例；
- 考试模式交卷前静默、简答交卷后自评且只记一次；
- 旧进度清理、错题重排和末题独立重练；
- 后端 owner 隔离、版本条件更新与 409 冲突；
- 真实 Chromium 练习/考试/刷新续存/390px 冒烟。

## 隐私与公开范围

公开仓库只放生成器、技能、脱敏示例、测试和后端模板。不得提交：

- 真实试卷或购买题库；
- 个人作答记录；
- Cookie、Token、密码、私钥；
- Qoder Sites 描述符、项目 ID、站点 ID、schemaRef；
- 未获授权的题目、答案或解析。

生成的 HTML 会把题目、答案、解析和速记内容嵌入客户端，**不能作为防泄题系统或安全考试系统**。

## 技能使用

仓库内 `skills/quiz-builder/` 是唯一源。安装到 Qoder 用户级技能目录后，可通过以下方式触发：

- `/quiz-builder`
- 自然语言：`把这份试卷做成刷题页`
- 自然语言：`整理旧题库并生成刷题台`

安装时保留完整目录结构；不要只复制 `SKILL.md`。

## 已知边界

- 浏览器冒烟使用 Chromium 视口模拟，不等同于真实手机/触屏测试。
- 云端 Function、数据库迁移和跨设备同步需要实际环境验收。
- 校验器检查结构与引用，不验证答案真实性、内容授权或考试政策。
- 题库更新后应重新校验、重新构建、重新跑冒烟，不手改生成 HTML。
