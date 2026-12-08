# CogniFlow 后端镜像
#
# 为什么用 slim 而不是 alpine：alpine 的 musl libc 与本项目依赖
# （psycopg-binary / 未来可能的 FlagEmbedding + torch）兼容性差，
# 装上 wheel 也常跑不起来。python:3.11-slim 用 glibc，与本地环境一致。
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONUTF8=1

WORKDIR /app

# psycopg 运行期需要 libpq；curl 用于容器健康检查
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

# 先装依赖再拷代码：改代码不会让依赖层缓存失效，重建更快
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app

# 语料与索引是运行时产物，**不进镜像**：由 docker-compose 把宿主的
# ../data 与 ./data 挂进来。理由：语料会频繁扩充、索引重建后二进制会变，
# 打进镜像会导致「镜像与索引版本不一致」这类难查的问题。

EXPOSE 8000

# uvicorn 选 1 worker：本项目 PG Checkpointer 是 async 的，多 worker 下
# 每个 worker 各持一份连接没问题，但 /health 的 BM25 索引会被重复加载进
# 内存（每份约几十 MB）。单 worker 更适合单机演示；要扩 worker 见 README。
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
