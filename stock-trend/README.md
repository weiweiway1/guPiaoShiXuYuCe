# stock-trend —— 基于深度学习的股票时序预测系统

> 课题：未来 h 个交易日**趋势三分类**（上涨/下跌/震荡，h∈{1,5,10}，主任务 h=5）
> + 辅助任务：未来 h 日累计收益分位回归（点估计 + 90% 区间）。
>
> 开发方案：见上级目录《股票时序趋势预测系统-开发方案.md》（唯一需求与设计输入）。

## 仓库结构（monorepo，D8 与 cny-yield 完全隔离）

```
stock-trend/
├── deploy/            # docker-compose（唯一编排入口）+ 各 Dockerfile + nginx
│   └── mysql/init/    # 库表初始化 SQL + 32 股名单种子
├── pipeline/          # 采集/校验/趋势分析/特征/训练/评估（Python）
├── model-service/     # FastAPI + PyTorch 推理微服务（与 pipeline 同镜像不同入口）
├── app-server/        # Spring Boot 3 / Java 17 业务主服务（JWT 鉴权/调度/聚合）
├── frontend/          # Vue3 + ECharts SPA（六页）
└── docs/              # 数据字典等工程文档
```

## 快速开始

```bash
cd deploy
docker compose up -d                          # 基础设施（mysql + redis）
docker compose --profile pipeline up -d       # + 数据管道
docker compose --profile app up -d            # 全栈
```

- 开发期宿主端口（与 cny-yield 错峰）：MySQL `127.0.0.1:3307`、Redis `127.0.0.1:6380`、
  前端 `8090`、app-server `8091`；容器网络内仍是默认端口互访；
- 最终部署单独机器时改回 8080/8081（方案端口规约）。

## 里程碑

| 阶段 | 内容 | 状态 |
|---|---|---|
| W1 | 环境 + 架构骨架 + 库表 + 32 股名单定档 | ✅ 2026-11-22 |
| W2-3 | M1 数据管道（akshare 采集/涨跌停停牌标注/质量校验/双写/回补） | |
| W4 | M2 趋势分析预计算 + 典型化事实校验 | |
| W5-6 | M3 特征 v1 + 4 基线 + walk-forward 评估协议 | |
| W7-10 | M4 深度模型（LSTM/CNN-LSTM/LSTM-Attention/Transformer 多任务头） | |
| W11-12 | M5/M6 服务与前端（鉴权/缓存/降级/调度 + Vue 六页） | |
| W13 | 论文图表生产线 / 迁移包 / 交接文档 | |
