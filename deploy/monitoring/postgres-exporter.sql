-- Run once as the database administrator. Set a random password using psql \password.
CREATE ROLE matrix_exporter LOGIN CONNECTION LIMIT 3;
GRANT CONNECT ON DATABASE synapse, mas TO matrix_exporter;
GRANT pg_read_all_stats TO matrix_exporter;
-- No superuser, database ownership, write privileges or grants on application tables.
