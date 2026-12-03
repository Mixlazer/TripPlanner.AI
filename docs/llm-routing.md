# LLM Routing

The LLM router chooses models by task type, capability, availability, latency, and cost.

Fallback chain:

```text
primary_cloud -> secondary_cloud -> local_vLLM -> local_Ollama -> deterministic_template
```

Task defaults:

- Intent classification: local vLLM/Ollama first.
- JSON repair: local or cheap cloud.
- Reranking: local or cheap cloud.
- Final explanation: primary cloud, then secondary cloud, then local.
- Degraded result: deterministic template.

Provider response normalization must produce:

- provider
- model
- content
- tool_calls
- finish_reason
- usage
- safety
- latency
- raw reference

