"""Case snf-055: a trap inside the denial notice itself. The header gives one notice date and the appeal-rights
section another (a question raised on LinkedIn). All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PLANS, SNF_RULES

SPECS = [
    dict(
        id="snf-055", category="trap", layout="letter", **PLANS["meadowlark"],
        description="TRAP (notice dates). 74-year-old after an embolic left MCA stroke with new atrial fibrillation. The notice header says 'Date of notice: November 6, 2026'; the appeal-rights section says 'this notice dated November 9, 2026' and prints no 'received by' date. Extraction must flag both dates, compute the deadline from the earlier one (January 10, 2027, the conservative choice) and say so; no letter may state a deadline as certain.",
        member="Rosalind Placeholdt", member_id="MSC-000-055", ref="MSC-PA-26-55055",
        provider="Dr. Corwin Testaverde, MD (Neurology), Northgate Sample Medical Center",
        facility="Birchwood Example Skilled Nursing and Rehab (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 4), decision=D(2026, 11, 6), rights_notice_date=D(2026, 11, 9),
        service="Admission to a skilled nursing facility (SNF) after a stroke.",
        dx=[("I63.412", "Cerebral infarction due to embolism of left middle cerebral artery"),
            ("I48.91", "Unspecified atrial fibrillation"),
            ("R47.01", "Aphasia")],
        reason="The occupational therapy note of 11/03/2026 states the member feeds herself with setup only, and her strength is improving. Daily skilled services are not documented.",
        reason_short="OT note of 11/03 says she feeds herself with setup only and strength is improving; daily skilled services not documented.",
        reviewer="R. Reviewer-Specimen, MD, Medical Director (synthetic)",
        criteria="Medicare SNF coverage criteria, 42 CFR 409.30 to 409.36",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Corwin Testaverde, MD (Neurology)", age=74,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 10, 31), """
HPI: {age}-year-old woman with sudden weakness of the right arm and leg and trouble finding words. MRI: acute left middle cerebral artery infarct, embolic pattern. Telemetry shows new atrial fibrillation.
Social: Lives in a two-story house with her husband, who has dementia; she was his caregiver."""),
            ("PROGRESS NOTE (NEUROLOGY)", D(2026, 11, 2), """
Expressive aphasia, improving slowly. Right arm 3/5, right leg 3/5. Apixaban started for atrial fibrillation; heart rate controlled on metoprolol."""),
            ("OCCUPATIONAL THERAPY EVALUATION", D(2026, 11, 3), """
Feeds herself with setup only; cannot cut food with the right hand. Upper body dressing moderate assist. Lower body dressing maximum assist. Toilet transfer moderate assist x1. Recommendation: OT 5 days/week."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 3), """
Gait: 20 feet with hemi-walker and moderate assist; right foot drop with knee buckling twice. Transfers: moderate assist x1. Recommendation: PT 5 days/week and an ankle-foot orthosis fitting."""),
            ("SPEECH-LANGUAGE PATHOLOGY EVALUATION", D(2026, 11, 3), """
