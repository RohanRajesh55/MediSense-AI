"""NLM RxNorm REST API connector for medication name normalization."""

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.text_utils import pick_approximate_candidate
from medisense.schemas import NormalizedDrug, ToolTraceEntry

RXNORM_BASE = "https://rxnav.nlm.nih.gov/REST"


class RxNormConnector:
    """Resolve brand names, generic names, and misspellings to canonical RxCUI/ingredients."""

    def __init__(self, client: CachedAPIClient) -> None:
        self._client = client

    async def normalize_drug(self, drug_name: str) -> tuple[NormalizedDrug, list[ToolTraceEntry]]:
        """Normalize *drug_name* to an RxCUI and active ingredient name."""
        query = drug_name.strip()
        traces: list[ToolTraceEntry] = []
        if not query:
            return NormalizedDrug(query=drug_name, canonical_name="", match_type="unmapped"), traces

        # 1. Exact/normalized lookup
        exact_data, trace = await self._client.get_json(
            "rxnorm.rxcui",
            f"{RXNORM_BASE}/rxcui.json",
            params={"name": query, "search": 2},
            ttl_seconds=604800,
            tool_name="rxnorm_lookup",
        )
        traces.append(trace)

        rxcui: str | None = None
        match_type: str = "unmapped"
        id_list = (exact_data or {}).get("idGroup", {}).get("rxnormId") or []
        if id_list:
            rxcui = str(id_list[0])
            match_type = "exact"
        else:
            # 2. Approximate spelling/synonym fallback
            approx_data, approx_trace = await self._client.get_json(
                "rxnorm.approx",
                f"{RXNORM_BASE}/approximateTerm.json",
                params={"term": query, "maxEntries": 3},
                ttl_seconds=604800,
                tool_name="rxnorm_approximate",
            )
            traces.append(approx_trace)
            candidates = (approx_data or {}).get("approximateGroup", {}).get("candidate") or []
            # Only accept fuzzy hits whose name is close to the input; weak matches stay
            # unmapped instead of resolving arbitrary strings to unrelated RxCUIs.
            picked = pick_approximate_candidate(query, candidates)
            if picked:
                rxcui = picked
                match_type = "approximate"

        if not rxcui:
            return (
                NormalizedDrug(
                    query=query,
                    rxcui=None,
                    canonical_name=query.lower(),
                    ingredient_name=query.lower(),
                    match_type="unmapped",
                ),
                traces,
            )

        # 3. Fetch concept properties
        props_data, prop_trace = await self._client.get_json(
            "rxnorm.properties",
            f"{RXNORM_BASE}/rxcui/{rxcui}/properties.json",
            ttl_seconds=604800,
            tool_name="rxnorm_properties",
        )
        traces.append(prop_trace)
        props = (props_data or {}).get("properties") or {}
        canonical = str(props.get("name") or query).strip()
        tty = props.get("tty")
        synonym = props.get("synonym")
        synonyms = [synonym] if synonym else []

        # 4. If brand/dose-form concept, resolve base ingredient(s) (tty=IN)
        ingredient_name: str | None = canonical.lower() if tty == "IN" else None
        if ingredient_name is None:
            rel_data, rel_trace = await self._client.get_json(
                "rxnorm.related",
                f"{RXNORM_BASE}/rxcui/{rxcui}/related.json",
                params={"tty": "IN"},
                ttl_seconds=604800,
                tool_name="rxnorm_ingredient",
            )
            traces.append(rel_trace)
            groups = (rel_data or {}).get("relatedGroup", {}).get("conceptGroup") or []
            ingredients: list[str] = []
            for group in groups:
                for cp in group.get("conceptProperties") or []:
                    name = cp.get("name")
                    if name:
                        ingredients.append(str(name).lower())
            if ingredients:
                ingredient_name = ", ".join(dict.fromkeys(ingredients))

        return (
            NormalizedDrug(
                query=query,
                rxcui=rxcui,
                canonical_name=canonical,
                ingredient_name=ingredient_name or canonical.lower(),
                term_type=tty,
                synonyms=synonyms,
                match_type=match_type,  # type: ignore[arg-type]
            ),
            traces,
        )
