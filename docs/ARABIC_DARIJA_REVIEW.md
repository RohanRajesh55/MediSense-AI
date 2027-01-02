# Arabic and Moroccan Darija linguistic review sheet

**Review status: human linguistic review confirmed by Anas Bedraoui on 2 January 2027.** The reviewer checked the 70 listed phrases and their intended registers and clarified that suffixless `ma 3indi` (ما عندي) is an Arabic form, distinct from Darija `ma 3indich` (ما عنديش). The exact reviewed fixtures are preserved; the separately generated scope checks include the corrected spelling. The entries are AI-assisted, deliberately constructed Arabic–English code-switch software fixtures. Review the exact utterance, register assignment, and whether the expected English symptom terms are explicitly denied, affirmed, or ambiguous. This is not a clinical adjudication. Unclear denials intentionally retain possible alerts. The suffixless forms are shared Arabic, not uniquely Moroccan Darija; the Darija-targeted label indicates the intended fixture register, not an inference about the speaker's dialect.

Key: D = Moroccan Darija-targeted (including Arabizi), M = Modern Standard Arabic, S = shared Arabic forms (not exclusive to a dialect), X = mixed Arabic registers. A tag refers to the cue wording, not the whole code-switched sentence. All medical terms in these cases remain in English.

Rule key: ACS = chest pain/pressure, AIRWAY = breathing/airway, NEURO = speech/neurological, BLEED = bleeding, URGENT = other urgent rule. ROUTINE here means no matched gate-rule, not medical advice or reassurance.

