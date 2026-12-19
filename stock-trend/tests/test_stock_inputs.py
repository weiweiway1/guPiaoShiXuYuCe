import unittest
import numpy as np
import pandas as pd

from pipeline.features.builder import build_dataset, feature_columns
from pipeline.features.infer import latest_sample
from pipeline.features.sequences import build_sequences, build_dl_inputs
from pipeline.evaluation.walkforward import Fold, training_masks


class StockInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = pd.bdate_range("2023-08-01", periods=150)
        frames = []
        for i, name in enumerate(["HS300", "000001", "600519"]):
            close = 100 + np.sin(np.arange(150) * (i + 1) / 5)
            rows = pd.DataFrame(dict(asset_code=name, trade_date=days, close=close,
                open=close, high=close + 1, low=close - 1, volume=100,
                log_return=np.r_[np.nan, np.diff(np.log(close))], limit_hit=None, suspended=0))
            if name == "600519":
                rows.loc[94:97, "close"] = np.nan
                rows.loc[94:97, "suspended"] = 1
            frames.append(rows)
        cls.days = days
        cls.quotes = pd.concat(frames, ignore_index=True)
        cls.ind = pd.DataFrame(dict(stock_code=["600519", "000001"], industry="样本"))
        cls.ds = build_dataset(cls.quotes, cls.ind)
        cls.ds["_d"] = cls.ds.trade_date

    def test_single_stock_uses_full_vocabulary(self):
        rows = self.ds.groupby("asset_code").tail(1).reset_index(drop=True)
        seq, scalar, ids, _ = build_dl_inputs(rows, build_sequences(self.quotes), feature_columns(rows))
        quotes = self.quotes[self.quotes.asset_code != "000001"]
        item = latest_sample("600519", quotes, self.ind)
        self.assertEqual(item["stock_idx"][0], 1)
        np.testing.assert_array_equal(ids, [0, 1])
        np.testing.assert_allclose(item["X_seq"][0], seq[1])
        np.testing.assert_allclose(item["X_scalar"][0], scalar[1])
        self.assertEqual(latest_sample("600519", quotes, self.ind, ["600519","000001"])["stock_idx"][0], 0)
        with self.assertRaises(ValueError):
            latest_sample("600519", quotes, self.ind, ["000001"])

    def test_horizon_uses_actual_trading_dates(self):
        ds, days = self.ds, self.days
        self.assertFalse(any(c.startswith("y_") for c in feature_columns(ds)))
        fold = Fold(1, 2024, *(str(d.date()) for d in days[[0, 96, 97, 125, 126, 149]]))
        tr, va = training_masks(ds, 5, fold)
        origin = (ds.asset_code == "600519") & (ds.trade_date == days[90])
        self.assertEqual(ds.loc[origin, "y_date_h5"].item(), days[99])
        self.assertFalse(tr[origin].item())
        self.assertTrue(tr[(ds.asset_code == "000001") & (ds.trade_date == days[90])].item())
        self.assertLess(ds.loc[tr, "y_date_h5"].max(), ds.loc[va, "_d"].min())
        self.assertLessEqual(ds.loc[va, "y_date_h5"].max(), days[125])
