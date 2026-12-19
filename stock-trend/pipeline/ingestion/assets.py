"""资产清单与涨跌停规则（方案 3.1 / 5.2）。

- 资产 = stock_dict 的 32 只个股 + 沪深300 指数（HS300，市场因子）
- 涨跌停幅度按板块与日期：
    主板 ±10%（2020-08-24 创业板注册制改革前创业板同为 ±10%）
    创业板 ±20%（2020-08-24 起；本项目名单中爱美客 2020-09-28 上市，恒为 20%）
    指数无涨跌停
- 名单 32 只均为非 ST 蓝筹，ST ±5% 规则不适用（如名单变动需扩展此处）。
"""

from dataclasses import dataclass
from datetime import date

from .. import config
from ..db import get_conn

CHINEXT_LIMIT_REFORM_DATE = date(2020, 8, 24)  # 创业板注册制改革（±20%）生效日


@dataclass(frozen=True)
class Asset:
    asset_code: str
    name: str
    is_index: bool
    board: str = "主板"           # 主板 / 创业板（指数无意义）
    industry: str = ""            # 申万一级行业（指数为空）
    list_date: date | None = None


def load_assets() -> list[Asset]:
    """从 stock_dict 读取 32 只个股，并追加 HS300 指数。"""
    assets: list[Asset] = []
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT stock_code, name, industry, board, list_date FROM stock_dict ORDER BY stock_code"
        )
        for code, name, industry, board, list_date in cur.fetchall():
            assets.append(
                Asset(
                    asset_code=code,
                    name=name,
                    is_index=False,
                    board=board,
                    industry=industry,
                    list_date=list_date,
                )
            )
    assets.append(
        Asset(
            asset_code=config.INDEX_CODE,
            name="沪深300",
            is_index=True,
            list_date=date(2002, 1, 4),  # 指数基期后的发布起点，仅作数据起点参考
        )
    )
    return assets


def limit_pct(asset: Asset, d: date) -> float | None:
    """资产在日期 d 的涨跌停幅度（小数）。指数返回 None（无限制）。"""
    if asset.is_index:
        return None
    if asset.board == "创业板" and d >= CHINEXT_LIMIT_REFORM_DATE:
        return 0.20
    return 0.10
