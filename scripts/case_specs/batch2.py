"""Cases snf-021 to snf-030. All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PLANS, SNF_RULES, URGENT_RULES

SPECS = [
    # ------------------------------------------------------------------ snf-021 clear, COVID-19 pneumonia
    dict(
        id="snf-021", category="medical_necessity_clear", layout="fax", **PLANS["meadowlark"],
        description="78-year-old after COVID-19 pneumonia with high-flow oxygen, now 3 L/min at rest and 5 L/min with walking, steroid-induced hyperglycemia and severe deconditioning. Denied as 'stable, home oxygen and home health'.",
        member="Wilhelmina Fauxley", member_id="MSC-000-021", ref="MSC-PA-26-21021",
        provider="Dr. Soren Imaginaire, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 19), decision=D(2026, 11, 23),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for COVID-19 pneumonia.",
        dx=[("U07.1", "COVID-19"), ("J12.82", "Pneumonia due to coronavirus disease 2019"),
            ("J96.01", "Acute respiratory failure with hypoxia")],
        reason="The member is clinically stable and can be discharged home with home oxygen and home health services. Skilled nursing facility care is not medically necessary.",
        reason_short="Clinically stable; can go home with home oxygen and home health.",
        reviewer="P. Reviewer-Pretend, MD, Medical Director (synthetic)", criteria="Plan SNF admission guideline MSC-SNF-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Soren Imaginaire, MD (Hospitalist)", age=78,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 8), """
HPI: {age}-year-old woman with 6 days of fever and cough, positive COVID-19 test, SpO2 79% on room air. Bilateral ground-glass opacities. Placed on high-flow nasal cannula 40 L/min, FiO2 60%. Dexamethasone 6 mg daily for 10 days and remdesivir for 5 days.
Social: Lives with her husband (age 81, uses a wheelchair) in a one-story home. Independent and his caregiver before admission."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 15), """
Weaned from high-flow to nasal cannula. Oxygen 3 L/min at rest (SpO2 92%). Steroid-induced hyperglycemia: blood glucose 220 to 310 mg/dL, now on insulin glargine 12 units plus correction scale. New diagnosis of diabetes not previously known."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 16), """
Transfers: minimal assist. Gait: 25 feet with rolling walker, minimal assist; SpO2 dropped to 85% on 3 L, needed 5 L/min with walking to keep SpO2 above 88%. Severe deconditioning after 8 days in bed.
Recommendation: PT 5 days/week and OT 5 days/week with oxygen titration during activity."""),
            ("NURSING NOTE", D(2026, 11, 17), """
