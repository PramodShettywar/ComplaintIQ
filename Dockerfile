# Stage 1: build the dashboard
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: API, models and the built dashboard
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend
WORKDIR /app
# scikit-learn and torch need the OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# CPU-only torch keeps the image several GB smaller
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web /web/dist frontend/dist
# Run as a normal user, not root
RUN useradd -m app && chown -R app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20m CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/api/health')"
# First start loads the data and analytics (several minutes); later starts skip that step
CMD ["sh", "-c", "python -m complaintiq.bootstrap --if-empty && uvicorn complaintiq.api.main:app --host 0.0.0.0 --port 8000"]
