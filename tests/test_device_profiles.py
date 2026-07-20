from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from corx_relay_tool.services.device_profiles import (
    DeviceProfile,
    DeviceProfileStore,
    default_profile_path,
)


class DeviceProfileStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.path = Path(self.temporary_directory.name) / "nested" / "profiles.json"

    def test_missing_file_loads_three_site_defaults_without_writing(self) -> None:
        store = DeviceProfileStore(self.path)

        profiles = store.load()

        self.assertEqual(
            [(item.name, item.host) for item in profiles],
            [
                ("示例继电器 1", "192.0.2.10"),
                ("示例继电器 2", "192.0.2.20"),
                ("示例继电器 3", "192.0.2.30"),
            ],
        )
        for profile in profiles:
            self.assertEqual(profile.mode, "legacy_tcp")
            self.assertEqual(profile.port, 50000)
            self.assertEqual(profile.timeout_ms, 1200)
            self.assertEqual(profile.retries, 1)
            self.assertEqual(profile.unit_id, 1)
            self.assertEqual(profile.coil_base, 0)
        self.assertEqual(store.last_profile_id, "device-1")
        self.assertIsNone(store.load_warning)
        self.assertFalse(self.path.exists())

    def test_save_and_load_round_trip_with_document_schema(self) -> None:
        store = DeviceProfileStore(self.path)
        profiles = [
            DeviceProfile(
                profile_id="laser-room",
                name="激光雷达机房",
                host="relay.local",
                port=502,
                mode="modbus_tcp",
                timeout_ms=2000,
                retries=2,
                unit_id=7,
                coil_base=10,
            )
        ]

        store.save(profiles, "laser-room")

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(raw), {"schema_version", "last_profile_id", "profiles"})
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(raw["last_profile_id"], "laser-room")
        loaded_store = DeviceProfileStore(self.path)
        self.assertEqual(loaded_store.load(), profiles)
        self.assertEqual(loaded_store.last_profile_id, "laser-room")
        self.assertIsNone(loaded_store.load_warning)

    def test_corrupt_json_is_nonfatal_and_reports_warning(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"schema_version": ', encoding="utf-8")
        store = DeviceProfileStore(self.path)

        profiles = store.load()

        self.assertEqual(len(profiles), 3)
        self.assertIsInstance(store.load_warning, str)
        self.assertIn("默认配置", store.load_warning)
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"schema_version": ')

    def test_invalid_document_is_nonfatal_and_reports_warning(self) -> None:
        invalid = {
            "schema_version": 1,
            "last_profile_id": "missing",
            "profiles": [],
        }
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(invalid), encoding="utf-8")
        store = DeviceProfileStore(self.path)

        profiles = store.load()

        self.assertEqual(len(profiles), 3)
        self.assertTrue(store.load_warning)

    def test_validation_rejects_bad_values_and_duplicate_ids(self) -> None:
        invalid_values = (
            {"profile_id": "bad id"},
            {"host": "192.0.2.999"},
            {"port": 0},
            {"mode": "telnet"},
            {"timeout_ms": 99},
            {"retries": 4},
            {"unit_id": 256},
            {"coil_base": 65532},
        )
        base = {
            "profile_id": "valid",
            "name": "有效配置",
            "host": "192.0.2.10",
        }
        for changes in invalid_values:
            values = dict(base)
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises((TypeError, ValueError)):
                    DeviceProfile(**values)

        profile = DeviceProfile(**base)
        with self.assertRaises(ValueError):
            DeviceProfileStore(self.path).save([profile, profile], "valid")

    def test_last_profile_must_reference_a_saved_profile(self) -> None:
        profile = DeviceProfile("one", "一号", "192.168.1.1")
        store = DeviceProfileStore(self.path)

        with self.assertRaises(ValueError):
            store.save([profile], "not-there")

    def test_failed_replace_preserves_previous_file_and_cleans_temp(self) -> None:
        store = DeviceProfileStore(self.path)
        store.save()
        original = self.path.read_bytes()
        changed = [DeviceProfile("new", "新配置", "192.168.1.2")]

        with mock.patch(
            "corx_relay_tool.services.device_profiles.os.replace",
            side_effect=OSError("simulated interruption"),
        ):
            with self.assertRaises(OSError):
                store.save(changed, "new")

        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_profile_helpers_preserve_order_and_selection(self) -> None:
        store = DeviceProfileStore(self.path)
        replacement = DeviceProfile(
            "device-2", "示例继电器 2 备用", "192.0.2.21"
        )
        store.upsert(replacement)
        store.select("device-2")

        self.assertIs(store.get("device-2"), replacement)
        self.assertEqual(store.last_profile_id, "device-2")
        self.assertTrue(store.delete("device-2"))
        self.assertEqual(store.last_profile_id, "device-1")
        self.assertFalse(store.delete("does-not-exist"))

    def test_linux_default_path_honours_xdg_config_home(self) -> None:
        with mock.patch(
            "corx_relay_tool.services.device_profiles.sys.platform", "linux"
        ), mock.patch.dict(
            os.environ, {"XDG_CONFIG_HOME": "/tmp/custom-config"}, clear=False
        ):
            path = default_profile_path()

        self.assertEqual(
            path,
            Path("/tmp/custom-config/corx-tools/corx-relay-debugger/device_profiles.json"),
        )


if __name__ == "__main__":
    unittest.main()
