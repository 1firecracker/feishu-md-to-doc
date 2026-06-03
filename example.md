# Example Document

This is a demo markdown file to test `feishu-md-to-doc`.

## Features

- **Bold text** and *italic text*
- `Inline code` and ~~strikethrough~~
- Bullet lists (like this one)

## Ordered List

1. First item
2. Second item
3. Third item

## Table

| Method | Approach | Limitation |
|---|---|---|
| Sliding Window | Truncate old context | Loses information |
| RAG | Retrieve relevant chunks | High latency |
| Memory Agent | Curate & compress | Complex to implement |

## Code Block

```python
def hello():
    print("Hello from Feishu!")
    return True
```

## Quote

> This is a blockquote.
> It can span multiple lines.

---

## Mermaid Diagram

```mermaid
graph TD
    A[Markdown] --> B[Convert API]
    B --> C[Build Descendants]
    C --> D[Feishu Doc]
```

End of demo.
