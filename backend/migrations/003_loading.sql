CREATE TABLE trucks (
    id uuid PRIMARY KEY,
    name text NOT NULL UNIQUE,
    scan_version integer NOT NULL DEFAULT 0 CHECK (scan_version >= 0),
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE scans (
    truck_id uuid NOT NULL REFERENCES trucks(id),
    box text NOT NULL CHECK (char_length(box) BETWEEN 1 AND 48),
    code text NOT NULL CHECK (char_length(code) BETWEEN 1 AND 48),
    measurement jsonb NOT NULL CHECK (jsonb_typeof(measurement) = 'object'),
    scanned_by uuid REFERENCES users(id),
    scanned_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (truck_id, box, code)
);
CREATE TABLE plans (
    id uuid PRIMARY KEY,
    truck_id uuid NOT NULL REFERENCES trucks(id),
    run_id uuid NOT NULL REFERENCES runs(id),
    scan_version integer NOT NULL CHECK (scan_version >= 0),
    kept integer NOT NULL CHECK (kept >= 0),
    reprints integer NOT NULL CHECK (reprints >= 0),
    loaded integer NOT NULL CHECK (loaded >= 0),
    total_risk double precision NOT NULL CHECK (total_risk >= 0),
    assignments jsonb NOT NULL CHECK (jsonb_typeof(assignments) = 'array'),
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (truck_id, scan_version, run_id)
);
CREATE TABLE loads (
    truck_id uuid NOT NULL REFERENCES trucks(id),
    box text NOT NULL CHECK (char_length(box) BETWEEN 1 AND 48),
    code text NOT NULL CHECK (char_length(code) BETWEEN 1 AND 48),
    risk double precision NOT NULL CHECK (risk BETWEEN 0 AND 1),
    plan_id uuid NOT NULL REFERENCES plans(id),
    scan_version integer NOT NULL,
    receipt_key text NOT NULL CHECK (char_length(receipt_key) BETWEEN 1 AND 96),
    loaded_by uuid REFERENCES users(id),
    loaded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (truck_id, box),
    UNIQUE (truck_id, code),
    UNIQUE (truck_id, receipt_key)
);
CREATE INDEX trucks_recent ON trucks (created_at DESC, id DESC);
CREATE INDEX plans_recent ON plans (truck_id, created_at DESC, id DESC);
CREATE INDEX loads_recent ON loads (truck_id, loaded_at DESC, box);
