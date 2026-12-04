"""Configuration des logs : une ligne par événement, lisible dans ``kubectl logs``."""
from __future__ import annotations

import logging

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def setup_logging(level: str = "INFO") -> None:
    """Configure le logger racine (idempotent)."""
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format=LOG_FORMAT, force=True)
    # Le driver Cassandra est très verbeux en INFO (découverte des nœuds).
    logging.getLogger("cassandra").setLevel(logging.WARNING)
