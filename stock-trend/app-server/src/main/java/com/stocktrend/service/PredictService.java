package com.stocktrend.service;

import com.stocktrend.mapper.PredictionMapper;
import com.stocktrend.mapper.RegistryMapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

/** 预测编排（方案八）：Redis pred:{stock}:{model}:{h} → 未命中即时推理 →
 * 写缓存/结果表；降级：2s 超时 + 1 次幂等重试后返回最近一次成功结果 +
 * 显式标注数据日期（禁止旧数据装新预测）。
 */
@Slf4j
@Service
public class PredictService {

    private final StringRedisTemplate redis;
    private final RegistryMapper registryMapper;
    private final PredictionMapper predictionMapper;
    private final ObjectMapper objectMapper;
    private final RestClient modelServiceClient;
    private final String baseUrl;

    public PredictService(StringRedisTemplate redis,
                          RegistryMapper registryMapper,
                          PredictionMapper predictionMapper,
                          ObjectMapper objectMapper,
                          @Value("${app.model-service-base-url}") String baseUrl) {
        this.redis = redis;
        this.registryMapper = registryMapper;
        this.predictionMapper = predictionMapper;
        this.objectMapper = objectMapper;
        this.baseUrl = baseUrl;
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(Duration.ofSeconds(1));
        f.setReadTimeout(Duration.ofSeconds(2)); // 推理超时 2s（方案八）
        this.modelServiceClient = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(f)
                .build();
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> predict(String stock, String model, int horizon, String asOf) {
        requireActive(model);
        String key = cacheKey(stock, model, horizon, asOf);

        // 1) 缓存命中（数据更新链统一重建，保留 24 小时）
        String cached = null;
        try {
            if (key != null) cached = redis.opsForValue().get(key);
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存读取失败，改用即时推理: {}", e.getMessage());
        }
        if (cached != null) {
            try {
                Map<String, Object> data = objectMapper.readValue(cached, Map.class);
                data.put("from_cache", true);
                data.put("degraded", false);
                return data;
            } catch (Exception e) {
                log.warn("缓存反序列化失败，走即时推理: {}", e.getMessage());
            }
        }

        // 2) 即时推理（失败 1 次幂等重试）
        java.util.HashMap<String, Object> body = new java.util.HashMap<>();
        body.put("stock_code", stock);
        body.put("model_id", model);
        body.put("horizon", horizon);
        if (asOf != null && !asOf.isBlank()) {
            body.put("as_of", asOf);
        }
        RuntimeException lastError = null;
        for (int attempt = 0; attempt < 2; attempt++) {
            try {
                Map<String, Object> resp = modelServiceClient.post()
                        .uri("/internal/predict")
                        .body(body)
                        .retrieve()
                        .body(Map.class);
                Map<String, Object> data = (Map<String, Object>) resp.get("data");
                if (data == null) throw new IllegalStateException("model-service 响应缺少 data");
                data.put("from_cache", false);
                data.put("degraded", false);
                // 历史回放（asOf 非空）只走缓存，不写 prediction_result——该表是"最新预测"，供仪表盘与降级兜底使用
                boolean isReplay = asOf != null && !asOf.isBlank();
                persist(key, data, stock, model, horizon, !isReplay);
                return data;
            } catch (ResourceAccessException e) {
                lastError = e; // 网络/超时 → 幂等重试
                log.warn("model-service 调用失败(第{}次): {}", attempt + 1, e.getMessage());
            } catch (org.springframework.web.client.HttpClientErrorException.NotFound e) {
                // 模型不存在/未 ACTIVE：明确错误，不重试不降级
                throw new IllegalArgumentException(
                        "模型 " + model + " 不存在或未上线（h=" + horizon + "），请先在管理页激活");
            } catch (org.springframework.web.client.HttpClientErrorException e) {
                throw new IllegalArgumentException("请检查模型、预测期和基准日");
            } catch (org.springframework.web.client.RestClientException e) {
                lastError = e; // 5xx 等其他服务端错误 → 幂等重试
                log.warn("model-service 调用失败(第{}次): {}", attempt + 1, e.getMessage());
            }
        }

        // 3) 降级：最近一次成功结果 + 显式标注
        // 历史回放不降级："最近一次"是别的日期的预测，且没有走势路径，冒充回放结果会误导对比验证
        if (asOf != null && !asOf.isBlank()) {
            throw new IllegalStateException("推理服务响应超时（历史回放不提供降级结果），请稍后重试: " + lastError);
        }
        Map<String, Object> last = registryMapper.selectLatestPrediction(stock, model, horizon);
        if (last != null) {
            last.put("from_cache", false);
            last.put("degraded", true);
            last.put("degraded_reason", "推理服务不可用，返回最近一次成功预测");
            return last;
        }
        throw new IllegalStateException("推理服务不可用且无历史预测: " + lastError);
    }

    private void persist(String key, Map<String, Object> data, String stock, String model, int horizon,
                         boolean persistDb) {
        try {
            if (key != null) redis.opsForValue().set(key, objectMapper.writeValueAsString(data), Duration.ofHours(24));
        } catch (Exception e) {
            log.warn("缓存写入失败: {}", e.getMessage());
        }
        if (!persistDb) {
            return;
        }
        try {
            predictionMapper.upsertPrediction(stock, model, horizon,
                    String.valueOf(data.get("as_of_date")),
                    String.valueOf(data.get("trend_pred")),
                    num(data.get("prob_up")), num(data.get("prob_flat")), num(data.get("prob_down")),
                    num(data.get("ret_pred")), num(data.get("interval_low")), num(data.get("interval_high")));
        } catch (Exception e) {
            log.warn("prediction_result 落库失败: {}", e.getMessage());
        }
    }

    private static Double num(Object o) {
        return o == null ? null : ((Number) o).doubleValue();
    }

    /** 批量预测：全股票池 × 指定模型 × h（参考"运行完整分析"一键模式）。
     * 单次特征构造耗时数秒，走独立 60s 超时客户端（绕过单次预测 2s 即时口径），
     * 结果照常写缓存与结果表；单只失败不中断。 */
    public java.util.List<Map<String, Object>> predictBatch(String model, int horizon, java.util.List<String> stocks) {
        requireActive(model);
        if (horizon != 1 && horizon != 5 && horizon != 10) throw new IllegalArgumentException("预测期无效");
        org.springframework.web.client.RestClient slow = batchClient();
        java.util.List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (String stock : stocks) {
            String key = cacheKey(stock, model, horizon, null);
            try {
                Map<String, Object> resp = slow.post()
                        .uri("/internal/predict")
                        .body(Map.of("stock_code", stock, "model_id", model, "horizon", horizon))
                        .retrieve()
                        .body(Map.class);
                @SuppressWarnings("unchecked")
                Map<String, Object> data = (Map<String, Object>) resp.get("data");
                if (data == null) throw new IllegalStateException("响应缺少 data");
                data.put("from_cache", false);
                data.put("degraded", false);
                persist(key, data, stock, model, horizon, true);
                out.add(data);
            } catch (Exception e) {
                log.warn("批量预测 {} 失败: {}", stock, e.getMessage());
                Map<String, Object> err = new HashMap<>();
                err.put("stock_code", stock);
                err.put("error", e.getMessage());
                out.add(err);
            }
        }
        return out;
    }

    private org.springframework.web.client.RestClient batchClient() {
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(Duration.ofSeconds(2));
        f.setReadTimeout(Duration.ofSeconds(60));   // 单只特征构造耗时数秒
        return RestClient.builder().baseUrl(baseUrl).requestFactory(f).build();
    }

    private void requireActive(String model) {
        if (registryMapper.activeCount(model) == 0) {
            throw new IllegalArgumentException("模型不存在或未上线");
        }
    }

    // 与 pipeline.jobs 共用版本号。旧请求只能写入旧版本，避免更新后的缓存被回填。
    private static final String PREFIX = "pred:stocktrend:v2:";
    public void invalidateAll() {
        try {
            redis.opsForValue().increment(PREFIX + "epoch");
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存版本切换失败: {}", e.getMessage());
        }
    }

    private String cacheKey(String asset, String model, int horizon, String asOf) {
        try {
            String epoch = redis.opsForValue().get(PREFIX + "epoch");
            return PREFIX + (epoch == null ? "0" : epoch) + ":" + asset + ":" + model + ":" + horizon
                    + (asOf == null || asOf.isBlank() ? "" : ":" + asOf);
        } catch (org.springframework.dao.DataAccessException e) {
            log.warn("预测缓存不可用: {}", e.getMessage());
            return null;
        }
    }
}
