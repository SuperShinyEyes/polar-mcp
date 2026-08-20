from __future__ import annotations

import inspect
import json
import unittest
from typing import Any

from adapters.read_tools import ReadOnlyPolarTools
from polar_core.clients.base import ApiPage
from polar_core.errors import PolicyViolation
from polar_core.models import DataDomain, DateRange, DisclosureGrant
from polar_core.privacy import contains_forbidden_keys
from polar_core.service import PolarService


class FakeV4:
    api_version = "v4-test"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    async def fetch_activity(self, period: DateRange) -> tuple[ApiPage, ...]:
        return (ApiPage("/activity/list", self.payload),)

    async def fetch_sleep(self, period: DateRange) -> tuple[ApiPage, ...]:
        return (ApiPage("/sleeps", self.payload),)

    async def fetch_recovery(self, period: DateRange) -> tuple[ApiPage, ...]:
        return (ApiPage("/nightly-recharge-results", self.payload),)

    async def fetch_training(self, period: DateRange) -> tuple[ApiPage, ...]:
        return (ApiPage("/training-sessions/list", self.payload),)

    async def fetch_heart_rate(self, period: DateRange) -> tuple[ApiPage, ...]:
        return (ApiPage("/continuous-samples", self.payload),)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_training_result_redacts_and_summarizes_before_return(self) -> None:
        payload = {
            "trainingSessions": [
                {
                    "identifier": {"id": "session-record"},
                    "userId": "subject-id",
                    "accessToken": "credential",
                    "latitude": 60.17,
                    "longitude": 24.94,
                    "distanceMeters": 5_000,
                    "samples": list(range(100)),
                }
            ]
        }
        service = PolarService(FakeV4(payload))  # type: ignore[arg-type]

        result = await service.query(
            DataDomain.TRAINING, DateRange.parse("2026-08-01", "2026-08-02")
        )
        output = result.to_dict()

        self.assertFalse(contains_forbidden_keys(output))
        self.assertEqual(output["items"][0]["identifier"]["id"], "session-record")
        self.assertEqual(output["items"][0]["distanceMeters"], 5_000)
        self.assertEqual(output["items"][0]["samples"]["sample_count"], 100)
        self.assertEqual(output["provenance"]["precise_location"], "redacted")
        self.assertEqual(output["provenance"]["units"]["distanceMeters"], "m")

    async def test_heart_rate_is_a_daily_statistic_not_raw_samples(self) -> None:
        payload = {
            "continuousSamples": {
                "heartRateSamplesPerDay": [
                    {
                        "date": "2026-08-01",
                        "deviceRef": {"deviceId": "watch"},
                        "samples": [
                            {"heartRate": 50},
                            {"heartRate": 70},
                            {"heartRate": 90},
                        ],
                    }
                ]
            }
        }
        service = PolarService(FakeV4(payload))  # type: ignore[arg-type]

        result = await service.query(
            DataDomain.HEART_RATE, DateRange.parse("2026-08-01", "2026-08-02")
        )

        self.assertEqual(
            result.items[0],
            {
                "date": "2026-08-01",
                "sample_count": 3,
                "minimum_bpm": 50,
                "average_bpm": 70.0,
                "maximum_bpm": 90,
            },
        )

    async def test_policy_rejects_large_range_before_http_fetch(self) -> None:
        service = PolarService(FakeV4({}))  # type: ignore[arg-type]
        with self.assertRaises(PolicyViolation):
            await service.query(
                DataDomain.RECOVERY, DateRange.parse("2026-01-01", "2026-02-01")
            )

    async def test_large_strings_are_bounded_within_result_budget(self) -> None:
        payload = {
            "trainingSessions": [
                {"name": f"session-{index}", "note": "x" * 50_000}
                for index in range(50)
            ]
        }
        service = PolarService(FakeV4(payload))  # type: ignore[arg-type]

        result = await service.query(
            DataDomain.TRAINING, DateRange.parse("2026-08-01", "2026-08-02")
        )
        serialized = json.dumps(result.to_dict()).encode()

        self.assertTrue(result.truncated)
        self.assertLessEqual(len(serialized), 100_000)

    async def test_confirmed_location_disclosure_is_core_only(self) -> None:
        payload = {"trainingSessions": [{"latitude": 60.17, "longitude": 24.94}]}
        service = PolarService(FakeV4(payload))  # type: ignore[arg-type]
        result = await service.query(
            DataDomain.TRAINING,
            DateRange.parse("2026-08-01", "2026-08-02"),
            disclosure=DisclosureGrant(precise_location=True, user_confirmed=True),
        )
        self.assertEqual(result.items[0]["latitude"], 60.17)


class AdapterBoundaryTests(unittest.TestCase):
    def test_agent_facing_methods_have_no_raw_location_or_auth_arguments(self) -> None:
        methods = [
            ReadOnlyPolarTools.get_activity,
            ReadOnlyPolarTools.get_sleep,
            ReadOnlyPolarTools.get_recovery,
            ReadOnlyPolarTools.get_training_sessions,
            ReadOnlyPolarTools.get_heart_rate,
        ]
        for method in methods:
            parameters = set(inspect.signature(method).parameters)
            self.assertEqual(parameters, {"self", "start_date", "end_date"})
            self.assertFalse(parameters & {"raw", "location", "token", "authenticate", "revoke"})


if __name__ == "__main__":
    unittest.main()