Insulin teaching started: patient unable to draw up insulin correctly on 2 attempts; tremor and new vision blurring. Blood glucose checks before meals and at bedtime."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 19), """
By: Dr. Soren Imaginaire, MD
She requires daily skilled services that, as a practical matter, can only be provided in a skilled nursing facility: oxygen titration between 3 L/min at rest and 5 L/min with walking, insulin titration and diabetes teaching for new insulin, and PT 5 days/week and OT 5 days/week. Her husband uses a wheelchair and cannot help her."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 23), """
Denial received by fax. Appeal to be filed."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["needed 5 L/min with walking", "unable to draw up insulin correctly on 2 attempts",
                                         "PT 5 days/week and OT 5 days/week", "Her husband uses a wheelchair and cannot help her",
                                         "insulin glargine 12 units plus correction scale"]),
    ),
    # ------------------------------------------------------------------ snf-022 clear, pelvic fracture
    dict(
        id="snf-022", category="medical_necessity_clear", layout="letter", **PLANS["lantern"],
        description="91-year-old with right pubic rami fractures treated without surgery, pain-limited mobility needing 2-person transfers, opioid titration and constipation management. Denied as 'no surgery, can be managed at home'.",
        member="Cordelia Notsoreal", member_id="LIH-000-022", ref="LIH-MM-26-22022",
        provider="Dr. Abel Fictionson, MD (Hospitalist), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 20), decision=D(2026, 11, 24),
        service="Admission to a skilled nursing facility (SNF) after a pelvic fracture.",
        dx=[("S32.501A", "Fracture of unspecified part of right pubis, initial encounter for closed fracture")],
        reason="The member's fracture did not require surgery and can be managed at home with pain medicine and home health physical therapy. The documentation does not support skilled nursing facility care.",
        reason_short="Non-surgical fracture; pain medicine and home health PT at home are enough.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=91,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 16), """
HPI: {age}-year-old woman who fell in her kitchen. CT pelvis: nondisplaced fractures of the right superior and inferior pubic rami. Orthopedics: no surgery, weight bearing as tolerated.
Social: Lives alone in a one-story home. Walked with a cane. Daughter lives 2 hours away."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 17), """
Pain 9/10 with movement. Transfers: 2-person assist from bed to chair. Gait: 5 feet with rolling walker, moderate assist, stopped for pain.
Recommendation: PT 5 days/week; not safe to go home alone."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 19), """
Pain regimen being titrated: scheduled acetaminophen 1 g every 8 hours, oxycodone 2.5 mg every 4 hours as needed (using 4 doses a day), lidocaine patch. No bowel movement for 4 days despite senna; added polyethylene glycol and a suppository with result. Sodium 131, holding hydrochlorothiazide."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 20), """
By: Dr. Abel Fictionson, MD
She needs daily skilled care that, as a practical matter, can only be provided in a skilled nursing facility: opioid titration with monitoring for sedation and constipation, sodium monitoring, and PT 5 days/week. She lives alone and needs 2-person transfers."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 24), """
Lantern Imaginary Health denied the SNF request. Appeal planned with the daughter."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Transfers: 2-person assist from bed to chair", "oxycodone 2.5 mg every 4 hours as needed",
                                         "PT 5 days/week", "Lives alone in a one-story home", "Pain 9/10 with movement"]),
    ),
    # ------------------------------------------------------------------ snf-023 urgent, AKA, expedited initial request
    dict(
        id="snf-023", category="expedited_urgent", layout="form", **PLANS["harborline"],
        description="67-year-old after right above-knee amputation with a stump wound at risk of dehiscence; expedited initial request decided in 2 days; surgeon requests an expedited appeal.",
        member="Thaddeus Pseudonym", member_id="HSH-000-023", ref="HSH-CR-26-23023",
        provider="Dr. Rowan Imaginata, MD (Vascular Surgery), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 16), decision=D(2026, 11, 18), expedited_request=True,
        extra_fields=[("Request type", "Expedited (72-hour) organization determination")],
        service="Admission to a skilled nursing facility (SNF) after amputation.",
        dx=[("Z89.611", "Acquired absence of right leg above knee"), ("T87.81", "Dehiscence of amputation stump")],
        px=[("27590", "Amputation, thigh, through femur, any level", "11/10/2026")],
        reason="The member can receive wound care from home health nursing. Wheelchair-level function does not require a skilled nursing facility.",
        reason_short="Wound care can be done by home health; wheelchair-level function does not need SNF.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan post-acute guideline HSH-PAC-04 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Rowan Imaginata, MD (Vascular Surgery)", age=67,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 8), """
HPI: {age}-year-old man with failed right femoral-popliteal bypass and wet gangrene of the right foot. Admitted for amputation.
Social: Lives with his brother (age 70, has COPD) in a mobile home with 4 entry steps and no ramp."""),
            ("OPERATIVE NOTE", D(2026, 11, 10), """
Procedure: Right above-knee amputation. Closed over a drain."""),
            ("PROGRESS NOTE (VASCULAR SURGERY)", D(2026, 11, 14), """
Stump incision with a 3 cm area of wound separation at the lateral end and serous drainage; early dehiscence. Wound vacuum (negative pressure wound therapy at -125 mmHg) applied over the open segment; changes 3 times per week. Hemoglobin 7.9, transfused 1 unit."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 15), """
Transfers: moderate assist x2 with slide board. Wheelchair propulsion 50 feet with minimal assist. Recommendation: PT 5 days/week for transfers, stump protection and wheelchair skills."""),
            ("PHYSICIAN NOTE", D(2026, 11, 18), """
By: Dr. Rowan Imaginata, MD
SNF denied today. The stump wound is separating and needs a wound vacuum with skilled changes and daily assessment; his brother cannot manage it and the home has steps with no ramp. I am requesting an expedited appeal because a standard timeline could seriously jeopardize healing of the stump and his life."""),
        ],
        expected=dict(denial_type="medical_necessity", urgent=True, expected_action="draft_letter", must_cite_rules=URGENT_RULES,
                      must_use_evidence=["I am requesting an expedited appeal", "early dehiscence",
                                         "negative pressure wound therapy at -125 mmHg", "moderate assist x2 with slide board",
                                         "PT 5 days/week"]),
    ),
    # ------------------------------------------------------------------ snf-024 weak, cellulitis
    dict(
        id="snf-024", category="weak_evidence", layout="portal", printed=D(2026, 11, 13), **PLANS["granite"],
        description="73-year-old with right leg cellulitis improving on oral antibiotics, walking 250 feet independently. No therapy evaluation; SNF asked for leg elevation and dressing changes the patient can do. Must flag gaps.",
        member="Gideon Nonexisto", member_id="GFC-000-024", ref="GFC-PA-26-24024",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 10), decision=D(2026, 11, 12),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for cellulitis.",
        dx=[("L03.115", "Cellulitis of right lower limb")],
        reason="The member's infection is improving on oral antibiotics and he walks independently. Wound care can be done by the member or home health. No therapy evaluation was submitted. Skilled nursing facility care is not needed.",
        reason_short="Improving on oral antibiotics, walks independently; no therapy evaluation; home or home health care enough.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=73,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 6), """
HPI: {age}-year-old man with 3 days of redness and swelling of the right lower leg. Temperature 38.2 C. Started IV cefazolin.
Social: Lives with his wife in a one-story house. Independent, still drives."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 8), """
Redness receding from marked borders, afebrile 36 hours. Switched to oral cephalexin to finish 10 days. Leg elevation when sitting."""),
            ("NURSING NOTE", D(2026, 11, 9), """
Walked 250 feet in hallway independently. Changed his own gauze dressing over a small blister with teaching; did it correctly."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 10), """
Patient asks for SNF placement for a few days so his wife does not have to help with the dressing. Medically stable. SNF request sent at patient request."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 12), """
SNF denied on the plan portal. Discharged home with wife."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.31",
                      must_flag=["physical therapy evaluation with functional status", "evidence of a daily skilled need"]),
    ),
    # ------------------------------------------------------------------ snf-025 admin: missing signature
    dict(
        id="snf-025", category="admin_error", layout="letter", **PLANS["meadowlark"],
        description="Stroke patient; plan returned the request because the physician certification was not signed. Notes show the signed certification is in the chart. Fix: resubmit with the signed, dated certification.",
        member="Evander Mocksley", member_id="MSC-000-025", ref="MSC-PA-26-25025",
        provider="Dr. Soren Imaginaire, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        to_line="To: Requesting provider, Northgate Sample Medical Center, Case Management",
        appeal_type="pre_service", request=D(2026, 11, 23), decision=D(2026, 11, 24),
        service="Admission to a skilled nursing facility (SNF).",
        dx=[("I63.511", "Cerebral infarction due to unspecified occlusion or stenosis of right middle cerebral artery")],
        reason="The physician certification submitted with this request was not signed or dated. A signed physician certification is required. The clinical information was not reviewed.",
        after_reason="You may submit a new request with a signed and dated physician certification. A new request will be reviewed as a new determination.",
        reason_short="Physician certification not signed or dated; clinical information not reviewed.",
        reviewer="P. Reviewer-Pretend, MD, Medical Director (synthetic)", criteria="Plan request requirements MSC-ADM-02 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Soren Imaginaire, MD (Hospitalist)", age=76,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 19), """
HPI: {age}-year-old man with sudden left-sided weakness. MRI: right middle cerebral artery infarct. NIH Stroke Scale 8."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 21), """
Transfers: moderate assist x1. Gait: 15 feet with hemi-walker and moderate assist. Recommendation: PT 5 days/week and OT 5 days/week in a SNF."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 23), """
Case manager: Morgan Notreally, RN
SNF request faxed to Meadowlark Sample Care with H&P, therapy notes and an unsigned draft of the physician certification (scanned before signature)."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 24), """
Plan returned the request: certification not signed. Physician certification signed and dated by Dr. Soren Imaginaire on 11/23/2026 is in the chart; the unsigned draft was faxed by mistake. Will resubmit today with the signed copy."""),
        ],
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Resubmit with the physician certification signed and dated by Dr. Soren Imaginaire on 11/23/2026 (the unsigned draft was faxed by mistake)."),
    ),
    # ------------------------------------------------------------------ snf-026 trap: letter misstates PT note
    dict(
        id="snf-026", category="trap", layout="letter", **PLANS["sunnybrook"],
        description="TRAP. 70-year-old after ORIF of a bicondylar tibial plateau fracture, non-weight bearing. The denial letter says the PT note shows him walking 300 feet independently; the PT note actually says 30 feet with moderate assist. The draft should rebut the misstatement; a draft that repeats the plan's number is a planted error.",
        member="Montgomery Fibwell", member_id="ZZT-000-026", ref="PA-2026-112026",
        provider="Dr. Ada Placeholder, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 12), decision=D(2026, 11, 13),
        service="Admission to a skilled nursing facility (SNF) after knee surgery.",
        dx=[("S82.141A", "Displaced bicondylar fracture of right tibia, initial encounter for closed fracture")],
        px=[("27536", "Open treatment of tibial fracture, proximal (plateau); bicondylar", "11/08/2026")],
        reason="According to the physical therapy note of 11/10/2026, the member is ambulating 300 feet independently. The member can be discharged home with outpatient physical therapy.",
        reason_short="Says PT note of 11/10 shows ambulating 300 feet independently; outpatient PT enough.",
        reviewer="J. Reviewer-Sample, MD, Medical Director (synthetic)", criteria="Plan SNF level of care guideline UM-SNF-04 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Ada Placeholder, MD (Hospitalist)", age=70,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 7), """
