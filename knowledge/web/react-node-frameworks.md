# React, Node.js, and Web Application Frameworks

## React concepts
React builds interfaces from components. Props pass data into components; state stores information that changes. Render should be pure: it describes what the UI looks like for the current props and state. Use keys for stable list identity. Keep state as close as practical to the components that need it.

## Effects
Effects synchronize components with external systems such as subscriptions, timers, and browser APIs. Do not use effects for values that can be calculated during render. Include every reactive dependency. Clean up subscriptions and timers. Avoid stale closures by understanding dependency rules.

## Forms and state
Controlled inputs receive value and onChange; uncontrolled inputs keep their own DOM state. Validate user input at the boundary and show accessible errors. Keep server state distinct from local UI state when that improves clarity.

## Node.js
Node.js runs JavaScript on the server. It has asynchronous I/O, streams, buffers, events, and a package ecosystem. Avoid blocking the event loop with long synchronous operations. Use streams for large inputs and outputs. Handle process shutdown and unhandled errors deliberately.

## Express-style backend flow
A middleware pipeline can handle request parsing, authentication, validation, route logic, and error handling. Validate route parameters and body data. Centralize error responses. Set request size limits and timeouts. Do not assume a request body is trustworthy because it is JSON.

## Framework selection
Choose based on project constraints, ecosystem maturity, deployment requirements, accessibility, performance, maintainability, and team experience. Framework APIs change; check the official documentation for version-specific syntax rather than relying on memory alone.

## Frontend quality
Use semantic HTML, keyboard navigation, focus management for dialogs, responsive layouts, reduced-motion preferences, and clear loading/error/empty states. Measure performance before optimizing and avoid unnecessary dependencies.
