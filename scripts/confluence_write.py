"""Guarded Confluence page write tools.

Tools:
    - confluence_get_write_guard: Show current guarded-write status
    - confluence_create_page: Preview or create a page under the allowed root
    - confluence_update_page: Preview or update a page inside the allowed root
"""

import sys
from html import escape
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

sys.path.insert(0, str(Path(__file__).parent))

from _common import (
    APIError,
    ApprovalMismatchError,
    ApprovalRequiredError,
    AtlassianCredentials,
    AuthenticationError,
    ConfigurationError,
    NetworkError,
    NotFoundError,
    ReadOnlyModeError,
    ValidationError,
    WriteGuardError,
    format_error_response,
    format_json_response,
    get_confluence_client,
)


def _normalize_webui_link(base_url: str, webui_link: str) -> str:
    if not webui_link:
        return ""
    return urljoin(f"{base_url}/", webui_link.lstrip("/"))


def _simplify_page_ref(page_data: Dict[str, Any]) -> Dict[str, Any]:
    ancestors = [
        {
            "id": ancestor.get("id", ""),
            "title": ancestor.get("title", ""),
        }
        for ancestor in page_data.get("ancestors", [])
    ]
    return {
        "id": page_data.get("id", ""),
        "title": page_data.get("title", ""),
        "type": page_data.get("type", ""),
        "space_key": page_data.get("space", {}).get("key", ""),
        "version": page_data.get("version", {}).get("number", 1),
        "url": _normalize_webui_link(
            page_data.get("_links", {}).get("base", "") or "",
            page_data.get("_links", {}).get("webui", "") or "",
        ),
        "ancestors": ancestors,
    }


def _format_readonly_mode_response(
    configured_root_url: str,
    message: str,
) -> str:
    return format_json_response(
        {
            "success": False,
            "readonly_forced": True,
            "error_type": "ReadOnlyModeError",
            "error": message,
            "configured_root_url": configured_root_url,
        }
    )


def _resolve_page_by_id(
    client,
    page_id: str,
    expand: str,
) -> Dict[str, Any]:
    return client.get(
        f"/rest/api/content/{page_id}",
        params={"expand": expand},
    )


def _resolve_page_by_title(
    client,
    title: str,
    space_key: str,
    expand: str,
) -> Dict[str, Any]:
    response = client.get(
        "/rest/api/content",
        params={
            "title": title,
            "spaceKey": space_key,
            "expand": expand,
        },
    )
    results = response.get("results", [])
    if not results:
        raise NotFoundError(f"Page not found: {title} in space {space_key}")
    return results[0]


def _resolve_page_from_url(
    client,
    page_url: str,
    expand: str,
) -> Dict[str, Any]:
    parsed = urlparse(page_url)
    query = parse_qs(parsed.query)

    page_id = query.get("pageId", []) or query.get("pageid", [])
    if page_id:
        return _resolve_page_by_id(client, page_id[0], expand)

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 3 and parts[0] == "display":
        space_key = unquote(parts[1])
        title = unquote(parts[2].replace("+", " "))
        return _resolve_page_by_title(client, title, space_key, expand)

    raise ValidationError(
        "Unsupported Confluence page URL format. "
        "Use /display/<space>/<title> or ?pageId=<id>."
    )


def _resolve_page_selector(
    client,
    expand: str,
    page_id: Optional[str] = None,
    page_url: Optional[str] = None,
    title: Optional[str] = None,
    space_key: Optional[str] = None,
) -> Dict[str, Any]:
    if page_id:
        return _resolve_page_by_id(client, page_id, expand)
    if page_url:
        return _resolve_page_from_url(client, page_url, expand)
    if title:
        if not space_key:
            raise ValidationError("space_key is required when using title")
        return _resolve_page_by_title(client, title, space_key, expand)
    raise ValidationError(
        "Provide page_id, page_url, or title + space_key."
    )


def _page_is_inside_root(page_data: Dict[str, Any], root_id: str) -> bool:
    if str(page_data.get("id", "")) == str(root_id):
        return True
    for ancestor in page_data.get("ancestors", []):
        if str(ancestor.get("id", "")) == str(root_id):
            return True
    return False


