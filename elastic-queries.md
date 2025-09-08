# Difference Between `match` with `operator: "and"` and `bool` with Multiple `match` Clauses in Elasticsearch

## Version 1 – Single `match` with `operator: "and"`

```json
{
  "match": {
    "path": {
      "query": "project report",
      "operator": "and"
    }
  }
}
```

**How it works:**
- Tokenizes the query string into terms
- Requires all terms to match in the field (order does not matter)
- Analyzed once as a single query
- Less granular control — all terms share the same settings and boosts

## Version 2 – `bool` with Multiple `match` Clauses

```json
{
  "bool": {
    "must": [
      { "match": { "path": "project" }},
      { "match": { "path": "report" }}
    ]
  }
}
```

**How it works:**
- Each term is matched in a separate query clause
- More granular control: can boost terms, target different fields, or mix query types
- Scores from individual clauses are combined
- Allows more complex logic (e.g., `must_not`, `should`)

## Summary Table

| Feature | Version 1 (`operator: "and"`) | Version 2 (`bool` with matches) |
|---------|-------------------------------|----------------------------------|
| Query parsed once | ✅ | ❌ (parsed separately) |
| All terms required | ✅ | ✅ |
| Term-level boosts | ❌ | ✅ |
| Combine fields/queries | ❌ | ✅ |
| Simplicity | ✅ | ❌ (more verbose) |

## Rule of Thumb

- **Use Version 1** for simple "all terms must match" in one field
- **Use Version 2** when you need term-level control, boosts, or complex combinations