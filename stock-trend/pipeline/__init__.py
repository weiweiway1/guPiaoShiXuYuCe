"""stock-trend pipeline：个股行情采集 / 质量校验 / 趋势分析 / 特征 / 训练 / 评估。

M1 阶段交付：ingestion（akshare 适配 + 涨跌停/停牌标注 + 质量校验）、
storage（MySQL + Parquet 双写）、backfill（全量回补 / 增量更新）、
jobs（FastAPI 管理端点）。

题目：《基于深度学习的股票时序预测系统设计与实现》——主任务为未来 h 日
趋势三分类（h∈{1,5,10}，主任务 h=5），辅助任务为累计收益分位回归。
"""

__version__ = "0.1.0"
