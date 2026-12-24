import pytest

from backend.platform.review_flagging import (
    CLASS_LABELS,
    REVIEW_FLAG_DESCRIPTION,
    REVIEW_FLAG_RULE_VERSION,
    aggregate_review_flags,
    calculate_review_flag,
    configured_threshold,
    public_review_result,
)


def distribution(maximum, label="Glioma"):
    remainder = (1 - maximum) / 3
    return {
        key: maximum if key == label else remainder
        for key in CLASS_LABELS
    }


def test_probability_just_below_threshold_is_flagged_without_rounding():
    result = calculate_review_flag(distribution(0.5999999), 0.60)

    assert result["review_flag"] == "flagged"
    assert result["review_flag_probability"] == 0.5999999
    assert result["review_flag_threshold"] == 0.60
    assert result["review_flag_rule_version"] == REVIEW_FLAG_RULE_VERSION


def test_probability_equal_to_threshold_is_not_flagged():
    result = calculate_review_flag(distribution(0.60), 0.60)

    assert result["review_flag"] == "unflagged"
    assert result["review_flag_probability"] == 0.60


def test_probability_above_threshold_is_not_flagged():
    assert calculate_review_flag(distribution(0.600001), 0.60)["review_flag"] == "unflagged"


@pytest.mark.parametrize("label", CLASS_LABELS)
def test_each_supported_class_is_evaluated_in_the_existing_class_set(label):
    probabilities = {key: float(key == label) for key in CLASS_LABELS}

    result = calculate_review_flag(probabilities, 0.60)

    assert result["review_flag"] == "unflagged"
    assert result["review_flag_probability"] == 1.0


@pytest.mark.parametrize(
    "probabilities",
    [
        None,
        {},
        {"Glioma": 1.0},
        {**distribution(0.5), "Other": 0.0},
        {**distribution(0.5), "Glioma": None},
        {**distribution(0.5), "Glioma": True},
        {**distribution(0.5), "Glioma": float("nan")},
        {**distribution(0.5), "Glioma": float("inf")},
        {**distribution(0.5), "Glioma": -0.1},
        {**distribution(0.5), "Glioma": 1.1},
        {**distribution(0.5), "No Tumor": 0.1},
    ],
)
def test_missing_invalid_or_non_distribution_probabilities_are_unavailable(probabilities):
    result = calculate_review_flag(probabilities, 0.60)

    assert result["review_flag"] == "unavailable"
    assert result["review_flag_probability"] is None
    assert result["review_flag_threshold"] == 0.60
    assert result["review_flag_rule_version"] == REVIEW_FLAG_RULE_VERSION


def test_probability_values_must_form_a_distribution():
    result = calculate_review_flag(
        {"Glioma": 0.4, "Meningioma": 0.3, "No Tumor": 0.2, "Pituitary": 0.05},
        0.60,
    )

    assert result["review_flag"] == "unavailable"


def test_historical_records_without_flag_metadata_remain_unavailable():
    result = public_review_result(
        {"probabilities": distribution(0.9), "predicted_class": "Glioma"}
    )

    assert result["review_flag"] == "unavailable"
    assert result["review_flag_reason"] == "flag_metadata_not_stored"
    assert result["review_flag_threshold"] is None


def test_records_api_exposes_valid_flags_and_keeps_legacy_flags_unavailable():
    from backend.platform.queries import records

    probabilities = distribution(0.8)
    persisted = {
        "probabilities": probabilities,
        **calculate_review_flag(probabilities, 0.60),
    }
    rows = [
        {"id": "new", "result": persisted},
        {"id": "historical", "result": {"probabilities": distribution(0.9)}},
    ]

    class Result:
        def fetchall(self):
            return rows

    class Connection:
        def execute(self, *_):
            return Result()

    response = records(Connection(), "org")

    assert response[0]["result"]["review_flag"] == "unflagged"
    assert response[0]["result"]["review_flag_probability"] == 0.8
    assert response[1]["result"]["review_flag"] == "unavailable"
    assert response[1]["result"]["review_flag_reason"] == "flag_metadata_not_stored"


def test_stored_flag_must_match_the_canonical_rule():
    probabilities = distribution(0.59)
    persisted = {
        "probabilities": probabilities,
        **calculate_review_flag(probabilities, 0.60),
    }
    persisted["review_flag"] = "unflagged"

    result = public_review_result(persisted)

    assert result["review_flag"] == "unavailable"
    assert result["review_flag_reason"] == "stored_flag_metadata_invalid"


