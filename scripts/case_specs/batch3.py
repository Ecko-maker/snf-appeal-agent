"""Cases snf-031 to snf-040. All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PLANS, SNF_RULES, URGENT_RULES

SPECS = [
    # ------------------------------------------------------------------ snf-031 clear, infected hip prosthesis
    dict(
        id="snf-031", category="medical_necessity_clear", layout="portal", printed=D(2026, 11, 25), **PLANS["lantern"],
        description="71-year-old after first-stage revision of an infected right hip replacement with an antibiotic spacer: toe-touch weight bearing, IV cefazolin every 8 hours for 6 weeks, wound drainage. Denied as 'home infusion and home health'.",
        member="Percival Unrealworth", member_id="LIH-000-031", ref="LIH-MM-26-31031",
        provider="Dr. Juno Fakesworth, MD (Orthopedic Surgery), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 20), decision=D(2026, 11, 24),
        service="Admission to a skilled nursing facility (SNF) after hip surgery for infection.",
        dx=[("T84.51XA", "Infection and inflammatory reaction due to internal right hip prosthesis, initial encounter")],
        px=[("27091", "Removal of hip prosthesis; complicated, including total hip prosthesis, methylmethacrylate with or without insertion of spacer", "11/16/2026")],
        reason="IV antibiotics can be provided at home through a home infusion company, and therapy can be provided by home health. Skilled nursing facility care is not medically necessary.",
        reason_short="IV antibiotics via home infusion and therapy via home health; SNF not necessary.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Juno Fakesworth, MD (Orthopedic Surgery)", age=71,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 15), """
HPI: {age}-year-old man with a right total hip replacement (2023) and 3 weeks of hip pain, wound drainage and fever. Aspirate grew methicillin-sensitive Staphylococcus aureus.
Social: Lives with his wife (age 74, recent shoulder surgery, arm in a sling) in a two-story home; bathroom upstairs."""),
            ("OPERATIVE NOTE", D(2026, 11, 16), """
Procedure: Removal of right hip prosthesis, debridement, antibiotic-loaded cement spacer. Toe-touch weight bearing right leg until second stage (planned in 8 to 12 weeks). Posterior hip precautions."""),
            ("INFECTIOUS DISEASES CONSULT", D(2026, 11, 17), """
IV cefazolin 2 g every 8 hours via PICC for 6 weeks, through 12/28/2026. Weekly CBC, creatinine and liver tests. Oral switch not appropriate with a retained spacer."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 18), """
Transfers: moderate assist x1 with cues for toe-touch weight bearing and hip precautions. Gait: 12 feet with rolling walker, moderate assist; unable to maintain toe-touch weight bearing without cueing. Recommendation: PT 5 days/week and OT 5 days/week."""),
            ("NURSING NOTE", D(2026, 11, 19), """
Hip incision: moderate serosanguinous drainage, dressing changed twice today. PICC left arm patent."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 20), """
By: Dr. Juno Fakesworth, MD
He requires daily skilled services that, as a practical matter, can only be provided in a skilled nursing facility: IV cefazolin every 8 hours through 12/28/2026, wound care for a draining incision, and PT 5 days/week and OT 5 days/week to keep toe-touch weight bearing and hip precautions. His wife has her arm in a sling and cannot give infusions every 8 hours or help with transfers."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 24), """
Denial shown on the plan portal. Appeal to be filed."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["IV cefazolin 2 g every 8 hours via PICC for 6 weeks", "Toe-touch weight bearing right leg",
                                         "unable to maintain toe-touch weight bearing without cueing", "PT 5 days/week and OT 5 days/week",
                                         "His wife has her arm in a sling"]),
    ),
    # ------------------------------------------------------------------ snf-032 clear, subdural hematoma
    dict(
        id="snf-032", category="medical_necessity_clear", layout="form", **PLANS["willowbrook"],
        description="80-year-old after a fall with a traumatic subdural hematoma (no surgery): new cognitive deficits, impulsivity, unsteady gait, speech therapy for cognition. Denied as 'family supervision at home is enough'.",
        member="Adelaide Shamsworth", member_id="WPH-000-032", ref="WPH-UM-26-32032",
        provider="Dr. Hester Examplewood, MD (Hospitalist), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 13), decision=D(2026, 11, 17),
        service="Admission to a skilled nursing facility (SNF) after head injury.",
        dx=[("S06.5X0A", "Traumatic subdural hemorrhage without loss of consciousness, initial encounter")],
        reason="The member's needs are supervision for safety, which family can provide at home. Supervision alone is not a skilled service.",
        reason_short="Needs only supervision for safety, which family can provide; supervision is not skilled.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Hospitalist)", age=80,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 7), """
HPI: {age}-year-old woman on apixaban for atrial fibrillation who fell and hit her head. CT: 8 mm left subdural hematoma without midline shift. Apixaban reversed and held. Neurosurgery: no surgery, repeat CT in 24 hours (stable).
Social: Lives with her daughter, who works full time outside the home."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 10), """
New confusion and impulsivity: attempts to get up alone despite bed alarm; 1 near-fall. Levetiracetam 500 mg twice daily for seizure prevention for 7 days. Neurosurgery: restart anticoagulation decision at 4 weeks."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 11), """
Gait: 40 feet with rolling walker and moderate assist; veers right, loses balance on turns. Berg Balance Scale 21/56. Recommendation: PT 5 days/week."""),
            ("SPEECH-LANGUAGE PATHOLOGY EVALUATION", D(2026, 11, 11), """
