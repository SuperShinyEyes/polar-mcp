from __future__ import annotations

import unittest
from datetime import date

from polar_core.errors import PolicyViolation
from polar_core.models import DateRange, DisclosureGrant
from polar_core.privacy import (
    bound_nested_sequences,
    contains_forbidden_keys,
    redact_payload,
)


class DateRangeTests(unittest.TestCase):
    def test_range_is_exclusive_end_and_chunks_without_gaps(self) -> None:
        period = DateRange.parse("2026-08-01", "2026-08-05")

        self.assertEqual(period.days, 4)
        self.assertEqual(
            period.chunks(2),
            (
                DateRange(date(2026, 8, 1), date(2026, 8, 3)),
                DateRange(date(2026, 8, 3), date(2026, 8, 5)),
            ),
        )

    def test_rejects_invalid_dates_and_empty_ranges(self) -> None:
        with self.assertRaises(PolicyViolation):
            DateRange.parse("08/01/2026", "2026-08-02")
        with self.assertRaises(PolicyViolation):
            DateRange.parse("2026-08-01", "2026-08-01")

    def test_sensitive_disclosures_need_confirmation(self) -> None:
        with self.assertRaises(PolicyViolation):
            DisclosureGrant(raw_data=True).validate()
        with self.assertRaises(PolicyViolation):
            DisclosureGrant(precise_location=True).validate()
        DisclosureGrant(raw_data=True, user_confirmed=True).validate()


class PrivacyTests(unittest.TestCase):
    def test_redacts_secrets_identifiers_and_location_recursively(self) -> None:
        payload = {
            "access_token": "secret",
            "profile": {"polarUserId": "subject", "email": "a@example.com"},
            "session": {
                "identifier": {"id": "record-id"},
                "startLatitude": 60.1,
                "gpsCoordinates": [60.1, 24.9],
                "deviceId": "watch-id",
                "oauthAccessToken": "another-secret",
                "distanceMeters": 10_000,
            },
        }

        clean = redact_payload(payload)

        self.assertFalse(contains_forbidden_keys(clean))
        self.assertEqual(clean["session"]["identifier"]["id"], "record-id")
        self.assertEqual(clean["session"]["distanceMeters"], 10_000)
        self.assertNotIn("access_token", clean)

    def test_location_can_only_be_preserved_by_explicit_call(self) -> None:
        clean = redact_payload({"latitude": 60.1}, allow_precise_location=True)
        self.assertEqual(clean, {"latitude": 60.1})

    def test_nested_sequences_are_bounded_without_mutating_input(self) -> None:
        payload = {"samples": [1, 2, 3, 4], "nested": {"values": [5, 6, 7]}}
        shaped = bound_nested_sequences(payload, maximum_items=2)

        self.assertTrue(shaped.truncated)
        self.assertEqual(shaped.value, {"samples": [1, 2], "nested": {"values": [5, 6]}})
        self.assertEqual(payload["samples"], [1, 2, 3, 4])


if __name__ == "__main__":
    unittest.main()
