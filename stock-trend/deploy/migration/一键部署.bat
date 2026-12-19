@echo off
chcp 65001 >nul
rem stock-trend Windows 目标机一键部署（CRLF）
echo [1/6] 加载离线镜像 ...
docker load -i images\mysql.tar
docker load -i images\redis.tar
docker load -i images\pipeline.tar
docker load -i images\app-server.tar
docker load -i images\nginx.tar

echo [2/6] 启动基础设施（mysql + redis）...
cd stock-trend\deploy
docker compose up -d
echo 等待 MySQL 就绪（约 30 秒）...
timeout /t 30 /nobreak >nul

echo [3/6] 恢复数据库 ...
docker exec -i stock-mysql mysql -uroot -pstock_root --default-character-set=utf8mb4 < ..\backup\stock_trend.sql

echo [4/6] 恢复工件卷（模型工件/实验明细/图表）...
docker run --rm -v stock-trend_artifact:/artifact -v "%cd%\..\backup:/bk" stock-trend-pipeline sh -c "cd /artifact && tar xzf /bk/artifact.tar.gz"

echo [5/6] 启动全栈 ...
docker compose --profile app up -d
echo 等待服务就绪（约 40 秒）...
timeout /t 40 /nobreak >nul

echo [6/6] 打开系统首页（http://localhost:8080，admin/admin123）...
start http://localhost:8080
echo.
echo 部署完成。若页面未自动打开请手动访问 http://localhost:8080
pause