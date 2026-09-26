# Work-item Intent Schema v1

Context Engine MVP captures product/work-item intent locally before an investigation begins. The captured intent is historical input to the investigation; it is not repository evidence.

Canonical JSON fields:

- `schema_version`: integer, currently `1`.
- `provider`: non-empty provider identifier, such as `azure_devops`.
- `work_item_id`: non-empty provider-specific work-item identifier.
- `title`: required work-item title.
- `description`: optional string; absence is represented as `null`.
- `acceptance_criteria`: optional array. Each item contains a stable `id` within the captured intent and required `text`.
- `metadata`: optional string-to-string metadata map.

Example:

```json
{
  "schema_version": 1,
  "provider": "azure_devops",
  "work_item_id": "12345",
  "title": "Process an order",
  "description": "Capture the order-processing intent.",
  "acceptance_criteria": [
    {
      "id": "criterion-1",
      "text": "The order can be accepted."
    }
  ],
  "metadata": {}
}
```

If a criterion ID is omitted during local parsing, the implementation assigns deterministic IDs of the form `criterion-N` based on input order.

The MVP does not call Azure DevOps. Provider and work-item identifiers are preserved so a future integration can supply the same canonical representation.

Captured intent is immutable. A later change must create a new intent revision/capture rather than overwriting the original record.
