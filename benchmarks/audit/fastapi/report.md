# Documentation drift report: fastapi

- Files in context: 996 (197 documentation)
- Prompt tokens (one request): 1259981
- Model: subq-savant-1.4 · 842.05s

## D001 [verified] Pydantic v1 is documented as supported although Pydantic v2.9+ is required

- Category: version · Severity: medium
- Documentation: `docs/en/docs/deployment/versions.md:85`
  > new versions of Pydantic (above `1.0.0`) are always compatible with FastAPI.
- Implementation: `pyproject.toml:44`
  ```
  dependencies = [
    "starlette>=1.6.0",
    "anyio>=4.1.0",
    "pydantic>=2.9.0",
  ```
- Why: The versions guide tells users that any Pydantic version above 1.0.0 is compatible with FastAPI and can be pinned, and it shows `pydantic>=2.7.0,<3.0.0` as an example pin. The project metadata requires Pydantic v2 with a minimum of 2.9.0, so neither a Pydantic v1 pin nor the 2.7.0 example is supported.
- Fix: Document that FastAPI requires Pydantic v2 (>= 2.9.0) and update the example pin to `pydantic>=2.9.0,<3.0.0`.

## D002 [verified] Docs claim `response_model=PlaneItem | CarItem` raises an error, but `|` unions are supported

- Category: example · Severity: low
- Documentation: `docs/en/docs/tutorial/extra-models.md:187`
  > we would get an error, because Python would try to perform an **invalid operation** between `PlaneItem` and `CarItem`
- Implementation: `tests/test_response_model_as_return_annotation.py:216`
  ```
  "/response_model_union-no_annotation-return_model1",
    response_model=User | Item,
  ```
- Why: The tutorial says that using a PEP 604 union as a value, `response_model=PlaneItem | CarItem`, would raise an error. FastAPI requires Python >= 3.11, where `A | B` on classes produces `types.UnionType`, FastAPI handles that type (see `fastapi/types.py` and `fastapi/_compat/shared.py`), and the test suite passes `response_model=User | Item`. A similar statement appears in docs/en/docs/advanced/advanced-python-types.md.
- Fix: Remove the claim that `response_model=PlaneItem | CarItem` errors, or note that the vertical bar works on Python 3.10+ and `Union` is only needed for older Python versions.
