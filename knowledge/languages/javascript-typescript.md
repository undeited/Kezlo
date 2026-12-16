# JavaScript and TypeScript Guide

## JavaScript essentials
JavaScript is dynamically typed and uses lexical scope. `const` prevents reassignment of a binding, not mutation of an object. Use `let` for bindings that change and avoid `var` in modern code. Prefer strict equality (`===`) and explicit conversions.

## Functions and objects
Functions are first-class values. Arrow functions capture the surrounding `this`; regular methods have their own call-time `this`. Objects store properties, while arrays are ordered collections. Use `Map` and `Set` when their semantics fit better than plain objects and arrays.

## Asynchronous JavaScript
Promises represent future results. `async` functions return promises, and `await` pauses that async function until a promise settles. Handle errors with `try/catch` and make cancellation or timeout behavior explicit.
```javascript
async function loadJson(url, signal) {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json();
}
```

## DOM safety
Use `textContent` for plain text. Do not place untrusted strings in `innerHTML`. Register event listeners with `addEventListener`, and remove listeners or abort requests when components are disposed. Avoid relying on global variables for application state.

## Modules
Use ES modules with `export` and `import`. Keep modules focused. Avoid circular imports. In Node.js, understand the project's module mode and file extensions.

## TypeScript
TypeScript adds static type checking and compiles to JavaScript. Prefer explicit interfaces or type aliases for public shapes. Use generics for reusable algorithms. Avoid `any`; use `unknown` and narrow the value. Types disappear at runtime, so validate untrusted JSON separately.
```typescript
interface User {
  id: string;
  displayName: string;
  email?: string;
}

function getDisplayName(user: User): string {
  return user.displayName.trim();
}
```

## Tooling
Node.js runs JavaScript outside browsers. npm, pnpm, and yarn manage packages. ESLint detects common errors; Prettier formats code. Use a lockfile and scripts in `package.json`. For browser projects, test in real target browsers and inspect network requests and console errors.

## Common pitfalls
Do not assume an asynchronous operation has finished without awaiting it. Avoid mutating shared arrays or objects unexpectedly. Use `===` instead of loose equality in most application code. Validate numbers because `NaN` is still of type `number`. Watch for time-zone and daylight-saving behavior when handling dates.
