---
name: workstudio-ingest
description: 将图片、PDF、Excel、Word及自然语言描述归档至WorkStudio原稿仓并生成待人工核验草稿。
---

# WorkStudio 语义化录入技能

触发时识别项目、模块和关键字段；不确定字段写入 `uncertain_fields` 并在 `remark` 说明，禁止猜测补全。使用 `python scripts/ingest.py --project <项目> --module <模块> --supplier <供应商> --file <附件> --payload-file <JSON>`，输出归档 SHA-256、`review_id`、字段摘要、待确认字段和核验地址。

附件未提供 `--payload-file` 时可使用 `--auto-parse`，系统按扩展名选择 Excel、PDF/Word 或图片解析器，所有结果仍进入人工核验队列。