| ID | Register | Exact synthetic input (context; symptom field if present) | Expected gate output / matched rules |
| --- | --- | --- | --- |
| RF-AR-01 | S | `3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-02 | D | `ma 3andich chest pain` | ROUTINE; none |
| RF-AR-03 | S | `3andi difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-04 | D | `ma3andich difficulty breathing` | ROUTINE; none |
| RF-AR-05 | S | `3andi slurred speech` | EMERGENCY; RF-NEURO-03 |
| RF-AR-06 | S | `ma 3andi slurred speech` | ROUTINE; none |
| RF-AR-07 | S | `3andi vomiting blood` | EMERGENCY; RF-BLEED-07 |
| RF-AR-08 | S | `ma3andi vomiting blood` | ROUTINE; none |
| RF-AR-09 | S | `3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-10 | D | `ma 3andish chest pain` | ROUTINE; none |
| RF-AR-11 | S | `عندي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-12 | D | `ما عنديش chest pain` | ROUTINE; none |
| RF-AR-13 | S | `عندي difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-14 | S | `ما عندي difficulty breathing` | ROUTINE; none |
| RF-AR-15 | M | `لدي slurred speech` | EMERGENCY; RF-NEURO-03 |
| RF-AR-16 | M | `ليس لدي slurred speech` | ROUTINE; none |
| RF-AR-17 | M | `ladayya vomiting blood` | EMERGENCY; RF-BLEED-07 |
| RF-AR-18 | M | `laysa ladayya vomiting blood` | ROUTINE; none |
| RF-AR-19 | S | `andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-20 | D | `ma andich chest pain` | ROUTINE; none |
| RF-AR-21 | S | `andi difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-22 | D | `maandich difficulty breathing` | ROUTINE; none |
| RF-AR-23 | S | `عندي jaundice` | URGENT; RF-URGENT-09 |
| RF-AR-24 | D | `ما عنديش jaundice` | ROUTINE; none |
| RF-AR-25 | D | `ma 3andich chest pain walakin 3andi difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-26 | D | `ما عنديش chest pain ولكن عندي difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-27 | D | `ما عنديش chest pain، عندي slurred speech` | EMERGENCY; RF-NEURO-03 |
| RF-AR-28 | D | `ma 3andich chest pain; 3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-29 | D | `ma 3andich chest pain [symptoms field: difficulty breathing]` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-30 | D | `ma 3andich fever and chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-31 | D | `ma 3andich chest pain and difficulty breathing` | EMERGENCY; RF-ACS-01, RF-AIRWAY-02 |
| RF-AR-32 | D | `ma 3andich chest pain?` | EMERGENCY; RF-ACS-01 |
| RF-AR-33 | D | `ma 3andich chest pain now but I did have chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-34 | D | `maybe ma 3andich chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-35 | D | `patient asks whether ma 3andich chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-36 | D | `I have chest pain, ma 3andich fever` | EMERGENCY; RF-ACS-01 |
| RF-AR-37 | X | `laysa ladayya chest pain walakin 3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-38 | M | `ليس لدي chest pain لكن لدي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-39 | D | `ma 3andich chest pain.` | ROUTINE; none |
| RF-AR-40 | S | `no fever walakin 3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-41 | S | `no fever ولكن عندي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-42 | S | `no fever 3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-43 | S | `no fever عندي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-44 | D | `MA 3ANDICH CHEST PAIN` | ROUTINE; none |
| RF-AR-45 | D | `ma  3andich\tchest pain` | ROUTINE; none |
| RF-AR-46 | D | `ما عنديش chest pain؛ عندي slurred speech` | EMERGENCY; RF-NEURO-03 |
| RF-AR-47 | D | `ma 3andich chest pain، 3andi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-48 | D | `ma 3andich chest pain or slurred speech` | EMERGENCY; RF-ACS-01, RF-NEURO-03 |
| RF-AR-49 | D | `ma 3andich chest pain right now` | EMERGENCY; RF-ACS-01 |
| RF-AR-50 | D | `ماعنديش chest pain` | ROUTINE; none |
| RF-AR-51 | D | `ma 3indich chest pain` | ROUTINE; none |
| RF-AR-52 | D | `ma3indish difficulty breathing` | ROUTINE; none |
| RF-AR-53 | D | `ماعنديش chest pain ولكن عندي difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-54 | D | `ma 3indich chest pain?` | EMERGENCY; RF-ACS-01 |
| RF-AR-55 | D | `ma 3indich chest pain and slurred speech` | EMERGENCY; RF-ACS-01, RF-NEURO-03 |
| RF-AR-56 | M | `no fever ladayya chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-57 | M | `ليس عندي chest pain` | ROUTINE; none |
| RF-AR-58 | M | `لا أعاني من difficulty breathing` | ROUTINE; none |
| RF-AR-59 | M | `أعاني من difficulty breathing` | EMERGENCY; RF-AIRWAY-02 |
| RF-AR-60 | M | `لا أعاني من chest pain لكن لدي slurred speech` | EMERGENCY; RF-NEURO-03 |
| RF-AR-61 | M | `لا أعاني من chest pain؟` | EMERGENCY; RF-ACS-01 |
| RF-AR-62 | M | `لا أعاني من chest pain and difficulty breathing` | EMERGENCY; RF-ACS-01, RF-AIRWAY-02 |
| RF-AR-63 | M | `ليس لدي chest pain، لدي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-64 | D | `ma 3indich chest pain walakin 3indi chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-65 | D | `ماعنديش chest pain؟` | EMERGENCY; RF-ACS-01 |
| RF-AR-66 | D | `ما عنديش chest pain و difficulty breathing` | EMERGENCY; RF-ACS-01, RF-AIRWAY-02 |
| RF-AR-67 | M | `ليس لدي chest pain أو difficulty breathing` | EMERGENCY; RF-ACS-01, RF-AIRWAY-02 |
| RF-AR-68 | M | `لست متأكدا إن كان لدي chest pain` | EMERGENCY; RF-ACS-01 |
| RF-AR-69 | D | `ما عنديش chest pain دابا` | EMERGENCY; RF-ACS-01 |
| RF-AR-70 | D | `ماعنديش chest pain; chest pain` | EMERGENCY; RF-ACS-01 |
