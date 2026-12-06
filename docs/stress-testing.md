---
title: Stress Testing
order: 10
---

# Stress & Adversarial Testing

`md2site` includes an opt-in stress suite under `tests/stress/` covering O(n log n) scaling budgets, hostile Markdown inputs, regex linearity (ReDoS), concurrent/crash chaos recovery, and filesystem edge cases.

Install the optional test dependencies and run the quick profile:

```bash
pip install -e ".[dev,stress]"
pytest -m stress --stress-profile quick
```

See [the stress suite guide](../tests/stress/README.md) for profiles (`quick` / `full`), `STRESS_TIME_FACTOR`, `budgets.toml`, strict `known_issue` xfails, and `--update-baseline`.
