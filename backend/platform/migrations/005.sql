-- Preserve existing reviewer decisions. Backfill missing review rows only.
INSERT INTO review_tasks(org,item,reason,discrepancy)
SELECT j.org,x.source_a,x.comparison||' / '||x.explanation||' / '||x.source_b::text,x.id
FROM cross_validations x JOIN batch_items i ON x.source_a=i.id JOIN batch_jobs j ON j.id=i.job
WHERE NOT EXISTS(SELECT 1 FROM review_tasks t WHERE t.discrepancy=x.id)
ON CONFLICT DO NOTHING;
CREATE UNIQUE INDEX single_discrepancy_review ON review_tasks(discrepancy) WHERE discrepancy IS NOT NULL;
