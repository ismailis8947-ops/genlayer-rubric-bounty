# RubricBounty — AI-judged bounty escrow on GenLayer

RubricBounty is an original GenLayer Intelligent Contract that escrows a
bounty reward under a public, weighted scoring rubric, then pays the
worker according to how well their submitted evidence satisfies that
rubric. Evaluation is done by GenLayer validators: they fetch the
evidence page, an LLM scores each rubric criterion, and the contract —
not the model — converts the score into a fixed payout tier.

## Why this needs GenLayer

A normal smart contract cannot read a web page or judge whether a piece
of work meets a written rubric. RubricBounty uses GenLayer's
non-deterministic execution for exactly that step, and keeps everything
else (escrow accounting, state transitions, payout math) deterministic:

- **Web access** — validators fetch the worker's evidence URL with
  `gl.nondet.web.get`.
- **LLM scoring** — `gl.nondet.exec_prompt(..., response_format="json")`
  scores each criterion 0–100.
- **Equivalence principle** — evaluation runs through
  `gl.vm.run_nondet_unsafe` with a custom validator: each validator
  independently re-fetches and re-scores, and agrees only if its
  weighted total is in the same payout tier and within 20 points of the
  leader's. Only numbers cross into deterministic state; model prose is
  never stored or trusted.
- **Prompt-injection guard** — fetched evidence is delimited in the
  prompt and explicitly treated as data to evaluate, never instructions.

## How it works

1. **Sponsor creates a bounty** — `create_bounty(title, brief, rubric_json)`
   is payable; the GEN sent becomes the escrowed reward. The rubric is
   2–5 criteria, each with a name, a description and an integer weight;
   weights must sum to 100. Invalid rubrics are rejected before custody.
2. **Worker submits evidence** — `submit_work(bounty_id, evidence_url, summary)`.
   The first submitter claims the bounty (the sponsor cannot work their
   own bounty); the worker may revise evidence before evaluation.
3. **Evaluation** — anyone calls `evaluate(bounty_id)`. Validators fetch
   the evidence URL and score it against the rubric. The weighted total
   (0–100) and per-criterion scores are stored on-chain.
4. **Appeal** — the worker may appeal once with revised evidence
   (`appeal(...)`), forcing one re-evaluation before settlement.
5. **Settlement** — sponsor or worker calls `finalize(bounty_id)`:
   the worker is paid their tier share and the remainder is refunded to
   the sponsor in the same transaction, so partial scores never strand
   funds.

### Payout tiers (fixed in contract code)

| Weighted score | Worker payout | Sponsor refund |
| --- | --- | --- |
| 80–100 | 100% | 0% |
| 60–79 | 70% | 30% |
| 40–59 | 30% | 70% |
| 0–39 | 0% | 100% |

The sponsor can also `cancel_bounty(bounty_id)` for a full refund while
no work has been submitted.

## Interface

| Method | Type | Description |
| --- | --- | --- |
| `create_bounty(title, brief, rubric_json)` | write, payable | Escrow reward under a rubric; returns bounty id |
| `submit_work(bounty_id, evidence_url, summary)` | write | Claim/revise evidence (https URL required) |
| `evaluate(bounty_id)` | write | Fetch evidence + LLM-score it; returns weighted score |
| `appeal(bounty_id, evidence_url, summary)` | write | Worker's one appeal with revised evidence |
| `finalize(bounty_id)` | write | Pay tier share to worker, refund rest to sponsor |
| `cancel_bounty(bounty_id)` | write | Sponsor refund before any submission |
| `get_bounty(bounty_id)` | view | Full bounty record as JSON |
| `get_bounty_count()` | view | Number of bounties created |

Example rubric:

```json
[
  {"name": "Accuracy", "description": "Claims match the evidence page.", "weight": 50},
  {"name": "Completeness", "description": "All brief points are covered.", "weight": 30},
  {"name": "Clarity", "description": "Concise and well-structured.", "weight": 20}
]
```

## Deploy and run

Contract source: [`contracts/rubric_bounty.py`](contracts/rubric_bounty.py)
(GenVM Python SDK, `from genlayer import *`, pinned runner in the file
header). Deploy it in [GenLayer Studio](https://studio.genlayer.com)
or with genlayer-py:

```bash
pip install genlayer-py
python3 scripts/deploy_and_test.py   # deploys + runs a full bounty cycle
```

`scripts/deploy_and_test.py` deploys to GenLayer Studio (studionet,
chain 61999), funds test accounts from the faucet, then runs a complete
cycle — create bounty → submit evidence → evaluate → finalize — and
writes the addresses and transaction hashes to `deployment.json`.
Note: Studio write transactions need estimated fees attached
(`estimate_transaction_fees_for_write`), otherwise they revert with
`FeesDistributionMissing`; the script handles this.

Offline logic tests (payout tiers, rubric validation, refund math):

```bash
python3 tests/test_logic.py
```

## Live deployment (GenLayer Studio)

See [`deployment.json`](deployment.json) for the deployed contract
address and the create/submit/evaluate/finalize transaction hashes from
the end-to-end test run, with explorer links.

## Limitations

- One worker per bounty (first submitter claims it); no multi-submission
  competition or deadline/expiry logic yet.
- Evidence is a single public https page, truncated to 6,000 characters
  for scoring; private or login-walled evidence cannot be fetched.
- Scores are only as good as the rubric: vague criteria produce vague
  scores. The tier + 20-point validator tolerance limits, but does not
  eliminate, model variance near tier boundaries — the appeal exists
  for that reason.
- Payouts are external messages that execute on finalization; if a
  payout message fails, the value is not automatically returned
  (standard GenLayer message semantics).
- Tested on GenLayer Studio (studionet) with test GEN only.
