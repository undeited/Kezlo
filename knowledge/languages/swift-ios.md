# Swift and iOS Development

## Swift overview
Swift is a compiled, strongly typed language used for Apple platforms. It emphasizes value types, optionals, protocols, generics, and memory safety. Common value types include `struct`, `enum`, and tuples; `class` provides reference semantics and inheritance.

## Optionals
An optional represents either a value or no value. Prefer `if let`, `guard let`, nil coalescing (`??`), or optional chaining. Avoid force unwrap (`!`) unless the invariant is genuinely guaranteed.
```swift
func greeting(for name: String?) -> String {
    guard let name, !name.isEmpty else {
        return "Hello!"
    }
    return "Hello, \(name)!"
}
```

## Protocol-oriented design
Protocols describe behavior. Extensions can provide default implementations. Use generics and protocol constraints to write reusable code without unnecessary inheritance.

## Concurrency
Use `async` and `await` for asynchronous work. Use `Task` to start a task and cancellation checks for cancellable work. `@MainActor` is appropriate for UI-bound state. Do not block the main thread with long-running work. Use actors to protect mutable state that is shared across concurrent tasks.

## SwiftUI
SwiftUI views describe UI from state. State changes cause the framework to recompute relevant view bodies. Use `@State` for local view-owned state, `@Binding` to edit state owned elsewhere, and observable models for shared feature state. Keep view bodies declarative and extract subviews when it improves clarity.
```swift
import SwiftUI

struct CounterView: View {
    @State private var count = 0

    var body: some View {
        VStack(spacing: 12) {
            Text("Count: \(count)")
            Button("Increase") { count += 1 }
        }
        .padding()
    }
}
```

## UIKit and app lifecycle
UIKit uses view controllers, views, delegates, and target-action. Respect the application lifecycle and scene lifecycle. Keep UI updates on the main actor. Use Auto Layout or stack views for adaptable layouts.

## Persistence and networking
Use `URLSession` for network requests, `Codable` for structured serialization, and suitable persistence such as SwiftData, Core Data, or files depending on requirements. Handle response status codes, decoding failures, cancellation, and offline states.

## App quality
Support Dynamic Type, VoiceOver, localization, dark mode, different screen sizes, and permission denial. Request only permissions required for a clear user-facing feature. Store credentials in Keychain rather than preferences. Test on simulator and physical devices where practical.
