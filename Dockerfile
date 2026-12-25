FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd -r -u 10001 izzat && mkdir /data && chown izzat /data
COPY backend/izzat ./izzat
COPY --from=ui /ui/dist /app/frontend/dist
ENV IZZAT_DATA=/data IZZAT_HOST=0.0.0.0 IZZAT_PORT=8400 PYTHONUNBUFFERED=1
USER izzat
VOLUME /data
EXPOSE 8400
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8400/api/health', timeout=4)"
CMD ["python", "-m", "izzat"]