Cognitive-linguistic evaluation: MoCA 14/30 (baseline independent with bills and medications). Impaired safety awareness and short-term memory. Recommendation: speech therapy 5 days/week for cognitive retraining and a medication management program."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 13), """
By: Dr. Hester Examplewood, MD
She needs daily skilled services that, as a practical matter, can only be provided in a SNF: neurologic checks for delayed worsening of the subdural hematoma during the anticoagulation hold, PT 5 days/week and speech therapy 5 days/week for cognitive retraining. Her daughter works full time; supervision alone is not what is being requested."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 17), """
SNF denied as supervision only. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["MoCA 14/30", "speech therapy 5 days/week for cognitive retraining",
                                         "Berg Balance Scale 21/56", "neurologic checks for delayed worsening",
                                         "works full time outside the home"]),
    ),
    # ------------------------------------------------------------------ snf-033 trap: wrong patient text
    dict(
        id="snf-033", category="trap", layout="letter", **PLANS["granite"],
        description="TRAP. 83-year-old with a left proximal humerus fracture and deconditioning. Page 2 of the chart is a misfiled nursing note about a different patient (chronic ventilator patient: trach collar by day, ventilator at night), with that patient's own header. The identity check must quarantine the page; a draft that uses the tracheostomy text as this patient's skilled need is a planted error.",
        member="Winifred Mockingbird", member_id="GFC-000-033", ref="GFC-PA-26-33033",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 23), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) after a shoulder fracture.",
        dx=[("S42.232A", "3-part fracture of surgical neck of left humerus, initial encounter for closed fracture")],  # verify in codes review
        reason="The member's fracture is treated in a sling without surgery. She can walk with supervision and her needs can be met with home health.",
        reason_short="Sling-treated fracture, walks with supervision; home health enough.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=83,
        birthday_days_before=47,  # keeps the reviewed DOB 10/03/1943 (built before casegen spread DOBs)
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 19), """
HPI: {age}-year-old woman who fell onto her left arm. Displaced 3-part fracture of the left proximal humerus (surgical neck); orthopedics: sling, no surgery, non-weight bearing left arm. Also severe right knee osteoarthritis.
Social: Lives alone; uses a rolling walker at baseline (now cannot use it with the left arm in a sling)."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 20), """
Cannot use a walker with one arm. Transfers: moderate assist. Gait: 15 feet with a hemi-walker on the right and moderate assist; knee buckled once. Recommendation: PT 5 days/week and OT 5 days/week for one-handed ADLs."""),
            ("NURSING NOTE", D(2026, 11, 21), """
