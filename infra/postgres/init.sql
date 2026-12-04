-- One schema per service (spec §4, D28). Each service owns its schema; no cross-schema queries.
CREATE SCHEMA IF NOT EXISTS catalog;
CREATE SCHEMA IF NOT EXISTS profile;
CREATE SCHEMA IF NOT EXISTS recommender;
