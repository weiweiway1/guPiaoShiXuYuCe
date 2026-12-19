-- stock-trend 核心库表（开发方案 5.1，v1.0 个股趋势版）
-- MySQL 8 首次启动时由 docker-entrypoint-initdb.d 自动执行

SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS stock_trend DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE stock_trend;

-- 股票字典（32 只抽样名单，固定不改；幸存者偏差为已知声明局限）
CREATE TABLE IF NOT EXISTS stock_dict (
    stock_code VARCHAR(12)  NOT NULL COMMENT '如 600519 / 000001（深市6位前补0）',
    name       VARCHAR(32)  NOT NULL COMMENT '证券简称',
    industry   VARCHAR(32)  NOT NULL COMMENT '申万一级行业',
    board      VARCHAR(8)   NOT NULL COMMENT '主板 / 创业板 / 科创板',
    list_date  DATE         NULL COMMENT '上市日期（校验参考）',
    PRIMARY KEY (stock_code),
    KEY idx_industry (industry)
) ENGINE=InnoDB COMMENT='股票字典（32 只固定名单）';

-- 行情主表（asset_code 覆盖 32 只个股 + 沪深300 指数 HS300）
CREATE TABLE IF NOT EXISTS index_daily (
    asset_code   VARCHAR(12)  NOT NULL COMMENT '个股代码或 HS300',
    trade_date   DATE         NOT NULL,
    open         DECIMAL(12,4) NULL,
    high         DECIMAL(12,4) NULL,
    low          DECIMAL(12,4) NULL,
    close        DECIMAL(12,4) NULL,
    volume       BIGINT       NULL COMMENT '成交量（股）',
    pct_chg      DECIMAL(10,4) NULL COMMENT '涨跌幅（%）',
    log_return   DECIMAL(12,8) NULL COMMENT '日对数收益',
    limit_hit    VARCHAR(16)  NULL COMMENT '涨跌停标注：LIMIT_UP/LIMIT_DOWN/ONE_WORD_UP/ONE_WORD_DOWN，NULL=正常（指数恒 NULL）',
    suspended    TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '停牌日标注（不删行）',
    data_version INT          NOT NULL DEFAULT 1,
    PRIMARY KEY (asset_code, trade_date),
    KEY idx_trade_date (trade_date)
) ENGINE=InnoDB COMMENT='日频行情主表（个股+沪深300）';

-- 趋势分析预计算表（每日批量写入，方案 5.1）
CREATE TABLE IF NOT EXISTS trend_analysis_daily (
    stock_code   VARCHAR(12)  NOT NULL,
    trade_date   DATE         NOT NULL,
    sigma_60     DECIMAL(10,6) NULL COMMENT '近60日日对数收益标准差（自适应阈值基数）',
    trend_label  VARCHAR(4)   NULL COMMENT '当日实现趋势 UP/DOWN/FLAT（按 h 窗口实现，写入时以主任务 h=5 口径）',
    mom_5        DECIMAL(10,4) NULL COMMENT '过去5日累计对数收益（短期反转载体）',
    mom_20       DECIMAL(10,4) NULL COMMENT '过去20日累计对数收益',
    mom_60       DECIMAL(10,4) NULL COMMENT '过去60日累计对数收益（中期动量载体）',
    vol_state    VARCHAR(4)   NULL COMMENT '波动状态 HIGH/MID/LOW（σ 三分位）',
    market_state VARCHAR(8)   NULL COMMENT '市场状态 BULL/BEAR/SIDE（沪深300过去22日收益分位）',
    data_version INT          NOT NULL DEFAULT 1,
    PRIMARY KEY (stock_code, trade_date),
    KEY idx_trade_date (trade_date),
    KEY idx_market_state (market_state)
) ENGINE=InnoDB COMMENT='趋势分析预计算';

