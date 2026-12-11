# Network Route Optimization API — Technical Documentation

This document explains how the service is built and how each request flows through it. The diagrams are
Mermaid and render on GitHub, in VS Code (with a Mermaid extension) and in most Markdown viewers.

**Contents**

1. [Overview](#1-overview)
2. [System architecture](#2-system-architecture)
3. [Application layers](#3-application-layers)
4. [Data model](#4-data-model)
5. [Graph synchronisation across workers](#5-graph-synchronisation-across-workers)
6. [Workflows](#6-workflows)
7. [Shortest-path algorithm](#7-shortest-path-algorithm)
8. [Caching](#8-caching)
9. [Security](#9-security)
10. [Failure handling and consistency](#10-failure-handling-and-consistency)
11. [Error model](#11-error-model)
12. [Performance](#12-performance)
13. [Testing strategy](#13-testing-strategy)
14. [Deployment](#14-deployment)
15. [Configuration](#15-configuration)
16. [Known limits and next steps](#16-known-limits-and-next-steps)

---

## 1. Overview

The service stores a **directed network** of servers (nodes) and one-way links between them (edges with a
latency). It answers **lowest-latency route** queries and keeps a searchable history of every route found.

| Endpoint | Purpose |
|---|---|
| `POST /nodes` · `GET /nodes` · `DELETE /nodes/{id}` | Create, list, delete servers |
| `POST /edges` · `GET /edges` · `DELETE /edges/{id}` | Create, list, delete one-way links |
| `POST /routes/shortest` | Fastest path between two nodes; recorded in history |
| `GET /routes/history` | Past queries, filterable by source, destination, date range, limit |
| `GET /health` | Liveness probe for load balancers |
| `/admin/` | Read-only browsing of all tables |

Every endpoint except `/health` requires an `X-API-Key` header (see [Security](#9-security)); the admin uses its
own username/password login.

**Stack:** Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 17, Redis 7.4, gunicorn, Docker Compose.

**Core idea:** PostgreSQL is the single source of truth. Each worker process keeps the graph **in memory** so a
route query never reads the graph from the database. Workers stay in step through a versioned change log in
PostgreSQL, with Redis holding only a fast "latest version" hint and a route cache.

---

## 2. System architecture

### 2.1 Runtime components

```mermaid
flowchart LR
    client["API client<br/>(Postman, curl, services)"]

    subgraph web["web container — gunicorn, N sync workers"]
        direction TB
        w1["Worker 1<br/>Django + in-memory graph"]
        w2["Worker 2<br/>Django + in-memory graph"]
        wn["Worker N<br/>Django + in-memory graph"]
    end

    subgraph data["Data stores (private network)"]
        pg[("PostgreSQL 17<br/>source of truth<br/>nodes · edges · history<br/>graph_state · graph_changes")]
        redis[("Redis 7.4<br/>graph version hint<br/>route cache")]
    end

    client -- "HTTP :8800 → :8000<br/>X-API-Key header" --> web
    w1 & w2 & wn -- "reads / writes" --> pg
    w1 & w2 & wn -- "hint + cache" --> redis
```

| Component | Role | Holds authoritative data? |
|---|---|---|
| gunicorn workers | Serve HTTP; each holds a full copy of the graph in memory | No |
| PostgreSQL | Nodes, edges, route history, graph version, change log | **Yes** |
| Redis | Latest-version hint, cached route answers | No (losing it only costs speed) |

### 2.2 Local Docker Compose topology

```mermaid
flowchart TB
    host["Laptop: 127.0.0.1:8800"]
    subgraph compose["docker compose project: leegality_routes"]
        migrate["migrate<br/>(one-off: manage.py migrate)"]
        webc["web<br/>gunicorn :8000"]
        pgc[("postgres<br/>volume: pgdata")]
        redisc[("redis<br/>maxmemory 256 MB, volatile-lru")]
    end
    host --> webc
    migrate --> pgc
    webc --> pgc
    webc --> redisc
    migrate -. "must finish first" .-> webc
```

- Only the API port is published, and only on `127.0.0.1`. PostgreSQL and Redis are reachable only inside the
  Compose network.
- `make up` builds the image, runs migrations, then starts `web`.
- A separate stack (`make perf-up`, port 8801) is used for load testing so its data never mixes with the main one.

---

## 3. Application layers

One Django app, `routing`, split into feature folders. Every feature follows the same layering.

```mermaid
flowchart TB
    mw["Middleware<br/>HealthCheck → Security → WhiteNoise → Session → Common → CSRF → Auth → Messages"]
    auth["ApiKeyAuthentication<br/>X-API-Key checked before any view code"]
    ctrl["Controller (DRF APIView)<br/>HTTP in / out only"]
    ser["Serializer<br/>validation, ms ↔ ns conversion, output shape"]
    svc["Service<br/>business rules, transactions, graph writes"]
    dao["DAO<br/>all ORM / SQL access"]
    graph["Graph engine + GraphSync<br/>(routing/graph)"]
    utils["utils/<br/>responses, error handler, fields, units, SafeRedis"]
    db[("PostgreSQL")]
    rd[("Redis")]

    mw --> auth --> ctrl --> ser
    ctrl --> svc
    svc --> dao --> db
    svc --> graph
    graph --> dao
    graph --> rd
    svc -.-> utils
    ctrl -.-> utils
```

| Layer | Knows about | Never does |
|---|---|---|
| Authentication | `X-API-Key` header, `API_KEYS` setting | Anything else about the request |
| Controller | HTTP, serializers, services | SQL, business rules |
| Serializer | Field rules, units | Database access |
| Service | Transactions, rules, graph | HTTP objects |
| DAO | ORM / SQL | Business decisions |
| Engine (`graph/engine.py`) | Pure Python data structures | Any Django import |

### 3.1 Code layout

```
config/                 settings (12-factor, env driven), urls, wsgi
routing/
  models.py             Node, Edge, RouteQuery, GraphState, GraphChange
  admin.py              read-only admin
  health/middleware.py  /health, first middleware
  nodes/  edges/  routes/
      controllers.py  serializers.py  services.py  dao.py  urls.py  tests/
  graph/
      engine.py         in-memory directed graph + shortest path
      sync.py           GraphSync: keeps a worker's graph current
      publisher.py      graph_write(): version lock + change log in one transaction
      changes.py        change-log vocabulary (add_node, set_edge, ...)
      hint.py           Redis version hint (Lua set-if-higher / compare-and-set)
      dao.py            version, change log, consistent snapshot
      warmup.py         builds the graph when a worker starts
      seed.py           random network generator for load tests
  routes/cache.py       version-keyed route cache
  utils/                API-key auth, responses, exception handler, fields, units, SafeRedis
  management/commands/  seed_graph, prune_graph_changes
gunicorn.conf.py        sync workers, per-worker warm-up
perf/locustfile.py      load test
```

---

## 4. Data model

```mermaid
erDiagram
    NODES ||--o{ EDGES : "source (outgoing)"
    NODES ||--o{ EDGES : "destination (incoming)"

    NODES {
        bigint id PK
        varchar name "unique, not empty"
    }
    EDGES {
        bigint id PK
        bigint source_id FK "ON DELETE CASCADE"
        bigint destination_id FK "ON DELETE CASCADE"
        bigint latency_ns "> 0"
    }
    ROUTE_QUERIES {
        bigint id PK
        varchar source "name, not FK"
        varchar destination "name, not FK"
        bigint total_latency_ns
        jsonb path
        timestamptz created_at
    }
    GRAPH_STATE {
        bigint id PK "single row, id = 1"
        bigint version
    }
    GRAPH_CHANGES {
        bigint version PK
        varchar op "add_node, remove_node, set_edge, remove_edge, rebuild"
        jsonb args
        timestamptz created_at
    }
```

**Database constraints are the real guards**, so concurrent requests cannot create bad data:

| Constraint | Rule |
|---|---|
| `node_name_unique` | Node names are unique (case-sensitive) |
| `node_name_not_empty` | No empty names |
| `edge_unique_direction` | One edge per `(source, destination)`; `A→B` and `B→A` are different edges |
| `edge_no_self_loop` | `source ≠ destination` |
| `edge_latency_positive` | Latency > 0 |

**Design notes**

- **Latency is stored as integer nanoseconds.** The API speaks milliseconds; input is rounded half-even to the
  nanosecond. Integer sums are exact, floats are not (`0.1 + 0.2 ≠ 0.3`).
- **History stores names, not foreign keys**, so it remains readable after nodes are deleted.
- **History indexes** — one per filter shape, each ending in the sort key, so every history query is an index
  scan that stops at `limit`:
  `(-created_at, -id)`, `(source, -created_at, -id)`, `(destination, -created_at, -id)`,
  `(source, destination, -created_at, -id)`.
- **`graph_state`** is a single row whose row lock serialises graph writes, giving gap-free versions in commit order.
- **`graph_changes`** is a transactional outbox: each graph write appends exactly one row in the same transaction.

---

## 5. Graph synchronisation across workers

Each gunicorn worker is a separate process with its own in-memory graph. A write handled by worker 1 must be
visible to worker 3 on its very next request. This is solved with three pieces:

```mermaid
flowchart LR
    subgraph pg["PostgreSQL (truth)"]
        gs["graph_state<br/>version = 42"]
        gc["graph_changes<br/>… 40, 41, 42"]
    end
    subgraph rd["Redis (hint)"]
        hint["graph:version = 42"]
    end
    subgraph w["Each worker"]
        sync["GraphSync<br/>local version = 40"]
        g["in-memory Graph"]
    end

    sync -- "1 · read hint (fast)" --> hint
    sync -- "2 · fetch changes > 40" --> gc
    sync -- "3 · apply 41, 42" --> g
    sync -. "fallback / periodic check" .-> gs
```

1. **Version** — every graph write takes the next number from `graph_state` under a row lock.
2. **Change log** — the write records what changed (`set_edge A B 10000000`) under that version, in the same commit.
3. **Hint** — after commit, the version is published to Redis (only ever moves forward, via a Lua set-if-higher script).

### 5.1 GraphSync decision flow (runs at the start of every route query)

```mermaid
flowchart TD
    start(["graph_sync.current()"]) --> built{"Graph built<br/>in this worker?"}
    built -- No --> rebuild["Rebuild from a consistent<br/>REPEATABLE READ snapshot"]
    built -- Yes --> readhint["Read version hint from Redis"]

    readhint --> needdb{"Hint missing (Redis down / flushed)<br/>OR 2 s since last DB check?"}
    needdb -- No --> latest_hint["latest = hint"]
    needdb -- Yes --> dbv["latest = graph_state.version"]
    dbv --> fix{"Hint state?"}
    fix -- "missing" --> reseed["Re-publish latest to Redis"]
    fix -- "ahead of DB" --> cas["Compare-and-set hint down to DB value"]
    fix -- "ok" --> cmp
    reseed --> cmp
    cas --> cmp
    latest_hint --> cmp

    cmp{"latest > local version?"}
    cmp -- No --> done(["Return graph"])
    cmp -- Yes --> replay["Fetch changes after local version<br/>(one query)"]
    replay --> each{"Next change is<br/>local + 1 and not 'rebuild'?"}
    each -- Yes --> apply["Apply to graph in place,<br/>local version += 1"] --> each
    each -- "No (gap / rebuild / unknown node)" --> rebuild
    each -- "All applied" --> reached{"Reached latest?"}
    reached -- Yes --> done
    reached -- "No: DB is ahead" --> rebuild
    reached -- "No: hint was ahead of DB" --> cas2["Correct hint to DB version"] --> done
    rebuild --> publish["Publish snapshot version to Redis"] --> done
```

Replaying a change costs microseconds; a full rebuild at 10k nodes / 50k edges costs a few hundred
milliseconds, so rebuilds only happen when replay is impossible (first request, pruned log, bulk reload).

### 5.2 Worker start-up (warm-up)

```mermaid
sequenceDiagram
    participant G as gunicorn master
    participant W as Worker process
    participant S as GraphSync
    participant P as PostgreSQL
    participant R as Redis

    G->>W: fork worker
    W->>S: post_worker_init → warm_up()
    S->>P: REPEATABLE READ snapshot (version, nodes, edges)
    P-->>S: rows
    S->>S: build in-memory graph
    S->>R: publish version (set-if-higher)
    Note over W: If the database is unreachable, warm-up logs a warning<br/>and the first request builds the graph instead.
    W-->>G: ready for requests
```

---

## 6. Workflows

### 6.1 Request pipeline (all endpoints)

```mermaid
flowchart LR
    req(["HTTP request"]) --> hc{"GET/HEAD /health?"}
    hc -- Yes --> ok(["200 {status: ok}<br/>no DB, no host check"])
    hc -- No --> mws["Django middleware<br/>(ALLOWED_HOSTS checked here)"]
    mws --> url{"URL matched?"}
    url -- No --> nf(["404 JSON"])
    url -- Yes --> key{"X-API-Key valid?"}
    key -- "missing / wrong" --> unauth(["401 {error}<br/>WWW-Authenticate: X-API-Key"])
    key -- Yes --> view["APIView controller"]
    view --> method{"Method allowed?"}
    method -- No --> na(["405 JSON"])
    method -- Yes --> valid["Serializer validation"]
    valid -- invalid --> bad(["400 {error, details}"])
    valid -- valid --> service["Service → DAO / graph"]
    service -- "domain error" --> derr(["400 / 404 {error}"])
    service -- success --> resp(["200 / 201 / 204 JSON"])
    service -- "unexpected error" --> ise(["500 {error} — logged"])
```

### 6.2 Create a node — `POST /nodes`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as NodeListCreateController
    participant Z as NodeInputSerializer
    participant S as NodeService
    participant P as PostgreSQL
    participant R as Redis

    C->>V: POST /nodes {"name": "ServerA"} + X-API-Key
    Note over V: key checked first (401 if missing / wrong)
    V->>Z: validate (string, trimmed, 1–255 chars)
    Z-->>V: name = "ServerA"
    V->>S: create_node("ServerA")
    S->>P: BEGIN
    S->>P: UPDATE graph_state SET version = version + 1 RETURNING version (row lock)
    S->>P: INSERT INTO nodes (name)
    alt name already exists
        P-->>S: IntegrityError (node_name_unique)
        S->>P: ROLLBACK (version bump undone)
        S-->>V: ValidationFailed
        V-->>C: 400 {"error": "name: A node named 'ServerA' already exists."}
    else inserted
        S->>P: INSERT INTO graph_changes (version, 'add_node', ["ServerA"])
        S->>P: COMMIT
        S->>R: on_commit → publish version (set-if-higher)
        V-->>C: 201 {"id": 1, "name": "ServerA"}
    end
```

No "does it exist?" pre-check is done: the unique constraint is the only race-safe check, and two concurrent
creates of the same name produce exactly one row and one clean 400 (covered by a real-thread race test).

### 6.3 Create an edge — `POST /edges`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as EdgeListCreateController
    participant Z as EdgeInputSerializer
    participant S as EdgeService
    participant P as PostgreSQL
    participant R as Redis

    C->>V: POST /edges {"source":"A","destination":"B","latency":12.5} + X-API-Key
    V->>Z: validate names + latency (0 < ms ≤ 60000, finite, not bool/string)
    Z-->>V: latency_ns = 12500000
    V->>S: create_edge("A", "B", 12500000)
    alt source == destination
        S-->>C: 400 "Source and destination must be different nodes."
    end
    S->>P: BEGIN + bump graph_state version (row lock)
    S->>P: SELECT nodes WHERE name IN ("A","B")
    alt a node is missing
        S->>P: ROLLBACK
        S-->>C: 400 "Node(s) not found: B"
    end
    S->>P: INSERT INTO edges
    alt (A, B) already exists
        P-->>S: IntegrityError edge_unique_direction
        S-->>C: 400 "An edge from 'A' to 'B' already exists."
    else node deleted concurrently
        P-->>S: foreign-key violation
        S-->>C: 400 "Node(s) not found: A, B"
    end
    S->>P: INSERT graph_changes (version, 'set_edge', ["A","B",12500000])
    S->>P: COMMIT
    S->>R: on_commit → publish version
    V-->>C: 201 {"id": 1, "source": "A", "destination": "B", "latency": 12.5}
```

### 6.4 Shortest route — `POST /routes/shortest`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as ShortestRouteController
    participant S as RouteService
    participant G as GraphSync + Graph
    participant R as Redis
    participant P as PostgreSQL

    C->>V: POST /routes/shortest {"source":"A","destination":"D"} + X-API-Key
    V->>S: shortest_route("A", "D")
    S->>G: current()
    G->>R: GET graph:version
    opt worker is behind
        G->>P: SELECT changes after local version
        G->>G: apply changes in place
    end
    G-->>S: graph at version v
    alt A or D not in graph
        S-->>C: 400 "Node(s) not found: …"
    end
    S->>R: GET route:v:["A","D"]
    alt cache hit
        R-->>S: [total_ns, path] or null (no path)
    else cache miss
        S->>G: shortest_path("A","D") — bidirectional Dijkstra + A*
        S->>R: SET route:v:["A","D"] EX 3600
    end
    alt no path
        S-->>C: 404 "No path exists between A and D"
    else path found
        S->>P: INSERT INTO route_queries (history)
        V-->>C: 200 {"total_latency": 20, "path": ["A","B","D"]}
    end
```

A cache hit costs exactly **one** database query (the history insert); this is asserted by a test.

### 6.5 Route history — `GET /routes/history`

```mermaid
flowchart TD
    q(["GET /routes/history?source&destination&date_from&date_to&limit"]) --> v["RouteHistoryQuerySerializer"]
    v --> c1{"limit 1–1000?<br/>dates ISO-8601?<br/>date_from ≤ date_to?"}
    c1 -- No --> e400(["400 {error, details}"])
    c1 -- Yes --> norm["Normalise dates<br/>no timezone → UTC<br/>date-only date_to → end of that day"]
    norm --> dao["RouteQueryDAO.search"]
    dao --> idx{"Filters given"}
    idx -- "none" --> i1["index (-created_at, -id)"]
    idx -- "source" --> i2["index (source, -created_at, -id)"]
    idx -- "destination" --> i3["index (destination, -created_at, -id)"]
    idx -- "both" --> i4["index (source, destination, -created_at, -id)"]
    i1 & i2 & i3 & i4 --> lim["ORDER BY created_at DESC, id DESC LIMIT n"]
    lim --> out(["200 [ {id, source, destination, total_latency, path, created_at} ]"])
```

### 6.6 Delete a node or an edge

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant S as NodeService / EdgeService
    participant P as PostgreSQL
    participant R as Redis
    participant W as Other workers

    C->>S: DELETE /nodes/7
    S->>P: BEGIN + bump version (row lock)
    S->>P: SELECT node 7
    alt not found
        S->>P: ROLLBACK
        S-->>C: 404 {"error": "Node 7 not found."}
    else found
        S->>P: DELETE node (edges removed by ON DELETE CASCADE)
        S->>P: INSERT graph_changes ('remove_node', ["ServerA"])
        S->>P: COMMIT
        S->>R: publish version
        S-->>C: 204
        W->>R: next request sees newer version
        W->>P: replay 'remove_node' → node and its in/out edges dropped from memory
    end
```

Route history is untouched by deletes, because it stores names rather than foreign keys.

### 6.7 Write → read consistency across workers

```mermaid
sequenceDiagram
    participant C1 as Client 1
    participant W1 as Worker 1
    participant P as PostgreSQL
    participant R as Redis
    participant W3 as Worker 3
    participant C2 as Client 2

    C1->>W1: DELETE /edges/12 (A→B)
    W1->>P: version 42, delete edge, log change 42 — COMMIT
    W1->>R: graph:version = 42
    W1-->>C1: 204
    C2->>W3: POST /routes/shortest A→D
    W3->>R: graph:version? → 42 (local 41)
    W3->>P: changes after 41 → [42 remove_edge A B]
    W3->>W3: apply, local = 42
    W3->>R: GET route:42:["A","D"] → miss (old answer was under key 41)
    W3->>W3: compute new route
    W3-->>C2: 200 new answer
```

### 6.8 Bulk load — `manage.py seed_graph`

Used for load tests. Inserting 50k edges one change at a time would flood the log, so the command writes all
rows in one `graph_write()` transaction and records a single `rebuild` change. Workers seeing `rebuild` reload
from a snapshot instead of replaying.

### 6.9 Health check — `GET /health`

```mermaid
flowchart LR
    alb["AWS ALB probe<br/>Host: 10.0.3.17:8000"] --> hcm{"HealthCheckMiddleware<br/>first in chain"}
    hcm -- "GET/HEAD /health" --> ok(["200 {status: ok}"])
    hcm -- "anything else" --> rest["Normal Django stack<br/>ALLOWED_HOSTS enforced"]
    rest -- "unknown Host" --> r400(["400"])
```

Load balancers send the task's private IP as `Host`, which is not in `ALLOWED_HOSTS`. Answering `/health`
before host validation keeps health checks working without loosening host validation for real endpoints.
The probe is a pure liveness check: it does not touch the database, and it needs no API key.

---

## 7. Shortest-path algorithm

### 7.1 What "shortest" means

Routes are compared by a pair **(total latency, hop count)**:

1. Lowest total latency wins.
2. On equal latency, fewer hops wins.
3. On a full tie, at each step the alphabetically smallest predecessor is kept.

So the same query on the same graph always returns the same path. `source == destination` returns
`{"total_latency": 0, "path": [source]}`.

### 7.2 In-memory representation

| Structure | Purpose |
|---|---|
| `_ids: name → int` | Dense integer ids for speed |
| `_out[u] = {v: latency_ns}` | Outgoing edges (forward search) |
| `_in[v] = {u: latency_ns}` | Incoming edges (backward search, O(degree) node removal) |
| `_free` | Freed ids reused so arrays don't grow under churn |

### 7.3 Two-phase search

```mermaid
flowchart TD
    s(["shortest_path(source, target)"]) --> same{"source == target?"}
    same -- Yes --> zero(["(0, [source])"])
    same -- No --> p1

    subgraph p1["Phase 1 — bidirectional Dijkstra: find the best COST"]
        direction TB
        init["Forward search from source over _out<br/>Backward search from target over _in"]
        loop{"top_forward + top_backward ≥ best?"}
        pick["Expand the side with the smaller queue top"]
        meet["Edge reaches a node the other side has seen →<br/>best = min(best, fwd + edge + bwd)"]
        init --> loop
        loop -- No --> pick --> meet --> loop
    end

    loop -- "Yes, or a queue is empty" --> found{"best found?"}
    found -- No --> none(["None → 404 No path"])
    found -- Yes --> p2

    subgraph p2["Phase 2 — A*: rebuild the PATH with exact tie-breaks"]
        direction TB
        h["Heuristic h(n) = exact backward distance if settled,<br/>else the backward frontier (a lower bound)"]
        astar["Expand nodes with f = g + h ≤ best only"]
        tie["Equal-cost arrival → keep alphabetically smaller predecessor"]
        h --> astar --> tie
    end

    p2 --> walk(["Walk predecessors back from target → path"])
```

**Why the stopping rule is not "stop when the two searches meet":** the best route can cross between the two
explored regions on an edge whose endpoints are not the first node both sides finish. Example:

```
S ──5──▶ M ──5──▶ T                 total 10
S ──4──▶ A ──1──▶ B ──4──▶ T        total  9   ← correct answer
```

Both searches first finish **M**, but the true best (9) goes through A→B. The search keeps the best total seen
and stops only when *forward queue minimum + backward queue minimum ≥ best*: any undiscovered route costs at
least that sum, so none can be cheaper.

**Why phase 2 exists:** bidirectional search finds the correct *cost* fast, but the path it would assemble
can differ from the one-directional tie-break rule. Phase 2 is an A* whose heuristic comes from the backward
search's exact distances, so it is consistent (never overestimates) and only explores nodes that can lie on
a best route. It keeps going past the target while queued priorities still equal the best cost, so every
tying predecessor is considered.

**Directionality is preserved:** the forward search follows only outgoing edges and the backward search only
incoming edges, so `A→B` never implies `B→A`. Dedicated tests cover rings, reversed chains, cheap wrong-way
edges and nodes with no incoming edges.

**Complexity:** O((V + E) log V) worst case for both phases, like Dijkstra; in practice each side explores
roughly a ball of half the radius, which is why measured p99 dropped ~5× at 10k nodes and ~10× at 50k.

---

## 8. Caching

| Item | Detail |
|---|---|
| Key | `route:{graph version}:{json([source, destination])}` |
| Value | `[total_ns, path]` or `null` for "no path" |
| TTL | `ROUTE_CACHE_TTL_SECONDS` (default 3600) |
| Invalidation | None needed: any write bumps the version, so old keys are simply never read again and expire |
| Eviction | Redis `maxmemory 256mb`, `volatile-lru` |

The pair is JSON-encoded so names containing `:` cannot collide (`"a:b"→"c"` vs `"a"→"b:c"`).
"No path" answers are cached too, because proving no path exists is the most expensive search.

---

## 9. Security

### 9.1 API key authentication

```mermaid
flowchart TD
    req(["Request to an API endpoint"]) --> h{"X-API-Key header present?"}
    h -- No --> m(["401 Missing X-API-Key header.<br/>WWW-Authenticate: X-API-Key"])
    h -- Yes --> cmp["Compare with every key in API_KEYS<br/>hmac.compare_digest (constant time)"]
    cmp --> ok{"Matches one?"}
    ok -- No --> w(["401 Invalid API key."])
    ok -- Yes --> perm["IsAuthenticated passes"] --> view(["Controller runs"])
```

- Implemented as a DRF authentication class (`routing/utils/auth.py`) set as the default for every API view,
  together with the `IsAuthenticated` permission. A new endpoint is protected without any extra code.
- `API_KEYS` is a comma-separated list. Rotation: add the new key, move clients over, remove the old key.
- **Fails closed:** with no keys configured, every API request is refused.
- Authentication runs before method, body and existence checks, so an unauthenticated caller cannot probe which
  ids exist or which methods are allowed. Unknown URLs still return 404 (no view is reached).
- Constant-time comparison stops an attacker from guessing a key one character at a time by measuring response
  times.
- Keys are never logged; in AWS they come from Secrets Manager. Docker Compose defaults to `local-dev-key`
  for local use only.

### 9.2 Security layers overall

| Layer | Protection |
|---|---|
| Network | Locally only `127.0.0.1:8800` is published; PostgreSQL and Redis are never exposed. On AWS: private subnets, security groups, HTTPS at the ALB |
| Host header | `ALLOWED_HOSTS` rejects unknown hosts with 400 (only `/health` is answered before this check) |
| Authentication | `X-API-Key` on every API endpoint |
| Input validation | Strict types, length limits, latency bounds; non-JSON bodies rejected |
| Data integrity | Database constraints (unique names / directions, no self-loops, positive latency) |
| SQL injection | ORM and parameterised SQL only |
| Admin | Separate username/password login, CSRF-protected, read-only, can be disabled with `DJANGO_ADMIN_ENABLED=false` |
| Secrets | Environment variables only; `.env` is not committed |
| Errors | No stack traces in responses (`DEBUG=false`); unexpected errors return a generic 500 and are logged |

**Rate limiting** is intentionally not done in the application: each worker would count separately, so limits
would not add up across workers and tasks. It belongs at the edge — AWS WAF rate-based rules on the ALB, or
API Gateway usage plans with per-key quotas.

---

## 10. Failure handling and consistency

| Situation | What happens |
|---|---|
| Two clients create the same node / edge at once | Database unique constraint lets one win; the other gets a clean 400 |
| Process crashes mid-write | Transaction rolls back: no row, no version bump, no change-log entry |
| Redis down | `SafeRedis` returns "no value" and skips Redis for 5 s (one timeout, not one per request). Workers read the version from PostgreSQL; queries run uncached; results stay correct |
| Hint publish lost after commit | Each worker also checks the database version every 2 s |
| Hint ahead of database (e.g. database restored) | Detected on the database check and corrected with a compare-and-set, without rebuild loops |
| Change log pruned past a worker's version | Gap detected → rebuild from a consistent snapshot |
| Bulk reload | `rebuild` change → workers reload from snapshot |
| Out-of-order hint publishes from concurrent commits | Lua set-if-higher: the hint never moves backwards |
| Graph version ordering | `graph_state` row lock taken first in every write: versions are gap-free and in commit order, and a fixed lock order means no deadlocks |
| Admin edits | Admin is read-only; edits there would bypass the change log |

---

## 11. Error model

Every error is JSON:

```json
{"error": "latency: Must be greater than 0.", "details": {"latency": ["Must be greater than 0."]}}
```

| Status | When |
|---|---|
| 400 | Validation failure, duplicate node/edge, unknown node, self-loop, bad history filters |
| 401 | `X-API-Key` missing or not one of `API_KEYS` |
| 404 | Unknown id on delete, no path between nodes, unknown URL |
| 405 | Method not allowed |
| 500 | Unexpected error (logged; body is a generic JSON error) |

---

## 12. Performance

**Target:** shortest path under 30 ms under realistic load.

| Measurement (10k nodes / 50k edges) | Result |
|---|---|
| Engine only, p50 / p99 | 0.95 ms / 5.5 ms (was 26.4 ms p99 before bidirectional search) |
| HTTP, 1 user, p99 | 10 ms |
| HTTP, 400 req/s with 2 % writes, p99 | 22 ms |
| Saturation (12 workers, one 16-core machine) | ~1,400 req/s |
| Graph memory per worker | ~5.5 MB |

**Method:** a generated random directed network (`seed_graph`, out-degree 5, latencies 0.5–50 ms), Locust
with a fixed request rate (open-loop, so latency is measured rather than queueing), uniformly random
source/destination pairs so almost every query misses the cache, and a steady stream of edge writes that keep
invalidating the cache. Load generator and server shared one machine, so HTTP numbers are indicative.

Reproduce:

```bash
make perf-up
make perf-seed ARGS="--nodes 10000 --out-degree 5"
make perf-run USERS=20 USER_RPS=10 DURATION=30s PAIRS=uniform
make perf-down
```

---

## 13. Testing strategy

- **Test-first** (red → green → refactor) for every feature; 584 tests, 99 % branch coverage, run against real
  PostgreSQL and Redis in Docker (`make test`).
- **Oracle tests:** the engine is compared with a brute-force Floyd–Warshall on random graphs.
- **Parity tests:** the bidirectional engine is compared with the original one-directional Dijkstra on every
  pair of 120 tie-heavy graphs, so paths (not just costs) are identical.
- **Mutation checks:** key lines were deliberately broken to confirm a test fails (e.g. "stop at first meeting"
  broke 165 tests).
- **Concurrency tests:** real threads with separate database connections and a barrier; duplicate creates
  produce one row; mixed writes leave a gap-free, replayable change log.
- **Cost assertions:** exact query counts per request, `EXPLAIN` checks that history uses its indexes without a
  sort, and a work budget on heap operations per query.
- **Security tests:** every endpoint refuses a missing or wrong key with 401, a refused write changes nothing,
  `/health` and the admin login stay reachable, and no configured keys means nothing is accepted.
- **API collection:** `documentation/postman/` exercises every endpoint end to end with assertions.

---

## 14. Deployment

### 14.1 Target AWS architecture

```mermaid
flowchart LR
    user["Clients"] --> r53["Route 53"]
    r53 --> waf["AWS WAF<br/>rate limits"] --> alb["Application Load Balancer<br/>HTTPS, health check GET /health"]
    subgraph vpc["VPC — private subnets"]
        subgraph ecs["ECS Fargate service (auto-scaling)"]
            t1["Task: gunicorn + graph"]
            t2["Task: gunicorn + graph"]
        end
        rds[("RDS PostgreSQL<br/>Multi-AZ")]
        ec[("ElastiCache Redis")]
    end
    alb --> t1 & t2
    t1 & t2 --> rds
    t1 & t2 --> ec
    sm["Secrets Manager"] -.-> ecs
    ecs -.-> cw["CloudWatch Logs"]
    mig["One-off ECS task:<br/>manage.py migrate"] --> rds
```

- The same Docker image runs locally and on ECS.
- Every task holds its own graph and syncs through the change log, so tasks scale horizontally with no extra
  coordination service.
- Migrations run as a one-off task before a deployment.
- Secrets (`DJANGO_SECRET_KEY`, `DB_PASSWORD`, `API_KEYS`) come from Secrets Manager; logs go to CloudWatch via stdout.
- A scheduled task can run `manage.py prune_graph_changes` to bound the change log.

### 14.2 Local

```bash
make up                                   # API at http://127.0.0.1:8800
curl http://127.0.0.1:8800/health
curl -H "X-API-Key: local-dev-key" http://127.0.0.1:8800/nodes
make superuser                            # login for /admin/
make test                                 # full suite in Docker
make down                                 # stop (data kept)
```

---

## 15. Configuration

| Variable | Default | Notes |
|---|---|---|
| `DB_HOST`, `DB_PASSWORD` | — | Required; the app refuses to start without them |
| `DB_NAME`, `DB_USER`, `DB_PORT` | `routes`, `routes`, `5432` | |
| `REDIS_URL` | `redis://localhost:6379/0` | Tests use db 1 |
| `DJANGO_SECRET_KEY` | dev-only value | Set in production |
| `DJANGO_DEBUG` | `false` | |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `API_KEYS` | — (Compose: `local-dev-key`) | Comma-separated keys accepted in `X-API-Key`; empty refuses every API request |
| `DJANGO_ADMIN_ENABLED` | `true` | Disable, or expose only internally, in production |
| `WEB_CONCURRENCY` | CPU count (4 in Compose) | gunicorn workers |
| `ROUTE_CACHE_TTL_SECONDS` | `3600` | |
| `GRAPH_SYNC_POLL_SECONDS` | `2` | Periodic database version check per worker |
| `GRAPH_CHANGES_KEEP` | `10000` | Rows kept by `prune_graph_changes` |
| `API_PORT` | `8800` | Host port (Compose) |

---

## 16. Known limits and next steps

| Limit | Next step |
|---|---|
| Any write invalidates the whole route cache | Acceptable while misses are cheap (~5 ms p99); could cache per region if write-heavy |
| Every worker holds the full graph (~5.5 MB at 10k / 50k) | Fine to ~100k nodes; beyond that use landmarks (ALT), contraction hierarchies, or a compiled engine / dedicated routing service |
| Sync workers serve one request per process | Scale with more workers / tasks; the graph is mutated in place, so threads would need locking |
| One key type, no per-client permissions | Store hashed keys in a table with a client name and scopes (read-only vs write) if several consumers need different rights |
| No rate limiting in the app | AWS WAF rate-based rules or API Gateway usage plans at the edge |
| Route history grows forever | Partition by month or add a retention job |
