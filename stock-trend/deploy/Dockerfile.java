# app-server 多阶段构建
FROM maven:3.9-eclipse-temurin-17 AS build
COPY deploy/maven-settings.xml /root/.m2/settings.xml
COPY app-server /build
WORKDIR /build
RUN mvn -q -B package -DskipTests

FROM eclipse-temurin:17-jre
ENV TZ=Asia/Shanghai
COPY --from=build /build/target/*.jar /app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=60", "-jar", "/app.jar"]
