# Documentation

| File | What it is |
|---|---|
| [TECHNICAL_DOCUMENTATION.md](TECHNICAL_DOCUMENTATION.md) | Architecture, data model, workflows, algorithm, caching, failure handling, deployment — with block and flow diagrams |
| [postman/network-route-optimization.postman_collection.json](postman/network-route-optimization.postman_collection.json) | Postman collection covering every endpoint, success and error cases, with test assertions |
| [postman/local.postman_environment.json](postman/local.postman_environment.json) | Environment with `baseUrl = http://127.0.0.1:8800` and `apiKey = local-dev-key` |

## Using the Postman collection

1. Start the API: `make up`.
2. In Postman, **Import** both files from `postman/` and select the **Local (make up)** environment.
   Every request sends `X-API-Key: {{apiKey}}` (set at collection level); change `apiKey` if you set your own `API_KEYS`.
3. Run the collection in order with the **Collection Runner**. It first shows the 401 responses for a missing
   and a wrong key, then creates nodes A–D and the edges
   A→B 10 ms, B→D 10 ms, A→C 5 ms, C→D 30 ms, then:
   - queries A→D (20 ms via B), D→A (404, edges are one-way) and the history;
   - deletes A→B and shows the answer change to 35 ms via C;
   - deletes everything it created.

Node names get a per-run prefix (`pm-<timestamp>-`), so you can run the collection repeatedly against the
same database. Requests can also be sent one by one; ids from the create requests are stored in collection
variables (`nodeAId`, `edgeABId`, …).
