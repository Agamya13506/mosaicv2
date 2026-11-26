# Intelligence provider handoff

Current provider: Groq, called exclusively by the FastAPI service. The frontend does not know a key and never calls Groq directly.

## Demand estimates

`GET /api/v1/forecasts?horizon=15|30|60` passes the generated network and horizon to `get_provider().generate(task, context)`. The provider returns JSON with exactly one item per route:

```json
{"items":[{"route_id":"r0","value":60,"lower":40,"upper":85}]}
```

Actual calls must return all six route IDs. Values must be finite, nonnegative, at most 5,000, and satisfy `lower <= value <= upper`. The backend adds route names, provenance and an unvalidated-estimate warning. Missing keys, rate limits, timeouts and invalid JSON surface as explicit errors.

## Adding trained models

Implement a Python provider with the same output contract, then change the factory to select it. Keep model training/evaluation separate from HTTP request handling. Load versioned artifacts once, preserve chronological evaluation results, and return model version/data provenance along with outputs when extending the contract.

For future fallback: call the trained provider first; catch a defined availability/inference exception and invoke Groq. Do not catch invalid user input or every programming exception. Tag the fallback output as an unvalidated LLM estimate and state why fallback occurred. Never label it as the trained model's prediction. No trained provider or runtime fallback chain is currently installed.

## Scenario explanations

`POST /api/v1/scenarios/{id}/run` computes static/reactive metrics locally, then asks Groq for a textual explanation of those supplied metrics. The model does not set fleet allocations or overwrite simulation metrics. If unavailable, a deterministic summary and explicit warning remain available.