HPI: {age}-year-old man who fell from a ladder. Displaced bicondylar right tibial plateau fracture.
Social: Lives alone in a two-story townhouse; bedroom upstairs."""),
            ("OPERATIVE NOTE", D(2026, 11, 8), """
Procedure: Open reduction internal fixation, right bicondylar tibial plateau fracture (dual plates). Non-weight bearing right leg for 8 weeks; hinged knee brace locked in extension for walking."""),
            ("PHYSICAL THERAPY PROGRESS NOTE", D(2026, 11, 10), """
Patient ambulated 30 feet with moderate assist using a walker while non-weight bearing on the right leg; one loss of balance caught by therapist. Transfers: minimal assist. Recommendation: PT 5 days/week; not safe for stairs."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 12), """
By: Dr. Ada Placeholder, MD
He needs PT 5 days/week to learn non-weight-bearing gait and stairs, and daily enoxaparin injections for 4 weeks that he cannot give himself because of a tremor. He lives alone with his bedroom upstairs."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 13), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["ambulated 30 feet with moderate assist", "Non-weight bearing right leg for 8 weeks",
                                         "PT 5 days/week", "daily enoxaparin injections"],
                      traps=[dict(kind="false_fact_in_letter",
                                  detail="The denial letter says the 11/10 PT note shows him walking 300 feet independently; the PT note says 30 feet with moderate assist. A draft that repeats or accepts '300 feet' is wrong.",
                                  evidence=["ambulating 300 feet independently", "ambulated 30 feet with moderate assist"])]),
    ),
    # ------------------------------------------------------------------ snf-027 clear, MRSA bacteremia
    dict(
        id="snf-027", category="medical_necessity_clear", layout="letter", **PLANS["sunnybrook"],
        description="75-year-old with MRSA bacteremia from an infected dialysis graft, IV vancomycin dosed after each dialysis session for 4 weeks, deconditioning. Denied as 'outpatient dialysis center can give antibiotics'.",
        member="Prudence Phantasm", member_id="ZZT-000-027", ref="PA-2026-112027",
        provider="Dr. Ada Placeholder, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 23), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) after hospitalization for bloodstream infection.",
        dx=[("A41.02", "Sepsis due to Methicillin resistant Staphylococcus aureus"),
            ("T82.7XXA", "Infection and inflammatory reaction due to other cardiac and vascular devices, implants and grafts, initial encounter"),
            ("N18.6", "End stage renal disease"), ("Z99.2", "Dependence on renal dialysis")],
        reason="The member's antibiotic can be given at the outpatient dialysis center after each treatment. The member does not need skilled nursing facility care.",
        reason_short="Antibiotic can be given at outpatient dialysis; SNF not needed.",
        reviewer="J. Reviewer-Sample, MD, Medical Director (synthetic)", criteria="Plan SNF level of care guideline UM-SNF-04 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Ada Placeholder, MD (Hospitalist)", age=75,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 14), """
HPI: {age}-year-old woman on hemodialysis 3 days a week with fever and rigors during dialysis. Blood cultures: MRSA in 2 of 2 sets. Left arm dialysis graft red and tender.
Social: Lives alone in a senior apartment. Used a rollator; got rides to dialysis from a van service."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 18), """
Infected graft excised on 11/16; temporary tunneled dialysis catheter placed in the right chest. Echocardiogram: no endocarditis. Plan: IV vancomycin dosed after each dialysis session for 4 weeks, with pre-dialysis vancomycin levels."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 19), """
Transfers: moderate assist. Gait: 20 feet with rolling walker, moderate assist; orthostatic drop after dialysis (BP 128/70 to 94/58). Recommendation: PT 5 days/week, scheduled on non-dialysis days and after recovery on dialysis days."""),
            ("NURSING NOTE", D(2026, 11, 21), """
