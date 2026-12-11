"""Load test: mostly shortest-path queries, some history reads, a trickle of writes (each write invalidates the cache).

PAIRS=uniform  every query picks a random pair: ~0% cache hits, Dijkstra on every request (worst case)
PAIRS=hot      queries come from 500 popular pairs (Zipf-like): mostly cache hits, like real traffic
USER_RPS=n     each user sends n requests/s (fixed load); unset = as fast as possible (saturation)
WRITE_WEIGHT=n relative weight of POST /edges (default 2 of 100); 0 = read-only
API_KEY=key    sent as X-API-Key (default local-dev-key, the compose default)
"""
import os
import random

from locust import FastHttpUser, between, constant_throughput, events, task

PAIRS = os.environ.get("PAIRS", "uniform")
HOT_PAIRS = 500
HEADERS = {"X-API-Key": os.environ.get("API_KEY", "local-dev-key")}
names = []
hot_pairs, hot_weights = [], []


@events.test_start.add_listener
def load_node_names(environment, **kwargs):
    import urllib.request, json
    request = urllib.request.Request(f"{environment.host}/nodes", headers=HEADERS)
    with urllib.request.urlopen(request) as response:
        names.extend(node["name"] for node in json.load(response))
    rng = random.Random(1)
    hot_pairs.extend(tuple(rng.sample(names, 2)) for _ in range(HOT_PAIRS))
    hot_weights.extend(1 / rank for rank in range(1, HOT_PAIRS + 1))


def pick_pair():
    if PAIRS == "hot":
        return random.choices(hot_pairs, hot_weights)[0]
    return random.sample(names, 2)


class ApiUser(FastHttpUser):
    default_headers = HEADERS
    wait_time = constant_throughput(float(os.environ["USER_RPS"])) if os.environ.get("USER_RPS") else between(0, 0.01)

    @task(90)
    def shortest(self):
        source, destination = pick_pair()
        with self.client.post("/routes/shortest", json={"source": source, "destination": destination},
                              name="POST /routes/shortest", catch_response=True) as response:
            if response.status_code in (200, 404):  # 404 = no path, a valid answer
                response.success()

    @task(8)
    def history(self):
        self.client.get(f"/routes/history?source={random.choice(names)}&limit=20", name="GET /routes/history")

    @task(int(os.environ.get("WRITE_WEIGHT", "2")))
    def add_edge(self):
        source, destination = random.sample(names, 2)
        with self.client.post("/edges", json={"source": source, "destination": destination,
                                              "latency": round(random.uniform(0.5, 50), 3)},
                              name="POST /edges", catch_response=True) as response:
            if response.status_code in (201, 400):  # 400 = edge already exists
                response.success()
