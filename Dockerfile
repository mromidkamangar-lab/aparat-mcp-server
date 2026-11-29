FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install chromium --with-deps

COPY aparat_client.py server.py ./

RUN mkdir -p /app/tmp_uploads /app/data

EXPOSE 8797

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8797"]
