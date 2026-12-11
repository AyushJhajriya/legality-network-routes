from datetime import datetime, timezone

import pytest

from routing.models import RouteQuery

pytestmark = pytest.mark.django_db


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


@pytest.fixture
def make_history():
    def make(source, destination, created_at, total_ns=1_000_000, path=None):
        record = RouteQuery.objects.create(
            source=source, destination=destination, total_latency_ns=total_ns, path=path or [source, destination]
        )
        RouteQuery.objects.filter(pk=record.pk).update(created_at=at(created_at))  # auto_now_add ignores given values
        return record.pk
    return make


@pytest.fixture
def history(make_history):
    return {
        "a_d_old": make_history("ServerA", "ServerD", "2026-02-20 14:32:00", 23_400_000, ["ServerA", "ServerB", "ServerD"]),
        "b_c": make_history("ServerB", "ServerC", "2026-02-20 15:10:00", 10_100_000),
        "a_c": make_history("ServerA", "ServerC", "2026-02-21 09:00:00"),
        "a_d_new": make_history("ServerA", "ServerD", "2026-02-22 23:59:59"),
    }


def ids(response):
    return [row["id"] for row in response.json()]


def get(api, **params):
    return api.get("/routes/history", params)


class TestHistoryListing:
    def test_returns_spec_shape(self, api, history):
        row = next(r for r in get(api).json() if r["id"] == history["a_d_old"])

        assert row == {
            "id": history["a_d_old"],
            "source": "ServerA",
            "destination": "ServerD",
            "total_latency": 23.4,
            "path": ["ServerA", "ServerB", "ServerD"],
            "created_at": "2026-02-20T14:32:00Z",
        }

    def test_newest_first(self, api, history):
        assert ids(get(api)) == [history["a_d_new"], history["a_c"], history["b_c"], history["a_d_old"]]

    def test_same_timestamp_breaks_ties_by_newest_id(self, api, make_history):
        first = make_history("X", "Y", "2026-01-01 00:00:00")
        second = make_history("X", "Y", "2026-01-01 00:00:00")

        assert ids(get(api)) == [second, first]

    def test_empty_history_is_an_empty_list(self, api):
        response = get(api)

        assert response.status_code == 200
        assert response.json() == []

    def test_costs_one_query(self, api, history, django_assert_num_queries):
        with django_assert_num_queries(1):
            get(api, source="ServerA", date_from="2026-02-20")


class TestHistoryFilters:
    def test_by_source(self, api, history):
        assert ids(get(api, source="ServerA")) == [history["a_d_new"], history["a_c"], history["a_d_old"]]

    def test_by_destination(self, api, history):
        assert ids(get(api, destination="ServerC")) == [history["a_c"], history["b_c"]]

    def test_by_source_and_destination(self, api, history):
        assert ids(get(api, source="ServerA", destination="ServerD")) == [history["a_d_new"], history["a_d_old"]]

    def test_limit_keeps_the_newest(self, api, history):
        assert ids(get(api, limit=2)) == [history["a_d_new"], history["a_c"]]

    def test_default_limit_is_100(self, api, make_history):
        for minute in range(105):
            make_history("X", "Y", f"2026-03-01 10:{minute // 60:02d}:{minute % 60:02d}")

        assert len(get(api).json()) == 100

    def test_datetime_range_is_inclusive(self, api, history):
        response = get(api, date_from="2026-02-20T15:10:00Z", date_to="2026-02-21T09:00:00Z")

        assert ids(response) == [history["a_c"], history["b_c"]]

    def test_date_only_date_to_covers_the_whole_day(self, api, history):
        assert ids(get(api, date_from="2026-02-22", date_to="2026-02-22")) == [history["a_d_new"]]

    def test_naive_datetimes_are_treated_as_utc(self, api, history):
        assert ids(get(api, date_to="2026-02-20T14:32:00")) == [history["a_d_old"]]

    def test_offsets_are_respected(self, api, history):
        # 20:02 at +05:30 is 14:32 UTC
        assert ids(get(api, date_from="2026-02-20T20:02:00+05:30", date_to="2026-02-20T20:02:00+05:30")) == [history["a_d_old"]]


class TestHistoryValidation:
    @pytest.mark.parametrize("limit", ["0", "-1", "abc", "1001", "2.5"])
    def test_rejects_invalid_limit(self, api, limit):
        response = get(api, limit=limit)

        assert response.status_code == 400
        assert response.json()["error"].startswith("limit:")

    def test_accepts_maximum_limit(self, api):
        assert get(api, limit=1000).status_code == 200

    @pytest.mark.parametrize("field", ["date_from", "date_to"])
    @pytest.mark.parametrize("value", ["yesterday", "2026-13-01", "20-02-2026", "2026-02-30"])
    def test_rejects_invalid_dates(self, api, field, value):
        response = get(api, **{field: value})

        assert response.status_code == 400
        assert response.json()["error"].startswith(f"{field}:")

    def test_rejects_date_from_after_date_to(self, api):
        response = get(api, date_from="2026-02-22", date_to="2026-02-21")

        assert response.status_code == 400
        assert response.json()["error"] == "date_from must not be after date_to."

    def test_post_is_not_allowed(self, api):
        assert api.post("/routes/history", {}, format="json").status_code == 405
