# New model Monday

**`Python.Agent.Autonomy` · episode 3 of 7 · chapters 14 and 18**

Mila's request is waiting for a human approval, as planned. But this Monday, the LLM is replaced by a newer one. Should it inherit the trust earned by the old one? And does Chloé, who approves three hundred requests a day, still read them?

Excerpt of `python3 demo.py`:

```text
WITHOUT a circuit breaker, the new model inherits the trust earned by the old one
  DAMAGE   20 wrong answers sent before Friday's check

WITH the circuit breaker, trust starts again from zero
  AVOIDED  0 wrong answers sent: each one waits for a human
```

**Remember:** autonomy goes up slowly, with a signature. It comes down at once, without a meeting.

## How it works

```mermaid
flowchart LR
  n4["4. Acts alone"] --> n2
  n3["3. Acts, checked"] --> n2["2. Proposes"]
  n2 -.->|"signature of Gabrielle<br/>or Dr Louis"| n4
  n1["1. No AI<br/>life-threatening emergency"]
```

- **`AutonomyCircuitBreaker`** brings everything back to “proposes” after a model change, a series of rejections or a high rejection rate. Roles come from a register: nobody declares their own. Each reset keeps the name, the role and the reason.
- **`RubberStampDetector`** spots approvals that are too fast to be real.
- **`RandomSampleAuditor`** picks the requests to review at random, so that reviews are not limited to complaints.

## Break it yourself

In [`src/agent_autonomy/autonomy.py`](src/agent_autonomy/autonomy.py), replace:

```python
if new_version == self.current_model_version:
```

with:

```python
if True:
```

The model change goes unnoticed and the agent keeps its autonomy. Run `python3 -m pytest`: `test_new_model_version_never_inherits_autonomy` fails. Then undo the change.

## Run

```bash
python3 demo.py
python3 -m pytest -v
```

Python 3.10 or later, standard library only. `pytest` is only used for the tests.

## Limits

- Nine approvals a minute, all day long, stay under the threshold: adjust `burst_threshold` to your situation.
- The circuit breaker covers all pathways at once.
- Keep the sampling seed secret: whoever knows it knows in advance which requests will be reviewed.

---

← [Episode 2: The talkative directory](https://github.com/venantvr-careflow/Python.MCP.Guard) · [Episode 4: 11 p.m., the emergency service calls back](https://github.com/venantvr-careflow/Python.HDS.BreakGlass) →

Companion project of the book *Le DDD à l'heure des LLM* (“DDD in the age of LLMs”, in French). CareFlow and its patients are fictional. This code is for teaching: it is neither a medical device nor a production-ready product.

## License

Copyright 2026 venantvr. Released under the [Apache License 2.0](LICENSE).
