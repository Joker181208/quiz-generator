# Canonical 题库 schema

## 文件与顶层对象

- 将题库保存为 UTF-8 JSON 对象；允许 UTF-8 BOM，不允许顶层数组直接作为 canonical bank。
- 保留全部顶层字段：`title`、`subtitle`、`source`、`exam_date`、`counts`、`questions`、`pending_review`。
- 将 `title`、`subtitle`、`source` 设为非空字符串；将 `exam_date` 设为非空字符串或 `null`。
- 将 `questions` 设为题目对象数组；将 `pending_review` 设为待复核题目 id 的字符串数组。
- 将 `pending_review` 与各题 `review_flags` 配合使用，不在其中写凭据、个人身份或真实云 ID。

## 统计字段

- 将 `counts` 设为对象，并保留 `total`、`single`、`multi`、`judge`、`subject` 五个字段。
- 将每个统计值设为非负整数，排除布尔值。
- 将 `counts.total` 设为 `questions.length`，将各题型计数设为实际题数。
- 不添加未知统计字段；缺失或统计不一致时重新从实题计算。

## 题目字段

- 为每题保留全部字段：`id`、`no`、`type`、`stem`、`options`、`answer`、`answerText`、`explanation`、`source_page`、`review_flags`。
- 将 `id` 设为稳定、非空、唯一的字符串；不将数字 id 直接写入 canonical JSON。
- 将 `no` 设为唯一整数；不要求连续，但应在人工核对时保持原题顺序。
- 将 `type` 设为 `single`、`multi`、`judge` 或 `subject` 之一。
- 将 `stem` 与 `explanation` 设为非空字符串。
- 将 `answerText` 设为字符串；主观题必须提供非空参考答案。
- 将 `review_flags` 设为字符串数组；无问题时使用空数组。
- 将 `source_page` 通常设为 `null` 或来源页码整数；当前校验器不约束其类型，交付前必须人工确认。

## 选项与答案

- 将 `options` 设为选项 key 到非空文本的对象；不写重复 key。
- 为单选题保留一个正确答案，答案数组形如 `["A"]`。
- 为多选题保留全部正确选项，答案数组形如 `["A","C"]`；不写重复 key。
- 为判断题使用 `{"T":"正确","F":"错误"}`，并将 `answer` 设为 `["T"]` 或 `["F"]`。
- 为主观题通常使用空 `options` 与空 `answer`，并在 `answerText` 填写参考答案。
- 确保客观题 `answer` 非空、无重复项，且每个 key 都存在于 `options`。
- 将 `answerText` 与 `answer`、解析保持一致；不要用展示文本替代选项 key。

## 题型契约

| 类型 | options | answer | answerText |
| --- | --- | --- | --- |
| `single` | 选项对象 | 恰好一个已有 key | 对应答案文本 |
| `multi` | 选项对象 | 一个或多个不同已有 key | 对应答案文本 |
| `judge` | 含 `T`/`F` 的选项对象 | `["T"]` 或 `["F"]` | 对应答案文本 |
| `subject` | 通常为空对象 | 通常为空数组 | 必填参考答案 |

## 旧题库适配

- 通过 `<技能目录>/scripts/adapters.py` 适配旧数据，不直接改写生成页。
- 使用 `adapt_legacy_array` 处理旧题目数组；使用 `adapt_wrapped_bank` 处理含 `questions` 的包装对象。
- 检查 `num` 到 `no`、字符串答案到数组、旧选项列表到对象、缺失字段默认值的转换。
- 检查 `c<章节>q<题号>` 到字符串数字 id 的转换；章节题号超过两位时重点检查唯一性。
- 将通用元信息改为已确认内容，并重新核对 `counts` 与 `pending_review` 映射。
- 适配后仍执行严格校验；适配器不证明原答案正确。

## 严格校验

- 运行：

```bash
python "<技能目录>/scripts/validate_bank.py" "<题库>" --strict
```

- 要求退出码 0 且输出 `OK`；修复错误后重跑。
- 将校验器未覆盖的语义检查列入人工验收：答案正确性、解析充分性、题干歧义、选项完整性、重复题意、来源授权和页码真实性。
- 不把 schema 通过等同于内容审定，也不把内容疑点隐藏在空 `review_flags` 中。