def test_stored_boolean_probability_is_not_accepted_as_numeric():
    probabilities = distribution(1.0)
    persisted = {
        "probabilities": probabilities,
        **calculate_review_flag(probabilities, 0.60),
        "review_flag_probability": True,
    }

    result = public_review_result(persisted)

    assert result["review_flag"] == "unavailable"
    assert result["review_flag_reason"] == "stored_flag_metadata_invalid"


def test_configured_threshold_changes_without_model_code_changes(monkeypatch):
    monkeypatch.setenv("PLATFORM_REVIEW_FLAG_THRESHOLD", "0.70")

    assert configured_threshold() == 0.70
    assert calculate_review_flag(distribution(0.65))["review_flag"] == "flagged"


@pytest.mark.parametrize("raw", ["nan", "inf", "-0.1", "1.1", "invalid"])
def test_invalid_configured_threshold_fails_explicitly(monkeypatch, raw):
    monkeypatch.setenv("PLATFORM_REVIEW_FLAG_THRESHOLD", raw)

    with pytest.raises(ValueError):
        configured_threshold()


def test_organization_scoped_flag_aggregate_is_unpaginated(monkeypatch):
    class Result:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class Connection:
        def __init__(self):
            self.statement = ""
            self.params = ()

        def execute(self, statement, params=()):
            self.statement = statement
            self.params = params
            return Result({"total_images": 4, "flagged": 1, "unflagged": 2})

    connection = Connection()
    monkeypatch.setenv("PLATFORM_REVIEW_FLAG_THRESHOLD", "0.60")

    response = aggregate_review_flags(connection, "org-one")

    assert response == {
        "rule_version": REVIEW_FLAG_RULE_VERSION,
        "threshold": 0.60,
        "description": REVIEW_FLAG_DESCRIPTION,
        "total_images": 4,
        "flagged": 1,
        "unflagged": 2,
        "total_valid": 3,
        "unavailable": 1,
    }
    assert "where j.org=%s" in connection.statement
    assert connection.params[-1] == "org-one"
    assert "limit" not in connection.statement.lower()
    assert "offset" not in connection.statement.lower()


def test_overview_api_exposes_aggregate_fields_without_changing_review_tasks(monkeypatch):
    pytest.importorskip("redis")
    pytest.importorskip("psycopg")
    import importlib.util
    import sys
    import types

    if importlib.util.find_spec("resource") is None:
        resource_stub = types.ModuleType("resource")
        resource_stub.RUSAGE_SELF = 0
        resource_stub.getrusage = lambda _who: types.SimpleNamespace(ru_maxrss=0)
        monkeypatch.setitem(sys.modules, "resource", resource_stub)
    from backend.platform import api

    class Result:
        def __init__(self, row=None, rows=None):
            self.row = row
            self.rows = rows or []

        def fetchone(self):
            return self.row

        def fetchall(self):
            return self.rows

    class Connection:
        def __init__(self):
            self.statements = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def execute(self, statement, params=()):
            self.statements.append((statement, params))
            if "result->>'review_flag'='flagged'" in statement:
                return Result({"total_images": 3, "flagged": 1, "unflagged": 1})
            if "filter(where j.kind='mri'" in statement:
                return Result({"images": 2, "reports": 0, "studies": 0, "patients": 0,
                               "duplicates": 0, "failed": 0, "pending": 0, "reviews": 1})
            return Result(rows=[])

    connection = Connection()
    monkeypatch.setattr(api, "connect", lambda: connection)
    monkeypatch.setattr(api.queries, "batches", lambda _connection, _org: [])
    monkeypatch.setenv("PLATFORM_REVIEW_FLAG_THRESHOLD", "0.60")

    response = api.overview({"org": "org-one"})

    assert response["review_flagging"]["flagged"] == 1
    assert response["review_flagging"]["unflagged"] == 1
    assert response["review_flagging"]["unavailable"] == 1
    assert response["totals"]["reviews"] == 1
    assert all(
        not sql.lstrip().lower().startswith(("insert", "update", "delete"))
        for sql, _ in connection.statements
    )
    aggregate_sql, aggregate_params = connection.statements[0]
    assert "where j.org=%s" in aggregate_sql
    assert aggregate_params[-1] == "org-one"
