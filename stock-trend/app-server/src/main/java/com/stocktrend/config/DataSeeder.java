package com.stocktrend.config;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.stocktrend.entity.User;
import com.stocktrend.mapper.UserMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.CommandLineRunner;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Component;

/** 种子账号：首次启动创建管理员（演示账号 admin / admin123，生产部署务必修改）。 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DataSeeder implements CommandLineRunner {

    private final UserMapper userMapper;

    @Override
    public void run(String... args) {
        Long exists = userMapper.selectCount(new QueryWrapper<User>().eq("username", "admin"));
        if (exists == 0) {
            User u = new User();
            u.setUsername("admin");
            u.setPasswordHash(new BCryptPasswordEncoder().encode("admin123"));
            u.setRole("ADMIN");
            userMapper.insert(u);
            log.info("已创建种子管理员账号 admin（默认密码 admin123，请尽快修改）");
        }
    }
}
