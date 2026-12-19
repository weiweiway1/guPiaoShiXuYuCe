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
        java.util.Collections.reverse(out);
        return out;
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
        return DatedCorrelation.calculate(byDate, window);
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
                if (!(r.get("volume") instanceof Number volume) || volume.doubleValue() <= 0) {
                    prevVol = -1;
                    continue;
                }
                double vol = volume.doubleValue();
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
}
