package com.stocktrend;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@EnableScheduling
public class StockTrendApplication {
    public static void main(String[] args) {
        SpringApplication.run(StockTrendApplication.class, args);
    }
}