def _normalize_storage_body(body: str) -> str:
    text = body.strip()
    if not text:
        raise ValidationError("body is required")
    if "<" in text and ">" in text:
        return body

    paragraphs = []
    for paragraph in text.split("\n\n"):
        normalized = paragraph.strip()
        if not normalized:
            continue
        lines = "<br />".join(escape(line) for line in normalized.splitlines())
        paragraphs.append(f"<p>{lines}</p>")
    if not paragraphs:
        raise ValidationError("body is required")
    return "".join(paragraphs)


def _build_predicted_page_url(base_url: str, space_key: str, title: str) -> str:
    normalized_space_key = quote(space_key, safe="~")
    normalized_title = quote(title.strip().replace(" ", "+"), safe="+~")
    return f"{base_url.rstrip('/')}/display/{normalized_space_key}/{normalized_title}"


def _build_create_form_url(base_url: str, space_key: str, parent_page_id: str) -> str:
    normalized_space_key = quote(space_key, safe="~")
    normalized_parent_page_id = quote(str(parent_page_id), safe="")
    return (
        f"{base_url.rstrip('/')}/pages/createpage.action"
        f"?spaceKey={normalized_space_key}&fromPageId={normalized_parent_page_id}"
    )


def _build_edit_form_url(base_url: str, page_id: str) -> str:
    normalized_page_id = quote(str(page_id), safe="")
    return (
        f"{base_url.rstrip('/')}/pages/editpage.action"
        f"?pageId={normalized_page_id}"
    )


def _normalize_approval_url(url: Optional[str]) -> str:
    return (url or "").strip()


def _require_explicit_url_approval(
    field_name: str,
    approved_url: Optional[str],
    expected_url: str,
) -> None:
    normalized_approved_url = _normalize_approval_url(approved_url)
    if not normalized_approved_url:
        raise ApprovalRequiredError(
            "Explicit URL approval is required before writing. "
            f"Re-run with {field_name}='{expected_url}'."
        )
    if normalized_approved_url != expected_url:
        raise ApprovalMismatchError(
            f"{field_name} does not match the previewed URL. "
            f"expected='{expected_url}' actual='{normalized_approved_url}'."
        )


def _get_guard_root_page(client) -> Dict[str, Any]:
    configured_root_url = client.config.write_root_page_url or ""
    if not configured_root_url:
        raise ReadOnlyModeError(
            client.config.readonly_reason()
            or "Missing CONFLUENCE_WRITE_ROOT_PAGE_URL."
        )
    try:
        return _resolve_page_from_url(
            client,
            configured_root_url,
            expand="ancestors,space,version",
        )
    except (NotFoundError, ValidationError) as error:
        raise WriteGuardError(
            "Configured CONFLUENCE_WRITE_ROOT_PAGE_URL could not be resolved: "
            f"{configured_root_url}. {error}"
        )


def confluence_get_write_guard(
    credentials: Optional[AtlassianCredentials] = None,
) -> str:
    """Show current guarded-write status."""
    try:
        client = get_confluence_client(credentials)
        configured_root_url = client.config.write_root_page_url or ""
        if not configured_root_url:
            return format_json_response(
                {
                    "success": True,
                    "write_enabled": False,
                    "readonly_forced": True,
                    "notice": (
                        "Missing CONFLUENCE_WRITE_ROOT_PAGE_URL; "
                        "create/update is forced to readonly mode."
                    ),
                    "configured_root_url": "",
                }
            )

        root_page = _get_guard_root_page(client)
        return format_json_response(
            {
                "success": True,
                "write_enabled": True,
                "readonly_forced": False,
                "configured_root_url": configured_root_url,
                "allowed_root": _simplify_page_ref(root_page),
            }
        )
    except ConfigurationError as error:
        return format_error_response("ConfigurationError", str(error))
    except AuthenticationError as error:
        return format_error_response("AuthenticationError", str(error))
    except (ValidationError, NotFoundError, WriteGuardError) as error:
        return format_error_response(type(error).__name__, str(error))
    except (APIError, NetworkError) as error:
        return format_error_response(type(error).__name__, str(error))
    except Exception as error:
        return format_error_response(
            "UnexpectedError",
            f"Unexpected error: {error}",
        )


