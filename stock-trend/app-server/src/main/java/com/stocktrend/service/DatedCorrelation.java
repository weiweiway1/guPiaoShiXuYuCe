package com.stocktrend.service;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 按日期配对的收益相关系数。缺少观测的日期对每一对股票单独剔除。 */
final class DatedCorrelation {
    private DatedCorrelation() {}

    static Map<String, Object> calculate(Map<String, Map<String, Double>> byDate, int window) {
        List<String> dates = byDate.keySet().stream().sorted().toList();
        List<Map<String, Double>> days = new ArrayList<>();
        for (int i = Math.max(0, dates.size() - window); i < dates.size(); i++) {
            days.add(byDate.get(dates.get(i)));
        }
        List<String> stocks = days.stream().flatMap(day -> day.keySet().stream()).distinct().sorted().toList();
        Double[][] matrix = new Double[stocks.size()][stocks.size()];
        for (int i = 0; i < stocks.size(); i++) {
            for (int j = i; j < stocks.size(); j++) {
                Double value = paired(days, stocks.get(i), stocks.get(j));
                matrix[i][j] = matrix[j][i] = value;
            }
        }
        return Map.of("window", days.size(), "stocks", stocks, "matrix", matrix);
    }

    private static Double paired(List<Map<String, Double>> days, String a, String b) {
        int n = 0;
        double mx = 0, my = 0, xx = 0, xy = 0, yy = 0;
        for (Map<String, Double> day : days) {
            Double x = day.get(a), y = day.get(b);
            if (x == null || y == null || !Double.isFinite(x) || !Double.isFinite(y)) continue;
            n++;
            double dx = x - mx, dy = y - my;
            mx += dx / n;
            my += dy / n;
            xx += dx * (x - mx);
            xy += dx * (y - my);
            yy += dy * (y - my);
        }
        if (n < 3 || xx <= 0 || yy <= 0) return null;
        return Math.max(-1, Math.min(1, xy / Math.sqrt(xx * yy)));
    }
}
