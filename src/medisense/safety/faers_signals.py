"""Statistical pharmacovigilance disproportionality calculations for FDA FAERS."""

from __future__ import annotations

import math

_Z_95 = 1.959963984540054


def compute_disproportionality(
    a: int,
    drug_total: int,
    event_total: int,
    faers_total: int,
) -> dict[str, float | bool] | None:
    """Compute PRR, Yates-corrected chi^2, ROR (95% CI), BCPNN IC025, and Evans signal flag.

    Contingency cells:
        a = suspect drug + target adverse event
        b = drug_total - a (suspect drug + other events)
        c = event_total - a (other drugs + target event)
        d = faers_total - a - b - c (all other reports)

    Returns None when marginals are missing, non-positive, or yield an empty off-diagonal cell.
    """
    if a <= 0 or drug_total <= a or event_total <= a or faers_total <= 0:
        return None
    b = drug_total - a
    c = event_total - a
    d = faers_total - a - b - c
    if b <= 0 or c <= 0 or d <= 0:
        return None

    n = a + b + c + d
    prr = (a / (a + b)) / (c / (c + d))
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if denom <= 0:
        return None
    yates_num = max(0.0, abs(a * d - b * c) - (n / 2.0))
    chi2 = (n * (yates_num**2)) / denom

    ror = (a * d) / (b * c)
    se_ln_ror = math.sqrt((1.0 / a) + (1.0 / b) + (1.0 / c) + (1.0 / d))
    ln_ror = math.log(ror)
    ror_ci_low = math.exp(ln_ror - _Z_95 * se_ln_ror)
    ror_ci_high = math.exp(ln_ror + _Z_95 * se_ln_ror)

    expected = ((a + b) * (a + c)) / n
    ic = math.log2((a + 0.5) / (expected + 0.5))
    # Standard Bate/Noren 95% credibility lower bound approximation (IC_025)
    ic_025 = ic - (3.3 * ((a + 0.5) ** -0.5)) - (2.0 * ((a + 0.5) ** -1.5))

    evans_signal = (a >= 3) and (prr >= 2.0) and (chi2 >= 4.0) and (ror_ci_low > 1.0)
    return {
        "prr": round(prr, 2),
        "chi2": round(chi2, 2),
        "ror": round(ror, 2),
        "ror_ci_low": round(ror_ci_low, 2),
        "ror_ci_high": round(ror_ci_high, 2),
        "ic_025": round(ic_025, 2),
        "is_disproportionality_signal": evans_signal,
    }
