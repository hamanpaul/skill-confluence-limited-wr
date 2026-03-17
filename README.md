# Atlassian Confluence Guarded Write

This repository packages a **Confluence-only** skill derived from
[`langpingxue/atlassian-skills`](https://github.com/langpingxue/atlassian-skills)
and narrows it to a safer guarded-write workflow.

It is intended for cases where you want:

- Confluence page read/search helpers
- Limited page creation and update
- Write access restricted to one configured root page and its descendants
- A preview-first workflow before any actual write happens

## What is included

- `SKILL.md`: skill manifest and capability description
- `scripts/`: Python implementation for Confluence read/search/write helpers
- `.env.example`: sample configuration for Cloud and Data Center deployments

## Safety model

This skill intentionally limits the original upstream write behavior:

- Confluence only, no Jira or Bitbucket integration
- No delete operation exposed through the guarded write workflow
- Write operations are only allowed under `CONFLUENCE_WRITE_ROOT_PAGE_URL`
- Create/update must be previewed first
- Actual writes require `confirm=True`
- Actual writes also require the exact previewed editor URL to be echoed back

If `CONFLUENCE_WRITE_ROOT_PAGE_URL` is missing or empty, the skill forces
create/update into read-only mode.

## Quick start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Create your local `.env`

Copy the sample file and edit it with your own environment values:

```bash
cp .env.example .env
```

Important:

- `.env` is intentionally ignored by Git
- Do **not** commit secrets or personal access tokens
- Keep `.env.example` as the shareable template

### 3. Configure `.env`

Choose one authentication mode depending on your Confluence deployment.

#### Confluence Cloud

```bash
CONFLUENCE_URL=https://your-company.atlassian.net/wiki
CONFLUENCE_USERNAME=your.email@company.com
CONFLUENCE_API_TOKEN=your_api_token
CONFLUENCE_SSL_VERIFY=true
CONFLUENCE_WRITE_ROOT_PAGE_URL=https://your-company.atlassian.net/wiki/spaces/SPACE/pages/123456789/Allowed+Root
```

#### Confluence Data Center / Server

```bash
CONFLUENCE_URL=https://confluence.your-company.com
CONFLUENCE_PAT_TOKEN=your_pat_token
CONFLUENCE_SSL_VERIFY=true
CONFLUENCE_WRITE_ROOT_PAGE_URL=https://confluence.your-company.com/display/~user/Allowed+Root
```

### 4. Understand each variable

- `CONFLUENCE_URL`: base URL of your Confluence instance
- `CONFLUENCE_USERNAME`: Cloud username/email for basic auth mode
- `CONFLUENCE_API_TOKEN`: Cloud API token paired with `CONFLUENCE_USERNAME`
- `CONFLUENCE_PAT_TOKEN`: Personal access token for Data Center / Server mode
- `CONFLUENCE_SSL_VERIFY`: whether TLS certificates should be verified
- `CONFLUENCE_WRITE_ROOT_PAGE_URL`: the page URL that defines the allowed write subtree

Notes:

- Use either `CONFLUENCE_PAT_TOKEN` **or**
  `CONFLUENCE_USERNAME` + `CONFLUENCE_API_TOKEN`
- Leave `CONFLUENCE_SSL_VERIFY=true` unless you knowingly need to trust a
  self-signed internal certificate
- If `CONFLUENCE_WRITE_ROOT_PAGE_URL` is not set, write functions stay disabled

## Guarded write workflow

The expected create/update flow is:

1. Check the current write guard with `confluence_get_write_guard(...)`
2. Preview the write with `confirm=False`
3. Show the returned editor URL to the user
4. Re-run the same action with `confirm=True`
5. Pass back the exact previewed URL in:
   - `approved_create_form_url` for create
   - `approved_edit_form_url` for update

This prevents ambiguous approval and reduces the chance of writing to the wrong
page subtree.

## Available functions

- `confluence_get_page(...)`
- `confluence_search(...)`
- `confluence_get_comments(...)`
- `confluence_get_labels(...)`
- `confluence_get_write_guard(...)`
- `confluence_create_page(...)`
- `confluence_update_page(...)`

See `SKILL.md` for full prompting examples and capability details.

## Development notes

- The local `.env` file is loaded from the repository root
- A lightweight local `dotenv` compatibility module is included in `scripts/`
- All responses are returned as JSON strings for easier structured parsing

## Upstream

This repository is based on:

- <https://github.com/langpingxue/atlassian-skills>

The implementation here is intentionally narrower and safer for limited
Confluence write scenarios.
