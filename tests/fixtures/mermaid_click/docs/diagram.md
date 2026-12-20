# Pipeline

```mermaid
flowchart LR
  A[Build] --> B{Tests pass?}
  B -->|yes| C[Deploy]
  B -->|no| D[Fix]
  click A "steps.md#build" "Build step"
  click C "https://example.com/deploy" "Deploy docs"
  click D href "missing.md" "Broken"
  click B call alert(1)
```