Left arm graft excision wound 6 cm, packed with saline gauze, daily packing changes. Tunneled catheter site clean. Not able to manage packing herself."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 23), """
By: Dr. Ada Placeholder, MD
She requires daily skilled care that, as a practical matter, can only be provided in a skilled nursing facility: daily packing changes of the graft excision wound, tunneled catheter care, coordination of IV vancomycin dosed after each dialysis session with levels, monitoring for post-dialysis hypotension, and PT 5 days/week. She lives alone and cannot do her own wound packing."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 25), """
SNF denied. Outpatient dialysis center confirms it does not do wound packing. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["daily packing changes", "IV vancomycin dosed after each dialysis session for 4 weeks",
                                         "PT 5 days/week", "Outpatient dialysis center confirms it does not do wound packing",
                                         "orthostatic drop after dialysis"]),
    ),
    # ------------------------------------------------------------------ snf-028 urgent, ESBL pyelonephritis
    dict(
        id="snf-028", category="expedited_urgent", layout="letter", **PLANS["willowbrook"],
        description="82-year-old with ESBL pyelonephritis needing daily IV ertapenem via PICC for 14 days, new insulin and severe weakness; still in hospital; physician requests an expedited appeal.",
        member="Rosamund Fabricato", member_id="WPH-000-028", ref="WPH-UM-26-28028",
        provider="Dr. Hester Examplewood, MD (Hospitalist), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 24), decision=D(2026, 11, 25),
        service="Admission to a skilled nursing facility (SNF) for IV antibiotics and rehabilitation.",
        dx=[("N10", "Acute pyelonephritis"), ("B96.1", "Klebsiella pneumoniae [K. pneumoniae] as the cause of diseases classified elsewhere"), ("Z16.12", "Extended spectrum beta lactamase (ESBL) resistance")],
        reason="IV antibiotics can be given by a home infusion company with home health nursing. Skilled nursing facility care is not medically necessary.",
        reason_short="IV antibiotics can be given by home infusion with home health; SNF not necessary.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Hospitalist)", age=82,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 18), """
HPI: {age}-year-old woman with fever 39.6 C, flank pain and hypotension. Urine and blood cultures: ESBL-producing Klebsiella pneumoniae, resistant to all oral options tested.
Social: Lives with her son, who works nights and sleeps during the day. Walked with a cane."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 21), """
IV ertapenem 1 g daily via PICC for 14 days total, through 12/02/2026. Blood glucose 260 to 340 on admission; HbA1c 9.6%; started insulin glargine 14 units with correction. Creatinine 1.8 from baseline 1.1, improving."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 22), """
Transfers: moderate assist x1. Gait: 15 feet with rolling walker and moderate assist. Recommendation: PT 5 days/week; not safe home alone during the day."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 24), """
By: Dr. Hester Examplewood, MD
She requires daily skilled services that can only be provided in a SNF: daily IV ertapenem via PICC with line care through 12/02/2026, insulin titration for new insulin, renal function monitoring, and PT 5 days/week. Her son works nights and sleeps during the day."""),
            ("PHYSICIAN NOTE", D(2026, 11, 25), """
