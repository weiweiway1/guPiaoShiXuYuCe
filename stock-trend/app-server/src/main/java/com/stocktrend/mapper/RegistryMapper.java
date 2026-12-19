package com.stocktrend.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.annotations.Update;

import java.util.List;
import java.util.Map;

/** 模型注册中心 / 实验记录 / 预测结果 / 任务日志查询。 */
@Mapper
public interface RegistryMapper {

    @Select("SELECT COUNT(*) FROM model_registry WHERE model_id = #{model} AND status = 'ACTIVE'")
    int activeCount(@Param("model") String model);


    @Update("UPDATE model_registry SET status = #{status} WHERE model_id = #{modelId}")
    int updateModelStatus(@Param("modelId") String modelId, @Param("status") String status);

    @Select("""
            SELECT model_id, model_type, feature_version, window_l, horizons, train_window,
                   metrics_summary, artifact_path, status, created_at
            FROM model_registry ORDER BY model_id
            """)
    List<Map<String, Object>> selectModels();

    @Select("""
            SELECT exp_id, model_id, config_json, data_snapshot_version, feature_version,
                   metrics_json, dm_matrix_path, seed, created_at
            FROM experiment_record ORDER BY exp_id DESC
            """)
    List<Map<String, Object>> selectExperiments();

    @Select("""
            SELECT exp_id, model_id, config_json, data_snapshot_version, feature_version,
                   metrics_json, dm_matrix_path, seed, created_at
            FROM experiment_record WHERE exp_id = #{expId}
            """)
    Map<String, Object> selectExperiment(@Param("expId") long expId);

    @Select("""
            SELECT id, task_type, status, started_at, finished_at, error_msg, trigger_by
            FROM task_log ORDER BY id DESC LIMIT #{limit}
            """)
    List<Map<String, Object>> selectTasks(@Param("limit") int limit);

    /** 降级用：某 (股票, 模型, horizon) 最近一次成功预测。 */
    @Select("""
            SELECT stock_code, model_id, horizon, as_of_date, trend_pred,
                   prob_up, prob_flat, prob_down, ret_pred, interval_low, interval_high
            FROM prediction_result
            WHERE stock_code = #{stock} AND model_id = #{model} AND horizon = #{h}
            ORDER BY as_of_date DESC LIMIT 1
            """)
    Map<String, Object> selectLatestPrediction(@Param("stock") String stock,
                                                @Param("model") String model,
                                                @Param("h") int horizon);
}
