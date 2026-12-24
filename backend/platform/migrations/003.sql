ALTER TABLE processing_attempts ADD COLUMN peak_kib bigint;
ALTER TABLE batch_items ADD COLUMN owner_token uuid;
CREATE INDEX items_source ON batch_items(source);
CREATE INDEX attempts_item ON processing_attempts(item);
