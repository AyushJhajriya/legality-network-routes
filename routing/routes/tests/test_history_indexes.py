from datetime import datetime, timezone

import pytest
from django.db import connection

from routing.routes.dao import RouteQueryDAO

pytestmark = pytest.mark.django_db


@pytest.fixture
def large_history():
    # Built in SQL: 30k ORM objects per test made this file the slowest in the suite.
    with connection.cursor() as cursor:
        cursor.execute("""
            INSERT INTO route_queries (source, destination, total_latency_ns, path, created_at)
            SELECT 'S' || (i % 50), 'S' || ((i * 7) % 50), i + 1,
                   jsonb_build_array('S' || (i % 50), 'S' || ((i * 7) % 50)),
                   timestamptz '2026-01-01 00:00:00+00' + i * interval '1 second'
            FROM generate_series(0, 29999) AS i
        """)
        cursor.execute("ANALYZE route_queries")


def plan(**filters):
    queryset = RouteQueryDAO.search(limit=100, **filters)
    return queryset.explain()


@pytest.mark.usefixtures("large_history")
@pytest.mark.parametrize(
    "filters, index",
    [
        ({}, "routequery_created_idx"),
        ({"source": "S3"}, "routequery_src_idx"),
        ({"destination": "S21"}, "routequery_dst_idx"),
        ({"date_from": datetime(2026, 1, 1, 5, tzinfo=timezone.utc)}, "routequery_created_idx"),
    ],
)
def test_broad_filters_read_an_index_in_order_without_sorting(filters, index):
    query_plan = plan(**filters)

    assert index in query_plan
    assert "Sort" not in query_plan


@pytest.mark.usefixtures("large_history")
def test_source_and_destination_use_their_index():
    # ~12 expected matches: the planner may fetch them via the index and sort, which is cheaper.
    assert "routequery_src_dst_idx" in plan(source="S3", destination="S21")
