package com.stocktrend.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;
import java.util.Map;

/** 股票/行情/趋势分析查询（index_daily / stock_dict / trend_analysis_daily）。 */
@Mapper
public interface StockMapper {

    @Select("SELECT stock_code, name, industry, board, list_date FROM stock_dict ORDER BY stock_code")
    List<Map<String, Object>> selectStocks();

    @Select("""
            SELECT trade_date, open, high, low, close, volume, pct_chg, log_return, limit_hit, suspended
            FROM index_daily
            WHERE asset_code = #{assetCode}
              AND trade_date >= #{fromDate} AND trade_date <= #{toDate}
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectDaily(@Param("assetCode") String assetCode,
                                          @Param("fromDate") String fromDate,
                                          @Param("toDate") String toDate);

    /** 市场指数（HS300）OHLCV 走势 + 状态分段（K 线蜡烛图数据源）。 */
    @Select("""
            SELECT i.trade_date, i.open, i.high, i.low, i.close, i.volume,
                   i.pct_chg, i.log_return,
                   (SELECT a.market_state FROM trend_analysis_daily a
                    WHERE a.stock_code = (SELECT MIN(stock_code) FROM stock_dict)
                      AND a.trade_date = i.trade_date) AS market_state
            FROM index_daily i
            WHERE i.asset_code = 'HS300'
              AND i.trade_date >= #{fromDate}
            ORDER BY i.trade_date
            """)
    List<Map<String, Object>> selectIndexDailyWithState(@Param("fromDate") String fromDate);

    @Select("""
            SELECT t.stock_code, t.trade_date, t.sigma_60, t.trend_label,
                   t.mom_5, t.mom_20, t.mom_60, t.vol_state, t.market_state
            FROM trend_analysis_daily t
            WHERE t.stock_code = #{stockCode}
              AND t.trade_date >= #{fromDate} AND t.trade_date <= #{toDate}
            ORDER BY t.trade_date
            """)
    List<Map<String, Object>> selectTrendAnalysis(@Param("stockCode") String stockCode,
                                                  @Param("fromDate") String fromDate,
                                                  @Param("toDate") String toDate);

    /** 市场状态分段序列（近 N 日，全市场共享：取任一股票的 market_state）。 */
    @Select("""
            SELECT t.trade_date, t.market_state
            FROM trend_analysis_daily t
            WHERE t.stock_code = (SELECT MIN(stock_code) FROM stock_dict)
              AND t.market_state IS NOT NULL
            ORDER BY t.trade_date DESC
            LIMIT #{days}
            """)
    List<Map<String, Object>> selectMarketState(@Param("days") int days);

    /** 跨股相关矩阵源数据：近 window 个交易日各股 log_return。 */
    @Select("""
            SELECT asset_code, trade_date, log_return
            FROM index_daily
            WHERE asset_code != 'HS300' AND log_return IS NOT NULL
              AND trade_date > DATE_SUB((SELECT MAX(trade_date) FROM index_daily), INTERVAL #{days} DAY)
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectRecentReturns(@Param("days") int days);

    /** 量价散点：近 N 日某（或全部）股票的收益-量变化。 */
    @Select("""
            SELECT asset_code, trade_date, log_return, volume
            FROM index_daily
            WHERE asset_code != 'HS300' AND log_return IS NOT NULL
              AND trade_date > DATE_SUB((SELECT MAX(trade_date) FROM index_daily), INTERVAL #{days} DAY)
            ORDER BY trade_date
            """)
    List<Map<String, Object>> selectRecentVolumePrice(@Param("days") int days);

    @Select("""
            SELECT MIN(trade_date) min_date, MAX(trade_date) max_date, COUNT(*) rows_total
            FROM index_daily
            """)
    Map<String, Object> selectDataMeta();

    /** 仪表盘：最新预测日的全部预测（看涨/看跌汇总 + 高置信排行）。 */
    @Select("""
            SELECT p.stock_code, s.name, s.industry, p.model_id, p.horizon, p.trend_pred,
                   p.prob_up, p.prob_flat, p.prob_down, p.ret_pred,
                   p.interval_low, p.interval_high, p.as_of_date
            FROM prediction_result p
            JOIN stock_dict s ON s.stock_code = p.stock_code
            WHERE p.as_of_date = (SELECT MAX(as_of_date) FROM prediction_result)
            ORDER BY p.prob_up DESC
            """)
    List<Map<String, Object>> selectLatestPredictions();

    /** 全股票多尺度动量热力图（近 N 日 mom_5 矩阵，分析页聚合用）。 */
    @Select("""
            SELECT t.stock_code, t.trade_date, t.mom_5
            FROM trend_analysis_daily t
            WHERE t.mom_5 IS NOT NULL
              AND t.trade_date > DATE_SUB((SELECT MAX(trade_date) FROM trend_analysis_daily), INTERVAL #{days} DAY)
            ORDER BY t.stock_code, t.trade_date
            """)
    List<Map<String, Object>> selectMomHeatmap(@Param("days") int days);

    /** 最新交易日全股票涨跌榜（仪表盘/分析页用）。 */
    @Select("""
            SELECT i.asset_code AS stock_code, s.name, s.industry,
                   i.close, i.pct_chg, i.log_return
            FROM index_daily i
            JOIN stock_dict s ON s.stock_code = i.asset_code
            WHERE i.trade_date = (SELECT MAX(trade_date) FROM index_daily WHERE asset_code != 'HS300')
              AND i.asset_code != 'HS300'
            ORDER BY i.pct_chg DESC
            """)
    List<Map<String, Object>> selectDailyRanking();

    /** 仪表盘：HS300 最新快照（市场概览）。 */
    @Select("""
            SELECT trade_date, close, pct_chg, log_return
            FROM index_daily
            WHERE asset_code = 'HS300'
            ORDER BY trade_date DESC
            LIMIT 1
            """)
    Map<String, Object> selectLatestIndex();
}
