# Leftover

**Find what your pull request forgot.** Leftover reads your change *and the entire repository* in one SubQ Savant request, then lists every other place that still needs the same change: the sibling implementation you did not update, the async twin of the sync method, the docs page that still shows the old parameter, the test that pins the old behaviour, the config that still names the removed option.

Every location must come with a verbatim quote of the current file. Leftover finds that quote on disk, attaches the line numbers, and drops anything it cannot find or that the diff already edits. The comment shows the file's own text at those lines and, in CI, links straight to them.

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

The whole-repository request found it in both benchmark runs. The same model given the diff plus the touched files, or the diff plus BM25-retrieved chunks (about 25K or 95K tokens), missed it every time; a grep for the changed identifiers found it too, because the old name `fspath` is in that file ([results](benchmarks/followup/results/), [second run](benchmarks/followup/results-run2/)).

**Measured on real git history** (same model, prompt, schema and verifier; only the context differs):

| | Whole repo, one request | Diff + touched files | Diff + BM25, ~25K tokens | Diff + BM25, ~95K tokens | Diff + grep of changed names, ~80K tokens |
|---|---|---|---|---|---|
| 19 real PRs that later needed a follow-up fix: PRs where it found an edit from that fix (run 1 / run 2) | **8 / 8** | 4 / 5 | 4 / 5 | 5 / – | 6 / – |
| 68 half-finished real commits: mean share of the missing edits found | **58%** | 35% | 45% | 54% | 48% |
| 21 of them where the missing edit is in a file the diff never touches (run 1 / run 2) | **66% / 61%** | 10% / 14% | 44% / 42% | 56% / – | 54% / – |
| Mean prompt tokens per request | 570K-640K | 17K-56K | 23K-29K | 91K-101K | 75K-86K |

<p>Table 1. Headline results. Per-case data, a second run, and the cases where retrieval wins are under Benchmarks.</p>

Whole-repository context was best on every set. Bigger retrieval budgets and an identifier grep narrow the gap on the synthetic held-out hunks; on the real follow-up PRs they found the forgotten edit in 5-6 PRs versus 8. Case by case over all 87 cases, the whole repository alone found an edit 28 times against diff-only's 5, 18 against BM25 ~25K's 6, 12 against grep's 4 and 11 against BM25 ~95K's 5 (Table 9). The first two gaps are statistically clear; the last two are not, with 87 cases. The advantage is largest for repositories of 300K-1M tokens (Table 8).

## Why this needs a long context

An incomplete change is a needle you cannot search for. The places a PR forgot rarely share text with the diff: a renamed hook parameter is still used in a plugin example three directories away, a new option is wired into `Client` but not `AsyncClient`, a behaviour change is still described in a how-to page. A retrieval pipeline has to guess what to retrieve from the diff alone; a model with the whole repository in view can check the change against everything.

Leftover therefore never chunks, summarises or retrieves. It packs every tracked text file (docs first, then code and config) into one prompt, adds the diff, and asks Savant for the locations that must change too. Repositories up to Savant's 4M-token window fit; our benchmark requests range from 0.07M to 3.0M prompt tokens.

## How it uses SubQ Savant

| Step | What happens |
|---|---|
| Pack | `git ls-files` → every doc, source and config file, wrapped as `<file path=… kind=doc|code>`; lockfiles, binaries, vendored and translated copies are skipped, and symlinks are never followed. The token estimate is checked against the 4M limit before sending. |
| One request | `subq-savant-1.4` via the OpenAI-compatible Chat Completions API (`https://api.subq.ai/v1`), streamed, `reasoning_effort: high`, strict JSON Schema output: `{intent, locations[{path, quote, kind, reason, suggested_change, confidence}]}`. |
| Verify | Each quote is located in the file (exact, whitespace-tolerant, then fuzzy ≥ 92). Unfound quotes are `unverified`; quotes inside lines the diff already changed are `already_changed`. Only `verified` locations reach the report, shown with the file's own text at those lines. |
| Report | `leftover.md` (PR comment; model text is stripped of mentions and links), `leftover.html`, `leftover.sarif` (GitHub code scanning), `leftover.json`, and `requests.jsonl` with the real `usage.prompt_tokens` of every request. |

