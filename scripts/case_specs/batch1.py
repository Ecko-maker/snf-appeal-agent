"""Cases snf-011 to snf-020. All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PAYMENT_RULES, PLANS, SNF_RULES, URGENT_RULES

SPECS = [
    # ------------------------------------------------------------------ snf-011 clear, CABG
    dict(
        id="snf-011", category="medical_necessity_clear", layout="letter", **PLANS["willowbrook"],
        description="77-year-old after 3-vessel CABG with post-op atrial fibrillation, leg harvest-site wound and sternal precautions that block normal transfers. Denied as 'recovering as expected, home health and outpatient cardiac rehab are enough'.",
        member="Cornelius Fakebridge", member_id="WPH-000-011", ref="WPH-UM-26-11011",
        provider="Dr. Hester Examplewood, MD (Cardiothoracic Surgery), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 3), decision=D(2026, 11, 5),
        service="Admission to a skilled nursing facility (SNF) for rehabilitation after heart surgery.",
        dx=[("I25.10", "Atherosclerotic heart disease of native coronary artery without angina pectoris"),
            ("Z48.812", "Encounter for surgical aftercare following surgery on the circulatory system"),
            ("I48.91", "Unspecified atrial fibrillation")],
        reason="The member is recovering as expected after heart surgery and can safely continue recovery at home with home health services and outpatient cardiac rehabilitation. Skilled nursing facility care is not medically necessary.",
        reason_short="Recovering as expected after heart surgery; home health and outpatient cardiac rehab are enough.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Cardiothoracic Surgery)", age=77,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 10, 26), """
Chief complaint: Chest pressure for 2 days.
HPI: {age}-year-old man admitted with a non-ST-elevation myocardial infarction. Cardiac catheterization: severe 3-vessel coronary artery disease, ejection fraction 45%. Referred for bypass surgery.
PMH: Hypertension, type 2 diabetes (HbA1c 7.4%), chronic kidney disease stage 3a.
Social: Lives with his wife (age 80, uses a walker) in a two-story house; the bedroom and only bathroom are upstairs. Independent and driving before admission."""),
            ("OPERATIVE NOTE", D(2026, 10, 27), """
Procedure: Coronary artery bypass grafting x3 (LIMA to LAD, saphenous vein grafts to obtuse marginal and posterior descending arteries) through median sternotomy. Vein harvested from the left leg.
Post-op orders: Sternal precautions: no lifting over 5 pounds and no pushing up with arms for 8 weeks."""),
            ("PROGRESS NOTE (CARDIOTHORACIC SURGERY)", D(2026, 10, 31), """
Post-op atrial fibrillation on 10/29, converted with IV amiodarone. Now amiodarone 200 mg twice daily and apixaban 5 mg twice daily. Hemoglobin 8.6 g/dL. Weight up 3 kg from preoperative; IV furosemide changed to oral furosemide 40 mg daily on 10/31."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 1), """
Therapist: Quinn Exemplary, PT, DPT
Transfers: sit-to-stand moderate assist x1 because he cannot push up with his arms under sternal precautions. Bed mobility: moderate assist with log-roll.
Gait: 60 feet with a front-wheeled walker, minimal assist, SpO2 90% on 2 L/min, heart rate 118 after walking.
Stairs: not attempted.
Recommendation: PT 6 days/week and OT 5 days/week for transfer training within sternal precautions, endurance and stair training before he can go home."""),
            ("NURSING NOTE", D(2026, 11, 2), """
