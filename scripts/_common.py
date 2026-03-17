"""Common utilities for the local Confluence guarded-write skill.

This is a small compatibility layer derived from the upstream
langpingxue/atlassian-skills readonly implementation, narrowed to
Confluence-only use.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from dotenv import load_dotenv


_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    load_dotenv(dotenv_path=_env_path, override=False)


class ConfigurationError(Exception):
    pass


class AuthenticationError(Exception):
    pass


class ValidationError(Exception):
    pass


class NotFoundError(Exception):
    pass


class APIError(Exception):
    pass


class NetworkError(Exception):
    pass


class ReadOnlyModeError(Exception):
    pass


class WriteGuardError(Exception):
    pass


class ApprovalRequiredError(Exception):
    pass


class ApprovalMismatchError(Exception):
    pass


def format_error_response(error_type: str, message: str, details: str = "") -> str:
    payload: Dict[str, Any] = {
        "success": False,
        "error": message,
        "error_type": error_type,
    }
    if details:
        payload["details"] = details
    return json.dumps(payload, ensure_ascii=False, indent=2)


def format_json_response(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


@dataclass
class AtlassianCredentials:
    confluence_url: Optional[str] = None
    confluence_username: Optional[str] = None
    confluence_api_token: Optional[str] = None
    confluence_pat_token: Optional[str] = None
    confluence_ssl_verify: bool = True
    confluence_write_root_page_url: Optional[str] = None

    def is_confluence_available(self) -> bool:
        if not self.confluence_url:
            return False
        has_pat = bool(self.confluence_pat_token)
        has_basic = bool(self.confluence_username and self.confluence_api_token)
        return has_pat or has_basic

    def is_guarded_write_available(self) -> bool:
        return self.is_confluence_available() and bool(
            (self.confluence_write_root_page_url or "").strip()
        )


class AtlassianConfig:
    def __init__(
        self,
        url: str,
        username: Optional[str] = None,
        api_token: Optional[str] = None,
        pat_token: Optional[str] = None,
        ssl_verify: bool = True,
        write_root_page_url: Optional[str] = None,
    ):
        self.url = url.rstrip("/") if url else ""
        self.username = username
        self.api_token = api_token
        self.pat_token = pat_token
        self.ssl_verify = ssl_verify
        self.write_root_page_url = (write_root_page_url or "").strip() or None

        if pat_token:
            self.auth_type = "pat"
        elif username and api_token:
            self.auth_type = "basic"
        else:
            self.auth_type = "unknown"

        self._validate()

    @classmethod
    def from_env(cls, prefix: str) -> "AtlassianConfig":
        url = os.getenv(f"{prefix}_URL", "")
        username = os.getenv(f"{prefix}_USERNAME")
        api_token = os.getenv(f"{prefix}_API_TOKEN")
        pat_token = os.getenv(f"{prefix}_PAT_TOKEN")
        write_root_page_url = os.getenv(f"{prefix}_WRITE_ROOT_PAGE_URL")
        ssl_verify_str = os.getenv(f"{prefix}_SSL_VERIFY", "true").lower()
        ssl_verify = ssl_verify_str in ("true", "1", "yes", "on")
        return cls(
            url=url,
            username=username,
            api_token=api_token,
            pat_token=pat_token,
            ssl_verify=ssl_verify,
            write_root_page_url=write_root_page_url,
        )

    @classmethod
    def from_credentials(cls, credentials: AtlassianCredentials) -> "AtlassianConfig":
        return cls(
            url=credentials.confluence_url or "",
            username=credentials.confluence_username,
            api_token=credentials.confluence_api_token,
            pat_token=credentials.confluence_pat_token,
            ssl_verify=credentials.confluence_ssl_verify,
            write_root_page_url=credentials.confluence_write_root_page_url,
        )

    def _validate(self) -> None:
        if not self.url:
            raise ConfigurationError(
                "Missing required configuration: CONFLUENCE_URL."
            )
        has_pat = bool(self.pat_token)
        has_basic = bool(self.username and self.api_token)
        if not has_pat and not has_basic:
            raise ConfigurationError(
                "Missing authentication credentials for Confluence. "
                "Provide CONFLUENCE_PAT_TOKEN or "
                "CONFLUENCE_USERNAME + CONFLUENCE_API_TOKEN."
            )

    def is_guarded_write_enabled(self) -> bool:
        return bool(self.write_root_page_url)

    def readonly_reason(self) -> Optional[str]:
        if self.is_guarded_write_enabled():
            return None
        return (
            "Missing CONFLUENCE_WRITE_ROOT_PAGE_URL; "
            "forcing read-only mode for create/update operations."
        )


class AtlassianClient:
    def __init__(self, config: AtlassianConfig):
        self.config = config
        self.ssl_verify = config.ssl_verify
        self.session = requests.Session()

        if config.auth_type == "pat":
            self.session.headers.update({"Authorization": f"Bearer {config.pat_token}"})
        elif config.auth_type == "basic":
            self.session.auth = (config.username, config.api_token)

        self.session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )

    def request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.config.url}{path}"
        try:
            response = self.session.request(
                method=method,
                url=url,
                params=params,
                json=data,
                timeout=30,
                verify=self.ssl_verify,
            )
            self._handle_error(response)
            return response.json() if response.content else {}
        except requests.exceptions.Timeout:
            raise NetworkError("Request timed out")
        except requests.exceptions.ConnectionError as e:
            raise NetworkError(f"Connection failed: {e}")
        except requests.exceptions.RequestException as e:
            raise NetworkError(f"Network error: {e}")

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, data: Optional[Dict[str, Any]] = None) -> Any:
        return self.request("POST", path, data=data)

    def put(self, path: str, data: Optional[Dict[str, Any]] = None) -> Any:
        return self.request("PUT", path, data=data)

    def _handle_error(self, response: requests.Response) -> None:
        if response.status_code < 400:
            return

        message = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                message = (
                    body.get("message")
                    or body.get("error")
                    or body.get("reason")
                    or ""
                )
        except ValueError:
            message = response.text.strip()

        message = message or f"HTTP {response.status_code}"

        if response.status_code in (401, 403):
            raise AuthenticationError(message)
        if response.status_code == 404:
            raise NotFoundError(message)
        raise APIError(message)


def get_confluence_client(
    credentials: Optional[AtlassianCredentials] = None,
) -> AtlassianClient:
    config = (
        AtlassianConfig.from_credentials(credentials)
        if credentials
        else AtlassianConfig.from_env("CONFLUENCE")
    )
    return AtlassianClient(config)
