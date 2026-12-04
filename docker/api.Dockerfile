# Image de l'API FastAPI : naimfer/mobility-api
# Build (depuis la racine du dépôt) :
#   docker build -f docker/api.Dockerfile -t naimfer/mobility-api:dev .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dépendances d'abord : couche mise en cache tant que requirements/ ne change pas.
COPY requirements/base.txt requirements/api.txt requirements/
RUN pip install -r requirements/api.txt

COPY starter/ starter/
COPY mobility/ mobility/

# Exécution sans privilèges root.
RUN useradd --system --uid 10001 --no-create-home app

# Métadonnées du build en dernier : leurs valeurs changent à chaque build et invalideraient
# le cache Docker des couches suivantes (dont l'installation des dépendances).
ARG VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
LABEL org.opencontainers.image.title="mobility-api" \
      org.opencontainers.image.description="API REST Urban Mobility Intelligence (FastAPI)" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.source="https://github.com/ni3ma-fer/efrei-real-time-urban-mobility-starter"
ENV APP_VERSION=${VERSION}
USER 10001

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/live', timeout=3)"

CMD ["uvicorn", "mobility.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
