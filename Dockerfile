FROM mcr.microsoft.com/playwright/python:v1.50.0-jammy

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
     PYTHONUNBUFFERED=1 \
     PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install -r requirements.txt \
  && playwright install chromium

COPY . .

ENV APPLYPILOT_DATA_DIR=/data \
     APPLYPILOT_HEADLESS=true

# All mutable state (SQLite DB, uploads, screenshots, generated resumes, vault key)
# lives under APPLYPILOT_DATA_DIR. Create it at build time and make it writable by
# the unprivileged runtime user (pwuser, or whatever UID a hosting platform assigns).
RUN mkdir -p /data \
  && chown -R pwuser:pwuser /app /data \
  && chmod 0777 /data

USER pwuser

EXPOSE 10000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]