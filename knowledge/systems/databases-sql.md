# Databases and SQL

## Relational model
A relational database stores data in tables. Rows represent records and columns represent attributes. Primary keys uniquely identify rows. Foreign keys enforce relationships. Constraints such as `NOT NULL`, `UNIQUE`, `CHECK`, and foreign keys protect data integrity.

## Basic SQL
```sql
SELECT department, COUNT(*) AS employee_count
FROM employees
WHERE active = TRUE
GROUP BY department
HAVING COUNT(*) >= 5
ORDER BY employee_count DESC;
```

## Joins
INNER JOIN returns matching rows. LEFT JOIN keeps every left-side row and fills unmatched right columns with NULL. RIGHT JOIN is the inverse; FULL OUTER JOIN keeps unmatched rows from both sides where supported. Join keys should represent the intended relationship and be indexed when useful.

## Transactions and ACID
Atomicity means all-or-nothing. Consistency means constraints remain satisfied. Isolation controls interference between concurrent transactions. Durability means committed changes survive failures according to the database's guarantees. Keep transactions short and use the appropriate isolation level.

## Indexes
Indexes speed selected reads but consume storage and add write overhead. A B-tree index supports equality, range, and ordered lookups. Composite indexes depend on column order. Use `EXPLAIN` or the database's query-plan tool rather than guessing. Avoid indexing every column.

## Normalization
Normalization reduces undesirable duplication and update anomalies. First normal form uses atomic values; higher forms address dependencies. Denormalization can improve reads in measured cases but requires a consistency strategy.

## SQL injection prevention
Use parameterized statements, never interpolate untrusted values into SQL syntax. Parameters represent values, not table or column identifiers. For dynamic identifiers, use a strict allowlist and appropriate identifier quoting.

## SQLite example with Python
```python
import sqlite3

with sqlite3.connect("app.db") as connection:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
    )
    connection.execute(
        "INSERT INTO notes (title) VALUES (?)",
        ("First note",),
    )
    rows = connection.execute(
        "SELECT id, title FROM notes ORDER BY id DESC"
    ).fetchall()
```

## NoSQL overview
Document databases store flexible documents; key-value stores map keys to values; wide-column stores support large distributed datasets; graph databases model connected entities. Choose based on access patterns, consistency needs, query requirements, and operational capabilities—not popularity alone.
