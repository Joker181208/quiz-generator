# 完整工作流

## 路径与输入

- 将 `<技能目录>`、`<工作目录>`、`<原始题库>`、`<题库>` 与 `<配置>` 替换为当前任务的绝对路径。
- 将真实工作副本放在公开仓库之外；不要在命令、示例或提交中写入个人绝对路径。
- 保留 `<技能目录>/scripts` 与 `<技能目录>/assets` 的相对结构，不引用仓库专属的 `examples/` 或 `tests/`。

## 1. 确认考试信息

- 记录考试名称、考试范围、题型、目标题数、考试日期、内容来源、授权范围和交付期限。
- 确认本地/云端形态、访问范围、标题文案、`notes` 与 `enable_memo` 开关。
- 确认题目、答案和解析是否允许进入交付页或公开站点。
- 将信息缺口和内容疑点写入待确认清单；不要推测答案。

## 2. 收卷与转录

- 将原始材料设为只读，在仓库外复制工作副本。
- 逐题转录 `stem`、`options`、`answer`、`answerText`、`explanation` 与 `source_page`。
- 对照原图检查选择题选项顺序、判断题正负向表述和多选漏项。
- 将模糊处写入 `review_flags`，将待确认题目的字符串 `id` 写入 `pending_review`。
- 不将录音转写中的姓名、电话、账号、地址或无关谈话写入题库。

## 3. 生成 canonical bank

- 为新题直接建立 canonical JSON；为旧数组或包装对象运行以下适配模板：

```bash
python - "<原始题库>" "<题库>" "<技能目录>/scripts" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[3])
import adapters

source_path = Path(sys.argv[1])
output_path = Path(sys.argv[2])
source = json.loads(source_path.read_text(encoding="utf-8-sig"))
if isinstance(source, list):
    bank = adapters.adapt_legacy_array(source)
elif isinstance(source, dict) and isinstance(source.get("questions"), list):
    bank = adapters.adapt_wrapped_bank(source)
else:
    raise ValueError("输入必须是旧题数组或含 questions 数组的包装对象")
for question in bank["questions"]:
    if type(question.get("id")) is int:
        question["id"] = str(question["id"])
output_path.write_text(
    json.dumps(bank, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
PY
```

- 将适配器生成的通用标题、副标题和来源改为经确认的真实元信息；不要保留“旧版导入题库”等占位文案。
- 检查旧 id `c章节q题号` 的转换结果，确认没有因 `章节×100+题号` 造成碰撞。
- 从实题重新计算 `counts.total/single/multi/judge/subject`，不要信任旧统计。
- 按 [题库 schema](bank-schema.md) 复核全部字段，再保存 `<题库>`。

## 4. 严格校验

- 运行：

```bash
python "<技能目录>/scripts/validate_bank.py" "<题库>" --strict
```

- 将退出码 0 且输出 `OK` 作为机器门禁。
- 逐条修复错误并重跑；不使用不带 `--strict` 的结果作为通过证据。
- 将语义疑点与 schema 错误分开处理；schema 通过不代表答案和解析正确。

## 5. 准备 config 并生成本地页

- 建立包含以下字段的 JSON 对象：

```json
{
  "app_title": "已确认的页面标题",
  "mob_title": "已确认的移动端标题",
  "brand_h1": "已确认的主标题",
  "brand_p": "已确认的说明文案",
  "ls_key": "唯一且稳定的本地存储键",
  "exam_iso": "",
  "exam_label": "考试日期待定",
  "site_url": "",
  "notes": true,
  "enable_memo": true
}
```

- 将 `exam_iso` 留空或设为 ISO 日期时间；将 `site_url` 留空或设为已确认的 `http(s)` 地址。
- 为不同题库使用不同 `ls_key`，避免浏览器记录串题。
- 运行：

```bash
python "<技能目录>/scripts/build_quiz.py" "<题库>" "<配置>" --mode local --out "<工作目录>/互动刷题页.html"
```

- 使用新的版本化输出名保护既有交付；`local` 模式覆盖同名文件时会生成 `_v1备份` 文件。
- 检查输出无 `__大写占位符__`，并确认 `file:` 打开时不请求云端状态接口。

## 6. 执行浏览器冒烟

- 准备 Node.js 22+；显式传入 Chromium 路径或设置 `CHROME_PATH`。
- 从 canonical bank 构造期望：`total` 等于总题数，`types` 包含四种题型计数，`ids` 按页面顺序列出全部字符串 id。
- 使用以下形状，不把尖括号占位符原样传给命令：

```json
{"total":6,"types":{"single":2,"multi":1,"judge":2,"subject":1},"ids":["id-1","id-2","id-3","id-4","id-5","id-6"]}
```

- 运行：

```bash
node "<技能目录>/scripts/smoke_test.mjs" --html "<工作目录>/互动刷题页.html>" --chrome "<Chromium 可执行文件>" --expect '<期望JSON>'
```

- 将退出码 0、`ok:true`、`browser_errors:[]` 和全部断言通过作为门禁。
- 若功能断言因题型不足无法执行，不删断言或伪造期望；报告覆盖缺口并停止完整验收。
- 按 [QA 清单](qa-checklist.md) 补充逐题内容核对、离线检查和交付检查。

## 7. 按需进入云端发布

- 在本地页通过后确认用户是否授权云端 Function、数据库与发布。
- 需要云端时按 [Qoder Sites 发布](sites-publishing.md) 调用 `new_project.scaffold(..., with_backend=True)`；不要只把 local HTML 当作 cloud 页发布。
- 将 scaffold 输出、schema、发布状态和运行时验收作为独立证据；不沿用本地冒烟结论证明云端同步。

## 8. 交付与留痕

- 记录最终题库路径、config、HTML、题数/题型、严格校验命令、冒烟命令和退出码。
- 将未决题目、未运行检查、未验证云端能力和已知限制写入交付摘要。
- 交付前按 [隐私边界](privacy.md) 检查文件清单；不把原始材料、真实作答记录或云描述符打入公开提交。
- 公开仓库按 [公开仓库发布](public-release.md) 补齐 README、校验命名与可见性、执行泄漏扫描、推送并回读远端 HEAD；不能只提交代码不写介绍。
