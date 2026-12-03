# Interactive Lab, 3D DNA Atlas, Queue/Allocation Models, and MCP Server Design

## Backend Architecture
- `backend/experiments/fitted_runners.py`: `simulate_queue_service` uses `heapq` event scheduling and Common Random Numbers (CRN) for arrival inter-arrival times, service work, and retry outcomes; `simulate_resource_allocation` solves exact greedy marginal allocation over `U_i(x) = g_i * (1 - exp(-x / s_i))` versus uniform equal split.
- `backend/experiments/trajectories.py`: `trajectory_for` downsamples exact curves from RK4 integration (Newton cooling), AR(1) feedback loop, finite-buffer trace, binned request latencies (queue), ranked utility share (allocation), multi-pass rolling force, and gauge drift traces.
- `backend/experiments/whatif.py`: `simulate_whatif` validates bounded parameter payloads using `experiments.models.select` and `intelligence.validation_engine.validate`.
- `backend/isomorph_app/atlas.py`: `jacobi_top_eigenvectors` and `pca_project_3d` diagonalize the covariance matrix across L2-normalized fingerprint subspaces (`functional`, `relational`, `topological`, `dynamic`, `constraint`) with canonical eigenvector sign orientation and process-level memoization.
- `backend/isomorph_app/mcp_server.py`: `McpDispatcher` handles MCP `2024-11-05` JSON-RPC over both newline-delimited JSONL and `Content-Length` stdio streams.

## Frontend Design
- `backend/isomorph_app/static/lib.js`: Pure testable geometry/chart helpers (`project3d`, `filterAtlasItems`, `buildTransplantPlan`, `layoutTransplant`, `layoutTrajectoryChart`, `extractSliderSpecs`).
- `backend/isomorph_app/static/app.js`: DOM construction exclusively via `document.createElement` / `document.createElementNS` and CSSOM properties; no external fonts/CDNs/inline styles.
