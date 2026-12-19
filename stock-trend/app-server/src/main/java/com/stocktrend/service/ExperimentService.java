package com.stocktrend.service;

import com.stocktrend.mapper.RegistryMapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.File;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** 实验/模型对比报告查询：experiment_record + DM 矩阵文件。 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ExperimentService {

    private final RegistryMapper registryMapper;
    private final ObjectMapper objectMapper;

    @Value("${app.artifact-dir}")
    private String artifactDir;

    public List<Map<String, Object>> experiments() {
        return registryMapper.selectExperiments();
    }

    public Map<String, Object> experiment(long expId) {
        Map<String, Object> exp = registryMapper.selectExperiment(expId);
        if (exp == null) throw new IllegalArgumentException("实验不存在: " + expId);
        try {
            exp.put("metrics", objectMapper.readValue(String.valueOf(exp.get("metrics_json")), Map.class));
        } catch (Exception e) {
            log.warn("metrics_json 解析失败 exp={}: {}", expId, e.getMessage());
        }
        return exp;
    }

    /** DM 检验矩阵（研究者视图）。 */
    public Map<String, Object> dmMatrix(long expId) {
        Map<String, Object> exp = registryMapper.selectExperiment(expId);
        if (exp == null) throw new IllegalArgumentException("实验不存在: " + expId);
        Object path = exp.get("dm_matrix_path");
        if (path == null) throw new IllegalArgumentException("该实验无 DM 矩阵");
        File f = resolve(String.valueOf(path));
        if (!f.exists()) throw new IllegalArgumentException("DM 矩阵文件不存在: " + path);
        try {
            Map<String, Object> dm = objectMapper.readValue(f, Map.class);
            Map<String, Object> out = new HashMap<>();
            out.put("exp_id", expId);
            out.put("model_id", exp.get("model_id"));
            out.put("dm", dm);
            return out;
        } catch (Exception e) {
            throw new IllegalStateException("DM 矩阵读取失败: " + e.getMessage());
        }
    }

    private File resolve(String path) {
        File f = new File(path);
        return f.isAbsolute() ? f : new File(artifactDir, path);
    }
}
