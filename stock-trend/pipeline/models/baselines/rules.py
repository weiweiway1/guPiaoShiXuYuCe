"""规则基线：动量符号规则 + 均线交叉规则（方案 6.3 表）。

一切模型必须先打败动量规则（A股短周期它接近随机）；MA 交叉是
"技术分析怎么比"的答辩答案。

- 动量符号规则：过去 5 日累计收益（mom_5）符号 → 趋势标签
    mom_5 > 0 → UP；< 0 → DOWN；= 0 → FLAT
- MA 交叉规则：MA5/MA20 交叉方向 × 价格短期方向：
    ma_cross_5_20 > 0 且 mom_5 > 0 → UP；
    ma_cross_5_20 < 0 且 mom_5 < 0 → DOWN；否则 FLAT
"""

import numpy as np
import pandas as pd

from .base import BaselineModel


class MomRuleBaseline(BaselineModel):
    model_id = "mom_rule"
    display_name = "动量符号规则"

    def fit(self, ds_train: pd.DataFrame, feature_cols: list[str]) -> "MomRuleBaseline":
        return self  # 规则无参数

    def predict(self, ds_test: pd.DataFrame, feature_cols: list[str]):
        mom = ds_test["mom_5"].to_numpy(dtype=float)
        labels = np.where(mom > 0, "UP", np.where(mom < 0, "DOWN", "FLAT"))
        probs = np.zeros((len(labels), 3))
        idx = {"UP": 0, "FLAT": 1, "DOWN": 2}
        for i, lab in enumerate(labels):
            probs[i, idx[lab]] = 1.0
        return labels, probs


class MaCrossRuleBaseline(BaselineModel):
    model_id = "ma_rule"
    display_name = "MA(5/20) 交叉规则"

    def fit(self, ds_train: pd.DataFrame, feature_cols: list[str]) -> "MaCrossRuleBaseline":
        return self  # 规则无参数

    def predict(self, ds_test: pd.DataFrame, feature_cols: list[str]):
        cross = ds_test["ma_cross_5_20"].to_numpy(dtype=float)
        mom = ds_test["mom_5"].to_numpy(dtype=float)
        labels = np.full(len(cross), "FLAT", dtype=object)
        labels[(cross > 0) & (mom > 0)] = "UP"
        labels[(cross < 0) & (mom < 0)] = "DOWN"
        probs = np.zeros((len(labels), 3))
        idx = {"UP": 0, "FLAT": 1, "DOWN": 2}
        for i, lab in enumerate(labels):
            probs[i, idx[lab]] = 1.0
        return labels, probs
