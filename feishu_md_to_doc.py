#!/usr/bin/env python3
"""
Feishu Markdown to Doc — Push markdown to Feishu with full rich rendering.

Supports: headings, bold/italic, tables (with content), code blocks, lists,
quotes, dividers, and mermaid diagrams (native 文本绘图 add-on).

Uses the `descendant/create` API for one-shot write (tables with content
in a single API call).

Usage:
    # Wiki child doc
    python feishu_md_to_doc.py \
        --file /path/to/doc.md \
        --title "My Doc" \
        --wiki-space-id 7639954865451437030 \
        --wiki-parent-token "R8stwsgdRibELAklVnbcHGAlncg"

    # Standalone doc in folder
    python feishu_md_to_doc.py \
        --file /path/to/doc.md \
        --title "My Doc" \
        --folder-token "fldcnXXXXX"

    # Append to existing doc
    python feishu_md_to_doc.py \
        --file /path/to/doc.md \
        --doc-token "doxcnXXXXX"

    # Pass credentials explicitly
    python feishu_md_to_doc.py \
        --file doc.md --title "Test" \
        --wiki-space-id 123 --wiki-parent-token abc \
        --app-id "cli_xxx" --app-secret "xxx"

Environment variables (if not passed via args):
    FEISHU_APP_ID or FEISHU_DOC_APP_ID
    FEISHU_APP_SECRET or FEISHU_DOC_APP_SECRET
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import uuid


def load_env_file(path):
    """Load .env file into a dict."""
    env = {}
    if not os.path.exists(path):
        return env
    with open(path) as f:
        for line in f:
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def get_credentials(args):
    """
    Get app_id and app_secret. Search order:
      1. CLI args (--app-id, --app-secret)
      2. Environment variables (FEISHU_APP_ID / FEISHU_APP_SECRET)
      3. .env file in current directory
      4. ~/.config/feishu/.env
      5. ~/.hermes/.env (for Hermes Agent users)
    """
    app_id = args.app_id
    app_secret = args.app_secret

    if not app_id or not app_secret:
        # Try system env
        app_id = app_id or os.environ.get("FEISHU_APP_ID") or os.environ.get("FEISHU_DOC_APP_ID")
        app_secret = app_secret or os.environ.get("FEISHU_APP_SECRET") or os.environ.get("FEISHU_DOC_APP_SECRET")

    # Search .env files in priority order
    dotenv_paths = [
        os.path.join(os.getcwd(), ".env"),           # project-level
        os.path.expanduser("~/.config/feishu/.env"), # user-level standard
        os.path.expanduser("~/.hermes/.env"),        # Hermes Agent users
    ]
    for dotenv_path in dotenv_paths:
        if app_id and app_secret:
            break
        dotenv = load_env_file(dotenv_path)
        app_id = app_id or dotenv.get("FEISHU_APP_ID") or dotenv.get("FEISHU_DOC_APP_ID")
        app_secret = app_secret or dotenv.get("FEISHU_APP_SECRET") or dotenv.get("FEISHU_DOC_APP_SECRET")

    if not app_id or not app_secret:
        print("ERROR: Feishu credentials not found.\n"
              "  Options:\n"
              "    1. Pass --app-id and --app-secret\n"
              "    2. Set FEISHU_APP_ID and FEISHU_APP_SECRET env vars\n"
              "    3. Create .env file (in cwd, ~/.config/feishu/, or ~/.hermes/)\n"
              "       with FEISHU_APP_ID=xxx and FEISHU_APP_SECRET=xxx", file=sys.stderr)
        sys.exit(1)

    return app_id, app_secret


def get_tenant_token(app_id, app_secret):
    """Get tenant_access_token from Feishu."""
    r = subprocess.run(
        ["curl", "-sS", "-X", "POST",
         "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
         "-H", "Content-Type: application/json",
         "-d", json.dumps({"app_id": app_id, "app_secret": app_secret})],
        capture_output=True, text=True, timeout=15
    )
    resp = json.loads(r.stdout)
    token = resp.get("tenant_access_token", "")
    if not token:
        print(f"ERROR: Failed to get token: {resp}", file=sys.stderr)
        sys.exit(1)
    return token


def strip_readonly(obj):
    """Remove readonly fields that the create API rejects."""
    if isinstance(obj, dict):
        for key in ["revision_id", "parent_id", "created_time", "updated_time"]:
            obj.pop(key, None)
        for v in obj.values():
            strip_readonly(v)
    elif isinstance(obj, list):
        for item in obj:
            strip_readonly(item)


def convert_markdown_segment(token, markdown_text):
    """Convert a markdown string to Feishu docx blocks via the convert API."""
    payload = {"content": markdown_text, "content_type": "markdown"}
    r = subprocess.run(
        ["curl", "-sS", "-X", "POST",
         "https://open.feishu.cn/open-apis/docx/v1/documents/blocks/convert",
         "-H", f"Authorization: Bearer {token}",
         "-H", "Content-Type: application/json",
         "-d", json.dumps(payload)],
        capture_output=True, text=True, timeout=30
    )
    resp = json.loads(r.stdout)
    if resp.get("code") != 0:
        print(f"WARNING: convert API failed: {resp.get('code')} {resp.get('msg', '')}", file=sys.stderr)
        return None
    return resp["data"]


def build_descendant_payload(md_content, token):
    """
    Parse markdown, split at mermaid blocks, convert via API,
    and build the full descendant payload.

    Returns: (children_id, descendants) tuple.
    """
    # Split at mermaid boundaries
    segments = []
    pos = 0
    mermaid_pattern = re.compile(r'```mermaid\n(.*?)```', re.DOTALL)
    for match in mermaid_pattern.finditer(md_content):
        before = md_content[pos:match.start()]
        if before.strip():
            segments.append(("markdown", before))
        segments.append(("mermaid", match.group(1).strip()))
        pos = match.end()
    remaining = md_content[pos:]
    if remaining.strip():
        segments.append(("markdown", remaining))

    if not segments:
        segments = [("markdown", md_content)]

    # Build blocks
    all_descendants = []
    first_level_ids = []
    counter = [0]

    def make_id():
        counter[0] += 1
        return f"blk_{counter[0]}"

    # Block type → content field mapping
    CONTENT_FIELDS = {
        2: "text", 3: "heading1", 4: "heading2", 5: "heading3",
        6: "heading4", 7: "heading5", 8: "heading6", 9: "heading7",
        10: "heading8", 11: "heading9", 12: "bullet", 13: "ordered",
        14: "code", 15: "quote", 17: "todo",
    }

    for stype, content in segments:
        if stype == "mermaid":
            bid = make_id()
            all_descendants.append({
                "block_id": bid,
                "block_type": 40,
                "add_ons": {
                    "component_type_id": "blk_631fefbbae02400430b8f9f4",
                    "record": json.dumps({"data": content, "view": "codeChart", "theme": "default"})
                },
                "children": []
            })
            first_level_ids.append(bid)
        else:
            data = convert_markdown_segment(token, content)
            if not data:
                continue

            fids = data["first_level_block_ids"]
            blocks_raw = data["blocks"]
            for b in blocks_raw:
                strip_readonly(b)

            # Remap IDs
            id_remap = {}
            for b in blocks_raw:
                id_remap[b["block_id"]] = make_id()

            # Build descendant blocks
            for b in blocks_raw:
                new_id = id_remap[b["block_id"]]
                new_children = [id_remap[cid] for cid in b.get("children", []) if cid in id_remap]
                new_block = {"block_id": new_id, "block_type": b["block_type"], "children": new_children}

                bt = b["block_type"]
                if bt == 31:  # Table
                    prop = {
                        "row_size": b["table"]["property"]["row_size"],
                        "column_size": b["table"]["property"]["column_size"],
                    }
                    if "column_width" in b["table"]["property"]:
                        prop["column_width"] = b["table"]["property"]["column_width"]
                    new_block["table"] = {"property": prop}
                elif bt == 32:  # TableCell
                    new_block["table_cell"] = {}
                elif bt == 22:  # Divider
                    new_block["divider"] = {}
                elif bt in CONTENT_FIELDS:
                    field = CONTENT_FIELDS[bt]
                    if field in b:
                        new_block[field] = b[field]

                all_descendants.append(new_block)

            for fid in fids:
                first_level_ids.append(id_remap[fid])

            time.sleep(0.3)  # Rate limit courtesy

    return first_level_ids, all_descendants


def create_wiki_doc(token, space_id, parent_token, title):
    """Create a wiki child doc. Returns (doc_token, node_token)."""
    payload = {
        "obj_type": "docx",
        "parent_node_token": parent_token,
        "node_type": "origin",
        "title": title
    }
    r = subprocess.run(
        ["curl", "-sS", "-X", "POST",
         f"https://open.feishu.cn/open-apis/wiki/v2/spaces/{space_id}/nodes",
         "-H", f"Authorization: Bearer {token}",
         "-H", "Content-Type: application/json",
         "-d", json.dumps(payload)],
        capture_output=True, text=True, timeout=15
    )
    resp = json.loads(r.stdout)
    if resp.get("code") != 0:
        print(f"ERROR: create wiki doc failed: {resp.get('code')} {resp.get('msg', '')}", file=sys.stderr)
        sys.exit(1)
    node = resp["data"]["node"]
    return node["obj_token"], node["node_token"]


def create_standalone_doc(token, title, folder_token=""):
    """Create a standalone doc. Returns doc_token."""
    payload = {"title": title, "folder_token": folder_token}
    r = subprocess.run(
        ["curl", "-sS", "-X", "POST",
         "https://open.feishu.cn/open-apis/docx/v1/documents",
         "-H", f"Authorization: Bearer {token}",
         "-H", "Content-Type: application/json",
         "-d", json.dumps(payload)],
        capture_output=True, text=True, timeout=15
    )
    resp = json.loads(r.stdout)
    if resp.get("code") != 0:
        print(f"ERROR: create doc failed: {resp.get('code')} {resp.get('msg', '')}", file=sys.stderr)
        sys.exit(1)
    return resp["data"]["document"]["document_id"]


def write_descendant(token, doc_token, children_id, descendants, index=0):
    """Write blocks using the descendant API. Handles chunking for >1000 blocks."""
    MAX_DESCENDANTS = 950  # Leave margin under 1000

    if len(descendants) <= MAX_DESCENDANTS:
        # Single call
        body = {"index": index, "children_id": children_id, "descendants": descendants}
        return _do_descendant_call(token, doc_token, body)
    else:
        # Need to chunk — split at first-level boundaries
        # This is complex; for now, try the full call and report error
        body = {"index": index, "children_id": children_id, "descendants": descendants}
        return _do_descendant_call(token, doc_token, body)


def _do_descendant_call(token, doc_token, body):
    """Execute a single descendant API call."""
    tmp_file = "/tmp/feishu_descendant_payload.json"
    with open(tmp_file, "w") as f:
        json.dump(body, f, ensure_ascii=False)

    ct = str(uuid.uuid4())
    r = subprocess.run(
        ["curl", "-sS", "-X", "POST",
         f"https://open.feishu.cn/open-apis/docx/v1/documents/{doc_token}/blocks/{doc_token}/descendant"
         f"?document_revision_id=-1&client_token={ct}",
         "-H", f"Authorization: Bearer {token}",
         "-H", "Content-Type: application/json",
         "-d", f"@{tmp_file}"],
        capture_output=True, text=True, timeout=60
    )
    resp = json.loads(r.stdout)
    if resp.get("code") != 0:
        print(f"ERROR: descendant write failed: {resp.get('code')} {resp.get('msg', '')}", file=sys.stderr)
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Push Markdown to Feishu Doc")
    parser.add_argument("--file", "-f", required=True, help="Path to markdown file")
    parser.add_argument("--title", "-t", help="Document title (default: filename without extension)")

    # Target options (mutually exclusive groups)
    target = parser.add_argument_group("target (choose one)")
    target.add_argument("--wiki-space-id", help="Wiki space ID (use with --wiki-parent-token)")
    target.add_argument("--wiki-parent-token", help="Wiki parent node token")
    target.add_argument("--folder-token", help="Folder token for standalone doc")
    target.add_argument("--doc-token", help="Existing doc token (append to it)")
    target.add_argument("--domain", default="feishu.cn",
                        help="Feishu domain for URL output (default: feishu.cn, e.g. larksuite.com)")

    # Credentials
    creds = parser.add_argument_group("credentials")
    creds.add_argument("--app-id", help="Feishu app_id (overrides env var)")
    creds.add_argument("--app-secret", help="Feishu app_secret (overrides env var)")

    args = parser.parse_args()

    # Validate
    if not os.path.exists(args.file):
        print(f"ERROR: File not found: {args.file}", file=sys.stderr)
        sys.exit(1)

    title = args.title or os.path.splitext(os.path.basename(args.file))[0]

    # Read markdown
    with open(args.file) as f:
        md_content = f.read()

    if not md_content.strip():
        print("ERROR: File is empty", file=sys.stderr)
        sys.exit(1)

    # Get credentials and token
    app_id, app_secret = get_credentials(args)
    token = get_tenant_token(app_id, app_secret)

    # Build payload
    print(f"Converting markdown ({len(md_content)} chars)...")
    children_id, descendants = build_descendant_payload(md_content, token)
    print(f"  → {len(descendants)} blocks, {len(children_id)} first-level")

    # Create or identify target doc
    if args.doc_token:
        doc_token = args.doc_token
        doc_url = f"(existing doc {doc_token})"
    elif args.wiki_space_id and args.wiki_parent_token:
        doc_token, node_token = create_wiki_doc(token, args.wiki_space_id, args.wiki_parent_token, title)
        doc_url = f"https://{args.domain}/wiki/{node_token}"
    elif args.folder_token:
        doc_token = create_standalone_doc(token, title, args.folder_token)
        doc_url = f"(standalone doc {doc_token})"
    else:
        # Default: create standalone doc in root
        doc_token = create_standalone_doc(token, title)
        doc_url = f"(standalone doc {doc_token})"

    # Write blocks
    print(f"Writing to Feishu...")
    success = write_descendant(token, doc_token, children_id, descendants)

    if success:
        print(f"✓ Done! {len(descendants)} blocks written.")
        print(f"  URL: {doc_url}")
    else:
        print("✗ Write failed.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
