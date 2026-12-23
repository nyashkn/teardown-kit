-- DuckDB views over the stored rows. Run from this folder:  duckdb -init views.sql
CREATE VIEW rows AS SELECT * FROM read_json('rows.jsonl', format='newline_delimited', maximum_object_size=4000000);
CREATE VIEW judgments AS SELECT * FROM read_json('raw/judgments.jsonl.gz', format='newline_delimited', columns={product:'VARCHAR', id:'VARCHAR', qset:'VARCHAR', model:'VARCHAR', cost:'DOUBLE', tokens:'BIGINT', answers:'JSON'});
-- one line per counted comment and topic; weight_rank 1 is the primary topic
CREATE VIEW tags AS
  SELECT product, id, source IN ('google_play','app_store') AS in_store, actor, judges_agree,
         generate_subscripts(tags, 1) AS weight_rank, unnest(tags) AS tag
  FROM rows WHERE flag IS NULL;
CREATE VIEW counts AS
  SELECT tag[1]::VARCHAR AS topic, tag[2]::VARCHAR AS kind, in_store, actor,
         count(*) FILTER (weight_rank = 1) AS primary_n, count(*) AS top3_n
  FROM tags GROUP BY ALL;
CREATE VIEW spend AS SELECT model, qset, count(*) AS requests, sum(cost) AS usd FROM judgments GROUP BY ALL;
