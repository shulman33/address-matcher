FROM python:3.11-slim-bookworm AS builder

WORKDIR /build
COPY services/python/requirements_lock.txt .
RUN pip install --no-cache-dir --target /deps -r requirements_lock.txt

FROM python:3.11-slim-bookworm

WORKDIR /app
COPY --from=builder /deps /deps
COPY services/python/main.py services/python/matcher.py services/python/models.py ./

ENV PYTHONPATH=/deps \
    PORT=8001
EXPOSE 8001
CMD ["python", "main.py"]
