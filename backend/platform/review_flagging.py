import math
import os
from collections.abc import Mapping
from numbers import Real


DEFAULT_REVIEW_FLAG_THRESHOLD = 0.60
REVIEW_FLAG_THRESHOLD_ENV = "PLATFORM_REVIEW_FLAG_THRESHOLD"
REVIEW_FLAG_RULE_VERSION = "low-confidence-review-v1"
REVIEW_FLAG_DESCRIPTION = (
    "Low-confidence review flag: an operational research heuristic based on the highest "
    "uncalibrated model softmax probability. It is not a diagnosis, clinical risk score, "
    "or validated measure of model uncertainty."
)
CLASS_LABELS = ("Glioma", "Meningioma", "No Tumor", "Pituitary")
PROBABILITY_TOLERANCE = 1e-6


def validate_threshold(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Review flag threshold must be a finite number from 0 to 1")
    try:
        threshold = float(value)
    except OverflowError as exc:
        raise ValueError("Review flag threshold must be a finite number from 0 to 1") from exc
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("Review flag threshold must be a finite number from 0 to 1")
    return threshold


def configured_threshold():
    raw = os.getenv(REVIEW_FLAG_THRESHOLD_ENV)
    if raw is None:
        return DEFAULT_REVIEW_FLAG_THRESHOLD
    try:
        threshold = float(raw)
    except ValueError as exc:
        raise ValueError(
            f"{REVIEW_FLAG_THRESHOLD_ENV} must be a finite number from 0 to 1"
        ) from exc
    return validate_threshold(threshold)


def _unavailable(threshold, reason):
    return {
        "review_flag": "unavailable",
        "review_flag_reason": reason,
        "review_flag_threshold": threshold,
        "review_flag_probability": None,
        "review_flag_rule_version": REVIEW_FLAG_RULE_VERSION,
    }


def _matches_probability(value, expected):
    if expected is None:
        return value is None
    if isinstance(value, bool) or not isinstance(value, Real):
        return False
    try:
        number = float(value)
    except OverflowError:
        return False
    return math.isfinite(number) and number == expected


def calculate_review_flag(probabilities, threshold=None):
    threshold = validate_threshold(
        configured_threshold() if threshold is None else threshold
    )
    if not isinstance(probabilities, Mapping) or set(probabilities) != set(CLASS_LABELS):
        return _unavailable(threshold, "probability_distribution_missing_or_invalid")

    values = []
    for label in CLASS_LABELS:
        value = probabilities[label]
        if isinstance(value, bool) or not isinstance(value, Real):
            return _unavailable(threshold, "probability_distribution_missing_or_invalid")
        try:
            number = float(value)
        except OverflowError:
            return _unavailable(threshold, "probability_distribution_missing_or_invalid")
        if not math.isfinite(number) or not 0 <= number <= 1:
            return _unavailable(threshold, "probability_distribution_missing_or_invalid")
        values.append(number)

    if abs(math.fsum(values) - 1.0) > PROBABILITY_TOLERANCE:
        return _unavailable(threshold, "probability_distribution_missing_or_invalid")

    highest = max(values)
    flagged = highest < threshold
    return {
        "review_flag": "flagged" if flagged else "unflagged",
        "review_flag_reason": (
            "maximum_probability_below_threshold"
            if flagged
            else "maximum_probability_at_or_above_threshold"
        ),
        "review_flag_threshold": threshold,
        "review_flag_probability": highest,
        "review_flag_rule_version": REVIEW_FLAG_RULE_VERSION,
    }


def aggregate_review_flags(connection, org):
    row = connection.execute(
        """select count(*) total_images,
            count(*) filter(where result->>'review_flag'='flagged'
                and result->>'review_flag_rule_version'=%s
                and jsonb_typeof(result->'review_flag_threshold')='number'
                and jsonb_typeof(result->'review_flag_probability')='number'
                and jsonb_typeof(result->'review_flag_reason')='string') flagged,
            count(*) filter(where result->>'review_flag'='unflagged'
                and result->>'review_flag_rule_version'=%s
                and jsonb_typeof(result->'review_flag_threshold')='number'
                and jsonb_typeof(result->'review_flag_probability')='number'
                and jsonb_typeof(result->'review_flag_reason')='string') unflagged
            from mri_analyses m join mri_images im on im.id=m.image
            join batch_items i on i.id=im.item join batch_jobs j on j.id=i.job
            where j.org=%s""",
        (REVIEW_FLAG_RULE_VERSION, REVIEW_FLAG_RULE_VERSION, org),
    ).fetchone()
    flagged = int(row["flagged"])
    unflagged = int(row["unflagged"])
    total_images = int(row["total_images"])
    return {
        "rule_version": REVIEW_FLAG_RULE_VERSION,
        "threshold": configured_threshold(),
        "description": REVIEW_FLAG_DESCRIPTION,
        "total_images": total_images,
        "flagged": flagged,
        "unflagged": unflagged,
        "total_valid": flagged + unflagged,
        "unavailable": total_images - flagged - unflagged,
    }


def public_review_result(result):
    if not isinstance(result, dict):
        return result

    stored_threshold = result.get("review_flag_threshold")
    stored_version = result.get("review_flag_rule_version")
    stored_flag = result.get("review_flag")
    stored_reason = result.get("review_flag_reason")
    stored_probability = result.get("review_flag_probability")
    if (
        stored_threshold is None
        or stored_version is None
        or stored_flag is None
        or stored_reason is None
        or stored_probability is None and stored_flag != "unavailable"
    ):
        state = _unavailable(None, "flag_metadata_not_stored")
    elif stored_version != REVIEW_FLAG_RULE_VERSION:
        state = _unavailable(None, "unsupported_flag_rule_version")
    else:
        try:
            expected = calculate_review_flag(
                result.get("probabilities"), stored_threshold
            )
        except ValueError:
            expected = _unavailable(None, "stored_flag_metadata_invalid")
        if (
            stored_flag != expected["review_flag"]
            or stored_reason != expected["review_flag_reason"]
            or not _matches_probability(
                stored_probability, expected["review_flag_probability"]
            )
        ):
            state = _unavailable(None, "stored_flag_metadata_invalid")
        else:
            state = expected
    return {**result, **state}
