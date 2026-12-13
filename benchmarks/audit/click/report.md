# Documentation drift report: click

- Files in context: 169 (55 documentation)
- Prompt tokens (one request): 349282
- Model: subq-savant-1.4 · 850.02s

## D001 [verified] Click's argument parser is described as optparse-based

- Category: renamed_or_removed · Severity: medium
- Documentation: `docs/why.md:37`
  > Click is internally based on `optparse` instead of `argparse`.
- Implementation: `src/click/core.py:1593`
  ```
  # Treat tokens as a stack, with the first token at the top.
        tokens = list(reversed(args))

        while tokens:
            token = tokens.pop()
  ```
- Why: The documentation says Click's parser is internally based on optparse, but the shipped implementation has its own token scanner and no longer uses the old optparse-derived parser.
- Fix: Replace the optparse-based explanation with a description of Click's own parser.

## D002 [verified] Locale documentation promises a RuntimeError that the implementation no longer raises

- Category: behavior · Severity: medium
- Documentation: `docs/unicode-support.md:60`
  > If Click encounters such an environment it will prevent further execution to force you to set a locale.
- Implementation: `src/click/_compat.py:53`
  ```
  rv = getattr(stream, "encoding", None) or sys.getdefaultencoding()
    if is_ascii_encoding(rv):
        return "utf-8"
  ```
- Why: The docs say Click aborts on an ASCII-configured environment, but the implementation handles an ASCII stream encoding by falling back to UTF-8 instead of preventing execution.
- Fix: Remove the RuntimeError description and document the UTF-8 fallback behavior.

## D004 [verified] Shell completion source variable is documented as foo_bar but implemented as prog_name

- Category: renamed_or_removed · Severity: medium
- Documentation: `docs/shell-completion.md:212`
  > `foo_bar` - The name of the executable being completed.
- Implementation: `src/click/shell_completion.py:335`
  ```
  "prog_name": self.prog_name,
  ```
- Why: The source template documentation lists foo_bar, but ShellComplete.source_vars provides prog_name; custom templates using foo_bar would fail formatting.
- Fix: Rename the documented template variable to prog_name, or add a foo_bar key to source_vars.

## D005 [verified] Multi-character short option names are documented as unsupported although the parser accepts them

- Category: behavior · Severity: medium
- Documentation: `docs/options.md:272`
  > Multi-character short option names are not supported. An argument like `-dbg` is interpreted as the combination of `-d`, `-b`, and `-g`, so Click reports `No such option: -d` if `-d` is not declared.
- Implementation: `src/click/core.py:1522`
  ```
  # --a is a long opt, -ab is a long opt with a short prefix
                        opt_prefixes.add(prefix)
                        long_opts[name] = param
  ```
- Why: The parser explicitly treats a declared token like -ab as a long option with a short prefix, so a declared multi-character short option is matched as a whole before short-option bundling is attempted.
- Fix: Document that declared multi-character short options are supported, and describe bundling only for undeclared combinations.

## D006 [verified] Boolean environment variables are documented as deactivating on unrecognized values, but they fail conversion

- Category: behavior · Severity: medium
- Documentation: `docs/options.md:707`
  > Any other value is interpreted as deactivating the flag
- Implementation: `src/click/types.py:844`
  ```
  normalized = self.str_to_bool(value)
        if normalized is None:
            self.fail(
  ```
- Why: For boolean flags, the environment-variable value is passed through to BoolParamType.convert; an unrecognized value is not treated as false, it raises a BadParameter instead.
- Fix: Document that unrecognized boolean environment values are rejected, or change the implementation to deactivate the flag.

## D007 [verified] default_map is documented as suppressing prompting, but it still prompts

- Category: behavior · Severity: medium
- Documentation: `docs/prompts.md:130`
  > However, this overrides the prompting mechanism, so that the user does not get the
option to change the value interactively.
- Implementation: `src/click/core.py:4218`
  ```
  elif (
            (value is UNSET or source >= ParameterSource.DEFAULT_MAP)
            and self.prompt is not None
            and (self.required or self.prompt_required)
            and not ctx.resilient_parsing
        ):
            value = self.prompt_for_value(ctx)
  ```
- Why: A value from default_map has ParameterSource.DEFAULT_MAP, which satisfies the prompt condition; the user is still prompted, with the mapped value as the default. Only environment-sourced values suppress the prompt.
- Fix: Clarify that environment variables suppress prompting while default_map still prompts, or change the source check.

## D003 [verified] FileError documentation names the removed FileType class

- Category: renamed_or_removed · Severity: low
- Documentation: `docs/exceptions.md:109`
  > {exc}`FileError` this is an error that is raised by the
  {class}`FileType` if Click encounters issues opening the file.
- Implementation: `src/click/types.py:886`
  ```
  class File(ParamType[t.IO[t.Any]]):
  ```
- Why: The documented class name FileType does not exist; the file-opening parameter type is implemented as File.
- Fix: Change {class}`FileType` to {class}`File`.
