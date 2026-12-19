package com.stocktrend.controller;

import com.stocktrend.common.ApiResponse;
import com.stocktrend.mapper.RegistryMapper;
import com.stocktrend.mapper.StockMapper;
import com.stocktrend.service.ExperimentService;
import com.stocktrend.service.StockService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** 前端只读 API（方案八 / 前端六页数据源，公开部分）。 */
@RestController
@RequiredArgsConstructor
public class ApiController {

    private final StockService stockService;
    private final StockMapper stockMapper;
    private final RegistryMapper registryMapper;
    private final ExperimentService experimentService;

    @GetMapping("/api/stocks")
    public ApiResponse<List<Map<String, Object>>> stocks() {
        return ApiResponse.ok(stockService.stocks());
    }

    @GetMapping("/api/stocks/daily")
    public ApiResponse<List<Map<String, Object>>> stockDaily(
            @RequestParam String stock_code,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to) {
        return ApiResponse.ok(stockService.daily(stock_code, from, to));
    }

    /** HS300 走势 + 市场状态分段（仪表盘市场概览）。 */
    @GetMapping("/api/index/daily")
    public ApiResponse<List<Map<String, Object>>> indexDaily(
            @RequestParam(required = false) String from) {
        return ApiResponse.ok(stockService.indexDaily(from));
    }

    @GetMapping("/api/trend/analysis")
    public ApiResponse<List<Map<String, Object>>> trendAnalysis(
            @RequestParam String stock_code,
            @RequestParam(required = false) String from,
            @RequestParam(required = false) String to) {
        return ApiResponse.ok(stockService.trendAnalysis(stock_code, from, to));
    }

    @GetMapping("/api/trend/state")
    public ApiResponse<List<Map<String, Object>>> trendState(
            @RequestParam(defaultValue = "250") int days) {
        return ApiResponse.ok(stockService.marketState(days));
    }

    @GetMapping("/api/analysis/correlation")
    public ApiResponse<Map<String, Object>> correlation(
            @RequestParam(defaultValue = "60") int window) {
        return ApiResponse.ok(stockService.correlation(Math.max(10, Math.min(window, 500))));
    }

    @GetMapping("/api/analysis/volume-price")
    public ApiResponse<List<Map<String, Object>>> volumePrice(
            @RequestParam(defaultValue = "60") int days) {
        return ApiResponse.ok(stockService.volumePrice(Math.max(10, Math.min(days, 500))));
    }

    /** 仪表盘聚合：市场概览 + 当日预测汇总 + 高置信信号排行。 */
    @GetMapping("/api/dashboard")
    public ApiResponse<Map<String, Object>> dashboard() {
        Map<String, Object> out = new HashMap<>();
        out.put("index", stockMapper.selectLatestIndex());
        out.put("meta", stockService.dataMeta());
        List<Map<String, Object>> preds = stockMapper.selectLatestPredictions();
        out.put("predictions", preds);
        Map<String, Object> summary = new HashMap<>();
        summary.put("total", preds.size());
        summary.put("up", preds.stream().filter(p -> "UP".equals(p.get("trend_pred"))).count());
        summary.put("down", preds.stream().filter(p -> "DOWN".equals(p.get("trend_pred"))).count());
        summary.put("flat", preds.stream().filter(p -> "FLAT".equals(p.get("trend_pred"))).count());
        if (!preds.isEmpty()) {
            summary.put("as_of_date", preds.get(0).get("as_of_date"));
        }
        out.put("summary", summary);
        // 高置信信号：P(UP) 或 P(DOWN) 最高的前 10
        preds.sort((a, b) -> Double.compare(
                Math.max(num(b.get("prob_up")), num(b.get("prob_down"))),
                Math.max(num(a.get("prob_up")), num(a.get("prob_down")))));
        out.put("high_confidence", preds.subList(0, Math.min(10, preds.size())));
        return ApiResponse.ok(out);
    }

    /** 全股票动量热力图（分析页聚合：近 N 日 mom_5 矩阵）。 */
    @GetMapping("/api/analysis/momentum")
    public ApiResponse<List<Map<String, Object>>> momentum(@RequestParam(defaultValue = "120") int days) {
        return ApiResponse.ok(stockMapper.selectMomHeatmap(Math.min(days, 500)));
    }

    /** 最新交易日涨跌榜（开源股票看板标配）。 */
    @GetMapping("/api/ranking")
    public ApiResponse<List<Map<String, Object>>> ranking() {
        return ApiResponse.ok(stockMapper.selectDailyRanking());
    }

    @GetMapping("/api/models")
    public ApiResponse<List<Map<String, Object>>> models() {
        return ApiResponse.ok(registryMapper.selectModels());
    }

    @GetMapping("/api/experiments")
    public ApiResponse<List<Map<String, Object>>> experiments() {
        return ApiResponse.ok(registryMapper.selectExperiments());
    }

    @GetMapping("/api/experiments/{expId}")
    public ApiResponse<Map<String, Object>> experiment(@PathVariable long expId) {
        return ApiResponse.ok(experimentService.experiment(expId));
    }

    @GetMapping("/api/experiments/{expId}/dm-matrix")
    public ApiResponse<Map<String, Object>> dmMatrix(@PathVariable long expId) {
        return ApiResponse.ok(experimentService.dmMatrix(expId));
    }

    private static double num(Object o) {
        return o == null ? 0 : ((Number) o).doubleValue();
    }
}
