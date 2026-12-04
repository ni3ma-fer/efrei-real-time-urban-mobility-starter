# Image du pipeline ETL : naimfer/mobility-etl
# Build (depuis la racine du dépôt) :
#   docker build -f docker/etl.Dockerfile -t naimfer/mobility-etl:dev .
# Par défaut : une collecte puis sortie (CronJob Kubernetes). Mode continu : --loop.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements/base.txt requirements/etl.txt requirements/
RUN pip install -r requirements/etl.txt

COPY starter/ starter/
COPY mobility/ mobility/

RUN useradd --system --uid 10001 --no-create-home app

# Métadonnées du build en dernier : leurs valeurs changent à chaque build et invalideraient
# le cache Docker des couches suivantes (dont l'installation des dépendances).
ARG VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
LABEL org.opencontainers.image.title="mobility-etl" \
      org.opencontainers.image.description="Pipeline ETL Dott GBFS + Open-Meteo -> PostgreSQL + Cassandra" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.source="https://github.com/ni3ma-fer/efrei-real-time-urban-mobility-starter"
USER 10001

ENTRYPOINT ["python", "-m", "mobility.etl"]
CMD ["--once"]
