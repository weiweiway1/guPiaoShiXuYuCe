package com.stocktrend.service;

import com.stocktrend.mapper.StockMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 股票/趋势分析聚合查询（方案八 / 前端六页数据源）。 */
@Service
@RequiredArgsConstructor
public class StockService {

    private final StockMapper stockMapper;

    public List<Map<String, Object>> stocks() {
        return stockMapper.selectStocks();
    }

    public Map<String, Object> dataMeta() {
        return stockMapper.selectDataMeta();
    }

    public List<Map<String, Object>> daily(String assetCode, String from, String to) {
        String maxDate = String.valueOf(stockMapper.selectDataMeta().get("max_date"));
        return stockMapper.selectDaily(assetCode,
                from != null ? from : "2000-01-01",
                to != null ? to : maxDate);
    }

    /** HS300 走势 + 市场状态分段（市场状态底色）。 */
    public List<Map<String, Object>> indexDaily(String from) {
        return stockMapper.selectIndexDailyWithState(from != null ? from : "2000-01-01");
    }

    public List<Map<String, Object>> trendAnalysis(String stockCode, String from, String to) {
        String maxDate = String.valueOf(stockMapper.selectDataMeta().get("max_date"));
        return stockMapper.selectTrendAnalysis(stockCode,
                from != null ? from : "2000-01-01",
                to != null ? to : maxDate);
    }

    public List<Map<String, Object>> marketState(int days) {
        List<Map<String, Object>> rows = stockMapper.selectMarketState(Math.min(days, 1000));
        List<Map<String, Object>> out = new ArrayList<>(rows);
        return out;   // 倒序取的最新 N 日，反转成时间正序
    }

    /** 跨股相关矩阵（近 window 个交易日 log_return 的 Pearson 相关）。 */
    public Map<String, Object> correlation(int window) {
        List<Map<String, Object>> rows = stockMapper.selectRecentReturns((int) (window * 1.6) + 5);
        Map<String, Map<String, Double>> byDate = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            String date = String.valueOf(r.get("trade_date"));
            byDate.computeIfAbsent(date, k -> new HashMap<>())
                    .put(String.valueOf(r.get("asset_code")), ((Number) r.get("log_return")).doubleValue());
        }
        List<String> dates = new ArrayList<>(byDate.keySet());
        Map<String, List<Double>> series = new LinkedHashMap<>();
        List<String> codes = new ArrayList<>();
        int taken = 0;
        for (int i = dates.size() - 1; i >= 0 && taken < window; i--) {
            Map<String, Double> m = byDate.get(dates.get(i));
            if (codes.isEmpty() && !m.isEmpty()) codes.addAll(m.keySet().stream().sorted().toList());
            for (Map.Entry<String, Double> e : m.entrySet()) {
                series.computeIfAbsent(e.getKey(), k -> new ArrayList<>()).add(e.getValue());
            }
            taken++;
        }
        series.values().forEach(java.util.Collections::reverse);

        double[][] corr = new double[codes.size()][codes.size()];
        for (int i = 0; i < codes.size(); i++) {
            for (int j = 0; j < codes.size(); j++) {
                corr[i][j] = i == j ? 1.0 : pearson(series.get(codes.get(i)), series.get(codes.get(j)));
            }
        }
        Map<String, Object> out = new HashMap<>();
        out.put("window", taken);
        out.put("stocks", codes);
        out.put("matrix", corr);
        return out;
    }

    /** 量价散点：近 N 日 (收益, 量变化) 对。 */
    public List<Map<String, Object>> volumePrice(int days) {
        List<Map<String, Object>> rows = stockMapper.selectRecentVolumePrice(days);
        // volume 对数变化率按股票分组计算
        Map<String, List<Map<String, Object>>> byCode = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            byCode.computeIfAbsent(String.valueOf(r.get("asset_code")), k -> new ArrayList<>()).add(r);
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (List<Map<String, Object>> g : byCode.values()) {
            double prevVol = -1;
            for (Map<String, Object> r : g) {
                double vol = ((Number) r.get("volume")).doubleValue();
                if (prevVol > 0 && r.get("log_return") != null) {
                    Map<String, Object> p = new HashMap<>();
                    p.put("asset_code", r.get("asset_code"));
                    p.put("trade_date", String.valueOf(r.get("trade_date")));
                    p.put("log_return", ((Number) r.get("log_return")).doubleValue());
                    p.put("vol_chg", Math.log(vol / prevVol));
                    out.add(p);
                }
                prevVol = vol;
            }
        }
        return out;
    }

    private static double pearson(List<Double> x, List<Double> y) {
        int n = Math.min(x.size(), y.size());
        if (n < 3) return 0;
        double mx = 0, my = 0;
        for (int i = 0; i < n; i++) { mx += x.get(i); my += y.get(i); }
        mx /= n; my /= n;
        double sxy = 0, sxx = 0, syy = 0;
        for (int i = 0; i < n; i++) {
            double dx = x.get(i) - mx, dy = y.get(i) - my;
            sxy += dx * dy; sxx += dx * dx; syy += dy * dy;
        }
        return sxx == 0 || syy == 0 ? 0 : sxy / Math.sqrt(sxx * syy);
    }
}
