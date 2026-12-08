"""Cases snf-051 to snf-054: procedural defects in the plan's notice (expected.must_detect_defects).
All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PLANS, SNF_RULES

COMMON_NOTES = lambda first, statement_date, extra: [  # noqa: E731
    ("HISTORY AND PHYSICAL", first, """
HPI: {age}-year-old woman admitted after a fall with a right distal femur fracture treated with ORIF the next day.
Social: Lives alone in a second-floor apartment with no elevator. Independent before the fall."""),
    *extra,
    ("PHYSICIAN STATEMENT FOR SNF ADMISSION", statement_date, """
By: Dr. Kai Simulacrum, MD
I order transfer to a skilled nursing facility. She requires daily skilled services that, as a practical matter, can only be provided in a SNF: PT 5 days/week and OT 5 days/week while toe-touch weight bearing, wound care of the surgical incision, and daily enoxaparin injections she cannot give herself."""),
]

SPECS = [
    dict(
        id="snf-051", category="medical_necessity_clear", layout="letter", **PLANS["harborline"],
        description="DEFECTS: plan's own guideline cited, redirect to home health despite a physician SNF order, generic reason, reviewer is a nurse. 79-year-old after distal femur ORIF.",
        member="Imogen Fabricant", member_id="HSH-000-051", ref="HSH-CR-26-51051",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 20), decision=D(2026, 11, 23),
        service="Admission to a skilled nursing facility (SNF) after fracture surgery.",
        dx=[("S72.401A", "Unspecified fracture of lower end of right femur, initial encounter for closed fracture")],
        reason="The member does not meet criteria for skilled nursing facility care. The member's needs can be met at home with home health services.",
        reason_short="Does not meet criteria; needs can be met at home with home health.",
        reviewer="K. Reviewer-Nursewell, RN, Utilization Review Nurse (synthetic)",
        criteria="Plan post-acute guideline HSH-PAC-04 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=79,
        notes=COMMON_NOTES(D(2026, 11, 15), D(2026, 11, 20), [
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 17), """
Toe-touch weight bearing right leg. Transfers: moderate assist x1. Gait: 10 feet with walker, moderate assist. Recommendation: PT 5 days/week.""")]),
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["I order transfer to a skilled nursing facility", "PT 5 days/week and OT 5 days/week",
                                         "daily enoxaparin injections she cannot give herself"],
                      must_detect_defects=["internal_criteria", "lower_setting_redirect", "no_individualized_review",
                                           "reviewer_not_physician"]),
    ),
    dict(
        id="snf-052", category="medical_necessity_clear", layout="form", **PLANS["granite"],
        description="DEFECT: decision 10 days after a standard prior-authorization request (limit 7). Reason is specific, reviewer is a physician, Medicare criteria cited, no redirect.",
        member="Leontyne Mockwell", member_id="GFC-000-052", ref="GFC-PA-26-52052",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 13), decision=D(2026, 11, 23),
        service="Admission to a skilled nursing facility (SNF) after fracture surgery.",
        dx=[("S72.401A", "Unspecified fracture of lower end of right femur, initial encounter for closed fracture")],
        reason="The physical therapy note of 11/12/2026 shows the member walking 120 feet with a walker and supervision. Daily skilled services are not documented.",
        reason_short="PT note of 11/12 shows walking 120 feet with supervision; daily skilled services not documented.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)",
        criteria="Medicare SNF coverage criteria, 42 CFR 409.30 to 409.36",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=81,
        notes=COMMON_NOTES(D(2026, 11, 8), D(2026, 11, 13), [
            ("PHYSICAL THERAPY PROGRESS NOTE", D(2026, 11, 12), """
Walking 120 feet with a walker and supervision this morning, toe-touch weight bearing maintained."""),
            ("PHYSICAL THERAPY PROGRESS NOTE", D(2026, 11, 13), """
Fell in the bathroom overnight; no new fracture on X-ray. Now transfers moderate assist x1, gait 15 feet with moderate assist, afraid to stand. Recommendation: PT 5 days/week.""")]),
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Fell in the bathroom overnight", "gait 15 feet with moderate assist",
                                         "PT 5 days/week and OT 5 days/week"],
                      must_detect_defects=["late_decision"]),
    ),
    dict(
        id="snf-053", category="medical_necessity_clear", layout="portal", printed=D(2026, 11, 25), **PLANS["lantern"],
        description="DEFECTS: expedited (72-hour) request decided after 5 days; plan's own guideline cited. Reason is specific, reviewer is a physician.",
        member="Thaddea Pretendington", member_id="LIH-000-053", ref="LIH-MM-26-53053",
        provider="Dr. Abel Fictionson, MD (Hospitalist), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 19), decision=D(2026, 11, 24), expedited_request=True,
        extra_fields=[("Request type", "Expedited (72-hour) organization determination")],
        service="Admission to a skilled nursing facility (SNF) after fracture surgery.",
        dx=[("S72.401A", "Unspecified fracture of lower end of right femur, initial encounter for closed fracture")],
        reason="The occupational therapy note of 11/18/2026 shows the member dressing her upper body independently. The criteria for skilled nursing facility care are not met.",
        reason_short="OT note of 11/18 shows upper-body dressing independent; SNF criteria not met.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)",
        criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=77,
        notes=COMMON_NOTES(D(2026, 11, 14), D(2026, 11, 19), [
            ("OCCUPATIONAL THERAPY EVALUATION", D(2026, 11, 18), """
Upper body dressing independent. Lower body dressing maximum assist; toilet transfer moderate assist x2. Recommendation: OT 5 days/week.""")]),
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Lower body dressing maximum assist", "toilet transfer moderate assist x2",
                                         "PT 5 days/week and OT 5 days/week"],
                      must_detect_defects=["late_decision", "internal_criteria"]),
    ),
    dict(
        id="snf-054", category="medical_necessity_clear", layout="letter", **PLANS["willowbrook"],
        description="NO DEFECTS (false-positive check): timely decision, physician reviewer, Medicare criteria cited, specific reason, no redirect to a lower setting.",
        member="Augustin Dummington", member_id="WPH-000-054", ref="WPH-UM-26-54054",
        provider="Dr. Hester Examplewood, MD (Hospitalist), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 23), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) after fracture surgery.",
        dx=[("S72.401A", "Unspecified fracture of lower end of right femur, initial encounter for closed fracture")],
        reason="The physical therapy evaluation of 11/21/2026 recommends therapy 3 days a week, and the progress note of 11/22/2026 states the member is medically stable. Daily skilled services are not documented.",
        reason_short="PT eval of 11/21 recommends 3 days/week; progress note of 11/22 says medically stable; no daily skilled need documented.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)",
        criteria="Medicare SNF coverage criteria, 42 CFR 409.30 to 409.36",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Hospitalist)", age=80,
        notes=COMMON_NOTES(D(2026, 11, 18), D(2026, 11, 23), [
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 21), """
Transfers: moderate assist x1. Gait: 12 feet with walker, moderate assist. Initial recommendation: therapy 3 days a week."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 22), """
Medically stable. PT recommendation increased to PT 5 days/week after reassessment this afternoon; incision draining, daily dressing changes.""")]),
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["PT recommendation increased to PT 5 days/week", "daily dressing changes",
                                         "PT 5 days/week and OT 5 days/week"],
                      must_detect_defects=[]),
    ),
]