<p>Table 2. The pipeline</p>

Savant is the only model used. No embedding model, no reranker, no agent loop.

## Quick start

```bash
export SUBQ_API_KEY=...            # https://console.subq.ai
uvx --from git+https://github.com/NL-Hackerton/leftover@v0.1.0 leftover pr path/to/repo --base origin/main
```

| Command | Purpose |
|---|---|
| `leftover pr <repo> --base <rev> [--head <rev>]` | What the change still has to touch. The change is `base...head`, or everything since the branch left `base` up to the working tree. `--source-url` links locations, `--min-confidence 0.85` keeps only suggestions the model is sure of (see Table 5), `--fail-on-leftover` exits 1 for CI. |
| `leftover audit <repo>` | Whole-repository audit: documentation that contradicts the implementation (same packing and verification engine). |
| `leftover pack <repo>` | Show what would be sent and the token estimate, without calling the API. |

<p>Table 3. Commands</p>

GitHub Actions: [`examples/github-action.yml`](examples/github-action.yml) runs on PRs labelled `leftover` (not on forks, which have no secrets), pins the release, keeps one PR comment up to date with links to the lines, and uploads SARIF. Use the comment as review input rather than a required check: in the benchmarks below, fewer than half of the extra suggestions outside the ground truth were wrong, but some were. The example passes `--min-confidence 0.85` for a quieter comment (Table 5). This repository's own unit tests and lint run on every push ([tests workflow](.github/workflows/tests.yml)).

