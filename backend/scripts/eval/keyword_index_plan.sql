-- Can the app's database user ever use a text (GIN) index? See docs/decisions/0009-hybrid-retrieval.md.
--
-- From the repository root (Git Bash). Uses the test database and rolls everything back:
--   docker compose exec -T postgres psql -U postgres -d ragengine_test < backend/scripts/eval/keyword_index_plan.sql
\set QUIET 1
\timing off
SET max_parallel_workers_per_gather = 0;
BEGIN;
CREATE TABLE bench (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organization_id uuid NOT NULL, document_id uuid NOT NULL, content text NOT NULL,
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED NOT NULL);
CREATE TEMP TABLE words AS SELECT row_number() OVER () - 1 AS n, w FROM (SELECT DISTINCT w FROM regexp_split_to_table((SELECT string_agg(content, ' ') FROM (SELECT 'the policy for annual leave and travel expenses covers every employee who books trains flights hotels meals cars parking training equipment repair warranty calibration battery sensor display network firmware update alarm reading export visitor laptop password vault incident supplier price delivery invoice payment quality liability agreement meeting room desk kitchen post emergency probation remote learning budget bonus manager approval request month year week day hour minute pound euro percent number device logger temperature humidity laboratory museum pharmacy warehouse cloud console report' content) x), ' ') w) y;
INSERT INTO bench (organization_id, document_id, content)
SELECT o.org, gen_random_uuid(), (SELECT string_agg(w, ' ') FROM (SELECT w FROM words, generate_series(1,2) r WHERE g.n IS NOT NULL ORDER BY random() LIMIT 150) z) || ' code E-' || g.n
FROM (VALUES ('00000000-0000-0000-0000-000000000001'::uuid, 25000), ('00000000-0000-0000-0000-000000000002'::uuid, 5000), ('00000000-0000-0000-0000-000000000003'::uuid, 500)) o(org, c), LATERAL generate_series(1, o.c) g(n);
CREATE INDEX bench_tenant ON bench (organization_id, document_id);
CREATE INDEX bench_gin ON bench USING gin (tsv);
ALTER TABLE bench ENABLE ROW LEVEL SECURITY;
CREATE POLICY p ON bench USING (organization_id = app_current_org_id()) WITH CHECK (organization_id = app_current_org_id());
GRANT SELECT ON bench TO app_user;
ANALYZE bench;
\pset tuples_only on
SELECT 'rows ' || count(*) || ', table ' || pg_size_pretty(pg_table_size('bench')) || ', gin ' || pg_size_pretty(pg_relation_size('bench_gin')) FROM bench;
\echo === 1. table owner, NO row security, rare term
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id FROM bench WHERE organization_id = '00000000-0000-0000-0000-000000000001' AND tsv @@ phraseto_tsquery('english', 'E-4207');
SELECT set_config('app.current_org_id', '00000000-0000-0000-0000-000000000001', true) IS NOT NULL;
SET LOCAL ROLE app_user;
\echo === 2. app_user WITH row security, same query
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id FROM bench WHERE organization_id = '00000000-0000-0000-0000-000000000001' AND tsv @@ phraseto_tsquery('english', 'E-4207');
\echo === 3. app_user, other plans switched off to FORCE the text index
SET LOCAL enable_seqscan = off; SET LOCAL enable_indexscan = off;
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id FROM bench WHERE organization_id = '00000000-0000-0000-0000-000000000001' AND tsv @@ phraseto_tsquery('english', 'E-4207');
RESET enable_seqscan; RESET enable_indexscan;
\echo === 4. app_user, small organization
SELECT set_config('app.current_org_id', '00000000-0000-0000-0000-000000000003', true) IS NOT NULL;
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id FROM bench WHERE organization_id = '00000000-0000-0000-0000-000000000003' AND tsv @@ phraseto_tsquery('english', 'E-207');
\echo === 5. app_user, realistic OR query with ranking, 25000 / 5000 / 500 chunks
SELECT set_config('app.current_org_id', '00000000-0000-0000-0000-000000000001', true) IS NOT NULL;
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id, ts_rank(tsv, q) r FROM bench, (SELECT $$'battery' | 'leav' | 'e' <-> '-207' | 'mean'$$::tsquery q) x WHERE tsv @@ q ORDER BY r DESC LIMIT 20;
SELECT set_config('app.current_org_id', '00000000-0000-0000-0000-000000000002', true) IS NOT NULL;
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id, ts_rank(tsv, q) r FROM bench, (SELECT $$'battery' | 'leav' | 'e' <-> '-207' | 'mean'$$::tsquery q) x WHERE tsv @@ q ORDER BY r DESC LIMIT 20;
\echo === 6. the same WITHOUT a stored column (text parsed for every question), 5000 chunks
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) SELECT id, ts_rank(to_tsvector('english', content), q) r FROM bench, (SELECT $$'battery' | 'leav' | 'e' <-> '-207' | 'mean'$$::tsquery q) x WHERE to_tsvector('english', content) @@ q ORDER BY r DESC LIMIT 20;
ROLLBACK;
SELECT 'left behind: ' || count(*) FROM pg_class WHERE relname LIKE 'bench%';
