# 股票时序趋势预测系统的离线实现

本目录是演示应用和毕业论文的对应代码。完整包已含运行环境及构建产物。以下命令用于复核与二次开发，均在本目录执行。

## 数据与模型

原始输入为项目中的 `artifact/parquet/quotes.parquet` 和 `deploy/mysql/init/02-seed-stock_dict.sql`。原始池为 32 只固定个股和沪深 300 指数，包含停牌行。训练期内，300896 的相邻有效收盘价推得的涨跌幅与字段值有两次偏差超过 0.01 个百分点。程序保留原始行情，在拟合与应用中排除该股。固定名单存在幸存者偏差，不能代表历史全市场。

`prepare.py` 生成 31 只股票的 `quotes.json`。`features.js` 汇总 61 根有效日线和市场收益，生成 47 个量价特征。三个步长各给出三种趋势分数、三个累计收益分位数和一个日均对数振幅。标签边界为 0.5 倍近 60 日对数收益样本标准差乘以步长平方根。训练、验证、测试分别为 78,806、14,707、28,806 个个股与日期组合。

`python compare.py` 在 CUDA 上复现输入与训练年份的七组验证比较，日志在 `validation/`。开发中曾查看早期测试表现，论文按回顾性实验解释。

训练段的最远标签截至 2020 年末，验证起点在 2021 至 2022 年且最远标签不跨到 2023 年，测试起点从 2023 年开始。标准化统计仅使用训练段。模型保存在 `model.json`，同时包含参数、标准化常量和验证损失记录。`test.csv.gz` 为逐笔结果，`metrics.json` 为固定样本汇总。请在工作副本中更改数据或重新训练，以免覆盖交付记录。

## 开发环境

复现实验使用 Python 3.11、NumPy 2.4.6、pandas 2.2.3、PyTorch 2.11.0+cu130 和 NVIDIA RTX 4090。仅开发或重训需要这些依赖。Node.js 24 需要在 PATH 中，随包 `runtime` 已提供 Node.js 24.24.0 的 Windows x64、macOS arm64/x64 和 Linux x64 文件。

```bash
python -m pip install -r requirements.txt
python audit.py
python verify.py
python build.py
node --disable-warning=ExperimentalWarning ../artifact/release/service/server.cjs
```

`audit.py` 从实际行情复核标签日期和基准。不要加 `-O`，它会关闭 Python 的断言。`verify.py` 比较所有测试起点的 JavaScript 推理与 GPU 导出值。上述检查和构建无需 GPU。离线演示无需执行 pip。

`build.py` 生成 `../artifact/release/` 下的 HTML、service、mysql 和启动脚本。脚本依赖同级 `runtime`，分发时把完整包中的该目录一并复制过去。只改页面可执行 `python build.py --ui`。如已改变行情或权重，先在新工作目录重建全部产物，避免把旧 local.sqlite 的追加行带入新快照。

```bash
node acceptance.cjs ../artifact/release/service
node acceptance.cjs ../artifact/release/service --benchmark
```

验收脚本使用临时副本，覆盖预测与核对、无效日期、访问控制、数据追加、重启和还原。计时按每类请求预热 10 次再采集 100 次。

## 在 GPU 上重新拟合

预先在开发环境安装匹配显卡驱动的 CUDA 版 PyTorch。本次使用的构建版本记录在 `metrics.json`。然后运行以下命令。

```bash
python -c "import torch; print(torch.__version__); assert torch.cuda.is_available()"
python train.py
python audit.py
python verify.py
python build.py
```

脚本没有 CPU 训练回退。不同硬件、驱动和软件版本可能产生浮点差异。日常推理使用随包的参数，普通电脑可以运行。

## 文件职责

| 模块 | 职责 |
| --- | --- |
| ui.js、market.js、forecast.js、app.js、style.css | 导航、图表、历史回放、预测和管理 |
| engine.js | 按日期截取窗口，查询、导出、批量推理与可选追加 |
| server.cjs | HTTP、SQLite、管理会话和子进程通信 |
| worker.cjs、features.js、inference.js | 计算特征及模型前向传播 |
| vendor | ECharts 及其许可、第三方声明 |
| launchers | Windows、macOS 和 Linux 的启动脚本 |

启动后只监听 127.0.0.1。浏览器向同源 `/api/` 发送 JSON POST。可在请求记录中查看 catalog、dashboard、analysis、predict、replay、batch、export、experiments、models 等响应。管理操作由临时会话保护。原始行情与固定评估在 market.sqlite，本机修改、操作和预测历史在 local.sqlite。完整关闭服务后再搬移数据库。

## 可选的数据库核对

在一个空的 MySQL 8 环境依次执行 `01-schema.sql`、`02-seed-stock_dict.sql` 和 `03-market.sql`。目标库为 `stock_trend`，含 32 只股票的原始名单和 132,634 条原始行情，其中包含沪深 300 和停牌行。如需核对完整评估，再执行一次 `04-evaluation.sql`。五张 `portable_` 前缀的表保留有效行情、模型登记、配置、分步长指标及逐笔测试结果。训练参数在 model.json 中，演示期间的个人操作仅保留在本机。请避免对已有业务库执行初始化脚本。

```sql
SELECT asset_code, trade_date, close FROM index_daily
WHERE asset_code = '600519' AND trade_date = '2026-10-23';
```

案例结果为 1,335.00 元。MySQL 仅为独立核对与原分层开发提供材料，不参与离线版日常请求。
