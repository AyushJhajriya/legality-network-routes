import multiprocessing
import os

bind = "0.0.0.0:8000"
# Dijkstra is CPU-bound: one worker per core. Set WEB_CONCURRENCY in containers (cpu_count sees host CPUs).
workers = int(os.environ.get("WEB_CONCURRENCY", multiprocessing.cpu_count()))
# GraphSync mutates the graph in place, so each process serves one request at a time.
# Not gthread+threads=1: a request queued behind an idle socket stalled ~5 s (measured); sync only logs a worker restart.
worker_class = "sync"
timeout = 30
graceful_timeout = 20
accesslog = "-" if os.environ.get("ACCESS_LOG") == "1" else None


def post_worker_init(worker):
    from routing.graph.warmup import warm_up

    warm_up()
