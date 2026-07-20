"""Persistent connection profiles for relay controllers.

The store deliberately has no Qt dependency.  This keeps profile loading
available before the GUI is constructed and makes it usable by command-line
tools as well.  Files are replaced atomically so an interrupted write cannot
leave a partially-written JSON document behind.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union


SCHEMA_VERSION = 1
PROFILE_FILENAME = "device_profiles.json"
SUPPORTED_MODES = frozenset(
    ("legacy_tcp", "legacy_udp", "modbus_tcp", "raw_tcp", "raw_udp")
)

_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_HOST_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_UNSET = object()


def _require_int(name: str, value: Any, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("{} must be an integer".format(name))
    if not minimum <= value <= maximum:
        raise ValueError(
            "{} must be between {} and {}".format(name, minimum, maximum)
        )
    return value


def _validate_host(host: Any) -> str:
    if not isinstance(host, str):
        raise TypeError("host must be a string")
    if not host or host != host.strip():
        raise ValueError("host must not be empty or contain surrounding whitespace")
    if len(host) > 253:
        raise ValueError("host is too long")

    # IP literals (including IPv6) are accepted first.  If it is not an IP,
    # apply conservative DNS hostname validation without doing a network lookup.
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        # A dotted decimal string is clearly intended to be IPv4.  Do not let
        # malformed addresses such as ``192.0.2.999`` fall through and be
        # mistaken for syntactically valid numeric DNS labels.
        if re.fullmatch(r"[0-9.]+", host):
            raise ValueError("host contains an invalid IP address")
        candidate = host[:-1] if host.endswith(".") else host
        labels = candidate.split(".")
        if not candidate or any(not _HOST_LABEL_RE.fullmatch(label) for label in labels):
            raise ValueError("host must be a valid IP address or DNS hostname")
    return host


@dataclass(frozen=True)
class DeviceProfile:
    """A named set of network and protocol parameters for one relay device."""

    profile_id: str
    name: str
    host: str
    port: int = 50000
    mode: str = "legacy_tcp"
    timeout_ms: int = 1200
    retries: int = 1
    unit_id: int = 1
    coil_base: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.profile_id, str):
            raise TypeError("profile_id must be a string")
        if not _PROFILE_ID_RE.fullmatch(self.profile_id):
            raise ValueError(
                "profile_id must be 1-64 ASCII letters, digits, '.', '_' or '-'"
            )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if (
            not self.name
            or self.name != self.name.strip()
            or len(self.name) > 100
            or any(ord(character) < 32 for character in self.name)
        ):
            raise ValueError("name must be 1-100 printable characters")
        _validate_host(self.host)
        _require_int("port", self.port, 1, 65535)
        if not isinstance(self.mode, str):
            raise TypeError("mode must be a string")
        if self.mode not in SUPPORTED_MODES:
            raise ValueError("unsupported connection mode: {}".format(self.mode))
        _require_int("timeout_ms", self.timeout_ms, 100, 10000)
        _require_int("retries", self.retries, 0, 3)
        _require_int("unit_id", self.unit_id, 0, 255)
        _require_int("coil_base", self.coil_base, 0, 65531)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "mode": self.mode,
            "timeout_ms": self.timeout_ms,
            "retries": self.retries,
            "unit_id": self.unit_id,
            "coil_base": self.coil_base,
        }

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> "DeviceProfile":
        if not isinstance(values, Mapping):
            raise TypeError("each profile must be a JSON object")
        required = {
            "profile_id",
            "name",
            "host",
            "port",
            "mode",
            "timeout_ms",
            "retries",
            "unit_id",
            "coil_base",
        }
        keys = set(values.keys())
        missing = required - keys
        unknown = keys - required
        if missing:
            raise ValueError(
                "profile is missing fields: {}".format(", ".join(sorted(missing)))
            )
        if unknown:
            raise ValueError(
                "profile contains unknown fields: {}".format(", ".join(sorted(unknown)))
            )
        return cls(
            profile_id=values["profile_id"],
            name=values["name"],
            host=values["host"],
            port=values["port"],
            mode=values["mode"],
            timeout_ms=values["timeout_ms"],
            retries=values["retries"],
            unit_id=values["unit_id"],
            coil_base=values["coil_base"],
        )


def default_profiles() -> List[DeviceProfile]:
    """Return fresh profile objects for three anonymous example devices."""

    return [
        DeviceProfile(profile_id="device-1", name="示例继电器 1", host="192.0.2.10"),
        DeviceProfile(profile_id="device-2", name="示例继电器 2", host="192.0.2.20"),
        DeviceProfile(profile_id="device-3", name="示例继电器 3", host="192.0.2.30"),
    ]


def default_profile_path() -> Path:
    """Return the per-user profile path without creating any directories."""

    if sys.platform.startswith("win"):
        root = os.environ.get("APPDATA")
        base = Path(root) if root else Path.home() / "AppData" / "Roaming"
    else:
        root = os.environ.get("XDG_CONFIG_HOME")
        base = Path(root) if root else Path.home() / ".config"
    return base / "corx-tools" / "corx-relay-debugger" / PROFILE_FILENAME


class DeviceProfileStore:
    """Load and atomically save a collection of :class:`DeviceProfile` values.

    ``load_warning`` is intentionally non-fatal: if a file is unreadable,
    malformed, or fails validation, :meth:`load` returns the built-in profiles
    and leaves the original file untouched for diagnosis.
    """

    def __init__(self, path: Optional[Union[str, os.PathLike]] = None) -> None:
        self.path = Path(path) if path is not None else default_profile_path()
        self.profiles = default_profiles()
        self.last_profile_id: Optional[str] = self.profiles[0].profile_id
        self.load_warning: Optional[str] = None

    def _use_defaults(self, warning: Optional[str] = None) -> List[DeviceProfile]:
        self.profiles = default_profiles()
        self.last_profile_id = self.profiles[0].profile_id
        self.load_warning = warning
        return list(self.profiles)

    @staticmethod
    def _validate_collection(profiles: Sequence[DeviceProfile]) -> List[DeviceProfile]:
        if isinstance(profiles, (str, bytes)) or not isinstance(profiles, Sequence):
            raise TypeError("profiles must be a sequence of DeviceProfile values")
        checked = list(profiles)
        identifiers = set()
        for profile in checked:
            if not isinstance(profile, DeviceProfile):
                raise TypeError("profiles must contain only DeviceProfile values")
            if profile.profile_id in identifiers:
                raise ValueError("duplicate profile_id: {}".format(profile.profile_id))
            identifiers.add(profile.profile_id)
        return checked

    @classmethod
    def _decode_document(
        cls, document: Any
    ) -> Tuple[List[DeviceProfile], Optional[str]]:
        if not isinstance(document, dict):
            raise ValueError("profile document must be a JSON object")
        required = {"schema_version", "last_profile_id", "profiles"}
        keys = set(document.keys())
        if keys != required:
            missing = required - keys
            unknown = keys - required
            details = []
            if missing:
                details.append("missing {}".format(", ".join(sorted(missing))))
            if unknown:
                details.append("unknown {}".format(", ".join(sorted(unknown))))
            raise ValueError("invalid profile document fields ({})".format("; ".join(details)))
        if document["schema_version"] != SCHEMA_VERSION or isinstance(
            document["schema_version"], bool
        ):
            raise ValueError("unsupported profile schema_version")
        raw_profiles = document["profiles"]
        if not isinstance(raw_profiles, list):
            raise TypeError("profiles must be a JSON array")
        profiles = cls._validate_collection(
            [DeviceProfile.from_dict(item) for item in raw_profiles]
        )
        last_profile_id = document["last_profile_id"]
        if last_profile_id is not None and not isinstance(last_profile_id, str):
            raise TypeError("last_profile_id must be a string or null")
        identifiers = {profile.profile_id for profile in profiles}
        if last_profile_id is not None and last_profile_id not in identifiers:
            raise ValueError("last_profile_id does not reference a saved profile")
        if profiles and last_profile_id is None:
            raise ValueError("last_profile_id is required when profiles are present")
        return profiles, last_profile_id

    def load(self) -> List[DeviceProfile]:
        self.load_warning = None
        try:
            if not self.path.exists():
                return self._use_defaults()
            with self.path.open("r", encoding="utf-8") as stream:
                document = json.load(stream)
            profiles, last_profile_id = self._decode_document(document)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as error:
            warning = "配置文件无效，已加载内置默认配置：{}".format(error)
            return self._use_defaults(warning)

        self.profiles = profiles
        self.last_profile_id = last_profile_id
        return list(self.profiles)

    def save(
        self,
        profiles: Optional[Sequence[DeviceProfile]] = None,
        last_profile_id: Any = _UNSET,
    ) -> None:
        checked = self._validate_collection(
            self.profiles if profiles is None else profiles
        )
        selected = self.last_profile_id if last_profile_id is _UNSET else last_profile_id
        if selected is not None and not isinstance(selected, str):
            raise TypeError("last_profile_id must be a string or None")
        identifiers = {profile.profile_id for profile in checked}
        if selected is not None and selected not in identifiers:
            raise ValueError("last_profile_id does not reference a saved profile")
        if checked and selected is None:
            raise ValueError("last_profile_id is required when profiles are present")

        document = {
            "schema_version": SCHEMA_VERSION,
            "last_profile_id": selected,
            "profiles": [profile.to_dict() for profile in checked],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".{}-".format(self.path.name),
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(document, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, str(self.path))
        except BaseException:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise

        self.profiles = checked
        self.last_profile_id = selected
        self.load_warning = None

    def get(self, profile_id: str) -> Optional[DeviceProfile]:
        for profile in self.profiles:
            if profile.profile_id == profile_id:
                return profile
        return None

    def select(self, profile_id: str) -> None:
        if self.get(profile_id) is None:
            raise KeyError(profile_id)
        self.last_profile_id = profile_id

    def upsert(self, profile: DeviceProfile) -> None:
        if not isinstance(profile, DeviceProfile):
            raise TypeError("profile must be a DeviceProfile")
        for index, existing in enumerate(self.profiles):
            if existing.profile_id == profile.profile_id:
                self.profiles[index] = profile
                return
        self.profiles.append(profile)
        if self.last_profile_id is None:
            self.last_profile_id = profile.profile_id

    def delete(self, profile_id: str) -> bool:
        for index, profile in enumerate(self.profiles):
            if profile.profile_id == profile_id:
                del self.profiles[index]
                if self.last_profile_id == profile_id:
                    self.last_profile_id = (
                        self.profiles[0].profile_id if self.profiles else None
                    )
                return True
        return False
