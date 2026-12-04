-- Schéma PostgreSQL (généré depuis mobility/storage/postgres.py, ne pas éditer à la main).
-- Les tables sont créées automatiquement au démarrage de l'API et de l'ETL (create_all).
-- Régénérer : python scripts/export_schemas.py

CREATE TABLE fleet_snapshots (
	snapshot_ts TIMESTAMP WITH TIME ZONE NOT NULL, 
	total_vehicles INTEGER NOT NULL, 
	available_vehicles INTEGER NOT NULL, 
	disabled_vehicles INTEGER NOT NULL, 
	reserved_vehicles INTEGER NOT NULL, 
	critical_vehicles INTEGER NOT NULL, 
	low_battery_vehicles INTEGER NOT NULL, 
	ok_battery_vehicles INTEGER NOT NULL, 
	unknown_battery_vehicles INTEGER NOT NULL, 
	avg_battery_pct FLOAT, 
	avg_range_km FLOAT, 
	availability_rate_pct FLOAT, 
	temperature_c FLOAT, 
	humidity_pct FLOAT, 
	precipitation_mm FLOAT, 
	wind_speed_kmh FLOAT, 
	PRIMARY KEY (snapshot_ts)
);

CREATE TABLE ingestion_runs (
	id SERIAL NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	status VARCHAR(16) NOT NULL, 
	snapshot_ts TIMESTAMP WITH TIME ZONE, 
	feed_last_updated TIMESTAMP WITH TIME ZONE, 
	vehicles_received INTEGER, 
	vehicles_loaded INTEGER, 
	rejected_missing_id INTEGER, 
	rejected_duplicates INTEGER, 
	rejected_coordinates INTEGER, 
	invalid_battery INTEGER, 
	invalid_range INTEGER, 
	cassandra_rows INTEGER, 
	duration_seconds FLOAT, 
	error_message TEXT, 
	PRIMARY KEY (id)
);

CREATE TABLE vehicle_types (
	vehicle_type_id VARCHAR(64) NOT NULL, 
	form_factor VARCHAR(32), 
	propulsion_type VARCHAR(32), 
	max_range_km FLOAT, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (vehicle_type_id)
);

CREATE TABLE vehicles_current (
	bike_id VARCHAR(64) NOT NULL, 
	vehicle_type_id VARCHAR(64) NOT NULL, 
	lat FLOAT NOT NULL, 
	lon FLOAT NOT NULL, 
	battery_pct FLOAT, 
	range_km FLOAT, 
	is_disabled BOOLEAN NOT NULL, 
	is_reserved BOOLEAN NOT NULL, 
	is_available BOOLEAN NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	battery_level VARCHAR(16) NOT NULL, 
	last_reported TIMESTAMP WITH TIME ZONE, 
	snapshot_ts TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (bike_id)
);
CREATE INDEX ix_vehicles_current_battery_level ON vehicles_current (battery_level);
CREATE INDEX ix_vehicles_current_battery_pct ON vehicles_current (battery_pct);
CREATE INDEX ix_vehicles_current_is_available ON vehicles_current (is_available);
CREATE INDEX ix_vehicles_current_vehicle_type_id ON vehicles_current (vehicle_type_id);

CREATE TABLE weather_observations (
	observed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	temperature_c FLOAT, 
	humidity_pct FLOAT, 
	precipitation_mm FLOAT, 
	wind_speed_kmh FLOAT, 
	fetched_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (observed_at)
);
