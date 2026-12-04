"""Exporte les schémas PostgreSQL et Cassandra en fichiers lisibles (documentation).

Usage (depuis la racine du dépôt) : ``python scripts/export_schemas.py``
Les schémas de référence restent ceux du code (mobility/storage/*.py) ; ces
fichiers servent à la lecture et à la revue.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

from mobility.storage.cassandra import keyspace_cql, table_cql  # noqa: E402
from mobility.storage.postgres import metadata  # noqa: E402

HEADER = "-- Régénérer : python scripts/export_schemas.py"


def export_postgres(path: Path) -> None:
    dialect = postgresql.dialect()
    lines = [
        "-- Schéma PostgreSQL (généré depuis mobility/storage/postgres.py, ne pas éditer à la main).",
        "-- Les tables sont créées automatiquement au démarrage de l'API et de l'ETL (create_all).",
        HEADER,
        "",
    ]
    for table in metadata.sorted_tables:
        lines.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            lines.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def export_cassandra(path: Path) -> None:
    lines = [
        "-- Schéma Cassandra (généré depuis mobility/storage/cassandra.py).",
        "-- Le keyspace est créé par l'ETL avec CASSANDRA_REPLICATION_FACTOR (3 sur Kubernetes).",
        HEADER,
        "",
        keyspace_cql("mobility", "datacenter1", 3) + ";",
        "",
    ]
    lines += [statement.replace("        ", "    ") + ";\n" for statement in table_cql("mobility")]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    export_postgres(ROOT / "database" / "postgres" / "schema.sql")
    export_cassandra(ROOT / "database" / "cassandra" / "schema.cql")
    print("Schémas exportés dans database/postgres/ et database/cassandra/")
