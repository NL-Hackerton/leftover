# Review of verified suggestions outside the ground truth

The benchmarks count a suggestion as correct only when it overlaps a ground-truth hunk. Whole-repository runs made 99 verified suggestions that do not; 24 of them were reviewed against the change and the repository (random sample, seed 5, drawn before one re-run case added 3 more). Labels:

- **valid**: the change really should touch this place too (the maintainers did not, or did it in a commit outside the ground truth, such as a changelog entry);
- **optional**: a reasonable improvement, not required;
- **wrong**: not needed;
- **unclear**: could not be decided without running the project's tooling.

| Change | Suggested location | Label | Note |
|---|---|---|---|
| rich "Various docstring fixes" | `rich/text.py:377` "Meta data" wording left in `Text.assemble` | valid | The change standardises "meta data" to "metadata" in neighbouring docstrings |
| flask "Preserve HttpOnly flag when deleting session cookie" | `docs/config.rst:219` | optional | Suggests documenting the deletion behaviour |
| flask "Preserve HttpOnly flag when deleting session cookie" | `tests/test_basic.py:347` | valid | The existing deletion test does not assert the HttpOnly flag |
| httpx "Typing: enable strict_equality" | 9 test assertions comparing `URL`/`Headers` with `str`/`dict` | wrong (9) | `URL` and `Headers` define `__eq__`, and mypy's `strict_equality` does not flag classes with a custom `__eq__` |
| httpx "is_informational / is_success / ..." | `docs/exceptions.md:17` says `raise_for_status()` raises on 4xx and 5xx only | valid | The change makes it raise for any non-2xx response |
| httpx "is_informational / is_success / ..." | `docs/api.md:64` lists `.is_redirect` but not the new helpers | valid | API reference missing the new properties |
| starlette "Implement `identity` on `SimpleUser`..." | `docs/authentication.md:60` "provides two properties" | valid | A third property now exists |
| starlette "Include Python 3.14 to the pipeline" | `pyproject.toml:25` classifiers stop at 3.13 | valid | Metadata does not advertise the newly tested version |
| rich "don't strip whitespace when soft_wrap is True" | `CHANGELOG.md:8` | valid | Changelog hunks are excluded from the ground truth by design |
| flask PR #1671 (JSON top-level arrays) | `docs/security.rst:93` label `json-security` vs new references to `json_security` | valid | The new cross-references would not resolve |
| httpx PR #804 (httpcore interface) | `docs/environment_variables.md:43` trace output names removed `httpx._dispatch` modules | valid | Stale documentation example |
| pytest PR #9363 (rename hook parameters) | `src/_pytest/hookspec.py:357` docstring still points to `fspath` | valid | New parameter is `module_path` |
| pytest PR #9309 (deprecations become errors) | `testing/deprecated_test.py:75` | unclear | Depends on the warning filter in effect for that test |
| pytest "Allow int for truncation_limit_*" | `doc/en/reference/reference.rst:2674` | optional | Suggests a `versionchanged` note |
| click PR #2588 (drop Python 3.7) | `requirements/tests37.txt:1` lock file for the removed environment | valid | Stale 3.7-only pins |
| click "Implement Unix line endings for shell completion output" | `tests/test_shell_completion.py:351` asserts on `result.output`, which normalises CRLF | valid | The test cannot catch the regression the change fixes |

<p>Table 1. 24 sampled suggestions: 12 valid, 2 optional, 1 unclear, 9 wrong (all 9 from one change)</p>
