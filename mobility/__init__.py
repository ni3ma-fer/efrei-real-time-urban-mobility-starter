"""Real-Time Urban Mobility Intelligence — package applicatif.

Sous-packages :
- ``mobility.domain``  : règles métier (niveaux de batterie, disponibilité) ;
- ``mobility.etl``     : collecte, nettoyage, transformation et chargement ;
- ``mobility.storage`` : accès PostgreSQL (état courant) et Cassandra (historique) ;
- ``mobility.api``     : API REST FastAPI consommée par le dashboard.
"""

__version__ = "1.0.0"
