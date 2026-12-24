ALTER TABLE batch_jobs ADD COLUMN manifest uuid REFERENCES files;
