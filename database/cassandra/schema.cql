-- Schéma Cassandra (généré depuis mobility/storage/cassandra.py).
-- Le keyspace est créé par l'ETL avec CASSANDRA_REPLICATION_FACTOR (3 sur Kubernetes).
-- Régénérer : python scripts/export_schemas.py

CREATE KEYSPACE IF NOT EXISTS mobility WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': 3};

CREATE TABLE IF NOT EXISTS mobility.vehicle_snapshots_by_vehicle (
        bike_id text,
        snapshot_ts timestamp,
        vehicle_type_id text,
        lat double,
        lon double,
        battery_pct double,
        range_km double,
        status text,
        battery_level text,
        is_disabled boolean,
        is_reserved boolean,
        last_reported timestamp,
        PRIMARY KEY ((bike_id), snapshot_ts)
    ) WITH CLUSTERING ORDER BY (snapshot_ts DESC);

CREATE TABLE IF NOT EXISTS mobility.fleet_snapshots_by_day (
        day date,
        snapshot_ts timestamp,
        total_vehicles int,
        available_vehicles int,
        disabled_vehicles int,
        reserved_vehicles int,
        critical_vehicles int,
        avg_battery_pct double,
        avg_range_km double,
        temperature_c double,
        PRIMARY KEY ((day), snapshot_ts)
    ) WITH CLUSTERING ORDER BY (snapshot_ts DESC);
