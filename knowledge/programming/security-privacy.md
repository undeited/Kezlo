# Secure Programming and Privacy

## Security mindset
Treat all input from users, browsers, files, databases, plugins, and networks as untrusted. Validate input according to its intended type and range. Encode output for its destination context. Apply least privilege, safe defaults, and defense in depth.

## Passwords and authentication
Never store plaintext passwords or reversible password encryption. Use a dedicated password-hashing function such as Argon2id, scrypt, or bcrypt with appropriate parameters and unique salts. Use established authentication libraries when available. Add rate limits, account recovery safeguards, secure session handling, and multi-factor authentication where appropriate.

## Injection prevention
Use parameterized SQL statements rather than string concatenation. Escape HTML according to context and prefer safe DOM APIs such as `textContent`. Avoid shell command construction from untrusted strings; use argument arrays and allowlists. Validate file paths and ensure resolved paths remain inside intended directories.

## Web security
HTTPS protects data in transit. Cookies for sessions should generally use `Secure`, `HttpOnly`, and an appropriate `SameSite` policy. Protect state-changing requests against CSRF. Use a Content Security Policy where practical. Restrict CORS to trusted origins. Do not expose internal error traces to untrusted clients.

## Server-side request forgery
When a server fetches a user-supplied URL, restrict schemes, resolve and reject loopback/private/link-local/multicast/reserved addresses, re-check every redirect, set timeouts, limit response sizes, and preferably allowlist destinations. DNS rebinding and redirects require careful treatment.

## Secrets
Load secrets from environment variables or a secret manager. Do not put secrets in frontend JavaScript, source control, logs, crash reports, or distributable archives. Rotate secrets after accidental exposure.

## File upload safety
Limit upload size and allowed file types; do not trust the filename or Content-Type header. Store uploads outside executable web roots, generate server-side names, and scan where appropriate. Prevent path traversal and verify file contents.

## Dependency hygiene
Use maintained dependencies, pin and review versions, scan for known vulnerabilities, and remove unused packages. Keep a software bill of materials for production systems. Apply updates deliberately and test them.

## Privacy principles
Collect only data needed for a stated purpose. Explain retention and sharing. Restrict access and delete data when it is no longer needed. Avoid logging sensitive content. Provide users with meaningful controls and do not claim data is anonymous unless re-identification risk has been assessed.

## Secure code review checklist
Check authentication, authorization, input validation, output encoding, secrets, file access, network destinations, error handling, dependency versions, logging, rate limiting, and tests for abuse cases. Security review should be part of design and development, not a final patch.
