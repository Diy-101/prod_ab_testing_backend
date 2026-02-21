# tests.unit.test_decision_service.py

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.schemas.decide import DecideRequest
from app.services.decision_service import DecisionService


def _make_variant(id: str, value: str, weight: int) -> MagicMock:
    v = MagicMock()
    v.id = id
    v.value = value
    v.weight = weight
    return v


class TestDecisionServiceUnitTests:
    class TestTargetingRules:
        @pytest.mark.parametrize(
            "targeting_rules, context, expected",
            [
                (None, {}, True),
                ({}, {}, True),
                ({"country": ["RU", "BY"]}, {"country": "RU"}, True),
                ({"country": ["RU", "BY"]}, {"country": "US"}, False),
                ({"country": "RU"}, {"country": "RU"}, True),
                ({"country": "RU"}, {"country": "US"}, False),
                (
                    {"country": ["RU", "BY"], "segment": ["premium"]},
                    {"country": "RU", "segment": "premium"},
                    True,
                ),
                (
                    {"country": ["RU", "BY"], "segment": ["premium"]},
                    {"country": "RU", "segment": "free"},
                    False,
                ),
            ],
        )
        def test_matches_targeting(self, targeting_rules, context, expected):
            assert DecisionService._matches_targeting(targeting_rules, context) == expected

    class TestTraffic:
        @pytest.mark.parametrize(
            "subject_id, salt, traffic_percentage, expected",
            [
                ("user1", "salt1", 100, True),
                ("user1", "salt1", 0, False),
                ("user1", "salt1", 50, True),
                ("user2", "salt1", 1, False),
            ],
        )
        def test_in_traffic(self, subject_id, salt, traffic_percentage, expected):
            assert DecisionService._in_traffic(subject_id, salt, traffic_percentage) == expected

        def test_same_user_same_result(self):
            result1 = DecisionService._in_traffic("user1", "salt1", 50)
            result2 = DecisionService._in_traffic("user1", "salt1", 50)
            assert result1 == result2

    class TestPickVariant:
        @pytest.mark.parametrize(
            "subject_id, salt, variants, expected",
            [
                ("user1", "salt1", [{"id": "v1", "value": "A", "weight": 100}], "v1"),
                (
                    "user1",
                    "salt1",
                    [
                        {"id": "v1", "value": "A", "weight": 50},
                        {"id": "v2", "value": "B", "weight": 50},
                    ],
                    "v1",
                ),
                (
                    "user2",
                    "salt1",
                    [
                        {"id": "v1", "value": "A", "weight": 50},
                        {"id": "v2", "value": "B", "weight": 50},
                    ],
                    "v2",
                ),
            ],
        )
        def test_pick_variant(self, subject_id, salt, variants, expected):
            variants = [_make_variant(v["id"], v["value"], v["weight"]) for v in variants]
            assert DecisionService._pick_variant(subject_id, salt, variants).id == expected  # type: ignore

        def test_pick_variant_same_user_same_variant(self):
            v1 = _make_variant("v1", "A", 50)
            v2 = _make_variant("v2", "B", 50)
            result1 = DecisionService._pick_variant("user1", "salt1", [v1, v2])
            result2 = DecisionService._pick_variant("user1", "salt1", [v1, v2])
            assert result1.id == result2.id  # type: ignore

    @pytest.mark.asyncio
    class TestDecideForFlag:
        async def test_flag_not_found_raises(self, decision_service):
            decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=None)
            with pytest.raises(ApiHTTPException) as exc:
                await decision_service._decide_for_flag("missing", "user1", {})
            assert exc.value.api_code == ErrorCode.FLAG_NOT_FOUND

        async def test_no_experiment_returns_default(self, decision_service):
            flag = MagicMock(key="my-flag", default_value="off")
            decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
            decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(
                return_value=None
            )
            saved = MagicMock(value="off", id="dec-1", experiment_id=None, variant_id=None)
            decision_service.decision_repository.create = AsyncMock(return_value=saved)

            result = await decision_service._decide_for_flag("my-flag", "user1", {})
            assert result.value == "off"
            assert result.experiment_id is None

        async def test_targeting_fails_returns_default(self, decision_service):
            flag = MagicMock(key="my-flag", default_value="off")
            experiment = MagicMock(targeting_rules={"country": ["RU"]})
            decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
            decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(
                return_value=experiment
            )
            saved = MagicMock(value="off", id="dec-1", experiment_id=None, variant_id=None)
            decision_service.decision_repository.create = AsyncMock(return_value=saved)

            result = await decision_service._decide_for_flag("my-flag", "user1", {"country": "US"})
            assert result.value == "off"

    @pytest.mark.asyncio
    class TestDecide:
        async def test_all_ok_returns_200(self, decision_service):
            flag = MagicMock(key="flag1", default_value="off")
            decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
            decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(
                return_value=None
            )
            saved = MagicMock(value="off", id="dec-1", experiment_id=None, variant_id=None)
            decision_service.decision_repository.create = AsyncMock(return_value=saved)

            request = DecideRequest(subject_id="user1", flags=["flag1"])
            response, status = await decision_service.decide(request)
            assert status == 200
            assert not response.errors

        async def test_missing_flag_returns_207(self, decision_service):
            decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=None)

            request = DecideRequest(subject_id="user1", flags=["missing"])
            response, status = await decision_service.decide(request)
            assert status == 207
            assert "missing" in response.errors
