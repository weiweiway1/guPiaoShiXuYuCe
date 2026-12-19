"""walk-forward 滚动协议（方案 7.1，禁止随机划分）。

分段（日历年，expanding window）：
    train = 数据起点 ~ test_year−2 年末（首折起 2010，训练窗随折增长）
    val   = test_year−1 全年（DL 早停 / XGBoost 折内调参用）
    test  = test_year 全年（预测起点段；标签跨出测试年属正常 walk-forward 语义）

测试段 2015..2025 共 11 折：覆盖 2015 股灾、2018 熊市、2020 疫情、
2024-2025 行情（方案 7.1 状态覆盖要求）。

协议要点（验收走查三条，方案十一-3）：
- 无随机划分：折边界按日历整块切分；
- 折内标准化：FoldScaler 统计量仅取训练段（见本文件 FoldScaler）；
- 标签阈值 σ 只用历史窗口：builder 的 vol_60 为过去 60 个有效交易日滚动 std，
  与折无关、天然仅含 ≤t 信息；
"""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Fold:
    fold_id: int
    test_year: int
    train_start: str   # YYYY-MM-DD（含）
    train_end: str     # YYYY-MM-DD（含）
    val_start: str
    val_end: str
    test_start: str
    test_end: str

    def contains_test(self, d) -> bool:
        return pd.Timestamp(self.test_start) <= pd.Timestamp(d) <= pd.Timestamp(self.test_end)


def generate_folds(first_year: int = 2010, last_test_year: int = 2025) -> list[Fold]:
    """expanding window 折表：test 2015..last_test_year。"""
    folds: list[Fold] = []
    for i, ty in enumerate(range(2015, last_test_year + 1)):
        folds.append(
            Fold(
                fold_id=i + 1,
                test_year=ty,
                train_start=f"{first_year}-01-01",
                train_end=f"{ty - 2}-12-31",
                val_start=f"{ty - 1}-01-01",
                val_end=f"{ty - 1}-12-31",
                test_start=f"{ty}-01-01",
                test_end=f"{ty}-12-31",
            )
        )
    return folds


class FoldScaler:
    """折内标准化：均值/方差仅取训练段，应用于验证/测试段（无跨折信息）。"""

    def __init__(self):
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None

    def fit(self, train_X: np.ndarray) -> "FoldScaler":
        self.mean_ = np.nanmean(train_X, axis=0)
        self.std_ = np.nanstd(train_X, axis=0)
        self.std_[self.std_ < 1e-12] = 1.0
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        X = np.where(np.isfinite(X), X, np.nan)
        out = (X - self.mean_) / self.std_
        return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)

    def fit_transform(self, train_X: np.ndarray) -> np.ndarray:
        return self.fit(train_X).transform(train_X)


def assign_fold(ds: pd.DataFrame, folds: list[Fold]) -> pd.Series:
    """为样本行标注所属测试折（test 年内的行；train/val 由切分即时构造）。"""
    dates = pd.to_datetime(ds["trade_date"])
    fold_of = pd.Series(0, index=ds.index)  # 0 = 不属于任何测试段
    for f in folds:
        mask = (dates >= f.test_start) & (dates <= f.test_end)
        fold_of[mask] = f.fold_id
    return fold_of


def observed_by(ds: pd.DataFrame, horizon: int, end) -> pd.Series:
    """仅使用在 end（含）之前已经观测到终点的监督样本，NaT 自动排除。"""
    return ds[f"y_date_h{horizon}"].le(pd.Timestamp(end))


def training_masks(ds: pd.DataFrame, horizon: int, fold: Fold):
    """起点与目标同时落在训练段或验证段，测试段只按预测起点划分。"""
    dates = ds["_d"]
    train = (dates >= fold.train_start) & observed_by(ds, horizon, fold.train_end)
    valid = (dates >= fold.val_start) & observed_by(ds, horizon, fold.val_end)
    return train, valid
