# Architecture

金额、单价、数量和工程量以字符串保存，计算使用 `Decimal`。所有 JSON 通过原子存储引擎写入，附件先进入 SHA-256 Vault，再生成 staging 待核验记录。

## 跨平台启动

macOS 与 Windows 均可从项目根目录执行：

```text
python scripts/dev.py backend
python scripts/dev.py frontend
python scripts/dev.py all
```

## 语义录入

```text
python scripts/ingest.py --project "轩兴四路" --module materials --supplier "供应商A" --file "receipt.pdf" --payload-file "payload.json"
```

`--payload-file` 按 UTF-8 读取，CLI 会解析完整项目名、project_id 或唯一中文简称；未匹配或多匹配时返回可选项目列表。

## v0.2.0 解析引擎

`backend/app/parsers/` 提供 Excel 多 Sheet、PDF/Word 与图片视觉降级解析。Web 使用 `POST /api/ingest/upload`；CLI 可使用 `python scripts/ingest.py --auto-parse ...`，结果统一进入人工核验队列。

模型接口：`GET /api/ingest/models`；重解析：`POST /api/staging/{item_id}/reparse`。默认优先本地 Ollama。

## v0.3.2 通用语义映射

`backend/app/parsers/llm_mapper.py` 提供业务 Schema 注册、前 12 行 Sheet 预览和 Ollama/云模型映射；模型不可用时自动回退关键词映射并标记 `mapping_fallback`。
