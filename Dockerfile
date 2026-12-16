FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY trading_lab/ ./trading_lab/
USER 10001:10001
HEALTHCHECK --interval=30s --timeout=10s --start-period=45s --retries=3 \
  CMD ["python", "-m", "trading_lab.cloud", "health"]
CMD ["python", "-m", "trading_lab.cloud"]
