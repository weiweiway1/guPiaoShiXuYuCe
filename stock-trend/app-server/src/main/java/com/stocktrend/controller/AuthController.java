package com.stocktrend.controller;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.stocktrend.common.ApiResponse;
import com.stocktrend.common.JwtUtil;
import com.stocktrend.entity.User;
import com.stocktrend.mapper.UserMapper;
import jakarta.validation.constraints.NotBlank;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.Map;

/** 注册/登录：BCrypt 散列 + JWT 签发（方案八）。 */
@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final UserMapper userMapper;
    private final JwtUtil jwtUtil;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();

    @Data
    public static class Credentials {
        @NotBlank(message = "用户名不能为空")
        private String username;
        @NotBlank(message = "密码不能为空")
        private String password;
    }

    @PostMapping("/register")
    public ApiResponse<Map<String, Object>> register(@RequestBody Credentials req) {
        if (req.getUsername().length() < 3 || req.getUsername().length() > 32) {
            throw new IllegalArgumentException("用户名长度需在 3~32 之间");
        }
        if (req.getPassword().length() < 6) {
            throw new IllegalArgumentException("密码至少 6 位");
        }
        Long exists = userMapper.selectCount(
                new QueryWrapper<User>().eq("username", req.getUsername()));
        if (exists > 0) {
            throw new IllegalArgumentException("用户名已存在");
        }
        User u = new User();
        u.setUsername(req.getUsername());
        u.setPasswordHash(encoder.encode(req.getPassword()));
        u.setRole("RESEARCHER"); // 注册默认研究者；管理员由种子账号管理
        userMapper.insert(u);
        return ApiResponse.ok(Map.of("username", u.getUsername(), "role", u.getRole()));
    }

    @PostMapping("/login")
    public ApiResponse<Map<String, Object>> login(@RequestBody Credentials req) {
        User u = userMapper.selectOne(
                new QueryWrapper<User>().eq("username", req.getUsername()));
        if (u == null || !encoder.matches(req.getPassword(), u.getPasswordHash())) {
            throw new IllegalArgumentException("用户名或密码错误");
        }
        Map<String, Object> data = new HashMap<>();
        data.put("token", jwtUtil.issue(u.getUsername(), u.getRole()));
        data.put("username", u.getUsername());
        data.put("role", u.getRole());
        return ApiResponse.ok(data);
    }
}
