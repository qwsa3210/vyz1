# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System deps (timezone optional)
RUN apt-get update -y && apt-get install -y --no-install-recommends \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

# Copy code and install deps
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

# Default timezone (override with -e TZ=Europe/Moscow)
ENV TZ=UTC

# TELEGRAM_BOT_TOKEN must be provided at runtime
CMD ["python", "/app/bot.py"]

