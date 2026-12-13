# MergeCourt — an escrow court for open-source bounties

**Contract (GenLayer Studionet, chain 61999):** `0xd85049a2d2059c618652fD0E1AEB03B61E502479`
**Live demo:** https://sentaseba.github.io/mergecourt/
**Repo:** https://github.com/Sentaseba/mergecourt
**Explorer:** https://explorer-studio.genlayer.com/address/0xd85049a2d2059c618652fD0E1AEB03B61E502479
**Deploy tx:** `0x886f9d20f619fe4e28632ce0c9004ac6d3b8e5e37355b572e504e60d0c7949d2` (ACCEPTED)

## The trust problem

A bounty escrow pays out when a pull request merges. Today the party holding
the money — or a centralized bounty platform — is also the party who certifies
"yes, it merged". The certifier and the payer are the same party; contributors
must trust that certification, and payers must trust a platform's database.

MergeCourt removes the certifier. Anyone asks the court to judge a GitHub pull
request. The Intelligent Contract reads the PR's **live** state from GitHub's
public REST API, reduces it to one verdict, and GenLayer validators must
independently re-fetch and agree on the reduced facts before anything is
stored. The stored verdict is a public, queryable judgment an escrow can gate
release on — no trusted party in between.

## Why this needs GenLayer (and only GenLayer)

- A deterministic smart contract **cannot read GitHub** — the fact "this PR
  merged" lives off-chain, in a live API document.
- A single oracle **moves** the trust problem instead of removing it: now the
  oracle operator is the certifier who can lie or be pressured.
- An LLM wrapper would be worse: the verdict must be a fact, not an opinion.
  MergeCourt uses **no LLM anywhere**.
- GenLayer is the core of the workflow, not decoration: the leader validator
  fetches the live GitHub document (`gl.nondet.web.render`), reduces it
  deterministically, and every validator re-fetches and checks the reduced
  facts under the **Equivalence Principle** (`gl.vm.run_nondet_unsafe`).
  Consensus is over verdict + state + merged flag + merge commit SHA + author
  — never the raw payload, whose volatile fields may differ between fetches.
  Validators also enforce leader self-consistency (a MERGED verdict must carry
  `merged: true` in its own facts). Remove GenLayer consensus and the product
  collapses back into "trust whoever says it merged".

## Verdicts

| Verdict | Meaning | Escrow action |
|---|---|---|
| `MERGED` | PR merged (merge commit SHA + time recorded) | release the bounty |
| `CLOSED_UNMERGED` | PR closed without merging | refund / re-open |
| `OPEN` | PR still open | wait; re-judge later (refreshes the record) |
| `NOT_FOUND` | unknown or private PR / failed read | proves nothing; never a failure verdict |

## Interface

- `judge_pull_request(owner, repo, number)` — write; returns the stored record JSON
- `get_verdict(owner, repo, number)` — view; raises if unjudged
- `get_total_judgments()` — view
- `get_purpose()` — view

State: `total_judgments: u256` + `verdicts: TreeMap[str, str]`
(key `owner/repo#number`, lowercased; value = JSON record with verdict,
state, merged, merged_at, merge_commit_sha, author, base_ref, title,
html_url, judged_by, judged_at).

## Live proof (2026-12-14)

- `judge_pull_request("python", "cpython", 1)` tx
  `0x91cac46e986205ceefd6d76626a473601c3974fffc1ce442d82e46d080bdd73f` — ACCEPTED.
- `get_total_judgments()` → `1`.
- `get_verdict("python","cpython",1)` → `MERGED`, merged_at
  `2017-02-10T23:10:14Z`, merge_commit_sha
  `79ab8be05fb4ffb5c258d2ca49be5fc2d4880431`, author `brettcannon` —
  matching an independent read of `api.github.com/repos/python/cpython/pulls/1`.

## Frontend

`index.html` — static page, no build step. Loads the official genlayer-js
SDK v2.2.0 from jsDelivr, two-client pattern: free lookup reads without a
wallet; judging connects an EVM wallet, switches to Studionet, submits
`judge_pull_request`, polls consensus status, and renders the verdict read
back from chain. Run: `python3 -m http.server 8080` in this folder.

## Tests

`python3 tests/test_mergecourt.py` — stubbed-GenVM tests of the verdict
reduction (all four verdicts, key folding, name validation): 11 checks.

## Limitations (honest)

- Public repos only (keyless GitHub API); private PRs read as NOT_FOUND.
- GitHub API rate limits apply to unauthenticated reads; a rate-limited read
  records NOT_FOUND, never a false failure — re-judge later.
- The verdict certifies GitHub's record at judgment time. It does not judge
  code quality — that stays with maintainers, exactly as it should.
- Studionet deployment; mainnet path is the same contract unchanged.
