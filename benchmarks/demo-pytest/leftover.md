### Leftover: places this change still has to touch

Intent: The change renames hook parameters fspath/startpath to collection_path/file_path/module_path/start_path across hookspec, compat proxy, and internal callers. Remaining locations still using the old names break hook validation or documentation consistency.

Read the whole repository with the change in one SubQ Savant request (974,865 tokens, 287s).

- **`doc/en/example/nonpython/conftest.py:5`** (docs) Implements pytest_collect_file with the removed fspath parameter; must use file_path (and update its body) to remain valid after the rename.
  ```
  def pytest_collect_file(parent, fspath):
      if fspath.suffix == ".yaml" and fspath.name.startswith("test"):
          return YamlFile.from_parent(parent, path=fspath)
  ```
  Suggested: Rename the parameter to file_path and update body references.
- **`src/_pytest/hookspec.py:357`** (docs) Stale hook documentation: after this change the new parameter is module_path, not fspath; the docstring now refers to a parameter that no longer exists.
  ```
  The ``path`` parameter has been deprecated in favor of ``fspath``.
  ```
  Suggested: Refer to module_path instead of fspath.
