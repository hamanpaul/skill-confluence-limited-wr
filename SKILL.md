name: atlassian-confluence-guarded-write
description: Confluence utilities with read support plus guarded create/update confined to the subtree under CONFLUENCE_WRITE_ROOT_PAGE_URL. Always preview first; actual writes require explicit confirm=True.
license: Upstream repo is MIT; this local install is a narrowed Confluence-only variant with guarded write support.
---

# Atlassian Confluence Guarded Write

This local skill is a **Confluence-focused** installation derived from:

- `https://github.com/langpingxue/atlassian-skills`

It is intentionally narrower and safer than a full Atlassian integration:

- **Confluence only**
- **Safer default**: SSL verification is enabled by default unless explicitly disabled
- **Guarded write**: create/update is only allowed under the subtree rooted at `CONFLUENCE_WRITE_ROOT_PAGE_URL`
- **Preview-first workflow**: write calls default to `confirm=False`, and even with `confirm=True` they still require the exact previewed editor URL to be echoed back as explicit approval

## What it can do

- Get a Confluence page by `page_id`
- Get a Confluence page by `title + space_key`
- Search Confluence using free text or CQL
- Read comments on a page
- Read labels on a page
- Show whether guarded write is enabled and which root page is allowed
- Preview page creation under the allowed subtree
- Preview page updates inside the allowed subtree
- Create or update pages only after an explicit `confirm=True`

## What it does not do

- It does **not** delete pages
- It does **not** write outside `CONFLUENCE_WRITE_ROOT_PAGE_URL`
- It does **not** write anything unless you explicitly rerun with `confirm=True`
- It does **not** write on ambiguous consent; actual writes require the exact previewed editor URL to be passed back in `approved_create_form_url` or `approved_edit_form_url`
- It does **not** modify comments or labels
- It does **not** include Jira or Bitbucket functions

## Configuration

Edit:

- `.env`

Supported auth modes:

### Confluence Cloud

```bash
CONFLUENCE_URL=https://your-company.atlassian.net/wiki
CONFLUENCE_USERNAME=your.email@company.com
CONFLUENCE_API_TOKEN=your_api_token
CONFLUENCE_SSL_VERIFY=true
CONFLUENCE_WRITE_ROOT_PAGE_URL=https://your-company.atlassian.net/wiki/spaces/SPACE/pages/123456789/Allowed+Root
```

### Confluence Data Center / Server

```bash
CONFLUENCE_URL=https://confluence.your-company.com
CONFLUENCE_PAT_TOKEN=your_pat_token
CONFLUENCE_SSL_VERIFY=true
CONFLUENCE_WRITE_ROOT_PAGE_URL=https://confluence.your-company.com/display/~user/Allowed+Root
```

If your internal server uses a self-signed certificate and you understand the risk, you can set:

```bash
CONFLUENCE_SSL_VERIFY=false
```

If `CONFLUENCE_WRITE_ROOT_PAGE_URL` is missing or empty, the skill **forces write calls into readonly mode** and returns a notice telling you why.

## Guarded write workflow

1. Call `confluence_get_write_guard(...)` to verify the configured root page.
2. Call `confluence_create_page(..., confirm=False)` or `confluence_update_page(..., confirm=False)`.
3. Show the returned editor URL and display URL to the user.
4. Only after the user approves the exact editor URL, rerun the same call with `confirm=True` plus:
   - create: `approved_create_form_url=<previewed create_form_url>`
   - update: `approved_edit_form_url=<previewed edit_form_url>`

The predicted URL is a best-effort display URL. The final canonical URL is returned after a real write succeeds.

## Trigger phrases

Use this skill when prompts look like:

- `Search Confluence for deployment guide`
- `Find page titled Runbook in OPS space`
- `Get comments for Confluence page 12345`
- `Show labels on page 12345`
- `Search Confluence with CQL ...`
- `Preview a Confluence page creation under my allowed subtree`
- `Prepare a Confluence page update and show me the URL before writing`

## Example usage

Examples of prompts to use in Copilot CLI:

- `Use the atlassian-confluence-guarded-write skill to search Confluence for "deployment guide"`
- `Find the Confluence page titled "API Documentation" in DEV space`
- `Get Confluence page 12345 and summarize it`
- `List comments on Confluence page 12345`
- `List labels on Confluence page 12345`
- `Search Confluence with CQL: space = DEV AND type = page AND text ~ "runbook"`
- `Check whether guarded write is enabled for Confluence`
- `Preview creating a child page under https://arc-conf.arcadyan.com.tw/display/~paul_chen/Agent+Generate`
- `Preview updating Confluence page 12345 and show me the final URL before asking me to confirm`
- `Do not create anything unless I explicitly confirm the previewed create_form_url`

## Available Python functions

- `confluence_get_page(page_id=..., title=..., space_key=..., credentials=...)`
- `confluence_search(query=..., limit=..., start_at=..., credentials=...)`
- `confluence_get_comments(page_id=..., credentials=...)`
- `confluence_get_labels(page_id=..., credentials=...)`
- `confluence_get_write_guard(credentials=...)`
- `confluence_create_page(title=..., body=..., parent_page_url=..., confirm=False, approved_create_form_url=..., credentials=...)`
- `confluence_update_page(page_id=... or page_url=..., new_title=..., body=..., confirm=False, approved_edit_form_url=..., credentials=...)`

## Notes

- This skill returns JSON strings for structured parsing.
- If configuration is incomplete, functions return JSON error responses.
- This local installation includes a tiny `dotenv` compatibility module because `python-dotenv` is not installed on this machine.
- Guarded write support relies on Confluence page ancestry checks, not just string-prefix URL matching.
- Confirming in natural language alone is not enough for a real write; the exact previewed editor URL must be passed back to the function.
