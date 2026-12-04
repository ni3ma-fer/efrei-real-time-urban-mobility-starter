"""Exporte la spécification OpenAPI de l'API dans docs/openapi.json.

Usage (depuis la racine du dépôt) : ``python scripts/export_openapi.py``
Permet de lire le contrat de l'API sans la lancer (ex. https://editor.swagger.io,
import dans Postman). Aucune base n'est nécessaire.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mobility.api.main import create_app  # noqa: E402
from mobility.config import Settings  # noqa: E402
from mobility.storage.postgres import PostgresRepository  # noqa: E402


def main() -> None:
    settings = Settings(cassandra_enabled=False, database_url_override="sqlite://")
    app = create_app(repository=PostgresRepository.from_url("sqlite://"), settings=settings, init_schema=False)
    target = ROOT / "docs" / "openapi.json"
    target.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Spécification OpenAPI écrite dans {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
