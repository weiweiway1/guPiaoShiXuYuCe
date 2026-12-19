package com.stocktrend.service;

import java.util.List;
import java.util.Map;

public class DatedCorrelationCheck {
    public static void main(String[] args) {
        Map<String, Map<String, Double>> days = Map.of(
            "01", Map.of("A", 1.0, "B", 1.0, "D", 3.0),
            "02", Map.of("A", 1.0, "B", -2.0, "C", 2.0),
            "03", Map.of("A", -12.0),
            "04", Map.of("A", 2.0, "B", -4.0),
            "05", Map.of("A", 3.0, "B", -6.0),
            "06", Map.of("A", 4.0)
        );
        var result = DatedCorrelation.calculate(days, 5);
        Double[][] m = (Double[][]) result.get("matrix");
        if (!result.get("stocks").equals(List.of("A","B","C"))
                || Math.abs(m[0][1] + 1) > 1e-10 || !m[0][1].equals(m[1][0])
                || m[0][2] != null || m[2][2] != null) throw new AssertionError(result);
        System.out.println("PASS paired correlation");
    }
}
