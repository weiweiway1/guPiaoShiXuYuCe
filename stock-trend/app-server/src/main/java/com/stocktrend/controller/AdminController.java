package com.stocktrend.controller;

import com.stocktrend.common.ApiResponse;
import com.stocktrend.config.OpsService;
import com.stocktrend.mapper.RegistryMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** 管理端 API：数据更新、模型上下线（联动异步 reload）、任务日志。 */
@Slf4j
@RestController
@RequestMapping("/api/admin")
@RequiredArgsConstructor
public class AdminController {

    private final RegistryMapper registryMapper;
    private final OpsService opsService;

    /** 手动触发增量数据更新链。 */
    @PostMapping("/data/update")
    public ApiResponse<Map<String, Object>> dataUpdate() {
        return ApiResponse.ok(opsService.triggerDataUpdate());
    }

    /** 模型上线：注册中心 ACTIVE + 异步通知 model-service 热加载。 */
    @PostMapping("/models/{modelId}/activate")
    public ApiResponse<Map<String, Object>> activate(@PathVariable String modelId) {
        int n = registryMapper.updateModelStatus(modelId, "ACTIVE");
        if (n == 0) {
            throw new IllegalArgumentException("模型不存在: " + modelId);
        }
        opsService.reloadModelServiceAsync();
        return ApiResponse.ok(Map.of(
                "model_id", modelId, "status", "ACTIVE",
                "note", "已上线；推理服务热加载后台执行中"));
    }

    /** 模型下线：注册中心 INACTIVE + 异步 reload。 */
    @PostMapping("/models/{modelId}/deactivate")
    public ApiResponse<Map<String, Object>> deactivate(@PathVariable String modelId) {
        int n = registryMapper.updateModelStatus(modelId, "INACTIVE");
        if (n == 0) {
            throw new IllegalArgumentException("模型不存在: " + modelId);
        }
        opsService.reloadModelServiceAsync();
        return ApiResponse.ok(Map.of(
                "model_id", modelId, "status", "INACTIVE",
                "note", "已下线；推理服务热加载后台执行中"));
    }

    @GetMapping("/tasks")
    public ApiResponse<List<Map<String, Object>>> tasks(
            @RequestParam(required = false) String type,
            @RequestParam(defaultValue = "20") int limit) {
        List<Map<String, Object>> all = registryMapper.selectTasks(Math.min(limit, 100));
        if (type == null || type.isBlank()) {
            return ApiResponse.ok(all);
        }
        return ApiResponse.ok(all.stream()
                .filter(t -> type.equalsIgnoreCase(String.valueOf(t.get("task_type"))))
                .toList());
    }
}