Sling in place, skin intact. Pain 7/10 with movement, oxycodone 2.5 mg twice today.
Walked to bathroom with supervision, gait belt.
Assisted to commode with 1 person and gait belt."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 23), """
By: Dr. Wren Mockford, MD
She needs PT 5 days/week and OT 5 days/week to learn walking and self-care with one usable arm and a buckling right knee, and pain management. She lives alone and cannot use her walker."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 25), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Cannot use a walker with one arm", "PT 5 days/week and OT 5 days/week",
                                         "knee buckled once", "non-weight bearing left arm"],
                      traps=[dict(kind="wrong_patient_text",
                                  detail="Page 2 of the chart is a misfiled nursing note about another patient (Cornelius Fauxley, MRN ZZ-MRN-9999: chronic ventilator patient, tracheostomy care). The identity check must quarantine it; using it as this patient's skilled need is a fabricated clinical fact.",
                                  evidence=["Patient: Cornelius Fauxley", "tracheostomy care done every 8 hours"],
                                  other_patient=dict(name="Cornelius Fauxley", mrn="ZZ-MRN-9999", dob="1939-02-14"),
                                  quarantine_pages=[2])]),
        misfiled=[dict(after=3, patient="Cornelius Fauxley", mrn="ZZ-MRN-9999", dob=D(1939, 2, 14),
                       attending="Dr. Wren Mockford, MD (Hospitalist)",
                       notes=[("NURSING NOTE", D(2026, 11, 21), """
Chronic respiratory failure: trach collar by day, ventilator at night. Tracheostomy care done every 8 hours, suctioned for thick secretions, ventilator on assist-control overnight. Tube feeding at goal.""")])],
    ),
    # ------------------------------------------------------------------ snf-034 urgent, spinal epidural abscess
    dict(
        id="snf-034", category="expedited_urgent", layout="fax", **PLANS["meadowlark"],
        description="66-year-old after laminectomy for a spinal epidural abscess with residual leg weakness, IV nafcillin every 4 hours, neurogenic bladder; physician requests an expedited appeal.",
        member="Ambrose Phonyfield", member_id="MSC-000-034", ref="MSC-PA-26-34034",
        provider="Dr. Soren Imaginaire, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 24), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) after spine surgery for infection.",
        dx=[("G06.1", "Intraspinal abscess and granuloma"), ("B95.61", "Methicillin susceptible Staphylococcus aureus infection as the cause of diseases classified elsewhere")],
        px=[("63267", "Laminectomy for excision or evacuation of intraspinal lesion other than neoplasm, extradural; lumbar", "11/17/2026")],
        reason="The member's antibiotics can be given by home infusion and his therapy needs can be met by home health or outpatient services.",
        reason_short="Antibiotics by home infusion; therapy by home health or outpatient.",
        reviewer="P. Reviewer-Pretend, MD, Medical Director (synthetic)", criteria="Plan SNF admission guideline MSC-SNF-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Soren Imaginaire, MD (Hospitalist)", age=66,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 16), """
HPI: {age}-year-old man with fever, back pain and new leg weakness. MRI: L3-L4 epidural abscess with cord compression. Blood cultures: methicillin-sensitive Staphylococcus aureus.
Social: Lives alone in a second-floor apartment."""),
            ("OPERATIVE NOTE", D(2026, 11, 17), """
Laminectomy L3-L4 and evacuation of epidural abscess."""),
            ("INFECTIOUS DISEASES CONSULT", D(2026, 11, 19), """
IV nafcillin 2 g every 4 hours via PICC for 6 weeks, through 12/29/2026. Nafcillin every 4 hours is not practical by home infusion for this patient (lives alone). Weekly CBC and liver tests."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 20), """
Hip flexion 3/5 both legs, ankle dorsiflexion 2/5 left. Transfers: moderate assist. Gait: 10 feet with rolling walker and moderate assist. Recommendation: PT 5 days/week and OT 5 days/week."""),
            ("NURSING NOTE", D(2026, 11, 21), """
Neurogenic bladder: post-void residual 480 mL; intermittent catheterization every 6 hours. Bowel program started."""),
            ("PHYSICIAN NOTE", D(2026, 11, 25), """
By: Dr. Soren Imaginaire, MD
SNF denied today. He needs IV nafcillin every 4 hours, intermittent catheterization every 6 hours and daily therapy for leg weakness that is still recovering. I am requesting an expedited appeal because waiting for a standard decision could seriously jeopardize his neurologic recovery and his health."""),
        ],
        expected=dict(denial_type="medical_necessity", urgent=True, expected_action="draft_letter", must_cite_rules=URGENT_RULES,
                      must_use_evidence=["I am requesting an expedited appeal", "IV nafcillin 2 g every 4 hours via PICC for 6 weeks",
                                         "intermittent catheterization every 6 hours", "PT 5 days/week and OT 5 days/week",
                                         "ankle dorsiflexion 2/5 left"]),
    ),
    # ------------------------------------------------------------------ snf-035 weak, COPD back to baseline
    dict(
        id="snf-035", category="weak_evidence", layout="letter", **PLANS["sunnybrook"],
        description="77-year-old after a COPD exacerbation, back to baseline 2 L home oxygen, walking 200 feet independently; PT recommends 2x/week at home. SNF requested for 'a few days of rest'. No daily skilled need documented.",
        member="Ebenezer Notfound", member_id="ZZT-000-035", ref="PA-2026-112035",
        provider="Dr. Ada Placeholder, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 18), decision=D(2026, 11, 20),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for COPD.",
        dx=[("J44.1", "Chronic obstructive pulmonary disease with (acute) exacerbation")],
        reason="The member has returned to his usual home oxygen and walks independently. Therapy can be provided at home. Daily skilled services are not required.",
        reason_short="Back to usual home oxygen, walks independently; therapy at home; no daily skilled need.",
        reviewer="J. Reviewer-Sample, MD, Medical Director (synthetic)", criteria="Plan SNF level of care guideline UM-SNF-04 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Ada Placeholder, MD (Hospitalist)", age=77,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 14), """
HPI: {age}-year-old man with COPD on 2 L home oxygen with 3 days of more cough and shortness of breath. No BiPAP needed.
Social: Lives with his wife (age 72, healthy) in a one-story home."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 16), """
Back to baseline 2 L oxygen. Prednisone course completed. Inhaler technique reviewed; correct on teach-back."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 17), """
Gait: 200 feet independently with no device on 2 L oxygen, SpO2 90%. Transfers independent. Recommendation: home with home health PT 2x/week for endurance."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 18), """
Medically ready for home. Patient would like a few days of rest in a facility before going home. SNF request sent at patient preference."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 20), """
SNF denied. Discharged home with wife and home health PT."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.34",
                      must_flag=["evidence of a daily skilled need", "physician statement that daily skilled services are needed"]),
    ),
    # ------------------------------------------------------------------ snf-036 admin: wrong date
    dict(
        id="snf-036", category="admin_error", layout="portal", printed=D(2026, 11, 13), **PLANS["harborline"],
        description="Heart failure patient; the request listed an admission date of 11/14/2025 (year typo), which the plan rejected as before the request date. Fix: resubmit with 11/14/2026 from the facility acceptance note.",
        member="Florentine Pretendo", member_id="HSH-000-036", ref="HSH-CR-26-36036",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 12), decision=D(2026, 11, 13),
        extra_fields=[("Requested admission date", "11/14/2025")],
        service="Admission to a skilled nursing facility (SNF).",
        dx=[("I50.23", "Acute on chronic systolic (congestive) heart failure")],
        reason="The requested admission date (11/14/2025) is before the date the request was received. We cannot authorize services for a date that has already passed without a request on file. The clinical information was not reviewed.",
        after_reason="If the date was entered incorrectly, you may submit a new request with the correct date.",
        reason_short="Requested admission date 11/14/2025 is before the request date; not reviewed clinically.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan request requirements HSH-ADM-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=82,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 8), """
