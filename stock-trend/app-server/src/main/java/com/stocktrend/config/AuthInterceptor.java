package com.stocktrend.config;

import com.stocktrend.common.JwtUtil;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** 鉴权拦截器：/api/predict 需登录；/api/admin/** 需 ADMIN（方案八）。 */
@Component
@RequiredArgsConstructor
public class AuthInterceptor implements HandlerInterceptor {

    private final JwtUtil jwtUtil;

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler)
            throws IOException {
        String auth = request.getHeader(HttpHeaders.AUTHORIZATION);
        if (auth == null || !auth.startsWith("Bearer ")) {
            return reject(response, 401, "未登录或缺少令牌");
        }
        Claims claims;
        try {
            claims = jwtUtil.parse(auth.substring(7));
        } catch (JwtException e) {
            return reject(response, 401, "令牌无效或已过期");
        }
        String role = String.valueOf(claims.get("role"));
        request.setAttribute("username", claims.getSubject());
        request.setAttribute("role", role);
        if (request.getRequestURI().startsWith("/api/admin") && !"ADMIN".equals(role)) {
            return reject(response, 403, "需要管理员权限");
        }
        return true;
    }

    private boolean reject(HttpServletResponse resp, int code, String message) throws IOException {
        resp.setStatus(code);
        resp.setContentType("application/json;charset=UTF-8");
        resp.getOutputStream().write(
                ("{\"code\":" + code + ",\"message\":\"" + message + "\",\"data\":null}")
                        .getBytes(StandardCharsets.UTF_8));
        return false;
    }
}
