package com.stocktrend.controller;

import com.stocktrend.common.ApiResponse;
import com.stocktrend.service.PredictService;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 预测 API（UC：趋势预测页）：需登录（WebConfig 拦截 /api/predict）。 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class PredictController {

    private final PredictService predictService;
    private final com.stocktrend.service.StockService store;

    @Data
    public static class PredictRequest {
        private String stock_code;
        private String model_id;
        private Integer horizon;
        private String as_of;   // 历史回放基准日（可选；null=最新交易日）
    }

    /** 批量预测：全股票池 × 模型 × h（参考 LSTM-Stock-Predictor "运行完整分析"）。 */
    @PostMapping("/predict/batch")
    public ApiResponse<java.util.List<Map<String, Object>>> predictBatch(@RequestBody PredictRequest req) {
        if (req.getModel_id() == null || req.getHorizon() == null) {
            throw new IllegalArgumentException("model_id / horizon 均为必填");
        }
        var stocks = store.stocks().stream().map(s -> String.valueOf(s.get("stock_code"))).toList();
        return ApiResponse.ok(predictService.predictBatch(req.getModel_id(), req.getHorizon(), stocks));
    }

    @PostMapping("/predict")
    public ApiResponse<Map<String, Object>> predict(@RequestBody PredictRequest req) {
        if (req.getStock_code() == null || req.getModel_id() == null || req.getHorizon() == null) {
            throw new IllegalArgumentException("stock_code / model_id / horizon 均为必填");
        }
        if (req.getHorizon() != 1 && req.getHorizon() != 5 && req.getHorizon() != 10) {
            throw new IllegalArgumentException("horizon ∈ {1,5,10}");
        }
        return ApiResponse.ok(predictService.predict(
                req.getStock_code(), req.getModel_id(), req.getHorizon(), req.getAs_of()));
    }
}
