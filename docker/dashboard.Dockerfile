# Image du tableau de bord Streamlit : naimfer/mobility-dashboard
# Build (depuis la racine du dépôt) :
#   docker build -f docker/dashboard.Dockerfile -t naimfer/mobility-dashboard:dev .
# Le dashboard n'accède qu'à l'API (variable API_URL), jamais aux bases.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    API_URL=http://api:8000

WORKDIR /app

COPY requirements/dashboard.txt requirements/
RUN pip install -r requirements/dashboard.txt

COPY .streamlit/ .streamlit/
COPY frontend/ frontend/

RUN useradd --system --uid 10001 --no-create-home app

# Métadonnées du build en dernier : leurs valeurs changent à chaque build et invalideraient
# le cache Docker des couches suivantes (dont l'installation des dépendances).
ARG VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
LABEL org.opencontainers.image.title="mobility-dashboard" \
      org.opencontainers.image.description="Tableau de bord métier Urban Mobility (Streamlit)" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.source="https://github.com/ni3ma-fer/efrei-real-time-urban-mobility-starter"
USER 10001

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"

CMD ["streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501"]
