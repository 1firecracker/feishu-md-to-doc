# feishu-md-to-doc

Push Markdown to Feishu (飞书) documents with **full rich rendering** — headings, bold/italic, tables with content, code blocks, mermaid diagrams, lists, quotes, and dividers.

Uses Feishu's `descendant/create` API to write all blocks (including nested table cells) in a **single API call**. A 300+ block document writes in ~4 seconds.

## Features

- ✅ Full Markdown → Feishu Docx rendering
- ✅ Tables with cell content (one-shot, no PATCH needed)
- ✅ Mermaid diagrams rendered as native 文本绘图 add-on
- ✅ Code blocks with language highlighting
- ✅ Headings, bold, italic, strikethrough, inline code
- ✅ Bullet lists, ordered lists, quotes, dividers
- ✅ Wiki child docs or standalone docs
- ✅ Single API call via `descendant` endpoint

## Quick Start

```bash
# Clone
git clone https://github.com/1firecracker/feishu-md-to-doc.git
cd feishu-md-to-doc

# Set credentials (choose one method)
export FEISHU_APP_ID="cli_xxxxx"
export FEISHU_APP_SECRET="xxxxx"

# Push to a wiki directory
python feishu_md_to_doc.py \
  --file /path/to/document.md \
  --title "My Document" \
  --wiki-space-id 7639954865451437030 \
  --wiki-parent-token "R8stwsgdRibELAklVnbcHGAlncg"

# Push to a folder as standalone doc
python feishu_md_to_doc.py \
  --file /path/to/document.md \
  --title "My Document" \
  --folder-token "fldcnXXXXX"

# Append to an existing doc
python feishu_md_to_doc.py \
  --file /path/to/document.md \
  --doc-token "doxcnXXXXX"
```

## Requirements

- Python 3.7+
- `curl` (used for HTTP calls, no pip dependencies)
- Feishu app with these scopes:
  - `docx:document` — create and edit documents
  - `docx:document.block:convert` — convert markdown to blocks
  - `wiki:wiki` — create wiki child docs (only if targeting wiki)

## Credentials

Credentials are searched in this order (first found wins):

| Priority | Source | Example |
|---|---|---|
| 1 | CLI arguments | `--app-id cli_xxx --app-secret xxx` |
| 2 | Environment variables | `export FEISHU_APP_ID=cli_xxx` |
| 3 | `.env` in current directory | `echo "FEISHU_APP_ID=cli_xxx" > .env` |
| 4 | `~/.config/feishu/.env` | Standard user-level config |
| 5 | `~/.hermes/.env` | For [Hermes Agent](https://github.com/nousresearch/hermes-agent) users |

Variable names accepted: `FEISHU_APP_ID` / `FEISHU_APP_SECRET` (or `FEISHU_DOC_APP_ID` / `FEISHU_DOC_APP_SECRET`).

## Supported Markdown

| Format | Rendered As |
|---|---|
| `# H1` – `###### H6` | Native heading blocks |
| `**bold**`, `*italic*`, `~~strike~~` | Text styles |
| `` `inline code` `` | Inline code |
| `- bullet` | Bullet list |
| `1. ordered` | Ordered list |
| `> quote` | Quote block |
| ` ```python ``` ` | Code block with language |
| `\| table \|` | Table with cell content |
| `---` | Divider |
| ` ```mermaid ``` ` | Native 文本绘图 diagram |
| `![](url)` | ❌ Not supported (needs image upload API) |

## How It Works

1. **Split** markdown at mermaid block boundaries
2. **Convert** non-mermaid segments via Feishu's `POST /docx/v1/documents/blocks/convert` API
3. **Build** mermaid blocks as native `block_type: 40` add-ons
4. **Remap** all block IDs to temporary IDs for the descendant API
5. **Create** target document (wiki child or standalone)
6. **Write** all blocks in one `descendant/create` call

## API Details

### Descendant API

```
POST /open-apis/docx/v1/documents/{doc_id}/blocks/{doc_id}/descendant
  ?document_revision_id=-1
  &client_token={UUIDv4}
```

Key constraints:
- `client_token` **must** be UUIDv4 format
- Max 1000 blocks per call
- Table blocks only need `property` (row_size, column_size) — no `cells` or `merge_info`

### Mermaid (文本绘图)

```json
{
  "block_type": 40,
  "add_ons": {
    "component_type_id": "blk_631fefbbae02400430b8f9f4",
    "record": "{\"data\":\"graph TD\\n  A --> B\",\"view\":\"codeChart\",\"theme\":\"default\"}"
  }
}
```

Theme options: `default`, `dark`, `forest`, `neutral`

## Common Issues

| Problem | Solution |
|---|---|
| `1770001 invalid param` | Ensure `client_token` is UUIDv4; remove `merge_info` from table property |
| `99991672` convert scope error | App needs `docx:document.block:convert` scope |
| Tables are empty | Use `descendant` API instead of `children` API |
| Block order is wrong | Follow `first_level_block_ids` order (blocks array is unordered) |
| Mermaid shows as code block | Pre-split markdown at mermaid boundaries before convert |

## License

MIT
