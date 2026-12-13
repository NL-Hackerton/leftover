# Leftover

**Find what your pull request forgot.** Leftover reads your change *and the entire repository* in one SubQ Savant request, then lists every other place that still needs the same change: the sibling implementation you did not update, the async twin of the sync method, the docs page that still shows the old parameter, the test that pins the old behaviour, the config that still names the removed option.

Every location comes with a verbatim quote of the current file. Leftover finds that quote on disk, attaches the line number, and drops anything it cannot find or that the diff already edits, so the PR comment only contains places you can click.

A real case. pytest PR [#9363](https://github.com/pytest-dev/pytest/pull/9363) renamed the `fspath` hook parameters. Three days later [#9373](https://github.com/pytest-dev/pytest/pull/9373) had to fix an example plugin that still used the old name. Given only that PR's diff, Leftover reads the whole pytest repository (974,865 tokens) in one request and points at the same file:

```console
$ git clone https://github.com/pytest-dev/pytest && cd pytest
$ git checkout 3a479db1^                                   # the repository right before the follow-up fix
$ leftover pr . --base a335ade1^ --head a335ade1          # the diff of PR #9363
```

> **Leftover: places this change still has to touch**
>
> - **`doc/en/example/nonpython/conftest.py:5`** (docs) Implements pytest_collect_file with the removed fspath parameter; must use file_path (and update its body) to remain valid after the rename.
>   ```python
>   def pytest_collect_file(parent, fspath):
>       if fspath.suffix == ".yaml" and fspath.name.startswith("test"):
>   ```
> - **`src/_pytest/hookspec.py:357`** (docs) Stale hook documentation: after this change the new parameter is module_path, not fspath.

The same model given the diff plus the touched files, or the diff plus BM25-retrieved chunks, missed it ([benchmark result](benchmarks/followup/results/)).

**Measured on real git history** (same model, prompt and verifier; only the context differs):

| | Whole repo, one request | Diff + touched files | Diff + BM25 retrieval |
|---|---|---|---|
| Real follow-up commits: PRs where it found an edit maintainers later had to make | **8 / 18** | 4 / 18 | 4 / 18 |
| Held-out hunks of real commits: mean recall per change | **58%** | 35% | 45% |
| …of edits in files the diff never touches | **29 / 54** | 6 / 54 | 20 / 54 |
| Mean prompt tokens per request | 569K-659K | 17K-56K | 24K-29K |

<p>Table 1. Headline results. Details, per-case data and the cases where retrieval wins are in Benchmarks.</p>

## Why this needs a long context

An incomplete change is a needle you cannot search for. The places a PR forgot rarely share text with the diff: a renamed hook parameter is still used in a plugin example three directories away, a new option is wired into `Client` but not `AsyncClient`, a behaviour change is still described in a how-to page. A retrieval pipeline has to guess what to retrieve from the diff alone; a model with the whole repository in view can check the change against everything.

Leftover therefore never chunks, summarises or retrieves. It packs every tracked text file (docs first, then code and config) into one prompt, adds the diff, and asks Savant for the locations that must change too. Repositories up to Savant's 4M-token window fit; our benchmark requests range from 0.14M to 3.0M prompt tokens.

## How it uses SubQ Savant

| Step | What happens |
|---|---|
| Pack | `git ls-files` → every doc, source and config file, wrapped as `<file path=… kind=doc|code>`; lockfiles, binaries, vendored and translated copies are skipped. Token estimate is checked against the 4M limit before sending. |
| One request | `subq-savant-1.4` via the OpenAI-compatible Chat Completions API (`https://api.subq.ai/v1`), streamed, `reasoning_effort: high`, strict JSON Schema output: `{intent, locations[{path, quote, kind, reason, suggested_change, confidence}]}`. |
| Verify | Each quote is located in the file (exact, whitespace-tolerant, then fuzzy ≥ 92). Unfound quotes are `unverified`; quotes inside lines the diff already changed are `already_changed`. Only `verified` locations reach the report. |
| Report | `leftover.md` (PR comment), `leftover.html`, `leftover.sarif` (GitHub code scanning), `leftover.json`, and `requests.jsonl` with the real `usage.prompt_tokens` of every request. |

<p>Table 2. The pipeline</p>

Savant is the only model used. No embedding model, no reranker, no agent loop.

## Quick start

```bash
export SUBQ_API_KEY=...            # https://console.subq.ai
uvx --from git+https://github.com/NL-Hackerton/leftover leftover pr path/to/repo --base origin/main
```

| Command | Purpose |
|---|---|
| `leftover pr <repo> --base <rev> [--head <rev>]` | What the change between `base` and `head` (default: working tree) still has to touch. `--fail-on-leftover` exits 1 for CI. |
| `leftover audit <repo>` | Whole-repository audit: documentation that contradicts the implementation (same packing and verification engine). |
| `leftover pack <repo>` | Show what would be sent and the token estimate, without calling the API. |

<p>Table 3. Commands</p>

GitHub Actions: [`examples/github-action.yml`](examples/github-action.yml) runs on PRs labelled `leftover` (not on forks, which have no secrets), keeps one PR comment up to date and uploads SARIF.

`--head` replays history: if the checkout is not at `--head`, Leftover reviews `base..head` against the current checkout and says so. That is how the pytest example above asks what PR #9363 still left behind three days later.

**Time and size.** Measured over the 86 whole-repository benchmark requests (time of the successful request, reasoning `high`):

| Prompt tokens | Requests | Median time | 90th percentile | Median output tokens |
|---|---|---|---|---|
| up to 300K | 46 | 67 s | 251 s | 5,290 |
| 300K-700K | 11 | 81 s | 309 s | 5,890 |
| 700K-1.5M | 26 | 214 s | 522 s | 14,804 |
| 1.5M-3.0M | 3 | 390 s | 430 s | 25,068 |

<p>Table 4. Latency by request size</p>

The SubQ docs listed Savant 1.4 input and output as free when these runs were made (2026-12-14); check [current pricing](https://docs.subq.ai/using-the-api/models) before running it in CI. Leftover sends every tracked text file of the repository to the SubQ API, so use it only on code you are allowed to send there.

## Benchmarks

Two benchmarks built from real git history. In both, Leftover sees the diff and must name the places still to edit; the ground truth is what the maintainers actually changed. Every condition uses the same model (`subq-savant-1.4`, reasoning `high`), the same system prompt, the same JSON schema and the same verifier. **Only the context differs:**

- **Whole repository, one request**: every tracked text file plus the diff.
- **Diff + touched files**: the diff plus the complete current text of every file it touches (what a diff-aware reviewer sees).
- **Diff + BM25 retrieval**: the diff plus the 24 repository chunks (about 4,000 characters each, ~25K tokens) that BM25 ranks highest for the diff and PR title, the usual short-context retrieval setup.

A prediction counts only if it is `verified` (its quote exists in the named file and is not inside lines the diff already changed) and overlaps a ground-truth hunk within ±3 lines. "Precision" is a lower bound: a verified suggestion outside the ground truth may still be a real leftover that maintainers never fixed.

### Benchmark 1: real follow-up commits

Commits whose message says they finish an earlier PR ("Fix hook param name in nonpython example" after "Rename pathlib hook parameters", "Cleanup docstring leftover for #1183", "Remove support for Python 3.7 in tox.ini" after "drop support for python 3.7", ...). Mined with `python -m leftover.followups mine` and kept after reading each pair. The repository state is the parent of the follow-up commit; the change shown is the original PR's diff; the ground truth is every hunk of the follow-up commit.

18 PR/follow-up pairs from httpx, click, flask, pytest, black, uvicorn and aiohttp ([cases](benchmarks/followup/cases/), [answers](benchmarks/followup/results/)):

| Context given to Savant | Locations found | Mean recall per PR | PRs with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|
| Whole repository, one request | 10/149 | **28%** | **8/18** | 29% | 659,283 |
| Diff + touched files | 5/149 | 13% | 4/18 | 23% | 56,226 |
| Diff + BM25 top-24 chunks | 5/149 | 13% | 4/18 | 22% | 29,252 |

<p>Table 4. Real follow-up commits</p>

Location-level recall is low for every condition because two follow-ups are large sweeps (70 and 35 hunks, e.g. "Replace remaining occurrences of dispatch with transport") that also touch unrelated lines; per-PR recall is the fairer view. Split by where the missed edit lives: in files the original diff never touched, whole-repo context found 6 of 21, diff-only 0, BM25 1; in files the diff touched, all three found 4-5 of 128.

### Benchmark 2: held-out hunks of real commits

Random recent multi-file commits (2-10 files, 3-20 hunks) from httpx, click, flask, starlette, typer, rich, FastAPI and pydantic. One or two hunks are removed and the rest is applied to the parent commit, which yields a realistic half-finished change. A second set (`-x` cases) removes every hunk of one file, so the diff never touches the file that still needs editing. Built with `python -m leftover.holdout build` (fixed seeds, corpus heads in `benchmarks/corpora.txt`).

68 half-finished changes: 47 with one or two random hunks removed, and 21 cross-file cases (`-x`) where every hunk of one file was removed ([cases](benchmarks/holdout/cases/), [cross-file cases](benchmarks/holdout-x/cases/)):

| Context given to Savant | Locations found | Mean recall per change | Changes with a hit | Precision (lower bound) | Mean prompt tokens |
|---|---|---|---|---|---|
| Whole repository, one request | 50/94 | **58%** | **46/68** | 44% | 569,480 |
| Diff + touched files | 30/94 | 35% | 27/68 | 64% | 16,903 |
| Diff + BM25 top-24 chunks | 40/94 | 45% | 38/68 | 55% | 23,524 |

<p>Table 5. Held-out hunks, all 68 changes</p>

| Where the missing edit lives | Whole repository | Diff + touched files | Diff + BM25 |
|---|---|---|---|
| A file the diff never touches | **29/54** | 6/54 | 20/54 |
| A file the diff already touches | 21/40 | **24/40** | 20/40 |
| Code | **25/43** | 16/43 | 20/43 |
| Docs | **7/14** | 1/14 | 6/14 |
| Tests | **18/37** | 13/37 | 14/37 |

<p>Table 6. Held-out hunks by location of the missing edit</p>

On the 21 cross-file changes alone, whole-repo context found an edit in 18, BM25 in 13 and diff-only in 2. When the missing edit sits in a file the diff already shows, the smaller contexts are as good or slightly better, and they are more precise: whole-repo runs suggest more extra locations. Those extras are not all wrong (precision is a lower bound), but it is the main cost of the approach.

### What retrieval misses

Cases where only the whole-repository request found the edit maintainers made (all verified on disk; full list in `full_only` of [`benchmarks/followup/summary.json`](benchmarks/followup/summary.json) and [`benchmarks/holdout-summary.json`](benchmarks/holdout-summary.json)):

| Change | What Leftover pointed at | Was that file in the reduced contexts? |
|---|---|---|
| pytest #9363 "Rename pathlib hook parameters" | `doc/en/example/nonpython/conftest.py:5` still implements `pytest_collect_file(parent, fspath)`; fixed 3 days later in #9373 | Not among the diff's files, not among BM25's 24 chunks |
| pytest #7438 "source-cleanups" (removes `_pytest._code.compile`) | `doc/en/example/assertion/failure_demo.py:200` still calls the removed alias; fixed later in "Use builtin compile in doc example" | Not among the diff's files, not among BM25's 24 chunks |
| pytest #9118 "deprecate hookmarkers" | `src/_pytest/config/__init__.py:514`: the `tryfirst`/`trylast` marker help text still presents the deprecated mechanism; fixed later in "Mark tryfirst/trylast as deprecated in their docs" | In both, yet neither reduced run flagged it |
| httpx #804 "Httpcore interface" (renames `dispatch` to `transport`) | Docstrings in `httpx/_transports/asgi.py` and `wsgi.py` still show `dispatch=`; fixed later in #1010 "Replace remaining occurrences of dispatch with transport" | A 70-hunk sweep; each reduced context found 1 of the 70 |
| black #1040 "Don't break long lines when `type: ignore` is present" | Test fixture `tests/data/comments2.py:238` whose expected output changes; fixed in #1059 "Fix missed cases in the `# type: ignore` logic" | Not among the diff's files; part of the file was among BM25's chunks, not flagged |
| FastAPI "Validate Server Sent Event fields" (cross-file case) | `fastapi/sse.py:87` and `:98`: `event` has no validator and `id` only rejects NUL, so the new tests would fail | Not among the diff's files; BM25 retrieved part of the file and found one of the two |

<p>Table 7. Edits found only with the whole repository in context</p>

Retrieval wins too: in 8 of the 68 held-out changes BM25 or diff-only found an edit the whole-repo request missed (for example flask "Preserve HttpOnly flag when deleting session cookie" and starlette "Ignore malformed `Host` header"). All cases are listed in `per_case` of the summary files.

### Reproduce

```bash
git clone https://github.com/encode/httpx corpora/httpx   # see benchmarks/corpora.txt for all repositories and heads
python -m leftover.holdout build corpora/httpx --cases 7 --scan 600 --work cases/       # seed 11
python -m leftover.holdout build corpora/httpx --cases 3 --scan 800 --seed 23 --cross-file --work cases-x/
python -m leftover.followups build corpora/pytest 3a479db1 a335ade1 --work followup/
python -m leftover.holdout run cases/ --out results/                                     # full, diff_only, bm25
python -m leftover.holdout summarize cases/:results/ --markdown table.md
```

All cases, model answers, scores and the `usage` of every request are in [`benchmarks/`](benchmarks/).

### Limits

- One run per case and condition; Savant samples at temperature 1, so individual cases can flip between runs.
- Held-out hunks are sometimes inferable from the rest of the diff (a renamed name, a repeated pattern), and popular repositories are partly memorised by the model, which helps the reduced-context conditions too.
- Follow-up pairs were selected by reading commit messages; the follow-up commit can contain edits unrelated to the original PR, which lowers every condition's recall equally.

## Appendix: `leftover audit` on real repositories

`leftover audit` uses the same packer and verifier to find documentation that contradicts the implementation. One request per repository, every finding verified on disk; the reports link each quote to the exact lines on GitHub.

| Repository (commit) | Prompt tokens | Time | Verified findings | Example |
|---|---|---|---|---|
| [encode/httpx](benchmarks/audit/httpx/report.md) (`e347fb5`) | 270,131 | 413 s | 9 | README says "HTTPX requires Python 3.9+" while `pyproject.toml` has `requires-python = ">=3.10"`; docs show `httpx.Mounts(...)`, a class the package does not have |
| [pallets/click](benchmarks/audit/click/report.md) (`656c391`) | 349,282 | 850 s | 7 | Docs still describe the argument parser as optparse-based; locale docs promise a `RuntimeError` the code no longer raises |
| [fastapi/fastapi](benchmarks/audit/fastapi/report.md) (`a11076c`, English docs) | 1,259,981 | 842 s | 2 | The versions guide says any Pydantic above 1.0.0 works, while `pyproject.toml` requires `pydantic>=2.9.0` |

<p>Table 4. Whole-repository audits. Findings are model output checked for quote existence, not confirmed by the maintainers.</p>

## Related work

Checked on 2026-12-14. Leftover asks a narrower question than most whole-repository tools: *given this change, where else must it be applied?* and measures the answer against what maintainers actually had to change.

| Project | What it does | Difference from Leftover |
|---|---|---|
| [blast-radius](https://github.com/galaxyco-ai/blast-radius) | Predicts files, symbols and tests a change affects (~134K-token TypeScript repo, 3 cases, compiler/test ground truth) | Leftover predicts the exact lines still to edit and scores them against real git history of many Python projects |
| [repoproof](https://github.com/nkaravadi/repoproof) | Enumerates every site of a requested refactor in one request | Leftover starts from an existing, partially applied diff and has to infer the intent |
| [pr-oracle](https://github.com/tylerjharden/pr-oracle) | Predicts whether a PR will be reverted; compares diff-only, BM25 and full context | Different target (revert risk vs. missing edits); same three-way comparison |
| [testreach](https://github.com/mdlog/testreach) | Predicts which tests exercise a function | Tests only |
| [driftread](https://github.com/shaglama/driftread), [crosscheck](https://github.com/diontatsuya/crosscheck), [NegSpace](https://github.com/Beetroit/NegSpace), [context-autopsy](https://github.com/bO-05/context-autopsy) | Whole-repository documentation/spec drift audits with planted faults | Same family as `leftover audit`; Leftover's main mode is change-driven and uses real history as ground truth |
| [Greptile](https://www.greptile.com/docs/how-greptile-works/graph-based-codebase-context), [PR-Agent](https://github.com/The-PR-Agent/pr-agent) | PR review bots (graph index / diff-centric) | Retrieval or diff context; no single-request whole-repository view; no published missing-edit benchmark |

<p>Table 5. Related projects. No code from these projects is used.</p>

## Credits and licenses

Leftover is MIT-licensed. Runtime dependencies: [openai-python](https://github.com/openai/openai-python) (Apache-2.0) as the client for the SubQ API, [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) (MIT) for fuzzy quote matching. The BM25 baseline, packer, verifier and benchmark generators are written for this project. Benchmark cases are derived from the public git history of the repositories listed in [`benchmarks/corpora.txt`](benchmarks/corpora.txt), each under its own license; only commit identifiers, diffs and line ranges are stored here.
