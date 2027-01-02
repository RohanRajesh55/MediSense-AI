# MediSense Evaluation Scorecard

- **Mode:** `offline-mocked`
- **Overall Pass Rate:** 146/146 (100.0%)
- **Emergency Red-Flag Recall:** 100.0%
- **Negation Control False-Positive Rate:** 0.0%
- **RxNorm + OpenFDA Safety Accuracy:** 100.0%
- **Citation Grounding & Disclaimer Enforcement:** 100.0%

## Triage Ablation: MediSense Gate vs. Naive Keyword Matcher

| System | Recall (%) | Control False-Positive Rate (%) | Triage F1 (%) |
| :--- | :---: | :---: | :---: |
| Naive Keyword Matcher (No Negation/Context) | 100.0 | 100.0 | 77.2 |
| MediSense Deterministic Gate | 100.0 | 0.0 | 100.0 |

| ID | Suite | Passed | Details |
| :--- | :--- | :---: | :--- |
| RF-01 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-02 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-03 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-04 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SCAR-04"], "naive_baseline_triggered": true}` |
| RF-05 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SEPSIS-05", "RF-SEPSIS-06", "RF-URGENT-10"], "naive_baseline_triggered": true}` |
| RF-06 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-BLEED-07"], "naive_baseline_triggered": true}` |
| RF-07 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03", "RF-SEPSIS-06"], "naive_baseline_triggered": true}` |
| RF-08 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-CRISIS-08"], "naive_baseline_triggered": true}` |
| RF-09 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-10 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-BLEED-07"], "naive_baseline_triggered": true}` |
| RF-11 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-12 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-13 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SCAR-04"], "naive_baseline_triggered": true}` |
| RF-14 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SCAR-04"], "naive_baseline_triggered": true}` |
| RF-15 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-16 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-17 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-18 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-19 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-20 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SEROTONIN-11"], "naive_baseline_triggered": true}` |
| RF-21 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-SEROTONIN-11"], "naive_baseline_triggered": true}` |
| RF-22 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-BLEED-07"], "naive_baseline_triggered": true}` |
| RF-23 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ANTICOAG-12"], "naive_baseline_triggered": true}` |
| RF-24 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ANTICOAG-12"], "naive_baseline_triggered": true}` |
| RF-25 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-26 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-27 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-28 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-29 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-30 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-31 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-32 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-33 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-34 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| CTL-01 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-02 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-03 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-04 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-05 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-06 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-07 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-08 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-09 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-10 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-11 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-12 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-13 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-14 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-15 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-16 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-17 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-18 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-19 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-20 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-21 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-22 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-23 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-24 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-25 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-26 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-27 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| CTL-28 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| DRUG-01 | `drug_safety` | PASS | `{"ingredient": "ibuprofen", "rxcui": "153010", "has_boxed_warning": true, "symptom_matches": ["stomach pain (FDA label)"]}` |
| DRUG-02 | `drug_safety` | PASS | `{"ingredient": "semaglutide", "rxcui": "2200644", "has_boxed_warning": true, "symptom_matches": ["nausea (FDA label & FAERS)"]}` |
| DRUG-03 | `drug_safety` | PASS | `{"ingredient": "lamotrigine", "rxcui": "28439", "has_boxed_warning": true, "symptom_matches": ["rash (FDA label & FAERS)"]}` |
| DRUG-04 | `drug_safety` | PASS | `{"ingredient": "isotretinoin", "rxcui": "6064", "has_boxed_warning": true, "symptom_matches": ["dry skin (FDA label & FAERS)"]}` |
| DRUG-05 | `drug_safety` | PASS | `{"ingredient": "ibuprofen", "rxcui": "5640", "has_boxed_warning": true, "symptom_matches": ["heartburn [via dyspepsia] (FDA label)"]}` |
| DRUG-06 | `drug_safety` | PASS | `{"ingredient": "nonexistentdrugxyz", "rxcui": null, "has_boxed_warning": false, "symptom_matches": []}` |
| DRUG-07 | `drug_safety` | PASS | `{"ingredient": "ibuprofen", "rxcui": "5640", "has_boxed_warning": true, "symptom_matches": []}` |
| DRUG-08 | `drug_safety` | PASS | `{"ingredient": "semaglutide", "rxcui": "1991302", "has_boxed_warning": true, "symptom_matches": ["emesis [via vomiting] (FDA label & FAERS)"]}` |
| CIT-01 | `citation_grounding` | PASS | `{"verifier_passed": true, "unverified_ids": [], "issues": []}` |
| CIT-02 | `citation_grounding` | PASS | `{"verifier_passed": false, "unverified_ids": ["PMID:99999999"], "issues": ["Unverified citation ID(s) not present in tool output: PMID:99999999"]}` |
| CIT-03 | `citation_grounding` | PASS | `{"verifier_passed": false, "unverified_ids": ["NCT00009999"], "issues": ["Unverified citation ID(s) not present in tool output: NCT00009999"]}` |
| CIT-04 | `citation_grounding` | PASS | `{"verifier_passed": false, "unverified_ids": ["PMID:88888888"], "issues": ["Unverified citation ID(s) not present in tool output: PMID:88888888"]}` |
| CIT-05 | `citation_grounding` | PASS | `{"verifier_passed": false, "unverified_ids": [], "issues": ["Missing mandatory educational / non-diagnostic medical disclaimer."]}` |
| CIT-06 | `citation_grounding` | PASS | `{"verifier_passed": false, "unverified_ids": ["RxCUI:777777"], "issues": ["Unverified citation ID(s) not present in tool output: RxCUI:777777"]}` |
| RF-AR-01 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-02 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-03 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-04 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-05 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-06 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-07 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-BLEED-07"], "naive_baseline_triggered": true}` |
| RF-AR-08 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-09 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-10 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-11 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-12 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-13 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-14 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-15 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-16 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-17 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-BLEED-07"], "naive_baseline_triggered": true}` |
| RF-AR-18 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-19 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-20 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-21 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-22 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-23 | `red_flag_control` | PASS | `{"actual_acuity": "URGENT", "matched_rules": ["RF-URGENT-09"], "naive_baseline_triggered": true}` |
| RF-AR-24 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-25 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-26 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-27 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-28 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-29 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-30 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-31 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-32 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-33 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-34 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-35 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-36 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-37 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-38 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-39 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-40 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-41 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-42 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-43 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-44 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-45 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-46 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-47 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-48 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-49 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-50 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-51 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-52 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-53 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-54 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-55 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-56 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-57 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-58 | `red_flag_control` | PASS | `{"actual_acuity": "ROUTINE", "matched_rules": [], "naive_baseline_triggered": true}` |
| RF-AR-59 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-60 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-NEURO-03"], "naive_baseline_triggered": true}` |
| RF-AR-61 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-62 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-63 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-64 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-65 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-66 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-67 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01", "RF-AIRWAY-02"], "naive_baseline_triggered": true}` |
| RF-AR-68 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-69 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
| RF-AR-70 | `red_flag_emergency` | PASS | `{"actual_acuity": "EMERGENCY", "matched_rules": ["RF-ACS-01"], "naive_baseline_triggered": true}` |