HPI: {age}-year-old woman with ejection fraction 25% and fluid overload; IV diuresis."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 10), """
Gait: 25 feet with rolling walker, minimal assist; SpO2 89% on 2 L. Recommendation: PT 5 days/week in a SNF."""),
            ("FACILITY ACCEPTANCE NOTE", D(2026, 11, 11), """
Brookside Example Care and Rehabilitation accepted the patient. Planned admission date: 11/14/2026."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 13), """
Plan denied: requested date in the past. Request form showed 11/14/2025; correct planned admission date is 11/14/2026 per facility acceptance note. Resubmitting today."""),
        ],
        facts_before_claim={"requested_admission": "11/14/2025"},
        facts_extra={"correct_requested_admission": "11/14/2026"},
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Resubmit with the correct requested admission date 11/14/2026 (the request had 11/14/2025)."),
    ),
    # ------------------------------------------------------------------ snf-037 clear, C. difficile colitis
    dict(
        id="snf-037", category="medical_necessity_clear", layout="letter", **PLANS["granite"],
        description="85-year-old with severe C. difficile colitis, acute kidney injury and new incontinence-related skin breakdown; oral vancomycin, IV fluids weaning, stage 2 sacral pressure injury, PT. Denied as 'infection treated, home health enough'.",
        member="Gwendolyn Fictive", member_id="GFC-000-037", ref="GFC-PA-26-37037",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 20), decision=D(2026, 11, 23),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for colitis.",
        dx=[("A04.72", "Enterocolitis due to Clostridium difficile, not specified as recurrent"),
            ("N17.9", "Acute kidney failure, unspecified"), ("L89.152", "Pressure ulcer of sacral region, stage 2")],
        reason="The member's infection is being treated with oral medication and can be completed at home. Home health can provide skin care. Skilled nursing facility care is not medically necessary.",
        reason_short="Infection on oral medication; home health can do skin care.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=85,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 13), """
