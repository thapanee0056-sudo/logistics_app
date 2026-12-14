CREATE TABLE IF NOT EXISTS transport_master (
    kind TEXT NOT NULL CHECK (kind IN ('carriers','vehicles','drivers','routes')),
    name TEXT NOT NULL,
    data TEXT NOT NULL CHECK (json_valid(data)),
    PRIMARY KEY (kind, name)
);
