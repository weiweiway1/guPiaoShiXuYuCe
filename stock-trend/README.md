# 股票时序趋势预测系统

## 与论文、演示一致的版本

见 [portable 使用与复现说明](portable/README.md)。Windows 用户请从离线包根目录启动。数据、模型和浏览器端图表均已随包提供。

## 分层开发工程

原有 Vue 3、Spring Boot、FastAPI 和 Python 管道保留供课程开发、扩展和对照。趋势分析按交易日对齐个股相关性，历史预测会检查窗口与目标日期。旧工程在 [原始数据字典](docs/data-dictionary.md) 中记录 32 只股票，交付模型经过筛选，支持 31 只股票。原分层工程的早期实验和权重格式与 portable 独立。论文数字来自 portable 内的评估记录。

| 子目录 | 用途 |
| --- | --- |
| frontend | Vue 页面及图表，包含前端测试 |
| app-server | Java 17 业务接口、鉴权与查询 |
| model-service | 原分层工程的推理接口 |
| pipeline | 采集、处理、分段和特征实验 |
| deploy | 容器编排与 MySQL 初始化 |
| tests | 时间窗口及特征检查 |

### 开发环境

安装依赖需要网络。可在 frontend 下执行 `npm ci`、`npm test` 和 `npm run build`，在 app-server 下用 JDK 17 执行 `mvn test`。Java 已通过编译，Maven 不自动执行独立的 main 方法测试。

容器开发在 deploy 下进行。新环境可用 `python init_env.py` 一次性生成本机的数据库口令和 JWT 密钥。已有 MySQL 卷请沿用原有口令。配置文件只保留在本机，勿提交或发送。可在此目录执行 `docker compose --profile pipeline --profile app up -d --build`。开发版还要单独导入行情、初始化用户、训练和注册它的模型。网络端口只绑定到本机。未把这一套容器作为移动答辩部署方案。

本机前端开发端口为 8090，业务端口为 8091，MySQL 与 Redis 使用 3307 和 6380。这些端口只适用于这里的容器工程，离线包每次显示自己的访问地址。
