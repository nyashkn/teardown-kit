"""What users say about the products, from app stores and elsewhere (`teardown-kit cross comments`).

A portfolio's `feedback/` folder holds only data: sources.toml (products, app ids, search terms), taxonomy.md (the topics),
hand.tsv and hand_draw.jsonl (hand labels), method.toml (the chosen judge), raw/ (what was collected and every cached model
answer) and the actions file. collect, discover, web, video write raw/; corpus dedupes; judge labels; check picks the judge;
labels and quotes turn answers into what page.py shows.

The angles, speakers and tie-breaks are written for education products. views.sql holds DuckDB views over rows.jsonl:
run `duckdb -init <this folder>/views.sql` from the feedback folder.
"""