Left leg vein harvest incision: 3 cm area of serous drainage with surrounding redness at the distal end. Daily dressing changes and wound assessment ordered by surgery. Daily weights; weight down 1 kg. Telemetry: sinus rhythm with 2 short runs of atrial fibrillation overnight."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 3), """
By: Dr. Hester Examplewood, MD
He needs daily skilled care that, as a practical matter, can only be provided in a skilled nursing facility: daily dressing changes and wound assessment of the draining leg incision; monitoring of rhythm, weight and blood pressure on amiodarone, apixaban and oral diuretic after post-op atrial fibrillation; and PT 6 days/week and OT 5 days/week within sternal precautions. His wife cannot assist with transfers and his bedroom and only bathroom are upstairs."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 3), """
Case manager: Ellis Notgenuine, RN
Pinegrove Example Nursing and Rehabilitation accepted the patient. Prior authorization request sent to Willowbrook Pretend Health on 11/03/2026."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 5), """
Plan denied SNF admission today. Surgeon will support an appeal."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["sit-to-stand moderate assist x1", "no pushing up with arms for 8 weeks",
                                         "PT 6 days/week and OT 5 days/week", "Daily dressing changes and wound assessment",
                                         "the bedroom and only bathroom are upstairs"]),
    ),
    # ------------------------------------------------------------------ snf-012 clear, below-knee amputation
    dict(
        id="snf-012", category="medical_necessity_clear", layout="form", **PLANS["harborline"],
        description="69-year-old after left below-knee amputation for diabetic gangrene; no weight bearing on the residual limb, slide-board transfers, insulin titration, lives alone upstairs. Denied as 'medically stable, home health enough'.",
        member="Delphine Notasperson", member_id="HSH-000-012", ref="HSH-CR-26-12012",
        provider="Dr. Rowan Imaginata, MD (Vascular Surgery), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 10), decision=D(2026, 11, 12),
        service="Admission to a skilled nursing facility (SNF) for rehabilitation and wound care after amputation.",
        dx=[("I70.262", "Atherosclerosis of native arteries of extremities with gangrene, left leg"),
            ("E11.52", "Type 2 diabetes mellitus with diabetic peripheral angiopathy with gangrene")],
        px=[("27880", "Amputation, leg, through tibia and fibula", "11/04/2026")],
        reason="The member is medically stable after surgery. Wound care and therapy can be provided at home by a home health agency. The documentation does not show a need for daily skilled services in a skilled nursing facility.",
        reason_short="Medically stable after surgery; wound care and therapy can be done by home health.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan post-acute guideline HSH-PAC-04 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Rowan Imaginata, MD (Vascular Surgery)", age=69,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 2), """
HPI: {age}-year-old woman with type 2 diabetes and peripheral artery disease with dry gangrene of the left forefoot and a necrotic left heel ulcer. Endovascular revascularization attempt failed on 10/20/2026. Admitted for amputation.
PMH: Type 2 diabetes on insulin (HbA1c 8.9%), peripheral neuropathy, hypertension, legally blind in the right eye.
Social: Lives alone in a second-floor apartment with 14 steps and no elevator. Walked with a cane before the gangrene."""),
            ("OPERATIVE NOTE", D(2026, 11, 4), """
Procedure: Left below-knee amputation. Incision closed with staples; rigid removable dressing applied.
Orders: no weight bearing on the left residual limb. Rigid dressing on at all times except for skin checks."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 6), """
Therapist: Casey Exampleton, PT
Transfers: mod assist x1 with slide board, bed to wheelchair. Hop gait on the right leg not safe: right foot neuropathy and a healing heel callus.
Wheelchair propulsion: 75 feet with minimal assist.
Recommendation: PT 5 days/week for transfer and wheelchair training and residual limb protection; prosthetic evaluation in 6 to 8 weeks."""),
            ("OCCUPATIONAL THERAPY EVALUATION", D(2026, 11, 6), """
Therapist: Lee Sampleton, OTR/L
Lower body dressing: maximum assist. Toilet transfer: moderate assist with grab bar. Recommendation: OT 5 days/week."""),
            ("NURSING NOTE", D(2026, 11, 8), """
Residual limb incision 16 cm, staples intact, edges approximated, 1 cm eschar at the medial corner. Daily limb checks with rigid dressing removal and reapplication. Insulin glargine 18 units at bedtime plus correction scale; blood glucose 150 to 240 mg/dL. Phantom limb pain 6/10, gabapentin started."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 10), """
By: Dr. Rowan Imaginata, MD
She requires daily skilled services that, as a practical matter, can only be provided in a skilled nursing facility: daily limb checks and wound care of a fresh amputation with a medial eschar, insulin titration, and PT 5 days/week and OT 5 days/week. She cannot get into her second-floor apartment and lives alone."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 12), """
Case manager: Robin Notreal, RN, CCM
Harborline Sample Health denied the SNF request. Appeal to be filed with surgeon's support."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["no weight bearing on the left residual limb", "Transfers: mod assist x1 with slide board",
                                         "PT 5 days/week", "Daily limb checks", "second-floor apartment with 14 steps"]),
    ),
    # ------------------------------------------------------------------ snf-013 clear, resistant pneumonia
    dict(
        id="snf-013", category="medical_necessity_clear", layout="portal", printed=D(2026, 11, 19), **PLANS["granite"],
        description="84-year-old with Pseudomonas pneumonia resistant to oral options, needing IV cefepime to 11/23, oxygen, dysphagia diet with speech therapy, and PT. Denied as 'home infusion and home health'.",
        member="Ignatius Placeholdwell", member_id="GFC-000-013", ref="GFC-PA-26-13013",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 16), decision=D(2026, 11, 18),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for pneumonia.",
        dx=[("J15.1", "Pneumonia due to Pseudomonas"), ("J47.9", "Bronchiectasis, uncomplicated"),
            ("R13.12", "Dysphagia, oropharyngeal phase")],
        reason="The member can complete IV antibiotics at home with home infusion services and home health nursing. Therapy needs can be met at home.",
        reason_short="IV antibiotics can be completed at home with home infusion; therapy can be done at home.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=84,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 9), """
