ALTER TABLE jobs ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1));
ALTER TABLE jobs ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
CREATE TABLE job_activity (
  event_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
  action TEXT NOT NULL, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, previous TEXT
);
CREATE INDEX job_activity_job ON job_activity(job_id, event_id DESC);
CREATE TABLE job_operations (
  job_id TEXT PRIMARY KEY REFERENCES jobs(id), sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  message TEXT NOT NULL, language TEXT NOT NULL
);
CREATE TABLE job_documents (
  document_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
  name TEXT NOT NULL, category TEXT NOT NULL, content BLOB NOT NULL, checksum TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(job_id, category, checksum)
);
CREATE TABLE sop_templates (
  service TEXT NOT NULL, step INTEGER NOT NULL, label TEXT NOT NULL, PRIMARY KEY(service, step)
);
CREATE TABLE sop_tasks (
  job_id TEXT NOT NULL REFERENCES jobs(id), step INTEGER NOT NULL, service TEXT NOT NULL,
  label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending'
  CHECK(status IN ('Pending','In Progress','Completed','Not Applicable')),
  owner TEXT NOT NULL DEFAULT '', task_date TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  document_id INTEGER REFERENCES job_documents(document_id), PRIMARY KEY(job_id, service, step)
);
CREATE TABLE import_queue (
  token TEXT PRIMARY KEY, file_name TEXT NOT NULL, checksum TEXT NOT NULL,
  content BLOB NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE import_history (
  import_id INTEGER PRIMARY KEY, file_name TEXT NOT NULL, checksum TEXT NOT NULL, sheet TEXT NOT NULL,
  total INTEGER NOT NULL, inserted INTEGER NOT NULL, updated INTEGER NOT NULL,
  duplicates INTEGER NOT NULL, invalid INTEGER NOT NULL, skipped INTEGER NOT NULL,
  errors TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(checksum,sheet)
);
CREATE INDEX jobs_shipment ON jobs(json_extract(data,'$.shipment'));
CREATE INDEX jobs_invoice ON jobs(json_extract(data,'$.invoice'));
CREATE INDEX jobs_identity ON jobs(coalesce(json_extract(data,'$.shipment'),''),
  coalesce(json_extract(data,'$.delivery'),''),coalesce(json_extract(data,'$.invoice'),''));
CREATE INDEX jobs_declaration ON jobs(json_extract(data,'$.declaration'));
CREATE INDEX jobs_code ON jobs(json_extract(data,'$.jobCode'));
CREATE INDEX jobs_customer ON jobs(archived,json_extract(data,'$.customer'));
CREATE INDEX jobs_type_date ON jobs(archived,json_extract(data,'$.service'),json_extract(data,'$.day'));
CREATE INDEX jobs_date ON jobs(archived,json_extract(data,'$.day'));
CREATE INDEX jobs_status ON jobs(archived,json_extract(data,'$.status'));
CREATE INDEX jobs_carrier ON jobs(archived,json_extract(data,'$.carrier'));
CREATE INDEX jobs_route ON jobs(archived,json_extract(data,'$.route'));
PRAGMA user_version = 2;

