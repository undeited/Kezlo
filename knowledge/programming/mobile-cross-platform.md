# Mobile and Cross-Platform App Development

## Platform constraints
Mobile apps operate under battery, memory, network, screen-size, background-execution, and permission constraints. Apps should remain usable when connectivity is absent or unreliable. Do not assume a process will remain alive indefinitely in the background.

## User interface
Use platform navigation, safe areas, accessibility labels, scalable text, dynamic layouts, and platform conventions. Keep touch targets comfortable and provide feedback for long-running work. Respect system dark mode and reduced-motion settings.

## Application state
Separate view state, domain state, and persisted state. Make loading, empty, error, and offline states explicit. Save important progress at appropriate lifecycle points rather than relying only on an in-memory view.

## Permissions and privacy
Ask for permissions only when a feature needs them and explain why. Provide a useful experience when users decline. Store credentials in the platform's secure storage facility. Minimize collection and retention of personal data.

## Networking
Use asynchronous networking with timeouts and cancellation. Validate server responses. Retry transient failures carefully and do not retry non-idempotent writes blindly. Consider caching and synchronization conflicts for offline-first applications.

## Testing
Test different screen sizes, OS versions, accessibility settings, permission states, network conditions, and lifecycle interruptions. Use simulators or emulators for broad checks and real devices for hardware-sensitive behavior.