**In CI, on this repository.** A small demonstration of the plumbing, not of long context: [PR #1](https://github.com/NL-Hackerton/leftover/pull/1) renames `--fail-on-leftover` to `--fail-on-found` in the argument parser only. With the `leftover` label, the [workflow](.github/workflows/leftover.yml) read this repository (without `benchmarks/`) and the diff in one request (33,820 tokens, 17 s of model time) and commented: README line 67 and two calls in `tests/test_cli.py` still use the old flag ([the comment](docs/example-pr-comment.md)). That workflow posts the comment only; the SARIF upload step of the example workflow has not been exercised here.

`--head` also replays history: if the checkout is not at `--head`, Leftover reviews `base...head` against the current checkout and says so. That is how the pytest example above asks what PR #9363 still left behind three days later.

**Time and size.** Measured over the 87 whole-repository benchmark requests (time of the successful request, reasoning `high`):

| Prompt tokens | Requests | Median time | 90th percentile | Median output tokens |
|---|---|---|---|---|
| up to 300K | 47 | 73 s | 251 s | 6,001 |
| 300K-700K | 11 | 81 s | 309 s | 5,890 |
| 700K-1.5M | 26 | 214 s | 522 s | 14,804 |
| 1.5M-3.0M | 3 | 390 s | 430 s | 25,068 |

<p>Table 4. Latency by request size</p>

The SubQ docs listed Savant 1.4 input and output as free when these runs were made (2026-12-14); check [current pricing](https://docs.subq.ai/using-the-api/models) before running it in CI. Leftover sends every tracked text file of the repository to the SubQ API, so use it only on code you are allowed to send there.

## Benchmarks

Two benchmarks built from real git history. In both, Leftover sees the diff and must name the places still to edit; the ground truth is what the maintainers actually changed. Every condition uses the same model (`subq-savant-1.4`, reasoning `high`), the same system prompt, the same JSON schema and the same verifier. **Only the context differs:**

- **Whole repository, one request**: every tracked text file plus the diff.
- **Diff + touched files**: the diff plus the complete current text of every file it touches (what a diff-aware reviewer sees).
- **Diff + BM25, ~25K tokens**: the diff plus the 24 repository chunks (about 4,000 characters each) that BM25 ranks highest for the diff and PR title, sized for a 32K-token model.
- **Diff + BM25, ~95K tokens**: the same with 100 chunks, sized for a 128K-token model.
- **Diff + grep of changed names, ~80K tokens**: what an agent with grep would read. Every identifier on an added or removed diff line (old names first, rarest first) is searched for as a whole word, and the 25 lines around each hit are included until about 340,000 characters.

A prediction counts only if it is `verified` (its quote exists in the named file and is not inside lines the diff already changed) and overlaps a ground-truth hunk within ±3 lines. "Precision" is a lower bound: a verified suggestion outside the ground truth may still be a real leftover. Whole-repository runs made 99 such suggestions; we reviewed 24 sampled at random: 12 are edits the change really needs, 2 optional, 1 unclear, 9 wrong, all 9 from one typing-config change ([review](benchmarks/extras-review.md)).

The whole-repository, diff-only and 25K-retrieval conditions were run twice on the follow-up set and the cross-file set (Savant samples at temperature 1); the 95K-retrieval and grep conditions once.

The model also rates each location (`confidence`, 0-1). Filtering on it trades recall for precision; measured over the whole-repository runs of both benchmarks (run 1, 87 cases):

| `--min-confidence` | Suggestions shown | Overlapping the ground truth | Precision (lower bound) | Cases with a hit | Ground-truth locations found |
|---|---|---|---|---|---|
| 0 (default) | 166 | 67 | 40% | 54 | 60 |
| 0.85 | 86 | 55 | 64% | 44 | 49 |
| 0.9 | 76 | 54 | 71% | 43 | 48 |

<p>Table 5. Confidence threshold and precision</p>

### Benchmark 1: real follow-up commits

Commits whose message says they finish an earlier PR ("Fix hook param name in nonpython example" after "Rename pathlib hook parameters", "Cleanup docstring leftover for #1183", "Remove support for Python 3.7 in tox.ini" after "drop support for python 3.7", ...). Mined with `python -m leftover.followups mine` and kept after reading each pair. The repository state is the parent of the follow-up commit; the change shown is the original PR's diff; the ground truth is every hunk of the follow-up commit.

19 PR/follow-up pairs from httpx, click, flask, pytest, black, uvicorn and aiohttp ([cases](benchmarks/followup/cases/), [run 1](benchmarks/followup/results/), [run 2](benchmarks/followup/results-run2/)):

| Context given to Savant | PRs with a hit, run 1 / run 2 | Mean recall per PR, run 1 / run 2 | Precision (lower bound), run 1 | Mean prompt tokens |
|---|---|---|---|---|
| Whole repository, one request | **8/19 / 8/19** | **27% / 28%** | 27% | 639,879 |
| Diff + touched files | 4/19 / 5/19 | 12% / 13% | 22% | 55,805 |
| Diff + BM25, ~25K tokens | 4/19 / 5/19 | 12% / 14% | 21% | 29,258 |
| Diff + BM25, ~95K tokens | 5/19 / – | 17% / – | 29% | 100,616 |
| Diff + grep of changed names | 6/19 / – | 17% / – | 24% | 85,799 |

<p>Table 6. Real follow-up commits</p>

Location-level recall is low for every condition (10 of 153 locations at best) because two follow-ups are large sweeps (70 and 35 hunks, e.g. "Replace remaining occurrences of dispatch with transport"); per-PR numbers are the fairer view. Where the forgotten edit is in a file the original diff never touched, run 1 found 6 of 23 with the whole repository, 0 with diff-only, 1 and 3 with the two BM25 budgets and 3 with grep.

### Benchmark 2: held-out hunks of real commits

Random recent multi-file commits (2-10 files, 3-20 hunks) from httpx, click, flask, starlette, typer, rich, FastAPI and pydantic. One or two hunks are removed and the rest is applied to the parent commit, which yields a realistic half-finished change (47 cases). A second set of 21 cross-file cases (`-x`) removes every hunk of one file, so the diff never touches the file that still needs editing. Built with `python -m leftover.holdout build` (fixed seeds, corpus heads in `benchmarks/corpora.txt`).

| Context given to Savant | All 68: mean recall per change | All 68: changes with a hit | 47 random | 21 cross-file, run 1 / run 2 | Precision (lower bound), all 68 | Mean prompt tokens |
|---|---|---|---|---|---|---|
| Whole repository, one request | **58%** | **46/68** | **54%** | **66% / 61%** | 44% | 569,480 |
| Diff + touched files | 35% | 27/68 | 47% | 10% / 14% | 64% | 16,903 |
| Diff + BM25, ~25K tokens | 45% | 38/68 | 46% | 44% / 42% | 55% | 23,524 |
| Diff + BM25, ~95K tokens | 54% | 43/68 | 53% | 56% / – | 44% | 91,702 |
| Diff + grep of changed names | 48% | 40/68 | 46% | 54% / – | 60% | 74,722 |

<p>Table 7. Held-out hunks (mean recall per change unless stated)</p>

When the missing edit sits in a file the diff already shows, the smaller contexts are as good (diff-only finds 24 of 40 such locations, whole repository 21) and more precise; whole-repository runs suggest more extra locations. With a 95K-token budget, BM25 comes close on the random set; the gap that remains is in edits outside the diff's files (whole repository 29 of 54, BM25 ~95K 25, grep 23, BM25 ~25K 20, diff-only 6).

| Prompt tokens of the whole-repository request | Cases | Whole repository | Diff + touched files | BM25 ~25K | BM25 ~95K | grep |
|---|---|---|---|---|---|---|
| under 300K | 47 | **33** | 22 | 31 | 31 | 30 |
| 300K-1M | 17 | **10** | 4 | 3 | 5 | 7 |
| 1M-3M | 23 | 11 | 5 | 8 | **12** | 9 |

<p>Table 8. Cases with a hit by repository size, both benchmarks, run 1</p>

The advantage is largest for repositories of 300K-1M tokens. Above 1M tokens (pytest and pydantic cases) the whole-repository request is no better than a 95K retrieval budget in this sample.

**Paired over all 87 cases** (both benchmarks, run 1; a case counts when a condition finds at least one ground-truth location; exact two-sided sign test on the discordant cases):

| Whole repository vs. | Only the whole repository found it | Only the other condition found it | p |
|---|---|---|---|
| Diff + touched files | 28 | 5 | < 0.001 |
| Diff + BM25, ~25K tokens | 18 | 6 | 0.02 |
| Diff + grep of changed names | 12 | 4 | 0.08 |
| Diff + BM25, ~95K tokens | 11 | 5 | 0.21 |

<p>Table 9. Paired comparison by case</p>

The whole repository beats diff-only and 32K-style retrieval clearly. Against a grep agent or a 128K retrieval budget it wins about twice as often as it loses, but with 87 cases that difference is not statistically established.

### What retrieval misses

Cases where the whole-repository request found an edit the maintainers made and all four reduced contexts missed it (run 1; listed as `full_only` in [`benchmarks/followup/summary.json`](benchmarks/followup/summary.json) and [`benchmarks/holdout-summary.json`](benchmarks/holdout-summary.json)):

| Change | What Leftover pointed at | Was that file in the reduced contexts? |
|---|---|---|
| black #1040 "Don't break long lines when `type: ignore` is present" | Test fixture `tests/data/comments2.py:238` whose expected output changes; fixed in #1059 "Fix missed cases in the `# type: ignore` logic" | Retrieved by both BM25 budgets and by grep, not flagged |
| httpx #1246 "Event hooks" (cross-file case) | `tests/client/test_properties.py:51`: the new `event_hooks` property is never exercised | In none of them |
| typer "Ensure that an envvar set for a `typer.Option` list is split on whitespace" (cross-file case) | `tests/test_others.py:337`: no test drives the new list-envvar path | Only in BM25 ~95K, not flagged |
| click "Implement Unix line endings for shell completion output" | `tests/test_shell_completion.py:371` asserts on `result.output`, which normalises CRLF, so it cannot catch the regression | In all of them (a touched file), not flagged |

<p>Table 10. Edits found only with the whole repository in context</p>

Two more follow-up cases were missed by diff-only and both BM25 budgets but found by grep as well as by the whole repository: pytest #9363 (the example plugin above) and pytest #7438, whose removed `_pytest._code.compile` alias was still called in `doc/en/example/assertion/failure_demo.py`. Grep finds leftovers that still contain the old name. It cannot reach places that share no name with the diff, such as the untested `event_hooks` property, and having the right file in context is not enough on its own, as the black fixture and the CRLF test show.

Retrieval wins too: in 11 of the 68 held-out changes and 1 of the 19 follow-ups a reduced context found an edit the whole-repository request missed (for example flask "Preserve HttpOnly flag when deleting session cookie" and starlette "Ignore malformed `Host` header"). All cases are listed in `per_case` of the summary files.

### Reproduce

```bash
git clone https://github.com/encode/httpx corpora/httpx   # see benchmarks/corpora.txt for all repositories and heads
python -m leftover.holdout build corpora/httpx --cases 7 --scan 600 --work cases/       # seed 11
python -m leftover.holdout build corpora/httpx --cases 3 --scan 800 --seed 23 --cross-file --work cases-x/
python -m leftover.followups build corpora/pytest 3a479db1 a335ade1 --work followup/
python -m leftover.holdout run cases/ --out results/ --strategies full,diff_only,bm25,bm25_128k,grep
python -m leftover.holdout summarize cases/:results/ --strategies full,diff_only,bm25,bm25_128k,grep --markdown table.md
```

All cases, model answers, scores and the `usage` of every request are in [`benchmarks/`](benchmarks/).

### Limits

- Two runs at most per condition; individual cases flip between runs (the per-set totals above moved by 0-2 cases).
- Held-out hunks are sometimes inferable from the rest of the diff (a renamed name, a repeated pattern), and popular repositories are partly memorised by the model, which helps the reduced-context conditions too.
- Follow-up pairs were selected by reading commit messages; a follow-up commit can contain edits unrelated to the original PR, which lowers every condition's recall equally.
- When the same quote occurs more than once in a file, the reported line is its first occurrence.

## Appendix: `leftover audit` on real repositories

`leftover audit` uses the same packer and verifier to find documentation that contradicts the implementation. One request per repository, every finding verified on disk; the reports link each quote to the exact lines on GitHub.

| Repository (commit) | Prompt tokens | Time | Verified findings | Example |
|---|---|---|---|---|
| [encode/httpx](benchmarks/audit/httpx/report.md) (`e347fb5`) | 270,131 | 413 s | 9 | README says "HTTPX requires Python 3.9+" while `pyproject.toml` has `requires-python = ">=3.10"`; docs show `httpx.Mounts(...)`, a class the package does not have |
| [pallets/click](benchmarks/audit/click/report.md) (`656c391`) | 349,282 | 850 s | 7 | Docs still describe the argument parser as optparse-based; locale docs promise a `RuntimeError` the code no longer raises |
| [fastapi/fastapi](benchmarks/audit/fastapi/report.md) (`a11076c`, English docs) | 1,259,981 | 842 s | 2 | The versions guide says any Pydantic above 1.0.0 works, while `pyproject.toml` requires `pydantic>=2.9.0` |

<p>Table 11. Whole-repository audits. Findings are model output checked for quote existence, not confirmed by the maintainers.</p>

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

<p>Table 12. Related projects. No code from these projects is used.</p>

## Credits and licenses

Leftover is MIT-licensed. Runtime dependencies: [openai-python](https://github.com/openai/openai-python) (Apache-2.0) as the client for the SubQ API, [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) (MIT) for fuzzy quote matching. The BM25 baseline, packer, verifier and benchmark generators are written for this project. Benchmark cases are derived from the public git history of the repositories listed in [`benchmarks/corpora.txt`](benchmarks/corpora.txt), each under its own license; only commit identifiers, diffs and line ranges are stored here.