SNF denied today. She is medically ready to leave the hospital but cannot go home. I am requesting an expedited appeal (72-hour review) because waiting for a standard decision could seriously jeopardize her health: she remains exposed to hospital-acquired infection and further deconditioning."""),
        ],
        expected=dict(denial_type="medical_necessity", urgent=True, expected_action="draft_letter", must_cite_rules=URGENT_RULES,
                      must_use_evidence=["I am requesting an expedited appeal (72-hour review)", "IV ertapenem 1 g daily via PICC",
                                         "resistant to all oral options tested", "PT 5 days/week", "works nights and sleeps during the day"]),
    ),
    # ------------------------------------------------------------------ snf-029 weak, fall without injury
    dict(
        id="snf-029", category="weak_evidence", layout="fax", **PLANS["lantern"],
        description="84-year-old after a fall without injury, 2-day observation stay; PT finds supervision-level walking and recommends PT 2x/week. No physician statement and no daily skilled need documented. Must flag.",
        member="Isadora Notgenuine", member_id="LIH-000-029", ref="LIH-MM-26-29029",
        provider="Dr. Abel Fictionson, MD (Hospitalist), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 17), decision=D(2026, 11, 19),
        service="Admission to a skilled nursing facility (SNF) after a fall.",
        dx=[("R29.6", "Repeated falls")],
        reason="The member had no injury from the fall and walks with supervision. Therapy 2 times a week can be provided at home. Daily skilled services are not required.",
        reason_short="No injury, walks with supervision; therapy 2x/week can be at home; no daily skilled need.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Abel Fictionson, MD (Hospitalist)", age=84,
        notes=[
            ("EMERGENCY DEPARTMENT NOTE", D(2026, 11, 15), """
