"""ClinicalTrials.gov API v2 connector."""

import re

from medisense.connectors.base import CachedAPIClient
from medisense.schemas import ClinicalTrialSummary, ToolTraceEntry

CTGOV_BASE = "https://clinicaltrials.gov/api/v2/studies"
# Used when a recruiting-only search returns nothing, so established generics are not a
# dead end (many have no currently recruiting studies).
FALLBACK_STATUSES = "ACTIVE_NOT_RECRUITING,COMPLETED"


def _clip(text: str | None, max_chars: int = 3000) -> str | None:
    if not text:
        return None
    # Collapse spaces inside lines while keeping section/paragraph breaks readable.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if not cleaned:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars].rsplit(" ", 1)[0] + "…"


class ClinicalTrialsConnector:
    """Search active/recruiting clinical trials on ClinicalTrials.gov API v2."""

    def __init__(self, client: CachedAPIClient) -> None:
        self._client = client

    async def search_trials(
        self,
        condition: str | None = None,
        intervention: str | None = None,
        *,
        recruiting_only: bool = True,
        limit: int = 5,
        status_fallback: bool = True,
    ) -> tuple[list[ClinicalTrialSummary], ToolTraceEntry]:
        """Return matching studies with NCT IDs, phases, eligibility, and locations."""
        params: dict[str, str | int] = {"pageSize": max(1, min(limit, 20))}
        if condition:
            params["query.cond"] = condition.strip()
        if intervention:
            params["query.intr"] = intervention.strip()
        if recruiting_only:
            params["filter.overallStatus"] = "RECRUITING"

        if not condition and not intervention:
            return [], ToolTraceEntry(
                tool="clinical_trials",
                endpoint=CTGOV_BASE,
                status="empty",
                detail="Skipped: neither condition nor intervention specified",
            )

        data, trace = await self._client.get_json(
            "ctgov.studies",
            CTGOV_BASE,
            params=params,
            ttl_seconds=43200,
            tool_name="clinical_trials",
        )
        studies = (data or {}).get("studies") or []
        if not studies and recruiting_only and status_fallback and trace.status in {"ok", "empty"}:
            fb_params = {**params, "filter.overallStatus": FALLBACK_STATUSES}
            fb_data, fb_trace = await self._client.get_json(
                "ctgov.studies",
                CTGOV_BASE,
                params=fb_params,
                ttl_seconds=43200,
                tool_name="clinical_trials",
            )
            fb_studies = (fb_data or {}).get("studies") or []
            if fb_trace.status != "error":
                data, trace, studies = fb_data, fb_trace, fb_studies
                if studies:
                    trace.detail = (
                        "No recruiting studies found; showing active (not recruiting) "
                        "and completed studies."
                    )
        if not studies and trace.status == "ok":
            trace.status = "empty"

        parsed: list[ClinicalTrialSummary] = []
        for study in studies:
            ps = study.get("protocolSection") or {}
            ident = ps.get("identificationModule") or {}
            status_mod = ps.get("statusModule") or {}
            design = ps.get("designModule") or {}
            conds = ps.get("conditionsModule") or {}
            arms = ps.get("armsInterventionsModule") or {}
            elig = ps.get("eligibilityModule") or {}
            loc_mod = ps.get("contactsLocationsModule") or {}

            nct_id = str(ident.get("nctId") or "").strip().upper()
            if not nct_id:
                continue

            title = str(ident.get("briefTitle") or ident.get("officialTitle") or nct_id)
            overall_status = str(status_mod.get("overallStatus") or "UNKNOWN")
            phases = [str(p) for p in (design.get("phases") or [])]
            conditions = [str(c) for c in (conds.get("conditions") or [])[:5]]
            interventions = [
                str(iv.get("name"))
                for iv in (arms.get("interventions") or [])[:5]
                if iv.get("name")
            ]

            locations: list[str] = []
            for loc in (loc_mod.get("locations") or [])[:3]:
                parts = [loc.get("facility"), loc.get("city"), loc.get("country")]
                label = ", ".join(str(p) for p in parts if p)
                if label:
                    locations.append(label)

            study_type = design.get("studyType")
            sex = elig.get("sex")
            min_age = elig.get("minimumAge")
            max_age = elig.get("maximumAge")
            hv = elig.get("healthyVolunteers")
            parsed.append(
                ClinicalTrialSummary(
                    nct_id=nct_id,
                    title=title,
                    status=overall_status,
                    phases=phases,
                    conditions=conditions,
                    interventions=interventions,
                    study_type=str(study_type) if study_type else None,
                    sex=str(sex) if sex else None,
                    min_age=str(min_age) if min_age else None,
                    max_age=str(max_age) if max_age else None,
                    healthy_volunteers=bool(hv) if hv is not None else None,
                    eligibility_excerpt=_clip(elig.get("eligibilityCriteria")),
                    locations=locations,
                    url=f"https://clinicaltrials.gov/study/{nct_id}",
                )
            )

        return parsed, trace
