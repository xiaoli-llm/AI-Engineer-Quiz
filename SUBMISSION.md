# 素材检索与结果导出

## 启动

在仓库根目录使用 Python 3.10+。以下命令以 PowerShell 为例。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
$env:KEEPSTACK_AI_ENABLED = 'false'
$env:KEEPSTACK_OCR_ENABLED = 'false'
$env:KEEPSTACK_HOST = '127.0.0.1'
$env:KEEPSTACK_DATA_DIR = 'data/search-demo'
.\.venv\Scripts\python.exe -m tests.search_catalog
.\.venv\Scripts\python.exe -m keepstack
```

macOS / Linux 使用 `.venv/bin/python`，并用 `export` 设置同名环境变量。生成脚本需要空数据目录。打开 <http://localhost:8000>，使用项目默认的本地演示账号 `admin` / `admin` 登录。

## 验证

运行 `python -m pytest -q -rs`，使用上面创建的虚拟环境。测试在临时目录中生成数据，复用 `tests/search_catalog.py`，不需要先生成演示库。

页面验证可先搜索 `harbor`，选择 **Harbor Campaign** 和 **image**，分别添加包含标签 `approved`、`campaign`，以及排除标签 `internal`、`embargoed`。选择 **Oldest**，应匹配 13 条。第一页显示 12 条，第二页显示 **Harbor photo 13**。在第二页点击 **Export all as CSV**，文件应按相同顺序包含 13 条数据。改成 **Newest** 应回到第一页，并将 **Harbor photo 13** 排在首位。编辑其标题并移除 `Harbor` 后，原搜索的匹配数应降至 12，重新导出的 CSV 也应少一条。

- Windows / Python 3.12 的完整测试结果为 **27 通过，2 跳过**。跳过的是上游的本地视觉模型和 Tesseract 测试，当前环境未安装这两个可选组件。
- 用 Chrome 实测了登录、组合筛选、双向翻页、排序后复位、从第二页导出全部匹配行、标题与标签编辑、空 CSV、快速切换请求、列表失败重试、导出失败提示，以及 390px 窄屏布局。

## 实现取舍和限制

- 列表和 CSV 使用相同的 SQLite 条件及排序，按照现有 FTS 字段和分词规则检索。相同排序值用素材 ID 打破平局。空白关键词不限制结果，只含标点且无法生成词项时返回空结果。
- 保留现有认证和前后端技术栈。列表支持原有的单标签参数，也可重复传入 `include_tags` 和 `exclude_tags`。每页 12 条，搜索界面使用关键词模式。
- CSV 使用带 BOM 的 UTF-8 编码。每行对应一条素材，`tags` 单元格是按名称排序的 JSON 字符串数组，例如 `["approved","campaign"]`，无标签时为 `[]`。其余字段保留原值，由 CSV 写入器进行转义。
- 分页和导出的一致性以数据在请求之间未变化为前提。CSV 在一次请求中同步生成，浏览器在收到内容后开始下载，特别大的目录会增加两端的内存占用。

题目范围内无已知未完成项。
