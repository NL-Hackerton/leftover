# Documentation drift report: httpx

- Files in context: 98 (30 documentation)
- Prompt tokens (one request): 270131
- Model: subq-savant-1.4 · 412.87s

## D001 [verified] README advertises Python 3.9+ while packaging requires 3.10+

- Category: version · Severity: high
- Documentation: `README.md:104`
  > HTTPX requires Python 3.9+.
- Implementation: `pyproject.toml:9`
  ```
  requires-python = ">=3.10"
  ```
- Why: README claims Python 3.9+ support, but the packaging metadata requires Python >=3.10 (and docs/index.md repeats the 3.9+ claim).
- Fix: Update the documented minimum Python version to 3.10+ (in README.md and docs/index.md).

## D002 [verified] Response.next()/anext() documented but no longer exist

- Category: renamed_or_removed · Severity: medium
- Documentation: `docs/api.md:81`
  > * `def .next()` - **Response**
- Implementation: `httpx/_models.py:538`
  ```
  self.next_request: Request | None = None
  ```
- Why: The API reference lists Response.next()/anext() methods, but responses only expose the next_request attribute; the methods were removed.
- Fix: Replace `.next()`/`.anext()` with the `next_request` attribute in docs/api.md.

## D003 [verified] Docs use nonexistent httpx.Mounts class

- Category: renamed_or_removed · Severity: medium
- Documentation: `docs/advanced/transports.md:190`
  > transport = httpx.Mounts({
- Implementation: `httpx/_transports/__init__.py:7`
  ```
  __all__ = [
    "ASGITransport",
    "AsyncBaseTransport",
    "BaseTransport",
    "AsyncHTTPTransport",
    "HTTPTransport",
    "MockTransport",
    "WSGITransport",
]
  ```
- Why: The docs show constructing httpx.Mounts, but no Mounts class exists in the package; mounts are passed as a plain mapping of URL patterns to transports.
- Fix: Replace the `httpx.Mounts(...)` example with a plain dict passed as `mounts=...` to the client.

## D004 [verified] Mounting example uses the old low-level handle_request signature

- Category: signature · Severity: medium
- Documentation: `docs/advanced/transports.md:285`
  > def handle_request(self, method, url, headers, stream, extensions):
- Implementation: `httpx/_transports/base.py:26`
  ```
  def handle_request(self, request: Request) -> Response:
  ```
- Why: The mounting-transports example implements the obsolete transport signature taking method/url/headers/stream/extensions and returning a tuple; the current Transport API takes a single Request and returns a Response.
- Fix: Rewrite the example to subclass BaseTransport and implement handle_request(self, request) returning httpx.Response.

## D005 [verified] Troubleshooting guide says HTTPS proxies are unsupported

- Category: behavior · Severity: medium
- Documentation: `docs/troubleshooting.md:63`
  > HTTPX does not properly support HTTPS proxies at this time.
- Implementation: `httpx/_transports/default.py:168`
  ```
  elif proxy.url.scheme in ("http", "https"):
            self._pool = httpcore.HTTPProxy(
  ```
- Why: The troubleshooting page says HTTPS proxies are unsupported, but the transports handle the https proxy scheme (with proxy_ssl_context) and Proxy accepts https URLs.
- Fix: Update the troubleshooting page to reflect current HTTPS proxy support (via `proxy=` and `Proxy(ssl_context=...)`).

## D006 [verified] Compatibility guide describes charset_normalizer auto-detection that isn't implemented

- Category: behavior · Severity: medium
- Documentation: `docs/compatibility.md:101`
  > HTTPX makes a guess at the encoding to use for decoding the response using `charset_normalizer`.
- Implementation: `httpx/_models.py:529`
  ```
  default_encoding: str | typing.Callable[[bytes], str] = "utf-8",
  ```
- Why: The compatibility guide claims charset_normalizer-based detection, but the implementation defaults to utf-8 and only auto-detects when a callable is supplied as default_encoding; charset_normalizer is not a dependency or import.
- Fix: Describe the actual default (utf-8) and note that auto-detection requires passing a callable (e.g. chardet) as default_encoding.

## D007 [verified] URL class docstring expects a leading '?' in .query

- Category: renamed_or_removed · Severity: low
- Documentation: `httpx/_urls.py:28`
  > assert url.query == b"?search=ab"
- Implementation: `httpx/_urls.py:271`
  ```
  query = self._uri_reference.query or ""
        return query.encode("ascii")
  ```
- Why: The URL class docstring example expects the query to include the leading '?', but URL.query returns the raw query without the leading '?' (as its own docstring states).
- Fix: Fix the class docstring example to `assert url.query == b"search=ab"`.

## D008 [verified] Transport docstring example passes a tuple as the request URL

- Category: example · Severity: low
- Documentation: `httpx/_transports/base.py:45`
  > url=(b"https", b"www.example.com", 443, b"/"),
- Implementation: `httpx/_urls.py:122`
  ```
  "Invalid type for url.  Expected str or httpx.URL,"
  ```
- Why: The BaseTransport.handle_request docstring example constructs a Request with a tuple URL, but URL() only accepts a string or httpx.URL and raises TypeError otherwise; the example cannot run.
- Fix: Update the docstring example to build the request with a URL string (e.g. "https://www.example.com/").

## D009 [verified] Multipart docs cap file tuples at 3 elements while code supports 4

- Category: behavior · Severity: low
- Documentation: `docs/advanced/clients.md:286`
  > More specifically, if a tuple is used as a value, it must have between 2 and 3 elements:
- Implementation: `httpx/_multipart.py:143`
  ```
  filename, fileobj, content_type, headers = value  # type: ignore
  ```
- Why: The multipart docs say a file tuple must have 2-3 elements, but FileField also accepts a 4-element tuple (filename, file, content type, headers), as exercised by the test suite.
- Fix: Document the optional 4th element (per-file headers) for multipart file tuples.
