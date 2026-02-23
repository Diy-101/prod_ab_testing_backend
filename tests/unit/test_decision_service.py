from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.schemas.decide import DecideRequest
from app.services.decision_service import DecisionService


@pytest.fixture
def decision_service():
    service = DecisionService(AsyncMock())
    service.feature_flag_repository = SimpleNamespace(get_by_key=AsyncMock())  # type: ignore
    service.experiment_repository = SimpleNamespace(get_active_by_flag_key=AsyncMock())  # type: ignore
    service.decision_repository = SimpleNamespace(
        create=AsyncMock(),
        get_latest_decision=AsyncMock(),
        count_experiment_decisions_since=AsyncMock(return_value=0),
    )  # type: ignore
    service.targeting_service = SimpleNamespace(matches_targeting=MagicMock(return_value=True))  # type: ignore
    return service


def _make_version(
    salt: str = "salt",
    traffic_percentage: int = 100,
    variants: list | None = None,
):
    if variants is None:
        variants = [
            SimpleNamespace(id="v1", value="A", weight=50),
            SimpleNamespace(id="v2", value="B", weight=50),
        ]
    return SimpleNamespace(
        salt=salt,
        traffic_percentage=traffic_percentage,
        targeting_rules={"dsl": "user.country == 'RU'"},
        variants=variants,
    )


def _make_experiment(exp_id: str, version: SimpleNamespace):
    return SimpleNamespace(id=exp_id, current_version=version)


@pytest.mark.asyncio
async def test_decide_returns_default_when_no_experiment(decision_service):
    flag = SimpleNamespace(key="flag", default_value="off")
    decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
    decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(return_value=None)
    decision_service.decision_repository.get_latest_decision = AsyncMock(return_value=None)
    decision_service.decision_repository.create = AsyncMock(
        return_value=SimpleNamespace(
            id="dec-1",
            value="off",
            experiment_id=None,
            variant_id=None,
        )
    )

    request = DecideRequest(subject_id="u1", flags=["flag"])
    response, status = await decision_service.decide(request)

    assert status == 200
    assert response.decisions["flag"].value == "off"
    assert response.decisions["flag"].experiment_id is None


@pytest.mark.asyncio
async def test_decide_idempotent_returns_existing_decision(decision_service):
    flag = SimpleNamespace(key="flag", default_value="off")
    decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
    decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(return_value=None)

    existing = SimpleNamespace(
        id="dec-1",
        value="off",
        experiment_id=None,
        variant_id=None,
    )
    decision_service.decision_repository.get_latest_decision = AsyncMock(return_value=existing)

    request = DecideRequest(subject_id="u1", flags=["flag"])
    response, status = await decision_service.decide(request)

    assert status == 200
    assert response.decisions["flag"].decision_id == "dec-1"
    decision_service.decision_repository.create.assert_not_called()


@pytest.mark.asyncio
async def test_decide_uses_experiment_variant(decision_service):
    flag = SimpleNamespace(key="flag", default_value="off")
    version = _make_version(salt="s1", traffic_percentage=100)
    experiment = _make_experiment("exp-1", version)

    decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
    decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(
        return_value=experiment
    )
    decision_service.decision_repository.get_latest_decision = AsyncMock(return_value=None)
    decision_service.decision_repository.create = AsyncMock(
        return_value=SimpleNamespace(
            id="dec-2",
            value="A",
            experiment_id="exp-1",
            variant_id="v1",
        )
    )

    request = DecideRequest(subject_id="u1", flags=["flag"], context={"country": "RU"})
    response, status = await decision_service.decide(request)

    assert status == 200
    assert response.decisions["flag"].experiment_id == "exp-1"


@pytest.mark.asyncio
async def test_cooldown_forces_default(decision_service):
    decision_service.MAX_EXPERIMENTS_BEFORE_COOLDOWN = 1
    decision_service.decision_repository.count_experiment_decisions_since = AsyncMock(
        return_value=1
    )

    flag = SimpleNamespace(key="flag", default_value="off")
    version = _make_version(salt="s1", traffic_percentage=100)
    experiment = _make_experiment("exp-1", version)

    decision_service.feature_flag_repository.get_by_key = AsyncMock(return_value=flag)
    decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(
        return_value=experiment
    )
    decision_service.decision_repository.get_latest_decision = AsyncMock(return_value=None)
    decision_service.decision_repository.create = AsyncMock(
        return_value=SimpleNamespace(
            id="dec-3",
            value="off",
            experiment_id=None,
            variant_id=None,
        )
    )

    request = DecideRequest(subject_id="u1", flags=["flag"])
    response, status = await decision_service.decide(request)

    assert status == 200
    assert response.decisions["flag"].experiment_id is None


@pytest.mark.asyncio
async def test_limit_active_experiments(decision_service):
    decision_service.MAX_ACTIVE_EXPERIMENTS_PER_SUBJECT = 1
    decision_service._priority_score = MagicMock(
        side_effect=lambda subject_id, experiment_id, salt: 0 if experiment_id == "exp-1" else 10
    )

    flag1 = SimpleNamespace(key="flag-1", default_value="off")
    flag2 = SimpleNamespace(key="flag-2", default_value="off")
    version1 = _make_version(salt="s1", traffic_percentage=100)
    version2 = _make_version(salt="s2", traffic_percentage=100)
    exp1 = _make_experiment("exp-1", version1)
    exp2 = _make_experiment("exp-2", version2)

    async def get_flag(key):
        return flag1 if key == "flag-1" else flag2

    async def get_exp(key):
        return exp1 if key == "flag-1" else exp2

    decision_service.feature_flag_repository.get_by_key = AsyncMock(side_effect=get_flag)
    decision_service.experiment_repository.get_active_by_flag_key = AsyncMock(side_effect=get_exp)
    decision_service.decision_repository.get_latest_decision = AsyncMock(return_value=None)
    decision_service.decision_repository.create = AsyncMock(
        side_effect=lambda decision: SimpleNamespace(
            id="dec",
            value=decision.value,
            experiment_id=decision.experiment_id,
            variant_id=decision.variant_id,
        )
    )

    request = DecideRequest(subject_id="u1", flags=["flag-1", "flag-2"])
    response, status = await decision_service.decide(request)

    assert status == 200
    assert response.decisions["flag-1"].experiment_id == "exp-1"
    assert response.decisions["flag-2"].experiment_id is None
