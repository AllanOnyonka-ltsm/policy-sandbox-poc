# Policy Simulation Sandbox Demo (Proof of Concept)

This repository contains an early-stage demo/proof of concept for simulating the directional impact of manifesto-style policy inputs (tax changes, subsidies, transfers) on macro outcomes. The system is intended as a learning sandbox, not a policy engine.

## Goals
- Accept policy inputs via Python objects (or JSON equivalents).
- Run simple Monte Carlo simulations under explicit model assumptions.
- Generate pseudo-real-time indicator series for scenario visualization.
- Compare proposed policies to historical references and emit MEAL-style context warnings.
- Offer a lightweight local UI for exploring scenarios.

## Quick Start
### CLI demo
```bash
PYTHONPATH=. python examples/demo.py
```

### Local UI
```bash
python -m policy_sim.server
```
Then open <http://127.0.0.1:8000> in your browser.

## Disclaimer
This demo/proof of concept uses simplified structural relationships and synthetic shocks. Outputs are illustrative and not suitable for policy decisions. Intended for local educational use only; policy inputs are capped at +/-20% of GDP (`+/-0.20`) and simulated poverty rates are clamped to `[0%, 100%]`.

## License
Licensed under the Apache License, Version 2.0 (see [LICENSE](LICENSE)).