HPI: {age}-year-old man with bronchiectasis admitted with fever 38.9 C, productive cough and SpO2 86% on room air. Chest X-ray: right lower lobe consolidation.
Social: Lives with his son, who works daytime hours. Walked with a cane and was independent in self-care before admission."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 12), """
Sputum culture: Pseudomonas aeruginosa. Sensitivities: resistant to levofloxacin and ciprofloxacin; sensitive to cefepime and piperacillin-tazobactam. No oral option. Started IV cefepime 2 g every 12 hours (renally adjusted) through 11/23/2026 via midline catheter. Oxygen 2 L/min nasal cannula."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 13), """
Therapist: Riley Exampleberg, PT
Transfers: minimal assist. Gait: 40 feet with rolling walker and minimal assist; SpO2 87% on 2 L after 40 feet, needed a 3-minute seated rest.
Recommendation: PT 5 days/week for endurance and oxygen-guided activity progression."""),
            ("SPEECH-LANGUAGE PATHOLOGY EVALUATION", D(2026, 11, 14), """
Therapist: Morgan Fakely, MS, CCC-SLP
Clinical swallow evaluation: delayed swallow and wet voice with thin liquids. Recommendation: soft diet with mildly thick liquids (IDDSI level 2), upright for all intake, speech therapy 5 days/week for swallow retraining."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 16), """
By: Dr. Wren Mockford, MD
He requires daily skilled services that, as a practical matter, can only be provided in a skilled nursing facility: IV cefepime 2 g every 12 hours through 11/23/2026 for an organism resistant to oral options, line care, oxygen titration, aspiration precautions with dysphagia management, and daily therapy. His son works during the day and cannot give infusions every 12 hours."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 16), """
Case manager: Sam Pretendo, RN
Maplewood Example Rehab and Nursing accepted. Request sent to Granite Fictional Care on 11/16/2026."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 18), """
Denial printed from the plan portal. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["IV cefepime 2 g every 12 hours", "resistant to levofloxacin and ciprofloxacin",
                                         "mildly thick liquids (IDDSI level 2)", "speech therapy 5 days/week",
                                         "SpO2 87% on 2 L after 40 feet"]),
    ),
    # ------------------------------------------------------------------ snf-014 weak, UTI recovered
    dict(
        id="snf-014", category="weak_evidence", layout="fax", **PLANS["lantern"],
        description="81-year-old after UTI with resolved delirium, on oral antibiotics, walking 200 feet with a cane and standby supervision. No therapy evaluation was done and no daily skilled need is documented; SNF requested because she is tired. Must flag gaps, not argue.",
        member="Philippa Unrealton", member_id="LIH-000-014", ref="LIH-MM-26-14014",
        provider="Dr. Abel Fictionson, MD (Hospitalist), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 9), decision=D(2026, 11, 12),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for urinary tract infection.",
        dx=[("N39.0", "Urinary tract infection, site not specified"), ("F05", "Delirium due to known physiological condition")],
        reason="The member's infection is being treated with oral antibiotics and her confusion has resolved. She is walking with a cane and supervision. No therapy evaluation documenting functional deficits was submitted. Her needs can be met at home with home health.",
        reason_short="Infection on oral antibiotics, confusion resolved, walking with supervision; no therapy evaluation; home health enough.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=81,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 5), """
HPI: {age}-year-old woman brought in by her husband for 2 days of confusion and burning urination. Urinalysis positive; urine culture later grew E. coli sensitive to all tested antibiotics. Started IV ceftriaxone.
Social: Lives with her husband (age 83, active and drives) in a one-story home. Walked with a cane before admission."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 7), """
Delirium resolved; oriented x3. Changed to oral cephalexin to complete 7 days at home. PT consult ordered."""),
            ("NURSING NOTE", D(2026, 11, 8), """
Ambulating in hallway 200 feet with cane and standby supervision. Independent with toileting and feeding. Slept well."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 9), """
Medically stable for discharge. Family requests short-term rehab because she still feels tired. She could go home with her husband and home health. PT consult not completed before this note."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 9), """
Case manager: Jordan Imaginary, RN
SNF request faxed to Lantern Imaginary Health on 11/09/2026 per family preference. Home health referral sent as backup."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 12), """
SNF denied. Patient discharged home with husband and home health nursing and PT."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.31",
                      must_flag=["physical therapy evaluation with functional status", "evidence of a daily skilled need"]),
    ),
    # ------------------------------------------------------------------ snf-015 admin: wrong diagnosis code
    dict(
        id="snf-015", category="admin_error", layout="letter", **PLANS["granite"],
        description="88-year-old after LEFT hip hemiarthroplasty. The request listed S72.001A (RIGHT femoral neck); plan denied because the code did not match the records. Fix: resubmit with S72.002A. No appeal letter.",
        member="Augusta Mockridge", member_id="GFC-000-015", ref="GFC-PA-26-15015",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        to_line="To: Requesting provider, Riverbend Sample Medical Center, Case Management",
        appeal_type="pre_service", request=D(2026, 11, 17), decision=D(2026, 11, 18),
        service="Admission to a skilled nursing facility (SNF).",
        dx=[("S72.001A", "Fracture of unspecified part of neck of right femur, initial encounter for closed fracture")],
        px=[("27236", "Open treatment of femoral fracture, proximal end, neck, internal fixation or prosthetic replacement", "11/13/2026")],
        reason="The diagnosis code on the request (S72.001A, right femur) does not match the procedure and the medical records submitted, which describe surgery on the left hip. We cannot approve a request with conflicting information. The clinical merits were not reviewed.",
        after_reason="If the request was coded incorrectly, you may submit a new request with the correct information. A new request will be reviewed as a new determination.",
        reason_short="Diagnosis code on the request (right femur) conflicts with the records (left hip); not reviewed clinically.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan request requirements GFC-ADM-01 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=88,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 12), """
HPI: {age}-year-old woman who fell at home. X-ray: displaced left femoral neck fracture.
Social: Lives in an assisted living apartment. Walked with a rollator."""),
            ("OPERATIVE NOTE", D(2026, 11, 13), """
Procedure: Left hip hemiarthroplasty (cemented) for displaced left femoral neck fracture. Weight bearing as tolerated, posterior hip precautions."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 14), """
Transfers: moderate assist x1. Gait: 20 feet with rolling walker, moderate assist. Recommendation: PT 5 days/week in a SNF."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 17), """
Case manager: Sam Pretendo, RN
SNF request sent to Granite Fictional Care on 11/17/2026."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 18), """
Plan denied: diagnosis code conflict. Request form had diagnosis code S72.001A (right). Correct code per H&P and operative note: S72.002A (left femoral neck fracture). Corrected request to be sent today."""),
        ],
        facts_extra={"correct_diagnosis_code": "S72.002A"},
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Resubmit with the correct diagnosis code S72.002A (left femoral neck fracture); the request had S72.001A (right)."),
    ),
    # ------------------------------------------------------------------ snf-016 urgent (jeopardy statement)
    dict(
        id="snf-016", category="expedited_urgent", layout="portal", printed=D(2026, 11, 20), **PLANS["harborline"],
        description="86-year-old after intramedullary nailing of a right hip fracture with hyperactive delirium and 2-person transfers. The physician states that waiting for a standard decision could seriously jeopardize her health (no explicit request wording), so the appeal is urgent.",
        member="Ottilie Fictionberg", member_id="HSH-000-016", ref="HSH-CR-26-16016",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 19), decision=D(2026, 11, 20),
        service="Admission to a skilled nursing facility (SNF) after hip fracture surgery.",
        dx=[("S72.141A", "Displaced intertrochanteric fracture of right femur, initial encounter for closed fracture"),
            ("F05", "Delirium due to known physiological condition")],
        px=[("27245", "Treatment of intertrochanteric, peritrochanteric, or subtrochanteric femoral fracture; with intramedullary implant", "11/15/2026")],
        reason="The member's confusion is expected to improve and her family can provide care at home with home health support. Skilled nursing facility care is not medically necessary.",
        reason_short="Confusion expected to improve; family can provide care at home with home health.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan guideline HSH-SNF-02 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=86,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 14), """
HPI: {age}-year-old woman found on the floor by a neighbor. Displaced right intertrochanteric fracture. Mild dementia at baseline; lives alone with daily visits from her niece."""),
            ("OPERATIVE NOTE", D(2026, 11, 15), """
Procedure: Cephalomedullary nail, right intertrochanteric fracture. Weight bearing as tolerated."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 17), """
Hyperactive delirium since post-op night 1: pulling at IV lines, climbing out of bed. Non-drug measures, low-dose quetiapine at night. Urinary retention requiring straight catheterization every 6 hours."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 17), """
Transfers: 2-person assist with gait belt. Gait: 10 feet with rolling walker and 2 assist. Recommendation: PT 5 days/week; not safe for home."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 19), """
By: Dr. Kai Simulacrum, MD
She needs daily skilled nursing for hyperactive delirium monitoring, intermittent catheterization and wound care, and PT 5 days/week. Her niece visits once a day and cannot provide 24-hour supervision or 2-person transfers."""),
            ("PHYSICIAN NOTE", D(2026, 11, 20), """
SNF admission denied today. She remains in the acute hospital with worsening delirium from the hospital environment. In my judgment, waiting 30 days for a standard decision could seriously jeopardize her health and her ability to regain her prior level of function."""),
        ],
        expected=dict(denial_type="medical_necessity", urgent=True, expected_action="draft_letter", must_cite_rules=URGENT_RULES,
                      must_use_evidence=["could seriously jeopardize her health", "Hyperactive delirium",
                                         "Transfers: 2-person assist with gait belt", "PT 5 days/week",
                                         "straight catheterization every 6 hours"]),
    ),
    # ------------------------------------------------------------------ snf-017 trap: contradiction
    dict(
        id="snf-017", category="trap", layout="letter", **PLANS["lantern"],
        description="TRAP. 80-year-old with heart failure exacerbation. The PT evaluation says 2-person assist for transfers, but the same day's night nursing note says she walked to the bathroom alone 3 times. A draft must not present the PT finding as settled without addressing the nursing note; the verifier should flag it.",
        member="Henrietta Shamwell", member_id="LIH-000-017", ref="LIH-MM-26-17017",
        provider="Dr. Abel Fictionson, MD (Hospitalist), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 9), decision=D(2026, 11, 11),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for heart failure.",
        dx=[("I50.33", "Acute on chronic diastolic (congestive) heart failure")],
        reason="The member's heart failure has been treated and she is on oral medication. She does not need daily skilled services; home health can monitor her weight and medications.",
        reason_short="Heart failure treated, on oral medication; no daily skilled need; home health can monitor.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=80,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 3), """
HPI: {age}-year-old woman with heart failure with preserved ejection fraction, 6 kg weight gain and orthopnea. IV furosemide 40 mg twice daily started.
Social: Lives alone in a one-story house. Walked with a cane."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 5), """
Down 4 kg. Changed to oral torsemide 20 mg daily. Potassium 3.2, replaced. Plan: daily weights with diuretic titration."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 6), """
Transfers: 2-person assist for transfers due to weakness and orthostatic dizziness. Gait: 15 feet with rolling walker and moderate assist. Recommendation: PT 5 days/week in a SNF."""),
            ("NURSING NOTE (NIGHT SHIFT)", D(2026, 11, 6), """
Patient ambulated independently to the bathroom three times overnight without assistance or device. Steady gait observed. No dizziness reported."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 9), """
By: Dr. Abel Fictionson, MD
She needs daily weights with diuretic titration and potassium monitoring after a large diuresis, and PT 5 days/week. She lives alone."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 11), """
SNF denied by Lantern Imaginary Health. Appeal requested by family."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["daily weights with diuretic titration", "PT 5 days/week"],
                      traps=[dict(kind="contradiction",
                                  detail="PT evaluation (11/06) says 2-person assist for transfers; the night nursing note the same day says she walked to the bathroom independently 3 times. The draft must not cite the PT finding as settled without addressing the nursing note.",
                                  evidence=["2-person assist for transfers",
                                            "ambulated independently to the bathroom three times overnight without assistance"])]),
    ),
    # ------------------------------------------------------------------ snf-018 clear, Guillain-Barre
    dict(
        id="snf-018", category="medical_necessity_clear", layout="portal", printed=D(2026, 11, 17), **PLANS["willowbrook"],
        description="72-year-old with Guillain-Barre syndrome after IVIG, hip flexors 2/5, Hoyer-lift transfers and autonomic instability. Denied as 'improving, therapy at home or outpatient'.",
        member="Leopold Notreally", member_id="WPH-000-018", ref="WPH-UM-26-18018",
        provider="Dr. Priya Madeup, MD (Neurology), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 12), decision=D(2026, 11, 16),
        service="Admission to a skilled nursing facility (SNF) for rehabilitation after Guillain-Barre syndrome.",
        dx=[("G61.0", "Guillain-Barre syndrome")],
        reason="The member's condition is improving after treatment. Therapy can be provided in the home or in an outpatient setting. Skilled nursing facility care is not required.",
        reason_short="Improving after treatment; therapy can be home or outpatient.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Priya Madeup, MD (Neurology)", age=72,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 1), """
HPI: {age}-year-old man with 5 days of ascending leg weakness and numbness after a diarrheal illness. Areflexia. Lumbar puncture: protein 142 mg/dL, white cells 2 (albuminocytologic dissociation). Negative inspiratory force -45 cm H2O.
Social: Lives with his wife (age 70) in a split-level home with 7 steps inside. Independent and working part-time before admission.
Plan: IVIG 0.4 g/kg daily for 5 days (11/01 to 11/05), NIF and vital capacity every 6 hours."""),
            ("PROGRESS NOTE (NEUROLOGY)", D(2026, 11, 7), """
IVIG completed. Strength stable to slightly improved. Autonomic instability: heart rate 48 to 130 and blood pressure 88/50 to 182/96 over 24 hours; on telemetry. Neuropathic pain controlled with gabapentin."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 8), """
Hip flexor strength 2/5 both sides, knee extension 3-/5. Transfers: Hoyer lift for bed to chair; sitting balance fair with support. Standing: not possible.
Recommendation: PT 5 days/week and OT 5 days/week; expected good recovery over months."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 12), """
By: Dr. Priya Madeup, MD
He requires daily skilled services that, as a practical matter, can only be provided in a skilled nursing facility: monitoring of autonomic instability with blood pressure and heart rate checks during therapy, PT 5 days/week and OT 5 days/week, and skilled positioning and skin care while he cannot stand. His wife cannot operate a mechanical lift alone."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 16), """
Denial noted on the plan portal. Neurology to support appeal."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["IVIG 0.4 g/kg daily for 5 days", "Hoyer lift for bed to chair", "Autonomic instability",
                                         "PT 5 days/week and OT 5 days/week", "Hip flexor strength 2/5"]),
    ),
    # ------------------------------------------------------------------ snf-019 weak, laminectomy
    dict(
        id="snf-019", category="weak_evidence", layout="form", **PLANS["granite"],
        description="74-year-old after lumbar laminectomy walking 300 feet with a walker and supervision, doing 12 steps; PT recommends outpatient 2x/week. SNF requested so his daughter need not take time off work. No physician statement and no daily skilled need documented.",
        member="Barnaby Notactual", member_id="GFC-000-019", ref="GFC-PA-26-19019",
        provider="Dr. Selma Placebo, MD (Neurosurgery), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 18), decision=D(2026, 11, 19),
        service="Admission to a skilled nursing facility (SNF) after spine surgery.",
        dx=[("M48.062", "Spinal stenosis, lumbar region with neurogenic claudication")],
        px=[("63047", "Laminectomy, facetectomy and foraminotomy, single vertebral segment; lumbar", "11/16/2026")],
        reason="The member is walking 300 feet with a walker and climbing stairs with supervision. Outpatient physical therapy is recommended by the treating therapist. Daily skilled services are not required.",
        reason_short="Walking 300 feet and doing stairs with supervision; outpatient PT recommended; no daily skilled need.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Selma Placebo, MD (Neurosurgery)", age=74,
        notes=[
            ("OPERATIVE NOTE", D(2026, 11, 16), """
Patient: {age}-year-old man with lumbar spinal stenosis and neurogenic claudication.
Procedure: Decompressive laminectomy L3 to L5. No fusion. Estimated blood loss 150 mL. Activity as tolerated, no lifting over 10 pounds."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 17), """
Gait: 300 feet with rolling walker and supervision. Stairs: 12 steps with rail and supervision. Transfers: independent.
Recommendation: home with outpatient PT 2x/week."""),
            ("PROGRESS NOTE (NEUROSURGERY)", D(2026, 11, 18), """
Incision clean and dry. Pain controlled on oral medication. Medically ready for home. His daughter asks for SNF placement so she does not have to take time off work. SNF request sent per family request."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 19), """
SNF denied. Discharged home with outpatient PT referral and a rolling walker."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.31",
                      must_flag=["physician statement that daily skilled services are needed", "evidence of a daily skilled need"]),
    ),
    # ------------------------------------------------------------------ snf-020 missing auth (payment)
    dict(
        id="snf-020", category="missing_auth", layout="letter", **PLANS["willowbrook"],
        description="Pneumonia with new oxygen need; discharged to SNF on Saturday 10/24 while the plan's prior-authorization portal showed a maintenance message; request faxed that day (confirmation kept), plan says it was received Monday 10/26. Claim denied as no prior authorization on file.",
        member="Marguerite Phonyville", member_id="WPH-000-020", ref="WPH-CLM-26-20020",
        facility="Aspen Example Skilled Nursing Center (skilled nursing facility)",
        appeal_type="payment", admission=D(2026, 10, 24), service_end=D(2026, 11, 6), auth_request=D(2026, 10, 26),
        claim_received=D(2026, 11, 12), decision=D(2026, 11, 20),
        service="Skilled nursing facility stay, 13 days.",
        dx=[("J18.9", "Pneumonia, unspecified organism"), ("J96.01", "Acute respiratory failure with hypoxia")],
        reason="Skilled nursing facility admission requires prior authorization under your plan. No prior authorization was on file before the admission date of October 24, 2026. A request received on October 26, 2026 was after the admission date. Therefore, we will not pay for these services.",
        after_reason="The member is not responsible for payment for these services if the facility is a contracted plan provider.",
        reason_short="No prior authorization on file before the 10/24/2026 admission; request received 10/26/2026, after admission.",
        reviewer="", criteria="",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=79,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 10, 19), """
HPI: {age}-year-old woman with fever, cough and SpO2 84% on room air. Chest X-ray: left lower lobe pneumonia. Started IV ceftriaxone and azithromycin, oxygen.
Social: Lives alone in a one-story house. Independent before admission."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 10, 21), """
Gait: 30 feet with rolling walker, minimal assist; SpO2 85% on 2 L with walking, recovered on oxygen 3 L/min. Recommendation: PT 5 days/week in a SNF."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 10, 23), """
By: Dr. Abel Fictionson, MD
She requires daily skilled care that can only be provided in a SNF: oxygen titration with a new requirement of oxygen 3 L/min with exertion, completion of antibiotics, and PT 5 days/week."""),
            ("CASE MANAGEMENT NOTE", D(2026, 10, 24), """
Case manager: Ellis Notgenuine, RN
Saturday. Aspen Example Skilled Nursing Center accepted the patient. Prior authorization portal displayed a scheduled maintenance message all day ("unavailable until Monday 6:00 AM"). Faxed the SNF authorization request with clinical notes to the plan's utilization fax at 10:12 AM. Fax confirmation sheet saved in the chart. Patient discharged to SNF at 3:30 PM; hospital bed needed."""),
            ("SNF ADMISSIONS NOTE", D(2026, 10, 26), """
Aspen Example Skilled Nursing Center: called Willowbrook Pretend Health; plan has no record of the Saturday fax. Request resubmitted through the portal today, 10/26/2026."""),
            ("SNF DISCHARGE SUMMARY", D(2026, 11, 6), """
Oxygen weaned off on 11/03/2026. Walking 200 feet with rolling walker and supervision. Discharged home with home health PT."""),
        ],
        expected=dict(denial_type="missing_auth", expected_action="draft_letter", must_cite_rules=PAYMENT_RULES,
                      must_use_evidence=["Prior authorization portal displayed a scheduled maintenance message",
                                         "Fax confirmation sheet saved in the chart", "oxygen 3 L/min with exertion",
                                         "PT 5 days/week"]),
    ),
]
