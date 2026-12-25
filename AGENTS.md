# WorkStudio 工程开发规范

- Codex 负责代码落地、自动化测试与执行反馈。
- 每次迭代同步更新 `VERSION` 与 `docs/CHANGELOG.md`，并通过后端测试与前端构建。
- 金额、单价、数量、工程量以字符串保存，计算使用 `Decimal` 与 `ROUND_HALF_UP`。
- JSON 读写必须经过 `backend/app/core/storage.py` 的 filelock + 临时文件原子替换。
- 新数据先进入 `data/staging/pending_review.json`，原稿按 SHA-256 保存到 `data/vault/`。
- Python 路径使用 `pathlib.Path`；JSON 相对路径使用 POSIX 风格；读写显式 UTF-8。
- 使用 `scripts/dev.py` 启动服务；CLI 支持 `--payload-file`。
- NAS 归档供应商名与文件名过滤 Windows 非法字符。
- 前端使用 AntD 紧凑主题与中文语言包；Modal/Drawer 设置 `maskClosable={false}`。

## 前端表格排版规范

- 业务中间列不写死宽度，使用 `scroll={{ x: "max-content" }}`，表头禁止单字折行。
- 仅固定左侧编号/姓名列与右侧操作列，并为固定列设置基础宽度。
- 编号、工种、状态、日期、月份、操作、原稿溯源居中；姓名、身份证号、供应商、材料名、账户、备注左对齐；金额、单价、天数、工时右对齐并使用等宽数字。
- 表头和单元格字号统一 13px，内边距保持至少 12px。

- 严禁臆想业务默认值：原稿不存在的字段默认空字符串 `""`，禁止硬编码业务值。
- 界面全中文展示：表单、表头、状态和提示不得直接暴露后端英文字段名。