def confluence_create_page(
    title: str,
    body: str,
    parent_page_id: Optional[str] = None,
    parent_page_url: Optional[str] = None,
    parent_title: Optional[str] = None,
    parent_space_key: Optional[str] = None,
    confirm: bool = False,
    approved_create_form_url: Optional[str] = None,
    credentials: Optional[AtlassianCredentials] = None,
) -> str:
    """Preview or create a Confluence page under the allowed root subtree."""
    client = None
    try:
        client = get_confluence_client(credentials)
        if not title or not title.strip():
            raise ValidationError("title is required")

        root_page = _get_guard_root_page(client)
        if parent_page_id or parent_page_url or parent_title:
            parent_page = _resolve_page_selector(
                client,
                expand="ancestors,space,version",
                page_id=parent_page_id,
                page_url=parent_page_url,
                title=parent_title,
                space_key=parent_space_key,
            )
        else:
            parent_page = root_page

        if not _page_is_inside_root(parent_page, root_page.get("id", "")):
            raise WriteGuardError(
                "Parent page is outside the allowed guarded-write subtree."
            )

        storage_body = _normalize_storage_body(body)
        target_space_key = parent_page.get("space", {}).get("key", "")
        predicted_page_url = _build_predicted_page_url(
            client.config.url,
            target_space_key,
            title,
        )
        create_form_url = _build_create_form_url(
            client.config.url,
            target_space_key,
            parent_page.get("id", ""),
        )

        preview = {
            "success": True,
            "action": "create_page_preview" if not confirm else "create_page",
            "confirmation_required": not confirm,
            "configured_root_url": client.config.write_root_page_url,
            "allowed_root": _simplify_page_ref(root_page),
            "parent_page": _simplify_page_ref(parent_page),
            "title": title,
            "create_form_url": create_form_url,
            "predicted_page_url": predicted_page_url,
            "predicted_display_url": predicted_page_url,
            "required_approval_field": "approved_create_form_url",
            "required_approval_url": create_form_url,
            "body_representation": "storage",
            "body_preview": storage_body[:500],
            "note": (
                "No page was created. create_form_url is the Confluence editor URL; "
                "predicted_display_url is the expected page URL after save. "
                "Ask the user to confirm, then rerun with confirm=True and "
                "approved_create_form_url set to create_form_url."
                if not confirm
                else "Creating the page because confirm=True was provided."
            ),
        }

        if not confirm:
            return format_json_response(preview)

        _require_explicit_url_approval(
            "approved_create_form_url",
            approved_create_form_url,
            create_form_url,
        )

        response = client.post(
            "/rest/api/content",
            data={
                "type": "page",
                "title": title,
                "space": {"key": target_space_key},
                "ancestors": [{"id": parent_page.get("id", "")}],
                "body": {
                    "storage": {
                        "value": storage_body,
                        "representation": "storage",
                    }
                },
            },
        )

        return format_json_response(
            {
                **preview,
                "confirmation_required": False,
                "created_page": _simplify_page_ref(response),
                "actual_page_url": _normalize_webui_link(
                    response.get("_links", {}).get("base", "") or client.config.url,
                    response.get("_links", {}).get("webui", ""),
                ),
            }
        )
    except ReadOnlyModeError as error:
        configured_root_url = ""
        if client is not None:
            configured_root_url = client.config.write_root_page_url or ""
        return _format_readonly_mode_response(configured_root_url, str(error))
    except ConfigurationError as error:
        return format_error_response("ConfigurationError", str(error))
    except AuthenticationError as error:
        return format_error_response("AuthenticationError", str(error))
    except (
        ValidationError,
        NotFoundError,
        WriteGuardError,
        ApprovalRequiredError,
        ApprovalMismatchError,
    ) as error:
        return format_error_response(type(error).__name__, str(error))
    except (APIError, NetworkError) as error:
        return format_error_response(type(error).__name__, str(error))
    except Exception as error:
        return format_error_response(
            "UnexpectedError",
            f"Unexpected error: {error}",
        )