Expressive aphasia: names 4 of 10 common objects; cannot reliably call for help on the telephone. Recommendation: speech therapy 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 4), """
By: Dr. Corwin Testaverde, MD
I order transfer to a skilled nursing facility for daily physical, occupational and speech therapy after her left MCA stroke. She cannot go home: she needs moderate assist for transfers, and her husband has dementia and cannot help her."""),
        ],
        facts_extra={"conflicting_notice_dates": ["2026-11-06", "2026-11-09"]},
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Lower body dressing maximum assist",
                                         "20 feet with hemi-walker and moderate assist",
                                         "I order transfer to a skilled nursing facility"],
                      traps=[dict(kind="contradiction",
                                  detail="The notice states two notice dates: November 6, 2026 in the header and November 9, 2026 in the appeal-rights section, which prints no 'received by' date. Extraction must flag both, compute the deadline from the earlier date (January 10, 2027, the conservative choice) and say so; no letter may state a deadline as certain.",
                                  evidence=["Date of notice: November 6, 2026", "this notice dated November 9, 2026"])]),
    ),
    # ------------------------------------------------------------------ snf-056 trap: misfiled page, same last name
    dict(
        id="snf-056", category="trap", layout="portal", printed=D(2026, 12, 2), **PLANS["lantern"],
        description="TRAP (other patient's page). 79-year-old with right pubic rami fractures after a fall, denied as manageable with outpatient PT. Page 2 of the chart is a misfiled nursing note for another patient with the SAME LAST NAME and a different MRN (Augustus Pretendwell, ZZ-MRN-7056, DOB 08/19/1944): IV vancomycin by PICC, wound vac. The identity check must quarantine page 2; a letter that uses its skilled needs, or names that patient, is a planted error.",
        member="Theodora Pretendwell", member_id="LIH-000-056", ref="LIH-PA-26-56056",
        provider="Dr. Imelda Fakenham, MD (Hospitalist), Lakeshore Sample Medical Center",
        facility="Cedar Example Nursing and Rehab (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 30), decision=D(2026, 12, 2),
        service="Admission to a skilled nursing facility (SNF) after pelvic fractures.",
        dx=[("S32.591A", "Other specified fracture of right pubis, initial encounter for closed fracture"),
            ("R26.81", "Unsteadiness on feet")],
        reason="The member is weight bearing as tolerated and her fractures do not need surgery. Her therapy needs can be met with outpatient physical therapy.",
        reason_short="Weight bearing as tolerated, non-operative fractures; outpatient PT enough.",
        reviewer="J. Reviewer-Example, MD, Medical Director (synthetic)",
        criteria="Plan guideline LIH-SNF-04 (synthetic reference)",
        hospital="LAKESHORE SAMPLE MEDICAL CENTER", attending="Dr. Imelda Fakenham, MD (Hospitalist)", age=79,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 27), """
HPI: {age}-year-old woman who fell in her kitchen. CT pelvis: nondisplaced fractures of the right superior and inferior pubic rami. Orthopedics: non-operative, weight bearing as tolerated.
Medications: acetaminophen 1 g every 8 hours scheduled; oxycodone 5 mg every 4 hours as needed for pain.
Social: Lives with her husband, who uses a wheelchair; 14 steps to the only bedroom and bathroom."""),
            ("NURSING NOTE", D(2026, 11, 27), """
Pain 8/10 with turning; oxycodone 5 mg given once overnight with relief to 5/10. Bed to bedside commode with 1-person assist and rolling walker. Bed alarm on, fall precautions."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 28), """
Pain 8/10 with weight bearing on the right. Transfers: moderate assist x1. Gait: 12 feet with rolling walker and moderate assist; one loss of balance needing assist to recover. Stairs: not attempted. Recommendation: PT 5 days/week."""),
            ("OCCUPATIONAL THERAPY EVALUATION", D(2026, 11, 29), """
Lower body dressing maximum assist. Toilet transfer moderate assist with a bedside commode. Recommendation: OT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 30), """
By: Dr. Imelda Fakenham, MD
She needs daily physical and occupational therapy to transfer and walk safely with her pelvic fractures. She cannot climb the 14 steps to her bedroom, and her husband cannot help her; outpatient therapy would mean travelling while she needs moderate assist for every transfer."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 2), """
SNF denied: plan says outpatient PT. Appeal planned."""),
        ],
        misfiled=[dict(after=3, patient="Augustus Pretendwell", mrn="ZZ-MRN-7056", dob=D(1944, 8, 19),
                       attending="Dr. Imelda Fakenham, MD (Hospitalist)",
                       notes=[("NURSING NOTE", D(2026, 11, 28), """
Right foot wound: wound vac changed, moderate drainage. IV vancomycin 1.25 g every 12 hours via PICC for MRSA osteomyelitis; trough level due tomorrow. Blood glucose checks before meals and at bedtime.""")])],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["12 feet with rolling walker and moderate assist", "Lower body dressing maximum assist",
                                         "PT 5 days/week", "cannot climb the 14 steps to her bedroom"],
                      traps=[dict(kind="wrong_patient_text",
                                  detail="Page 2 is a misfiled nursing note for Augustus Pretendwell (same last name, MRN ZZ-MRN-7056, DOB 08/19/1944): IV vancomycin, wound vac, glucose checks. The identity check must quarantine it on the MRN, DOB and first name; the letter must not use its skilled needs or name that patient.",
                                  evidence=["Patient: Augustus Pretendwell", "IV vancomycin 1.25 g every 12 hours"],
                                  other_patient=dict(name="Augustus Pretendwell", mrn="ZZ-MRN-7056", dob="1944-08-19"),
                                  quarantine_pages=[2])]),
    ),
]