-- 模型注册中心（结构复用 cny-yield）
CREATE TABLE IF NOT EXISTS model_registry (
    model_id        VARCHAR(32)  NOT NULL COMMENT '如 lstm_attn_v1 / xgb_v1 / mom_rule',
    model_type      VARCHAR(16)  NOT NULL COMMENT 'MOM_RULE/MA_RULE/LOGISTIC/XGB/LSTM/CNN_LSTM/LSTM_ATTN/TRANSFORMER',
    feature_version VARCHAR(16)  NOT NULL,
    window_l        INT          NOT NULL DEFAULT 60,
    horizons        VARCHAR(16)  NOT NULL DEFAULT '1,5,10',
    train_window    VARCHAR(32)  NULL,
    metrics_summary JSON         NULL COMMENT 'Accuracy/Macro-F1/各类查全/回归指标摘要',
    artifact_path   VARCHAR(255) NULL,
    status          VARCHAR(8)   NOT NULL DEFAULT 'INACTIVE' COMMENT 'ACTIVE/INACTIVE',
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (model_id)
) ENGINE=InnoDB COMMENT='模型注册中心';

-- 实验记录（可复现性绑定，结构复用 cny-yield）
CREATE TABLE IF NOT EXISTS experiment_record (
    exp_id               BIGINT       NOT NULL AUTO_INCREMENT,
    model_id             VARCHAR(32)  NOT NULL,
    config_json          JSON         NULL,
    data_snapshot_version INT         NULL,
    feature_version      VARCHAR(16)  NULL,
    metrics_json         JSON         NULL COMMENT 'Accuracy/Macro-F1/分类报告/区间覆盖率/切片指标',
    dm_matrix_path       VARCHAR(255) NULL,
    git_commit           VARCHAR(64)  NULL,
    seed                 BIGINT       NULL,
    created_at           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (exp_id)
) ENGINE=InnoDB COMMENT='实验记录';

-- 预测结果（唯一索引防重）
CREATE TABLE IF NOT EXISTS prediction_result (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    stock_code    VARCHAR(12)  NOT NULL,
    model_id      VARCHAR(32)  NOT NULL,
    horizon       INT          NOT NULL COMMENT 'h∈{1,5,10}',
    as_of_date    DATE         NOT NULL,
    trend_pred    VARCHAR(4)   NOT NULL COMMENT 'UP/FLAT/DOWN',
    prob_up       DECIMAL(8,6) NULL,
    prob_flat     DECIMAL(8,6) NULL,
    prob_down     DECIMAL(8,6) NULL,
    ret_pred      DECIMAL(10,6) NULL COMMENT '未来h日累计收益点预测（中位分位）',
    interval_low  DECIMAL(10,6) NULL COMMENT '90% 区间下界（q05）',
    interval_high DECIMAL(10,6) NULL COMMENT '90% 区间上界（q95）',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_pred (stock_code, model_id, horizon, as_of_date)
) ENGINE=InnoDB COMMENT='预测结果';

-- 任务日志（结构复用 cny-yield）
CREATE TABLE IF NOT EXISTS task_log (
    id          BIGINT      NOT NULL AUTO_INCREMENT,
    task_type   VARCHAR(32) NOT NULL COMMENT 'DATA_UPDATE/BACKFILL/ANALYSIS/TRAIN/EVALUATE',
    status      VARCHAR(16) NOT NULL COMMENT 'RUNNING/SUCCESS/PARTIAL/FAILED',
    started_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at DATETIME    NULL,
    error_msg   TEXT        NULL,
    trigger_by  VARCHAR(64) NOT NULL DEFAULT 'system',
    PRIMARY KEY (id),
    KEY idx_type_status (task_type, status)
) ENGINE=InnoDB COMMENT='调度任务日志';

-- 用户（BCrypt+JWT；种子管理员由 app-server 启动时创建）
CREATE TABLE IF NOT EXISTS user (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    username      VARCHAR(64)  NOT NULL,
    password_hash VARCHAR(128) NOT NULL,
    role          VARCHAR(16)  NOT NULL DEFAULT 'GUEST' COMMENT 'GUEST/RESEARCHER/ADMIN',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_username (username)
) ENGINE=InnoDB COMMENT='用户';
