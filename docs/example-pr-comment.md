<!-- leftover -->
### Leftover: places this change still has to touch

Intent: Rename the `pr` subcommand's CI exit flag from `--fail-on-leftover` to `--fail-on-found` (parser, handler and help text), so every user of the old flag name must be updated.

Read the whole repository with the change in one SubQ Savant request (33,820 tokens, 17s).

- **[`README.md:67`](https://github.com/NL-Hackerton/leftover/blob/354c53661a984617f3ddb870c8d3c10a142051fc/README.md#L67-L67)** (docs) The command table still documents the old flag name; after the rename, `--fail-on-leftover` is rejected by argparse.
  ```
  | `leftover pr <repo> --base <rev> [--head <rev>]` | What the change still has to touch. The change is `base...head`, or everything since the branch left `base` up to the working tree. `--source-url` links locations, `--fail-on-leftover` exits 1 for CI. |
  ```
  Suggested: Replace `--fail-on-leftover` with `--fail-on-found` in the `leftover pr` row.
- **[`tests/test_cli.py:47`](https://github.com/NL-Hackerton/leftover/blob/354c53661a984617f3ddb870c8d3c10a142051fc/tests/test_cli.py#L47-L47)** (tests) This test invokes the CLI with the removed option, so it will fail with an unrecognized-argument error instead of exercising the verified-location exit code.
  ```
      code = cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--fail-on-leftover"])
  ```
  Suggested: Pass `--fail-on-found` instead of `--fail-on-leftover`.
- **[`tests/test_cli.py:65`](https://github.com/NL-Hackerton/leftover/blob/354c53661a984617f3ddb870c8d3c10a142051fc/tests/test_cli.py#L65-L65)** (tests) The empty-diff test also uses the old flag; after the rename argparse exits before the code under test runs.
  ```
      assert cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--fail-on-leftover"]) == 0
  ```
  Suggested: Pass `--fail-on-found` instead of `--fail-on-leftover`.

