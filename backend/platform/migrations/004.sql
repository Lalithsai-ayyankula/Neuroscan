ALTER TABLE cross_validations ADD COLUMN llm_explanation jsonb;
CREATE INDEX review_by_org ON review_tasks(org,status);
CREATE INDEX images_by_item ON mri_images(item);
