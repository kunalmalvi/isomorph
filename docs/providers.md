# AI providers

Moved from the README.

## AI provider configuration
Set these on the backend (see `.env.example`).
| Variable | Meaning |
|---|---|
| `AI_PROVIDER` | `local` (default), `openai`, `gemini`, `anthropic` or `ollama` |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | Key for the chosen cloud provider. Keys are read from the environment only and never returned by the API |
| `OLLAMA_HOST` / `OPENAI_COMPAT_BASE_URL` | Base URL for a local or self-hosted OpenAI-compatible `/v1/chat/completions` server (default `http://localhost:11434`). Plain `http://` is permitted strictly on loopback (`localhost`, `127.0.0.1`, `::1`); remote endpoints must use `https://` |
| `OLLAMA_MODEL` / `OPENAI_COMPAT_MODEL` | Model name for `ollama` (default `llama3.1`) |
| `OPENAI_COMPAT_API_KEY` | Optional Bearer token for an OpenAI-compatible endpoint (not required on loopback) |

Behavior to know about:
- Only the perception stage (turning text into a structural draft) can use a remote or local LLM provider. All other stages are deterministic engine code.
- Output from a remote or local LLM provider is labelled `ai_hypothesis` and is validated against a schema. Invalid output fails the stage. It is never replaced with invented data.
- Selecting a cloud provider without a key fails the run with a visible error. There is no silent fallback to local.
- The adapters follow the public API shapes and were tested only against a mocked transport. They have never called a real endpoint (including Ollama).
- Settings shows which providers are configured (never the key values).

### Optional AI-assisted perception (off by default, NOT MEASURED)
Rule based perception stays the default. An opt-in mode asks a provider to propose entities, roles, relations and constraints and merges them in, validated and marked `ai_hypothesis` with low or medium confidence. Nothing from it becomes a fact, and it never overwrites a role the rules assigned.
- Enable per run: `python3 ./isomorph analyze --file problem.txt --ai-perception [--provider openai|gemini|anthropic|ollama]`, or run config `{"ai_perception": true}`. Enable by default for every run: `AI_PERCEPTION=true`. Both need `AI_PROVIDER` (or `--provider`) and the matching configuration (`OPENAI_API_KEY` etc., or `OLLAMA_HOST`/loopback Ollama). With the local provider or a missing key the perception stage fails with a visible error. There is no fallback.
- The problem text and uploaded document text are treated as untrusted data: they are sent as a JSON string value, never as instructions, and the reply must pass a strict schema and quote checks or the whole answer is rejected. This lowers prompt injection risk and does not remove it. Constraint text is taken from the quoted evidence only, labels must match whole words, AI mode rejects text over 20,000 characters (uploads allow 5 MB; shorten the text or use `ai_perception: false`), and `ai_perception: true` with structured `problem` input is rejected. Anyone who can set run config can enable AI perception and spend the provider key (bounded by the rate limit).
- **No claim is made that this mode is better.** It has not been run against any real provider. The sandbox that built it had no network and no key. Measure it yourself:
  ```
  export AI_PROVIDER=openai OPENAI_API_KEY=...      # or gemini / anthropic / ollama
  python3 ./isomorph eval-perception                # about 25 provider calls
  ```
  It prints the deterministic baseline next to the AI numbers on the same held-out problems and writes a results file under `data/benchmark_problems/ai_perception_results/` (provider, model, date, token usage, per problem outputs). Without a provider it refuses and prints no numbers. `--plumbing-test` runs a fake provider to test the harness and labels its output as NOT AI performance. Details: `docs/benchmark-notes.md`.