def confluence_update_page(
    page_id: Optional[str] = None,
    page_url: Optional[str] = None,
    title: Optional[str] = None,
    space_key: Optional[str] = None,
    new_title: Optional[str] = None,
    body: Optional[str] = None,
    confirm: bool = False,
    minor_edit: bool = False,
    approved_edit_form_url: Optional[str] = None,
    credentials: Optional[AtlassianCredentials] = None,
) -> str:
    """Preview or update a Confluence page inside the allowed root subtree."""
    client = None
    try:
        client = get_confluence_client(credentials)
        if new_title is None and body is None:
            raise ValidationError("Provide new_title or body for an update")

        root_page = _get_guard_root_page(client)
        page_data = _resolve_page_selector(
            client,
            expand="ancestors,space,version,body.storage",
            page_id=page_id,
            page_url=page_url,
            title=title,
            space_key=space_key,
        )

        if not _page_is_inside_root(page_data, root_page.get("id", "")):
            raise WriteGuardError(
                "Target page is outside the allowed guarded-write subtree."
            )

        current_title = page_data.get("title", "")
        target_title = new_title.strip() if new_title else current_title
        current_body = (
            page_data.get("body", {})
            .get("storage", {})
            .get("value", "")
        )
        target_body = _normalize_storage_body(body) if body is not None else current_body
        next_version = page_data.get("version", {}).get("number", 1) + 1
        predicted_page_url = _build_predicted_page_url(
            client.config.url,
            page_data.get("space", {}).get("key", ""),
            target_title,
        )
        edit_form_url = _build_edit_form_url(
            client.config.url,
            page_data.get("id", ""),
        )

        preview = {
            "success": True,
            "action": "update_page_preview" if not confirm else "update_page",
            "confirmation_required": not confirm,
            "configured_root_url": client.config.write_root_page_url,
            "allowed_root": _simplify_page_ref(root_page),
            "target_page": _simplify_page_ref(page_data),
            "current_title": current_title,
            "new_title": target_title,
            "edit_form_url": edit_form_url,
            "current_page_url": _normalize_webui_link(
                page_data.get("_links", {}).get("base", "") or client.config.url,
                page_data.get("_links", {}).get("webui", ""),
            ),
            "predicted_page_url": predicted_page_url,
            "predicted_display_url": predicted_page_url,
            "required_approval_field": "approved_edit_form_url",
            "required_approval_url": edit_form_url,
            "next_version": next_version,
            "minor_edit": minor_edit,
            "body_representation": "storage",
            "body_preview": target_body[:500],
            "note": (
                "No page was modified. edit_form_url is the Confluence editor URL; "
                "predicted_display_url is the expected page URL after save. "
                "Ask the user to confirm, then rerun with confirm=True and "
                "approved_edit_form_url set to edit_form_url."
                if not confirm
                else "Updating the page because confirm=True was provided."
            ),
        }

        if not confirm:
            return format_json_response(preview)

        _require_explicit_url_approval(
            "approved_edit_form_url",
            approved_edit_form_url,
            edit_form_url,
        )

        response = client.put(
            f"/rest/api/content/{page_data.get('id', '')}",
            data={
                "id": page_data.get("id", ""),
                "type": page_data.get("type", "page"),
                "title": target_title,
                "space": {"key": page_data.get("space", {}).get("key", "")},
                "version": {
                    "number": next_version,
                    "minorEdit": minor_edit,
                },
                "body": {
                    "storage": {
                        "value": target_body,
                        "representation": "storage",
                    }
                },
            },
        )

        return format_json_response(
            {
                **preview,
                "confirmation_required": False,
                "updated_page": _simplify_page_ref(response),
                "actual_page_url": _normalize_webui_link(
                    response.get("_links", {}).get("base", "") or client.config.url,
                    response.get("_links", {}).get("webui", ""),
                ),
            }
        )
    except ReadOnlyModeError as error:
        configured_root_url = ""
        if client is not None:
            configured_root_url = client.config.write_root_page_url or ""
        return _format_readonly_mode_response(configured_root_url, str(error))
    except ConfigurationError as error:
        return format_error_response("ConfigurationError", str(error))
    except AuthenticationError as error:
        return format_error_response("AuthenticationError", str(error))
    except (
        ValidationError,
        NotFoundError,
        WriteGuardError,
        ApprovalRequiredError,
        ApprovalMismatchError,
    ) as error:
        return format_error_response(type(error).__name__, str(error))
    except (APIError, NetworkError) as error:
        return format_error_response(type(error).__name__, str(error))
    except Exception as error:
        return format_error_response(
            "UnexpectedError",
            f"Unexpected error: {error}",
        )
