"""统计/机器学习基线：Logistic 回归 + XGBoost（方案 6.3 表）。

- Logistic：特征 v1 展平 + 行业 one-hot，multinomial，class_weight 逆频率
  （FLAT 占多数的不平衡由加权处理，方案 3.3）；折内标准化由实验脚本完成
- XGBoost：xgboost 多分类，折内用验证段早停调参（方案 6.3：早停调参折内），
  sample_weight 逆频率；答辩"为什么不用 XGBoost"的对比必备
"""

import logging

import numpy as np
import pandas as pd

from .base import BaselineModel

logger = logging.getLogger(__name__)

LABELS = ("UP", "FLAT", "DOWN")


def _class_weight(y: pd.Series) -> np.ndarray:
    """逆频率样本权重（训练段统计量）。"""
    counts = y.value_counts()
    w = y.map(lambda c: len(y) / (len(counts) * counts.get(c, 1)))
    return w.to_numpy(dtype=float)


class LogisticBaseline(BaselineModel):
    model_id = "logistic"
    display_name = "Logistic 回归"

    def __init__(self, max_iter: int = 1000, C: float = 1.0):
        self._max_iter = max_iter
        self._C = C
        self._model = None

    def fit(self, ds_train: pd.DataFrame, feature_cols: list[str]) -> "LogisticBaseline":
        from sklearn.linear_model import LogisticRegression

        X = ds_train[feature_cols].to_numpy(dtype=float)
        y = ds_train["y_label"].to_numpy()
        self._model = LogisticRegression(
            multi_class="multinomial", solver="lbfgs", max_iter=self._max_iter,
            C=self._C, class_weight="balanced",
        )
        self._model.fit(X, y)
        # sklearn 类别顺序对齐
        order = list(self._model.classes_)
        self._col_idx = [order.index(lab) for lab in LABELS]
        return self

    def predict(self, ds_test: pd.DataFrame, feature_cols: list[str]):
        X = ds_test[feature_cols].to_numpy(dtype=float)
        raw = self._model.predict_proba(X)
        probs = raw[:, self._col_idx]
        labels = np.asarray(LABELS)[np.argmax(probs, axis=1)]
        return labels, probs


class XGBoostBaseline(BaselineModel):
    model_id = "xgb"
    display_name = "XGBoost"

    def __init__(self, n_estimators: int = 600, learning_rate: float = 0.05,
                 max_depth: int = 6, early_stopping_rounds: int = 50):
        self._n_estimators = n_estimators
        self._lr = learning_rate
        self._max_depth = max_depth
        self._esr = early_stopping_rounds
        self._model = None

    def fit(self, ds_train: pd.DataFrame, feature_cols: list[str],
            ds_val: pd.DataFrame | None = None) -> "XGBoostBaseline":
        from xgboost import XGBClassifier

        X = ds_train[feature_cols].to_numpy(dtype=float)
        y = ds_train["y_label"].to_numpy()
        classes = list(LABELS)
        y_idx = np.array([classes.index(c) for c in y])
        w = _class_weight(ds_train["y_label"])

        self._model = XGBClassifier(
            objective="multi:softprob", num_class=3,
            n_estimators=self._n_estimators, learning_rate=self._lr,
            max_depth=self._max_depth, subsample=0.8, colsample_bytree=0.8,
            eval_metric="mlogloss", tree_method="hist", n_jobs=4, random_state=42,
            early_stopping_rounds=self._esr,  # xgboost>=2.0：构造器参数
        )
        if ds_val is not None and len(ds_val):
            # 折内早停调参：验证段（test 前一年）作 eval_set（方案 6.3）
            Xv = ds_val[feature_cols].to_numpy(dtype=float)
            yv_idx = np.array([classes.index(c) for c in ds_val["y_label"].to_numpy()])
            self._model.fit(
                X, y_idx, sample_weight=w,
                eval_set=[(Xv, yv_idx)], verbose=False,
            )
            logger.info("XGB 早停: best_iter=%s", getattr(self._model, "best_iteration", "?"))
        else:
            self._model.fit(X, y_idx, sample_weight=w, verbose=False)
        return self

    def predict(self, ds_test: pd.DataFrame, feature_cols: list[str]):
        X = ds_test[feature_cols].to_numpy(dtype=float)
        probs = self._model.predict_proba(X)  # 列 0..2 已按 classes 顺序（UP,FLAT,DOWN）
        labels = np.asarray(LABELS)[np.argmax(probs, axis=1)]
        return labels, probs
