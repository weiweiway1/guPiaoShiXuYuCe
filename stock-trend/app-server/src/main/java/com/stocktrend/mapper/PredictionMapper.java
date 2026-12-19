package com.stocktrend.mapper;

import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/** 预测结果落库（缓存落库，唯一索引防重）。 */
@Mapper
public interface PredictionMapper {

    @Insert("""
            INSERT INTO prediction_result
                (stock_code, model_id, horizon, as_of_date, trend_pred,
                 prob_up, prob_flat, prob_down, ret_pred, interval_low, interval_high)
            VALUES (#{stock}, #{model}, #{horizon}, #{asOf}, #{trend},
                    #{probUp}, #{probFlat}, #{probDown}, #{retPred}, #{low}, #{high}) AS new
            ON DUPLICATE KEY UPDATE
                trend_pred = new.trend_pred, prob_up = new.prob_up,
                prob_flat = new.prob_flat, prob_down = new.prob_down,
                ret_pred = new.ret_pred, interval_low = new.interval_low,
                interval_high = new.interval_high, created_at = CURRENT_TIMESTAMP
            """)
    int upsertPrediction(@Param("stock") String stock, @Param("model") String model,
                         @Param("horizon") int horizon, @Param("asOf") String asOf,
                         @Param("trend") String trend,
                         @Param("probUp") Double probUp, @Param("probFlat") Double probFlat,
                         @Param("probDown") Double probDown, @Param("retPred") Double retPred,
                         @Param("low") Double low, @Param("high") Double high);
}
