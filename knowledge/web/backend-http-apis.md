# Backend Development, HTTP, and API Design

## HTTP basics
HTTP is a request-response protocol. A request contains a method, target, headers, and sometimes a body. A response contains a status code, headers, and sometimes a body. Common methods include GET for retrieval, POST for processing or creation, PUT for replacement, PATCH for partial updates, and DELETE for removal.

## Status codes
2xx indicates success, 3xx redirection, 4xx client-side problems, and 5xx server-side failures. Common examples: 200 OK, 201 Created, 204 No Content, 400 Bad Request, 401 Unauthorized (not authenticated), 403 Forbidden (not allowed), 404 Not Found, 409 Conflict, 422 Unprocessable Content, 429 Too Many Requests, 500 Internal Server Error, and 503 Service Unavailable.

## API design checklist
Use clear resource names, consistent JSON shapes, explicit validation, predictable pagination, stable error payloads, timeouts, rate limits, request-size limits, and versioning where necessary. Document authentication and authorization separately. Do not expose stack traces or internal configuration.

## REST concepts
REST uses resources and uniform interfaces. A resource has a URI and representations such as JSON. A practical REST service should preserve HTTP method semantics, use appropriate status codes, and make retry behavior predictable. Not every JSON endpoint is strictly REST; consistency matters more than labels.

## JSON handling
Parse JSON with a real parser and validate the resulting types and fields. JSON syntax validity does not mean the data is trustworthy. Reject unexpected fields where appropriate, limit nesting and size, and encode JSON with a library rather than hand-building strings.

## Request validation
Validate length, range, format, authorization, and business rules on the server even when the browser validates too. Return actionable client errors. Do not echo secrets or sensitive submitted values.

## Reliability
Use request timeouts, bounded retries with backoff for transient failures, idempotency keys for retried writes, and circuit breakers only when their complexity is justified. Keep blocking work out of event-loop threads. Log request identifiers and response status.

## Minimal Python HTTP handler example
```python
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        body = json.dumps({"status": "ok"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
```

This example is for local learning, not a complete production server. Production services also need authentication, TLS termination, logging, limits, and careful concurrency management.