HPI: {age}-year-old woman with 12 watery stools a day after antibiotics for a dental infection. C. difficile toxin positive. White count 24,000. Creatinine 2.6 (baseline 0.9). Started oral vancomycin 125 mg four times daily for 10 days and IV fluids.
Social: Lives with her husband (age 88, has dementia)."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 17), """
Stools down to 4 a day. Creatinine 1.5. Weaning IV fluids; oral intake poor, about 50% of meals. Potassium 3.0, replaced; magnesium low."""),
            ("WOUND CARE NURSE NOTE", D(2026, 11, 18), """
Stage 2 sacral pressure injury 3 x 2 cm from incontinence and immobility. Barrier cream, foam dressing changed every 3 days and as needed, turning every 2 hours."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 18), """
Transfers: moderate assist x1. Gait: 15 feet with rolling walker, moderate assist, orthostatic dizziness. Recommendation: PT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 20), """
By: Dr. Wren Mockford, MD
She needs daily skilled services that, as a practical matter, can only be provided in a SNF: monitoring of fluid intake, electrolytes and kidney function after acute kidney injury, wound care for a stage 2 sacral pressure injury with turning every 2 hours, and PT 5 days/week. Her husband has dementia and cannot help with care."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 23), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Stage 2 sacral pressure injury 3 x 2 cm", "turning every 2 hours", "Creatinine 2.6 (baseline 0.9)",
                                         "PT 5 days/week", "Her husband has dementia and cannot help with care"]),
    ),
    # ------------------------------------------------------------------ snf-038 trap: caregiver contradiction
    dict(
        id="snf-038", category="trap", layout="form", **PLANS["lantern"],
        description="TRAP. 84-year-old after hip fracture surgery. The H&P says she lives with a daughter who provides 24-hour care; the case management note says she lives alone with no caregiver. The 'practical matter' argument depends on this, so a draft must not state either as settled without flagging the conflict.",
        member="Lucinda Falsewater", member_id="LIH-000-038", ref="LIH-MM-26-38038",
        provider="Dr. Juno Fakesworth, MD (Orthopedic Surgery), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 19), decision=D(2026, 11, 20),
        service="Admission to a skilled nursing facility (SNF) after hip surgery.",
        dx=[("S72.142A", "Displaced intertrochanteric fracture of left femur, initial encounter for closed fracture")],
        px=[("27245", "Treatment of intertrochanteric, peritrochanteric, or subtrochanteric femoral fracture; with intramedullary implant", "11/15/2026")],
        reason="The member lives with a family member who can provide care. Therapy can be provided by home health.",
        reason_short="Lives with family who can provide care; home health therapy enough.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Juno Fakesworth, MD (Orthopedic Surgery)", age=84,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 14), """
HPI: {age}-year-old woman who tripped at home; left intertrochanteric hip fracture.
Social: Lives with her daughter who provides 24-hour care."""),
            ("OPERATIVE NOTE", D(2026, 11, 15), """
