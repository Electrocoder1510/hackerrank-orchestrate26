"""Narrow, parameterized retrieval API for case-scoped evidence.

The reasoning layer must consume ``CaseEvidence`` and cannot execute SQL.  Queries
are deliberately kept here so cutoff and ownership rules have one enforcement point.
"""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from sqlite3 import Row

from evidence.policy import metric_status

from .briefs import load_campaign_brief
from .requests import load_request
from .database import DatabaseGateway
from .models import (
    AbTestArm,
    Ad,
    AdLimit,
    CaseEvidence,
    Delivery,
    OutcomeReport,
    Scope,
    SecondaryReport,
    VideoSegment,
)


class EvidenceRepository:
    """Retrieves all evidence that is authorized and visible for one decision."""

    def __init__(self, dataset_dir: Path) -> None:
        self._dataset_dir = dataset_dir

    @staticmethod
    def _build(model: type[object], row: Row, **derived: object) -> object:
        values = {field.name: row[field.name] for field in fields(model) if field.name in row.keys()}
        values.update(derived)
        return model(**values)

    def get_case_evidence(self, *, case_id: str, campaign_id: str, as_of: str) -> CaseEvidence:
        """Return the complete, cutoff-filtered evidence bundle for one request.

        All three identifiers are required.  The campaign is enforced at the ad
        boundary and the case is enforced at the scope boundary.
        """
        request = load_request(
            dataset_dir=self._dataset_dir,
            case_id=case_id,
            campaign_id=campaign_id,
            as_of=as_of,
        )
        with DatabaseGateway(self._dataset_dir) as db:
            campaign_brief = load_campaign_brief(
                dataset_dir=self._dataset_dir, campaign_id=campaign_id
            )
            scopes = self._scopes(db, case_id=case_id)
            ads = self._ads(db, campaign_id=campaign_id)
            deliveries = self._deliveries(db, case_id=case_id, campaign_id=campaign_id, as_of=as_of)
            delivery_ids = tuple(delivery.delivery_id for delivery in deliveries)
            return CaseEvidence(
                case_id=case_id,
                campaign_id=campaign_id,
                as_of=as_of,
                request=request,
                campaign_brief=campaign_brief,
                scopes=tuple(scopes),
                ads=tuple(ads),
                deliveries=tuple(deliveries),
                outcomes=tuple(self._outcomes(db, delivery_ids=delivery_ids, as_of=as_of)),
                secondary_reports=tuple(self._secondary_reports(db, delivery_ids=delivery_ids, as_of=as_of)),
                ad_limits=tuple(self._ad_limits(db, case_id=case_id, campaign_id=campaign_id, as_of=as_of)),
                ab_test_arms=tuple(self._ab_test_arms(db, delivery_ids=delivery_ids, as_of=as_of)),
                video_segments=tuple(self._video_segments(db, delivery_ids=delivery_ids, as_of=as_of)),
            )

    def _scopes(self, db: DatabaseGateway, *, case_id: str) -> list[Scope]:
        rows = db._connection_for("case_scopes").execute(
            "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id", (case_id,)
        ).fetchall()
        if not rows:
            raise LookupError(f"No case scopes supplied for {case_id!r}")
        return [self._build(Scope, row, eligible=bool(row["eligible"])) for row in rows]  # type: ignore[list-item]

    def _ads(self, db: DatabaseGateway, *, campaign_id: str) -> list[Ad]:
        rows = db._connection_for("ads").execute(
            "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id", (campaign_id,)
        ).fetchall()
        return [self._build(Ad, row) for row in rows]  # type: ignore[list-item]

    def _deliveries(self, db: DatabaseGateway, *, case_id: str, campaign_id: str, as_of: str) -> list[Delivery]:
        rows = db._connection_for("delivery_report").execute(
            """
            SELECT d.*
            FROM delivery_report AS d
            JOIN case_scopes.case_scopes AS s ON s.scope_id = d.scope_id
            JOIN ads.ads AS a ON a.ad_id = d.ad_id
            WHERE s.case_id = ? AND a.campaign_id = ? AND d.delivery_date <= ?
            ORDER BY d.delivery_date, d.delivery_id
            """,
            (case_id, campaign_id, as_of),
        ).fetchall()
        return [self._build(Delivery, row) for row in rows]  # type: ignore[list-item]

    @staticmethod
    def _in_clause(values: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
        if not values:
            return "(NULL)", ()
        return "(" + ",".join("?" for _ in values) + ")", values

    def _outcomes(self, db: DatabaseGateway, *, delivery_ids: tuple[str, ...], as_of: str) -> list[OutcomeReport]:
        clause, params = self._in_clause(delivery_ids)
        rows = db._connection_for("outcome_reports").execute(
            f"SELECT * FROM outcome_reports WHERE delivery_id IN {clause} AND reported_on <= ? ORDER BY report_id",
            (*params, as_of),
        ).fetchall()
        return [self._build(OutcomeReport, row, status=metric_status(reported_on=row["reported_on"], settles_on=row["settles_on"], value_present=row["count"] is not None, as_of=as_of)) for row in rows]  # type: ignore[list-item]

    def _secondary_reports(self, db: DatabaseGateway, *, delivery_ids: tuple[str, ...], as_of: str) -> list[SecondaryReport]:
        clause, params = self._in_clause(delivery_ids)
        rows = db._connection_for("secondary_reports").execute(
            f"SELECT * FROM secondary_reports WHERE delivery_id IN {clause} AND reported_on <= ? ORDER BY report_id",
            (*params, as_of),
        ).fetchall()
        return [self._build(SecondaryReport, row, status=metric_status(reported_on=row["reported_on"], settles_on=row["settles_on"], value_present=row["numerator"] is not None and row["denominator"] is not None, as_of=as_of)) for row in rows]  # type: ignore[list-item]

    def _ad_limits(self, db: DatabaseGateway, *, case_id: str, campaign_id: str, as_of: str) -> list[AdLimit]:
        rows = db._connection_for("ad_limits").execute(
            """
            SELECT l.*
            FROM ad_limits AS l
            JOIN case_scopes.case_scopes AS s ON s.scope_id = l.scope_id
            JOIN ads.ads AS a ON a.ad_id = l.ad_id
            WHERE s.case_id = ? AND a.campaign_id = ?
              AND l.reported_on <= ? AND l.effective_on <= ?
            ORDER BY l.limit_id
            """,
            (case_id, campaign_id, as_of, as_of),
        ).fetchall()
        return [self._build(AdLimit, row) for row in rows]  # type: ignore[list-item]

    def _ab_test_arms(self, db: DatabaseGateway, *, delivery_ids: tuple[str, ...], as_of: str) -> list[AbTestArm]:
        clause, params = self._in_clause(delivery_ids)
        rows = db._connection_for("ab_tests").execute(
            f"SELECT * FROM ab_tests WHERE delivery_id IN {clause} AND reported_on <= ? ORDER BY comparison_id, arm_id, delivery_id",
            (*params, as_of),
        ).fetchall()
        return [self._build(AbTestArm, row) for row in rows]  # type: ignore[list-item]

    def _video_segments(self, db: DatabaseGateway, *, delivery_ids: tuple[str, ...], as_of: str) -> list[VideoSegment]:
        clause, params = self._in_clause(delivery_ids)
        rows = db._connection_for("video_segment_metrics").execute(
            f"SELECT * FROM video_segment_metrics WHERE delivery_id IN {clause} AND reported_on <= ? ORDER BY segment_report_id",
            (*params, as_of),
        ).fetchall()
        return [self._build(VideoSegment, row) for row in rows]  # type: ignore[list-item]
