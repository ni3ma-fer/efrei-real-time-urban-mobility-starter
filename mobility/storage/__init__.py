"""Accès aux données.

- PostgreSQL (:mod:`mobility.storage.postgres`) : état courant de la flotte,
  référentiel des types, agrégats par snapshot, météo, journal des ingestions.
- Cassandra (:mod:`mobility.storage.cassandra`) : historique détaillé de chaque
  véhicule à chaque collecte (série temporelle volumineuse, répliquée RF=3).
"""
