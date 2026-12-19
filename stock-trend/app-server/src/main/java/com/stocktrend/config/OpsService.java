package com.stocktrend.config;

import com.stocktrend.service.PredictService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.Map;

/** 运维服务：pipeline 调用 + model-service 热加载 + 每日更新链（工作日 17:00 收盘后）。
 *  数据快照已定死（app.auto-update-enabled=false）：定时任务默认空转，
 *  手动更新入口（管理页）不受开关限制。 */
@Slf4j
@Component
public class OpsService {

    private final RestClient pipelineClient;
    private final RestClient modelServiceClient;
    private final PredictService predictService;

    public OpsService(@Value("${app.pipeline-base-url}") String pipelineUrl,
                      @Value("${app.model-service-base-url}") String modelUrl,
                      PredictService predictService) {
        SimpleClientHttpRequestFactory pf = new SimpleClientHttpRequestFactory();
        pf.setConnectTimeout(Duration.ofSeconds(2));
        pf.setReadTimeout(Duration.ofSeconds(10));
        this.pipelineClient = RestClient.builder().baseUrl(pipelineUrl).requestFactory(pf).build();

        SimpleClientHttpRequestFactory mf = new SimpleClientHttpRequestFactory();
        mf.setConnectTimeout(Duration.ofSeconds(2));
        mf.setReadTimeout(Duration.ofSeconds(10)); // reload 异步语义，即时返回
        this.modelServiceClient = RestClient.builder().baseUrl(modelUrl).requestFactory(mf).build();
        this.predictService = predictService;
    }

    /** 触发数据更新链（回补→分析重算→推理重载→缓存清理），后台执行立即返回。 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> triggerDataUpdate() {
        Map<String, Object> resp = pipelineClient.post()
                .uri("/jobs/update")
                .body(Map.of())
                .retrieve()
                .body(Map.class);
        // 数据更新后预测缓存统一重建（pred:* 无 TTL，由更新链清理）
        predictService.invalidateAll();
        return resp == null ? Map.of() : resp;
    }

    /** 模型上下线后热加载：异步执行，注册中心状态为准（热加载最终一致）。 */
    public void reloadModelServiceAsync() {
        java.util.concurrent.CompletableFuture.runAsync(() -> {
            try {
                Map<String, Object> resp = modelServiceClient.post()
                        .uri("/internal/reload")
                        .body(Map.of())
                        .retrieve()
                        .body(Map.class);
                log.info("model-service reload 完成: {}", resp);
            } catch (Exception e) {
                log.warn("model-service reload 失败（服务重启后生效）: {}", e.getMessage());
            }
        });
    }

    @Value("${app.auto-update-enabled:false}")
    private boolean autoUpdateEnabled;

    /** 每日 17:00（东八区，工作日）触发数据更新链——A 股收盘后。
     *  快照定死模式（auto-update-enabled=false）下空转，保持数据版本不变。 */
    @Scheduled(cron = "0 0 17 * * MON-FRI", zone = "Asia/Shanghai")
    public void dailyUpdate() {
        if (!autoUpdateEnabled) {
            return; // 数据快照定死：不自动更新
        }
        try {
            log.info("[定时调度] 触发每日数据更新链（17:00 工作日）");
            triggerDataUpdate();
        } catch (Exception e) { // 单点失败不扩散，保留上一交易日数据
            log.error("[定时调度] 数据更新触发失败: {}", e.getMessage());
        }
    }
}