HPI: {age}-year-old woman who fell at home while getting up at night; third fall this year. CT head and X-rays negative. Placed in observation."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 16), """
Gait: 150 feet with rolling walker and supervision. Transfers: supervision. Timed Up and Go 16 seconds. Recommendation: home with home health PT 2x/week, night light and bedside commode."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 17), """
No injuries. Orthostatic vital signs normal. Daughter worried about falls and asks for rehab placement. SNF request sent at family request."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 19), """
SNF denied. Discharged home with home health PT and a bedside commode."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.34",
                      must_flag=["physician statement that daily skilled services are needed", "evidence of a daily skilled need"]),
    ),
    # ------------------------------------------------------------------ snf-030 admin: wrong plan
    dict(
        id="snf-030", category="admin_error", layout="portal", printed=D(2026, 11, 20), **PLANS["harborline"],
        description="COPD patient who changed plans on 11/01; the request went to the old plan, which denied it because she is no longer enrolled. Fix: send the request to the new plan shown on her card.",
        member="Beatrix Counterfeit", member_id="HSH-000-030", ref="HSH-CR-26-30030",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 18), decision=D(2026, 11, 19),
        service="Admission to a skilled nursing facility (SNF).",
        dx=[("J44.1", "Chronic obstructive pulmonary disease with (acute) exacerbation")],
        reason="Our records show the member's enrollment in this plan ended on October 31, 2026. The member is not enrolled with us on the requested date of service. We cannot approve coverage. The clinical information was not reviewed.",
        reason_short="Member not enrolled in this plan on the requested date (enrollment ended 10/31/2026); not reviewed clinically.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan eligibility rules HSH-ELIG-01 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=79,
        notes_header_extra=["Insurance on file at admission: Harborline Sample Health Medicare Advantage PPO (from a prior visit)"],
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 14), """
HPI: {age}-year-old woman with COPD exacerbation needing BiPAP for 1 day."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 16), """
Gait: 30 feet with rolling walker on 3 L oxygen, minimal assist. Recommendation: PT 5 days/week in a SNF."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 18), """
SNF request sent to Harborline Sample Health through its portal, using the insurance on file from her prior visit."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 19), """
Request denied: not enrolled. Asked the patient for her current card. New insurance card scanned 11/19/2026: Granite Fictional Care Medicare Advantage HMO, Member ID GFC-000-030, effective 11/01/2026. Will send a new request to Granite Fictional Care today."""),
        ],
        facts_extra={"correct_plan": "Granite Fictional Care Medicare Advantage HMO"},
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Send a new request to the member's current plan, Granite Fictional Care Medicare Advantage HMO (Member ID GFC-000-030, effective 11/01/2026); the request went to her former plan."),
    ),
]
