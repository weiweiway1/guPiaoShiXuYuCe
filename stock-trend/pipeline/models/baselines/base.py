"""基线统一协议（方案 6.3：fit(train_end) → predict(as_of)）。

所有基线与深度模型共用该协议：
    fit(ds_train, feature_cols)                  在训练段拟合（规则基线无需拟合）
    predict(ds_test, feature_cols) -> (labels, probs)
        labels: (n,) ∈ {UP, FLAT, DOWN}
        probs:  (n, 3)，列顺序与 LABELS = (UP, FLAT, DOWN) 一致
"""

from abc import ABC, abstractmethod

import numpy as np
import pandas as pd

LABELS = ("UP", "FLAT", "DOWN")
PROB_COLS = ("prob_up", "prob_flat", "prob_down")


class BaselineModel(ABC):
    model_id: str = "abstract"
    display_name: str = "abstract"

    @abstractmethod
    def fit(self, ds_train: pd.DataFrame, feature_cols: list[str]) -> "BaselineModel":
        """训练段拟合。ds_train 含特征列 + y_label_h{h} 标签列。"""

    @abstractmethod
    def predict(self, ds_test: pd.DataFrame, feature_cols: list[str]) -> tuple[np.ndarray, np.ndarray]:
        """测试段预测，返回 (labels, probs)。"""


def _matrix(ds: pd.DataFrame, feature_cols: list[str]) -> np.ndarray:
    return ds[feature_cols].to_numpy(dtype=float)
