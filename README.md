# Network Route Optimization API

A Django REST service that stores a directed network of servers (nodes) and links (edges with latency), answers
**lowest-latency route** queries, and keeps a searchable history of every route found.

- Python 3.12 · Django 5.2 LTS · Django REST Framework · PostgreSQL 17 · Redis 7.4 · gunicorn · Docker Compose
- Shortest path at 10k nodes / 50k edges: **p99 5.5 ms** in the engine, **p99 22 ms over HTTP at 400 req/s**
  (with writes continuously invalidating the cache) — see [Performance](#performance)
- 584 tests, 99% branch coverage, built test-first
- Every endpoint except `/health` requires an `X-API-Key` header
- Architecture with diagrams and a Postman collection: [documentation/](documentation/README.md)

---

## Quick start

Requires Docker and docker-compose.

```bash
cp .env.example .env      # optional; defaults work for local use
make up                   # build, start Postgres + Redis, run migrations, start the API
curl http://127.0.0.1:8800/health        # {"status":"ok"}
curl -H "X-API-Key: local-dev-key" http://127.0.0.1:8800/nodes   # list of nodes
```

The API listens on **http://127.0.0.1:8800** (container port 8000; change the host port with `API_PORT`).
Postgres and Redis are not published to the host.

| Command | Purpose |
|---|---|
| `make` | list all commands |
| `make up` / `make down` | start / stop the stack (data is kept) |
| `make logs` / `make ps` | follow API logs / container status |
| `make test` | run the test suite in Docker against real Postgres and Redis |
| `make coverage` | tests with a branch-coverage report |
| `make superuser` | create a login for the read-only admin at `/admin/` |
| `make clean` | stop everything and delete the database volume |

---

## API

All bodies are JSON. Latencies are **milliseconds** on the wire. Errors are always `{"error": "..."}`;
field validation errors also carry `details` per field.

### Authentication

Every endpoint except `GET /health` requires an API key in the `X-API-Key` header.

```http
GET /nodes                              401 → {"error": "Missing X-API-Key header."}
GET /nodes   X-API-Key: wrong           401 → {"error": "Invalid API key."}
GET /nodes   X-API-Key: local-dev-key   200
```

- Valid keys come from `API_KEYS` (comma-separated, so a new key can be added before the old one is removed).
  Docker Compose defaults to `local-dev-key` for local use only.
- 401 responses carry `WWW-Authenticate: X-API-Key`. Authentication runs before method and body checks, so an
  unauthenticated request learns nothing else about the API.
- Keys are compared in constant time. If `API_KEYS` is empty, every request is refused (fails closed).
- The admin at `/admin/` uses its own username/password login, not the API key.

A ready-made Postman collection is in [documentation/postman](documentation/README.md).

### Nodes

```http
POST /nodes            {"name": "ServerA"}
201 → {"id": 1, "name": "ServerA"}
400 → {"error": "name: A node named 'ServerA' already exists.", "details": {"name": ["..."]}}
400 → {"error": "name: This field is required.", "details": {"name": ["..."]}}

GET /nodes             200 → [{"id": 1, "name": "ServerA"}, ...]
DELETE /nodes/{id}     204 (its edges are removed too) · 404 → {"error": "Node 7 not found."}
```

Names: string, 1–255 characters, surrounding whitespace trimmed, case-sensitive, unique.

### Edges

```http
POST /edges            {"source": "ServerA", "destination": "ServerB", "latency": 12.5}
201 → {"id": 1, "source": "ServerA", "destination": "ServerB", "latency": 12.5}
400 → {"error": "An edge from 'ServerA' to 'ServerB' already exists."}
400 → {"error": "Node(s) not found: Ghost"}
400 → {"error": "Source and destination must be different nodes."}
400 → {"error": "latency: Must be greater than 0.", "details": {"latency": ["..."]}}

GET /edges             200 → [{"id": 1, "source": "ServerA", "destination": "ServerB", "latency": 12.5}, ...]
DELETE /edges/{id}     204 · 404 → {"error": "Edge 7 not found."}
```

Edges are **directed**: `A → B` does not imply `B → A`. One edge per `(source, destination)`.
Latency: a positive number of milliseconds, at most 60,000; booleans, strings, NaN and infinity are rejected.

### Shortest route

```http
POST /routes/shortest  {"source": "ServerA", "destination": "ServerD"}
200 → {"total_latency": 23.4, "path": ["ServerA", "ServerB", "ServerD"]}
404 → {"error": "No path exists between ServerD and ServerA"}
400 → {"error": "Node(s) not found: Ghost"}
```

- Lowest total latency wins; on equal latency the route with **fewer hops**; on a full tie the
  alphabetically smallest predecessor at each step — so the same query always returns the same path.
- `source == destination` → `{"total_latency": 0, "path": ["ServerA"]}`.
- Every successful query is recorded in the history.

### Route history

```http
GET /routes/history?source=ServerA&destination=ServerD&limit=10&date_from=2026-02-20&date_to=2026-02-21
200 → [{"id": 1, "source": "ServerA", "destination": "ServerD", "total_latency": 23.4,
        "path": ["ServerA", "ServerB", "ServerD"], "created_at": "2026-02-20T14:32:00Z"}]
```

| Parameter | Rule |
|---|---|
| `source`, `destination` | exact match; either, both or neither |
| `limit` | 1–1000, default 100 |
| `date_from`, `date_to` | ISO-8601 date (`2026-02-20`) or datetime (`2026-02-20T14:32:00Z`, offsets allowed); no timezone = UTC; both bounds inclusive; a date-only `date_to` covers that whole day |

Newest first (ties by id). Invalid values → 400; `date_from` after `date_to` → 400. History stores names, not
foreign keys, so it stays readable after nodes are deleted.

### Other

`GET /health` → `{"status": "ok"}` — no API key; answered by the first middleware, before host validation (AWS ALB probes use
the task's private IP as `Host`) and without touching the database · unknown URLs → 404 JSON · wrong method → 405 JSON.

---

## Architecture

```
            ┌──────────────── gunicorn: N sync worker processes ────────────────┐
request ──▶ │ API key → controller → serializer → service → DAO → PostgreSQL     │
            │                                     │                              │
            │            in-memory Graph per worker  ◀── GraphSync ── Redis hint  │
            └─────────────────────────────────────────────────────────────────────┘
```

**PostgreSQL is the source of truth; each worker keeps the graph in memory for fast queries.**

- **Writes** (`POST`/`DELETE` nodes and edges) run in one transaction that takes the next graph version from a
  single-row lock, changes the tables, and appends the change to a `graph_changes` log (transactional outbox).
  After commit the new version is published to Redis.
- **Reads** ask `GraphSync` for the current graph: it compares its version with the Redis hint and, if behind,
  replays only the missing changes from the log (microseconds). It rebuilds from a consistent snapshot only
  when it cannot replay (gap, pruned log). If Redis is down it falls back to Postgres; a periodic check
  (every 2 s) catches a lost hint, and a hint that is ahead of the database (e.g. after a restore) is corrected.
- **Route cache:** Redis key `route:{graph version}:{[source, destination]}` — any write changes the version, so
  stale answers are never served and nothing needs purging. "No path" answers are cached too.
  A cache hit costs one database query (the history insert).
- **Engine** (`routing/graph/engine.py`, pure Python): bidirectional Dijkstra finds the best cost, then an A*
  pass guided by the backward distances rebuilds the path with the exact tie-break rule above.

### Code layout

```
config/                 settings (12-factor env), urls, wsgi
routing/                the single Django app
  models.py             Node, Edge, RouteQuery, GraphState, GraphChange
  health/middleware.py  liveness probe, first in the middleware chain
  nodes/ edges/ routes/
                        controllers.py · serializers.py · services.py · dao.py · urls.py · tests/
  graph/                engine.py · sync.py · publisher.py · changes.py · hint.py · dao.py · seed.py · warmup.py
  utils/                API-key auth, responses, exceptions handler, fields (latency, ISO dates), units, Redis wrapper
  management/commands/  prune_graph_changes, seed_graph
  admin.py              read-only admin (edits there would bypass the change log)
perf/locustfile.py      load test
gunicorn.conf.py        sync workers, per-worker graph warm-up
```

---

## Key decisions

| Decision | Why |
|---|---|
| Latency stored as **integer nanoseconds** | Float sums drift (`0.1 + 0.2`); integers add exactly. Input is rounded half-even to the nanosecond, so even sub-microsecond values are kept. |
| **In-memory graph per worker**, synced from a change log | A query never touches the database for the graph; replaying a change is far cheaper than rebuilding. |
| **Version lock + outbox** instead of a queue (Kafka/SQS) | Gapless, commit-ordered versions with no extra infrastructure; Redis is only a hint, never the source of truth. |
| Database constraints as the real guard | Unique name, unique `(source, destination)`, no self-loops, positive latency — races end in a clean 400, not duplicates. |
| **Bidirectional Dijkstra + A\*** | p99 ≈5× lower at 10k nodes and ≈10× at 50k than plain Dijkstra, with identical answers (proved by parity tests); also uses less memory. |
| gunicorn **sync** workers | The graph is mutated in place, so one request per process. `gthread` was measured to stall requests ~5 s behind idle connections. |
| PostgreSQL over MySQL | Transactional DDL, `RETURNING`, partial/ordered indexes, `REPEATABLE READ` snapshots. |
| **`X-API-Key`** header, keys from the environment | Simple for service-to-service callers and easy to test; several keys allow rotation; no user accounts needed. |
| Four history indexes ending in `(created_at, id)` | Every filter combination is an index scan that stops at `limit` — verified with `EXPLAIN` tests. |

---

## Performance

Measured in-process with 300 random queries per size on random directed graphs (out-degree 5, latencies
0.5–50 ms), old and new engine on the same graphs — 0 differences in 1,500 compared queries:

| Graph | Engine p50 / p99 | Before optimisation p99 |
|---|---|---|
| 1k nodes / 5k edges | 0.26 / 1.4 ms | 2.1 ms |
| 10k / 50k | 0.95 / 5.5 ms | 26.4 ms |
| 50k / 250k | 2.7 / 25.3 ms | 260 ms |

Over HTTP (10k / 50k, random pairs so almost no cache hits, 2% writes): 1 user p99 10 ms; 400 req/s p99 22 ms;
about 1,400 req/s at saturation with 12 workers on one 16-core machine. A cache hit costs ~2.7 ms inside the service.

Reproduce on a separate stack (own data, port 8801):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-perf.txt   # locust
make perf-up
make perf-seed ARGS="--nodes 10000 --out-degree 5"
make perf-run USERS=20 USER_RPS=10 DURATION=30s PAIRS=uniform   # 200 req/s fixed load
make perf-down
```

Random graphs favour bidirectional search; networks with strong geography or hubs usually gain less.
Load generator and server shared one laptop, so HTTP figures are indicative.

---

## Testing

```bash
make test            # 584 tests, ~10 s, real Postgres + Redis
make coverage        # 99% branch coverage
```

- Written test-first (red → green → refactor); key code was also **mutation-checked** (deliberately broken to
  confirm a test fails).
- The engine is checked against a brute-force Floyd–Warshall oracle and against the original one-directional
  Dijkstra on every pair of tie-heavy random graphs.
- Concurrency tests use real threads with separate database connections: racing duplicate creates produce
  exactly one row, and mixed concurrent writes leave a gapless, replayable change log.
- Query-count and `EXPLAIN` assertions guard performance (a cache hit is one query; history uses its indexes).

---

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `DB_HOST`, `DB_PASSWORD` | — | **required**; the app refuses to start without them |
| `DB_NAME`, `DB_USER`, `DB_PORT` | `routes`, `routes`, `5432` | |
| `REDIS_URL` | `redis://localhost:6379/0` | tests use db 1 and flush it |
| `DJANGO_SECRET_KEY` | dev-only value | set in production |
| `DJANGO_DEBUG` | `false` | |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | comma-separated |
| `API_KEYS` | — (compose: `local-dev-key`) | comma-separated keys accepted in `X-API-Key`; empty refuses every API request |
| `DJANGO_ADMIN_ENABLED` | `true` | disable, or expose only internally, in production |
| `WEB_CONCURRENCY` | 4 (compose) | gunicorn workers; ≈ CPU cores |
| `ROUTE_CACHE_TTL_SECONDS` | `3600` | |
| `GRAPH_SYNC_POLL_SECONDS` | `2` | periodic database check per worker |
| `GRAPH_CHANGES_KEEP` | `10000` | rows kept by `manage.py prune_graph_changes` |
| `API_PORT` | `8800` | host port (compose) |

---

## Deploying to AWS

Route 53 → ALB (health check `GET /health`, works with the task IP as `Host`) → ECS Fargate tasks running this image → RDS PostgreSQL and
ElastiCache Redis; secrets (including `API_KEYS`) from Secrets Manager; logs to CloudWatch via stdout. Run migrations as a one-off
task. Each task keeps its own graph and stays in sync through the change log, so tasks scale horizontally.

## Known limits

- Any write invalidates the whole route cache; misses are cheap now, but write-heavy traffic gets few hits.
- Memory per worker grows with the graph (≈5.5 MB at 10k / 50k); beyond ~100k nodes consider landmarks (ALT),
  contraction hierarchies or a compiled engine.
- One shared key type: no per-client permissions or rate limiting. Rate limits belong at the edge (AWS WAF rate-based
  rules or API Gateway usage plans), because per-worker counters would not add up across workers and tasks.
