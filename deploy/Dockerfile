FROM python:3.11-slim

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install deps using Tsinghua mirror for fast builds on China VPS
COPY requirements.txt /app/requirements.txt
RUN pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r /app/requirements.txt

COPY src /app/src
COPY hub_server.py hub_sync.py run_daily.py /app/

RUN mkdir -p /app/data /app/output

EXPOSE 8765

CMD ["uvicorn", "hub_server:app", "--host", "0.0.0.0", "--port", "8765"]
