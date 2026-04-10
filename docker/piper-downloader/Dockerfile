FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY docker/required-voices.txt /app/required-voices.txt
COPY script/manage_voices.py /app/manage_voices.py

ENTRYPOINT ["python", "/app/manage_voices.py"]
