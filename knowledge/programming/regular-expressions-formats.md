# Regular Expressions, Data Formats, and Serialization

## Regular expressions
A regular expression describes a text pattern. Common syntax includes literals, character classes (`[0-9]`), repetitions (`*`, `+`, `?`, `{m,n}`), grouping, alternation (`|`), anchors (`^`, `$`), and captures. Prefer named captures for complex patterns. Test empty input, Unicode, newlines, and long strings. Avoid catastrophic backtracking on untrusted input.

## JSON
JSON represents objects, arrays, strings, numbers, booleans, and null. It has no comments, functions, dates, or undefined. Parse and serialize using standard library functions. Validate the structure after parsing and define how unknown fields are handled.

## YAML and TOML
YAML supports human-friendly configuration but has complex parsing rules; use safe loading modes and avoid unsafe object construction. TOML is commonly used for configuration with an explicit typed structure. Keep configuration simple and document defaults.

## CSV
CSV is a delimited tabular text format. Use a CSV library rather than splitting lines manually because fields may contain commas, quotes, and newlines. Define encoding, delimiter, header, and null conventions.

## Serialization design
Serialization is a data contract. Include schema versioning when persisted formats may evolve. Handle unknown fields and migrations deliberately. Never deserialize untrusted data using unsafe executable object formats.
