FROM python:3.15-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data TZ=Europe/Paris
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --system --uid 10001 app && mkdir /data && chown app /data
ARG APP_VERSION=""
ARG APP_BUILD=""
ARG SOURCE_URL=""
ENV APP_VERSION=$APP_VERSION APP_BUILD=$APP_BUILD SOURCE_URL=$SOURCE_URL
COPY app ./app
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status==200 else 1)"
# --forwarded-allow-ips : adresses autorisées à fournir X-Forwarded-For (votre reverse proxy). Voir README.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-*}\""]
