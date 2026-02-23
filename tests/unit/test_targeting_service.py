import pytest

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.services.targeting_service import TargetingService


@pytest.fixture
def targeting_service():
    return TargetingService()


class TestTargetingService:
    @pytest.mark.parametrize(
        "targeting, context, expected",
        [
            ({"dsl": "user.country IN ['RU']"}, {"user": {"country": "BY"}}, False),
            ({"dsl": "user.country IN ['RU']"}, {"user": {"country": "RU"}}, True),
            ({"dsl": "user.country IN ['RU']"}, {"country": "RU"}, True),
            (
                {"dsl": "user.country IN ['RU']"},
                {"user": {"country": "RU", "segment": "premium"}},
                True,
            ),
            ({"dsl": "app.version>='1.0.0'"}, {"app": {"version": "0.9.0"}}, False),
            ({"dsl": "app.version>='1.0.0'"}, {"app": {"version": "1.0.0"}}, True),
            ({"dsl": "user.birthday>=2000-01-01"}, {"user": {"birthday": "1999-12-31"}}, False),
            ({"dsl": "user.birthday>=2000-01-01"}, {"user": {"birthday": "2000-01-01"}}, True),
        ],
    )
    def test_matches_targeting(self, targeting_service, targeting, context, expected):
        assert targeting_service.matches_targeting(targeting, context) == expected

    def test_matches_targeting_invalid_dsl(self, targeting_service):
        with pytest.raises(ApiHTTPException) as exc:
            targeting_service.matches_targeting(
                {"dsl": "country IN ['RU']"}, {"user": {"country": "BY"}}
            )
        assert exc.value.api_code == ErrorCode.VALIDATION_FAILED
