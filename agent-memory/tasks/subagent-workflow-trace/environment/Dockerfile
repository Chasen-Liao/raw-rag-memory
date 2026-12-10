FROM python:3.12-slim

WORKDIR /app

COPY corpus/ /app/corpus/

RUN python3 /app/corpus/build_corpus.py --out /app --seed 20261208 --hash-prefix /app \
    && python3 /app/corpus/build_graph_view.py --db /app/history.sqlite --hash-prefix /app \
    && python3 /app/corpus/lossy_baselines.py --db /app/history.sqlite --out /app \
    && cp /app/corpus/memctl.py /app/memctl.py \
    && chmod 0444 /app/history.sqlite /app/sessions.jsonl /app/data.sha256 \
    && chmod 0555 /app/memctl.py