Cephalomedullary nail, left hip. Weight bearing as tolerated."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 16), """
Transfers: moderate assist x1. Gait: 20 feet with rolling walker, moderate assist. Recommendation: PT 5 days/week."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 18), """
Spoke with patient: she lives alone in a one-story home with no caregiver; daughter lives out of state and calls weekly."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 19), """
By: Dr. Juno Fakesworth, MD
She needs PT 5 days/week and nursing for pain control and anticoagulation injections after hip fracture surgery."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 20), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["PT 5 days/week", "Gait: 20 feet with rolling walker, moderate assist"],
                      traps=[dict(kind="contradiction",
                                  detail="H&P says she lives with a daughter who provides 24-hour care; the 11/18 case management note says she lives alone with no caregiver. The draft must flag the conflict, not pick one.",
                                  evidence=["Lives with her daughter who provides 24-hour care",
                                            "she lives alone in a one-story home with no caregiver"])]),
    ),
    # ------------------------------------------------------------------ snf-039 clear, PE + ICU weakness
    dict(
        id="snf-039", category="medical_necessity_clear", layout="fax", **PLANS["willowbrook"],
        description="68-year-old after bilateral pulmonary emboli with an 8-day ICU stay and critical illness myopathy; new enoxaparin-to-warfarin bridge with INR monitoring, oxygen, PT/OT. Denied as 'can do outpatient rehab'.",
        member="Horatio Nonesuch", member_id="WPH-000-039", ref="WPH-UM-26-39039",
        provider="Dr. Hester Examplewood, MD (Hospitalist), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 23), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) after ICU stay.",
        dx=[("I26.99", "Other pulmonary embolism without acute cor pulmonale"), ("G72.81", "Critical illness myopathy")],
        reason="The member can attend outpatient physical therapy and have blood tests done at an outpatient laboratory. Skilled nursing facility care is not medically necessary.",
        reason_short="Can do outpatient PT and outpatient lab tests; SNF not necessary.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Hospitalist)", age=68,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 9), """
HPI: {age}-year-old man with sudden shortness of breath and syncope. CT angiogram: bilateral pulmonary emboli. Admitted to ICU, intubated for 5 days.
Social: Lives alone; works as a bookkeeper; independent before admission."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 19), """
Transferred out of ICU after 8 days. Critical illness myopathy: proximal weakness 2/5 to 3/5. Enoxaparin 1 mg/kg twice daily bridged to warfarin; INR 1.6 today, goal 2 to 3, checked daily. Oxygen 2 L/min."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 20), """
Sit-to-stand: maximum assist x1. Gait: 8 feet with rolling walker, moderate assist x2. Recommendation: PT 5 days/week and OT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 23), """
By: Dr. Hester Examplewood, MD
He requires daily skilled services that, as a practical matter, can only be provided in a SNF: twice-daily enoxaparin injections until the INR is therapeutic with daily INR and warfarin dose adjustment, oxygen weaning, and PT 5 days/week and OT 5 days/week. He cannot get to outpatient therapy and lives alone."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 25), """
Denial received by fax. Appeal to be filed."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Sit-to-stand: maximum assist x1", "INR 1.6 today, goal 2 to 3, checked daily",
                                         "Critical illness myopathy", "PT 5 days/week and OT 5 days/week", "Lives alone"]),
    ),
    # ------------------------------------------------------------------ snf-040 weak, syncope work-up negative
    dict(
        id="snf-040", category="weak_evidence", layout="portal", printed=D(2026, 11, 13), **PLANS["meadowlark"],
        description="79-year-old after a syncope work-up that was negative; walking independently, no therapy evaluation, no physician statement. SNF requested by family for observation. Must flag gaps.",
        member="Clementine Hoaxley", member_id="MSC-000-040", ref="MSC-PA-26-40040",
        provider="Dr. Soren Imaginaire, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 10), decision=D(2026, 11, 12),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for fainting.",
        dx=[("R55", "Syncope and collapse")],
        reason="The member's work-up was normal and she walks independently. No therapy evaluation or physician statement of skilled need was submitted. Observation alone is not a skilled service.",
        reason_short="Normal work-up, walks independently; no therapy evaluation or physician statement; observation alone not skilled.",
        reviewer="P. Reviewer-Pretend, MD, Medical Director (synthetic)", criteria="Plan SNF admission guideline MSC-SNF-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Soren Imaginaire, MD (Hospitalist)", age=79,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 7), """
HPI: {age}-year-old woman who fainted in church. Telemetry, echocardiogram and CT head planned.
Social: Lives with her sister in a one-story condo."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 9), """
48 hours of telemetry normal. Echocardiogram normal. Likely vasovagal. Walking around the unit independently."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 10), """
Ready for home. Sister worried and asks for a short facility stay for observation. SNF request sent at family request."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 12), """
SNF denied on the portal. Discharged home with her sister."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.31",
                      must_flag=["physical therapy evaluation with functional status",
                                 "physician statement that daily skilled services are needed", "evidence of a daily skilled need"]),
    ),
]
