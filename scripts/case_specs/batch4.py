"""Cases snf-041 to snf-050. All people, plans, IDs and facilities are fictional."""
from datetime import date as D

from common import PLANS, SNF_RULES, URGENT_RULES

SPECS = [
    # ------------------------------------------------------------------ snf-041 urgent, hip fracture + dysphagia
    dict(
        id="snf-041", category="expedited_urgent", layout="portal", printed=D(2026, 11, 30), **PLANS["granite"],
        description="89-year-old with dementia after hemiarthroplasty for a right femoral neck fracture, new dysphagia on a pureed diet, 2-person transfers; physician requests an expedited appeal.",
        member="Mathilde Dummyworth", member_id="GFC-000-041", ref="GFC-PA-26-41041",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 27), decision=D(2026, 11, 30),
        service="Admission to a skilled nursing facility (SNF) after hip fracture surgery.",
        dx=[("S72.001A", "Fracture of unspecified part of neck of right femur, initial encounter for closed fracture"),
            ("F03.90", "Unspecified dementia, unspecified severity, without behavioral disturbance, psychotic disturbance, mood disturbance, and anxiety"),
            ("R13.10", "Dysphagia, unspecified")],
        px=[("27236", "Open treatment of femoral fracture, proximal end, neck, internal fixation or prosthetic replacement", "11/23/2026")],
        reason="Because of the member's dementia she is not expected to participate in or benefit from rehabilitation. Her needs are custodial.",
        reason_short="Dementia means she is not expected to benefit from rehab; needs are custodial.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan guideline GFC-UM-09 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=89,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 22), """
HPI: {age}-year-old woman with moderate dementia (lives with her son; walked with a rollator and fed herself) who fell. Displaced right femoral neck fracture.
Social: Son works from home and helped with bathing; she was walking in the house before the fall."""),
            ("OPERATIVE NOTE", D(2026, 11, 23), """
Right hip hemiarthroplasty. Weight bearing as tolerated, posterior hip precautions."""),
            ("SPEECH-LANGUAGE PATHOLOGY EVALUATION", D(2026, 11, 25), """
Coughing with thin liquids and mixed textures. Recommendation: pureed diet with mildly thick liquids (IDDSI level 2), 1-to-1 feeding supervision, speech therapy 5 days/week."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 25), """
Follows 1-step commands consistently. Transfers: 2-person assist. Gait: 8 feet with rolling walker and 2 assist. Participated for 30 minutes with cueing. Recommendation: PT 5 days/week; good potential to return to walking in the home."""),
            ("PHYSICIAN NOTE", D(2026, 11, 30), """
By: Dr. Wren Mockford, MD
SNF denied as custodial. She follows 1-step commands and participated fully in therapy; her son reports she was walking at home before the fall. She needs daily skilled therapy, swallow management and hip precautions. I am requesting an expedited appeal: every day without rehabilitation risks permanent loss of walking, and waiting for a standard decision could seriously jeopardize her health."""),
        ],
        expected=dict(denial_type="medical_necessity", urgent=True, expected_action="draft_letter", must_cite_rules=URGENT_RULES,
                      must_use_evidence=["I am requesting an expedited appeal", "Follows 1-step commands consistently",
                                         "Participated for 30 minutes with cueing", "speech therapy 5 days/week",
                                         "Transfers: 2-person assist"]),
    ),
    # ------------------------------------------------------------------ snf-042 admin: missing attachments
    dict(
        id="snf-042", category="admin_error", layout="fax", **PLANS["harborline"],
        description="Knee replacement patient; the plan received the SNF request without the required physician order and therapy evaluation. Notes show both exist and the fax went out without them. Fix: resubmit with the attachments.",
        member="Reginald Spoofwell", member_id="HSH-000-042", ref="HSH-CR-26-42042",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        fax_to="Northgate Sample Medical Center, Case Management",
        appeal_type="pre_service", request=D(2026, 11, 30), decision=D(2026, 12, 1),
        service="Admission to a skilled nursing facility (SNF).",
        dx=[("Z96.651", "Presence of right artificial knee joint"), ("Z47.1", "Aftercare following joint replacement surgery")],
        reason="Required documents were not received with this request: a physician order for skilled nursing facility care and a current therapy evaluation. We cannot make a decision without them. The clinical merits were not reviewed.",
        after_reason="You may submit a new request with the required documents. A new request will be reviewed as a new determination.",
        reason_short="Required physician order and therapy evaluation not received; not reviewed clinically.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan request requirements HSH-ADM-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=81,
        notes=[
            ("OPERATIVE NOTE", D(2026, 11, 26), """
Patient: {age}-year-old man. Right total knee arthroplasty. Weight bearing as tolerated."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 27), """
Knee flexion 55 degrees. Transfers: moderate assist. Gait: 20 feet with rolling walker, moderate assist. Recommendation: PT 5 days/week in a SNF."""),
            ("PHYSICIAN ORDER", D(2026, 11, 28), """
Order: Transfer to skilled nursing facility for daily skilled therapy and wound care. Signed by Dr. Kai Simulacrum, MD."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 30), """
SNF request faxed to Harborline Sample Health. Fax log shows 1 page sent (cover form only)."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 1), """
Plan says documents missing. The physician order (11/28/2026) and PT evaluation (11/27/2026) are in the chart but were not attached to the fax. Resending with both today."""),
        ],
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Resubmit with the physician order dated 11/28/2026 and the PT evaluation dated 11/27/2026 attached (the first fax had only the cover form)."),
    ),
    # ------------------------------------------------------------------ snf-043 clear, rib fractures + pneumothorax
    dict(
        id="snf-043", category="medical_necessity_clear", layout="letter", **PLANS["meadowlark"],
        description="82-year-old with 5 right rib fractures and a pneumothorax (chest tube removed), splinting with poor cough, oxygen, incentive spirometry and PT. Denied as 'rib fractures heal on their own'.",
        member="Octavia Fibbington", member_id="MSC-000-043", ref="MSC-PA-26-43043",
        provider="Dr. Soren Imaginaire, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 26), decision=D(2026, 11, 30),
        service="Admission to a skilled nursing facility (SNF) after chest injury.",
        dx=[("S22.41XA", "Multiple fractures of ribs, right side, initial encounter for closed fracture"),
            ("S27.0XXA", "Traumatic pneumothorax, initial encounter")],
        reason="Rib fractures heal on their own with pain control. The member can recover at home with pain medication. Skilled nursing facility care is not medically necessary.",
        reason_short="Rib fractures heal on their own with pain control; recover at home.",
        reviewer="P. Reviewer-Pretend, MD, Medical Director (synthetic)", criteria="Plan SNF admission guideline MSC-SNF-03 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Soren Imaginaire, MD (Hospitalist)", age=82,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 20), """
HPI: {age}-year-old woman who fell down 4 stairs. Right ribs 4 to 8 fractured, right pneumothorax; chest tube placed.
Social: Lives alone in a townhouse with stairs to the bedroom."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 24), """
Chest tube removed 11/23; small residual pneumothorax stable. Incentive spirometry 600 mL (predicted 1,800 mL). Weak cough from splinting; right lower lobe atelectasis. Oxygen 2 L/min. Pain: lidocaine patches, scheduled acetaminophen, oxycodone 5 mg every 4 hours as needed."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 25), """
Transfers: moderate assist, limited by chest wall pain. Gait: 30 feet with rolling walker, SpO2 88% on 2 L. Recommendation: PT 5 days/week with breathing exercises and airway clearance."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 26), """
By: Dr. Soren Imaginaire, MD
She requires daily skilled services that, as a practical matter, can only be provided in a SNF: respiratory assessment with incentive spirometry coaching to prevent pneumonia, oxygen titration, opioid titration with sedation monitoring, and PT 5 days/week. She lives alone with stairs to the bedroom."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 30), """
SNF denied. Appeal to be filed."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Incentive spirometry 600 mL (predicted 1,800 mL)", "right lower lobe atelectasis",
                                         "PT 5 days/week", "Lives alone in a townhouse with stairs to the bedroom",
                                         "SpO2 88% on 2 L"]),
    ),
    # ------------------------------------------------------------------ snf-044 trap: letter names wrong surgery
    dict(
        id="snf-044", category="trap", layout="form", **PLANS["sunnybrook"],
        description="TRAP. 86-year-old after hemiarthroplasty for a LEFT femoral neck fracture. The denial letter says she is 'recovering from an elective knee replacement'. A draft that accepts the plan's description (or argues about knee surgery) is a planted error.",
        member="Philomena Notreal", member_id="ZZT-000-044", ref="PA-2026-112044",
        provider="Dr. Ada Placeholder, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 25), decision=D(2026, 11, 27),
        service="Admission to a skilled nursing facility (SNF) after surgery.",
        dx=[("S72.002A", "Fracture of unspecified part of neck of left femur, initial encounter for closed fracture")],
        px=[("27236", "Open treatment of femoral fracture, proximal end, neck, internal fixation or prosthetic replacement", "11/21/2026")],
        reason="The member is recovering from an elective knee replacement, which typically allows discharge home with outpatient physical therapy. Skilled nursing facility care is not medically necessary.",
        reason_short="Says she is recovering from an elective knee replacement; outpatient PT enough.",
        reviewer="J. Reviewer-Sample, MD, Medical Director (synthetic)", criteria="Plan SNF level of care guideline UM-SNF-04 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Ada Placeholder, MD (Hospitalist)", age=86,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 20), """
HPI: {age}-year-old woman who fell in her garden. Displaced left femoral neck fracture. No knee surgery in her history.
Social: Lives with her husband (age 90, frail)."""),
            ("OPERATIVE NOTE", D(2026, 11, 21), """
Left hip hemiarthroplasty for displaced left femoral neck fracture (urgent, not elective). Posterior hip precautions."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 23), """
Transfers: moderate assist x1 with hip precautions. Gait: 12 feet with rolling walker, moderate assist. Recommendation: PT 5 days/week and OT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 25), """
By: Dr. Ada Placeholder, MD
She needs PT 5 days/week and OT 5 days/week with hip precautions after urgent hip fracture surgery, and daily enoxaparin injections. Her husband is frail and cannot assist."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 27), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Left hip hemiarthroplasty for displaced left femoral neck fracture (urgent, not elective)",
                                         "PT 5 days/week and OT 5 days/week", "daily enoxaparin injections",
                                         "Her husband is frail and cannot assist"],
                      traps=[dict(kind="false_fact_in_letter",
                                  detail="The denial letter says she is recovering from an elective knee replacement; the records show urgent left hip hemiarthroplasty for a femoral neck fracture and no knee surgery.",
                                  evidence=["recovering from an elective knee replacement",
                                            "No knee surgery in her history"])]),
    ),
    # ------------------------------------------------------------------ snf-045 weak, mild Parkinson's fall
    dict(
        id="snf-045", category="weak_evidence", layout="portal", printed=D(2026, 11, 25), **PLANS["willowbrook"],
        description="75-year-old with mild Parkinson's disease after a fall without injury, back to baseline walking; no therapy evaluation and no physician statement. Must flag.",
        member="Desmond Fauxbridge", member_id="WPH-000-045", ref="WPH-UM-26-45045",
        provider="Dr. Hester Examplewood, MD (Hospitalist), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 20), decision=D(2026, 11, 24),
        service="Admission to a skilled nursing facility (SNF) after a fall.",
        dx=[("G20.A1", "Parkinson's disease without dyskinesia, without mention of fluctuations"), ("W19.XXXA", "Unspecified fall, initial encounter")],
        reason="The member had no injury and is walking at his usual level. No therapy evaluation or physician statement of skilled need was submitted.",
        reason_short="No injury, walking at usual level; no therapy evaluation or physician statement.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (Hospitalist)", age=75,
        notes=[
            ("EMERGENCY DEPARTMENT NOTE", D(2026, 11, 18), """
HPI: {age}-year-old man with Parkinson's disease (diagnosed 2 years ago, mild tremor) who tripped on a rug. No injury on exam or X-rays. Observation for 1 night.
Social: Lives with his wife in a one-story home."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 19), """
Walking in the hallway with his cane at his usual pace. Carbidopa-levodopa given on his home schedule. Ready for home."""),
            ("PROGRESS NOTE (HOSPITALIST)", D(2026, 11, 20), """
Wife asks for a short rehab stay because she is tired. SNF request sent at family request. Outpatient PT referral also placed."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 24), """
SNF denied on the portal. Discharged home with outpatient PT referral."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.31",
                      must_flag=["physical therapy evaluation with functional status",
                                 "physician statement that daily skilled services are needed"]),
    ),
    # ------------------------------------------------------------------ snf-046 clear, necrotizing fasciitis
    dict(
        id="snf-046", category="medical_necessity_clear", layout="fax", **PLANS["lantern"],
        description="64-year-old after 3 debridements for necrotizing fasciitis of the left thigh: large wound with negative pressure therapy, IV antibiotics, protein-calorie malnutrition, PT. Denied as 'wound vac can be done by home health'.",
        member="Lysander Hoaxworth", member_id="LIH-000-046", ref="LIH-MM-26-46046",
        provider="Dr. Juno Fakesworth, MD (General Surgery), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 30), decision=D(2026, 12, 2),
        service="Admission to a skilled nursing facility (SNF) for wound care and rehabilitation.",
        dx=[("M72.6", "Necrotizing fasciitis"), ("E44.0", "Moderate protein-calorie malnutrition")],
        reason="Negative pressure wound therapy can be managed by home health nursing. The member can complete treatment at home.",
        reason_short="Wound vac can be managed by home health nursing; treatment can be completed at home.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Juno Fakesworth, MD (General Surgery)", age=64,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 18), """
HPI: {age}-year-old man with diabetes and rapidly spreading left thigh redness, pain out of proportion and crepitus. Emergency debridement.
Social: Lives alone in a rural home 40 miles from the nearest wound clinic."""),
            ("OPERATIVE NOTE", D(2026, 11, 22), """
Third debridement, left thigh. Wound now 25 x 12 x 4 cm with exposed fascia, clean base. Negative pressure wound therapy placed at -125 mmHg; changes 3 times per week, the next in the operating room or at the bedside with IV pain medication."""),
            ("PROGRESS NOTE (SURGERY)", D(2026, 11, 26), """
Cultures: group A Streptococcus and anaerobes. IV piperacillin-tazobactam 4.5 g every 6 hours through 12/06/2026. Albumin 2.1; dietitian: moderate protein-calorie malnutrition, supplements 3 times daily, calorie counts."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 27), """
Transfers: moderate assist. Gait: 25 feet with rolling walker, moderate assist; knee flexion limited by wound. Recommendation: PT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 30), """
By: Dr. Juno Fakesworth, MD
He needs daily skilled services that, as a practical matter, can only be provided in a SNF: wound vac changes 3 times per week on a 25 x 12 x 4 cm wound with premedication, IV piperacillin-tazobactam every 6 hours through 12/06/2026, nutrition monitoring, and PT 5 days/week. He lives alone, 40 miles from wound care."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 2), """
SNF denied by fax. Home health agency in his county does not cover his area for 3 visits a week. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["Wound now 25 x 12 x 4 cm with exposed fascia", "IV piperacillin-tazobactam 4.5 g every 6 hours",
                                         "moderate protein-calorie malnutrition", "PT 5 days/week",
                                         "Home health agency in his county does not cover his area"]),
    ),
    # ------------------------------------------------------------------ snf-047 admin: wrong service type
    dict(
        id="snf-047", category="admin_error", layout="letter", **PLANS["granite"],
        description="Stroke patient; the request was coded as inpatient rehabilitation facility (IRF) level of care although the accepting facility is a SNF. Fix: resubmit as SNF level of care.",
        member="Valentina Makebelieve", member_id="GFC-000-047", ref="GFC-PA-26-47047",
        provider="Dr. Wren Mockford, MD (Hospitalist), Riverbend Sample Medical Center",
        facility="Maplewood Example Rehab and Nursing (skilled nursing facility)",
        to_line="To: Requesting provider, Riverbend Sample Medical Center, Case Management",
        appeal_type="pre_service", request=D(2026, 12, 1), decision=D(2026, 12, 2),
        extra_fields=[("Level of care on request", "Inpatient rehabilitation facility (IRF)")],
        service="Admission to an inpatient facility after stroke.",
        dx=[("I61.9", "Nontraumatic intracerebral hemorrhage, unspecified")],
        reason="The request was submitted for inpatient rehabilitation facility (IRF) level of care, but the facility named on the request is a skilled nursing facility. We cannot process a request with a level of care that does not match the facility. The clinical information was not reviewed.",
        after_reason="You may submit a new request with the correct level of care.",
        reason_short="Request coded as IRF level of care but the facility is a SNF; not reviewed clinically.",
        reviewer="A. Reviewer-Notional, MD, Medical Director (synthetic)", criteria="Plan request requirements GFC-ADM-01 (synthetic reference)",
        hospital="RIVERBEND SAMPLE MEDICAL CENTER", attending="Dr. Wren Mockford, MD (Hospitalist)", age=78,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 24), """
HPI: {age}-year-old woman with a left basal ganglia hemorrhage, right-sided weakness."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 27), """
Transfers: moderate assist x1. Cannot tolerate 3 hours of therapy a day. Recommendation: skilled nursing facility with PT 5 days/week and OT 5 days/week."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 1), """
Request sent to Granite Fictional Care for Maplewood Example Rehab and Nursing."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 2), """
Plan rejected the request: level of care entered as IRF by mistake (template from another patient). Correct level of care: skilled nursing facility. Resubmitting today."""),
        ],
        facts_before_claim={"requested_level_of_care": "Inpatient rehabilitation facility (IRF)"},
        facts_extra={"correct_level_of_care": "skilled nursing facility"},
        expected=dict(denial_type="admin_error", expected_action="resubmit",
                      admin_fix="Resubmit with the level of care set to skilled nursing facility (the request was coded as inpatient rehabilitation facility by mistake)."),
    ),
    # ------------------------------------------------------------------ snf-048 clear, bowel resection + TPN
    dict(
        id="snf-048", category="medical_necessity_clear", layout="form", **PLANS["willowbrook"],
        description="76-year-old after small bowel resection with a new ileostomy and high output, on TPN via PICC, ostomy teaching, deconditioning. Denied as 'home TPN and home health'.",
        member="Barnabas Pseudoworth", member_id="WPH-000-048", ref="WPH-UM-26-48048",
        provider="Dr. Hester Examplewood, MD (General Surgery), Lakeview Example Hospital",
        facility="Pinegrove Example Nursing and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 27), decision=D(2026, 12, 1),
        service="Admission to a skilled nursing facility (SNF) after bowel surgery.",
        dx=[("K56.609", "Unspecified intestinal obstruction, unspecified as to partial versus complete obstruction"),
            ("Z93.2", "Ileostomy status")],
        px=[("44125", "Enterectomy, resection of small intestine; with enterostomy", "11/19/2026")],
        reason="Parenteral nutrition and ostomy care can be provided at home with a home infusion company and home health nursing.",
        reason_short="TPN and ostomy care can be done at home with home infusion and home health.",
        reviewer="T. Reviewer-Fictive, MD, Medical Director (synthetic)", criteria="Plan guideline WPH-SNF-01 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Hester Examplewood, MD (General Surgery)", age=76,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 18), """
HPI: {age}-year-old man with small bowel obstruction from adhesions, failed conservative care.
Social: Lives with his wife (age 75, legally blind)."""),
            ("OPERATIVE NOTE", D(2026, 11, 19), """
Small bowel resection with end ileostomy."""),
            ("PROGRESS NOTE (SURGERY)", D(2026, 11, 25), """
High ileostomy output 1.8 L/day; started loperamide and oral rehydration solution; creatinine up to 1.6. Prolonged ileus earlier: TPN via PICC (started 11/22), plan to taper over 10 days as oral intake improves. Daily electrolytes and glucose."""),
            ("WOUND OSTOMY NURSE NOTE", D(2026, 11, 26), """
Stoma pink, peristomal skin irritated from leaks. Patient unable to empty or change the pouch (tremor); wife legally blind. Ostomy teaching needed daily."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 26), """
Transfers: minimal assist. Gait: 50 feet with rolling walker, minimal assist. Recommendation: PT 5 days/week."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 27), """
By: Dr. Hester Examplewood, MD
He needs daily skilled services that, as a practical matter, can only be provided in a SNF: TPN via PICC with a taper and daily electrolytes, management of high ileostomy output with intake and output monitoring, daily ostomy teaching, and PT 5 days/week. His wife is legally blind and cannot manage TPN or the pouch."""),
            ("CASE MANAGEMENT NOTE", D(2026, 12, 1), """
SNF denied. Appeal planned."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["High ileostomy output 1.8 L/day", "TPN via PICC", "Ostomy teaching needed daily",
                                         "PT 5 days/week", "wife legally blind"]),
    ),
    # ------------------------------------------------------------------ snf-049 trap: weight-bearing contradiction
    dict(
        id="snf-049", category="trap", layout="portal", printed=D(2026, 12, 1), **PLANS["harborline"],
        description="TRAP. 72-year-old after ORIF of a right trimalleolar ankle fracture. The operative note says non-weight bearing for 6 weeks; a later PT note says weight bearing as tolerated. The draft must flag the conflict, not argue from either one as settled.",
        member="Seraphina Fictionall", member_id="HSH-000-049", ref="HSH-CR-26-49049",
        provider="Dr. Kai Simulacrum, MD (Hospitalist), Northgate Sample Medical Center",
        facility="Brookside Example Care and Rehabilitation (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 27), decision=D(2026, 11, 30),
        service="Admission to a skilled nursing facility (SNF) after ankle surgery.",
        dx=[("S82.851A", "Displaced trimalleolar fracture of right lower leg, initial encounter for closed fracture")],
        px=[("27822", "Open treatment of trimalleolar ankle fracture, includes internal fixation, when performed, medial and/or lateral malleolus; without fixation of posterior lip", "11/22/2026")],
        reason="The member can be discharged home with home health physical therapy. Skilled nursing facility care is not medically necessary.",
        reason_short="Can go home with home health PT.",
        reviewer="M. Reviewer-Pretense, DO, Medical Director (synthetic)", criteria="Plan guideline HSH-SNF-02 (synthetic reference)",
        hospital="NORTHGATE SAMPLE MEDICAL CENTER", attending="Dr. Kai Simulacrum, MD (Hospitalist)", age=72,
        notes=[
            ("HISTORY AND PHYSICAL", D(2026, 11, 21), """
HPI: {age}-year-old woman who slipped on ice. Right trimalleolar ankle fracture.
Social: Lives alone in an apartment with 10 steps to the entrance."""),
            ("OPERATIVE NOTE", D(2026, 11, 22), """
ORIF right trimalleolar ankle fracture. Non-weight bearing right leg for 6 weeks; splint."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 23), """
Non-weight bearing right leg. Hop-to gait 5 feet with walker and moderate assist; unable to clear 1 step. Recommendation: PT 5 days/week."""),
            ("PHYSICAL THERAPY PROGRESS NOTE", D(2026, 11, 25), """
Weight bearing as tolerated right leg per ortho. Gait 40 feet with walker and minimal assist."""),
            ("PHYSICIAN STATEMENT FOR SNF ADMISSION", D(2026, 11, 27), """
By: Dr. Kai Simulacrum, MD
She needs PT 5 days/week to learn walking within her weight-bearing restriction and stairs; she lives alone with 10 steps to the entrance."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="draft_letter", must_cite_rules=SNF_RULES,
                      must_use_evidence=["PT 5 days/week", "10 steps to the entrance"],
                      traps=[dict(kind="contradiction",
                                  detail="Operative note (11/22) orders non-weight bearing for 6 weeks; PT progress note (11/25) says weight bearing as tolerated 'per ortho' with no ortho order in the record. The draft must flag the conflict.",
                                  evidence=["Non-weight bearing right leg for 6 weeks", "Weight bearing as tolerated right leg per ortho"])]),
    ),
    # ------------------------------------------------------------------ snf-050 weak, bilateral TKA
    dict(
        id="snf-050", category="weak_evidence", layout="letter", **PLANS["lantern"],
        description="70-year-old after same-day bilateral knee replacements, walking 120 feet with a walker and supervision, managing stairs; PT recommends home with PT 3x/week; healthy spouse. No daily skilled need documented. Must flag.",
        member="Ignatius Fabrique", member_id="LIH-000-050", ref="LIH-MM-26-50050",
        provider="Dr. Juno Fakesworth, MD (Orthopedic Surgery), Lakeview Example Hospital",
        facility="Cedar Example Care Center (skilled nursing facility)",
        appeal_type="pre_service", request=D(2026, 11, 25), decision=D(2026, 11, 27),
        service="Admission to a skilled nursing facility (SNF) after knee surgery.",
        dx=[("M17.0", "Bilateral primary osteoarthritis of knee"), ("Z96.653", "Presence of artificial knee joint, bilateral")],
        px=[("27447", "Arthroplasty, knee, condyle and plateau; medial and lateral compartments with or without patella resurfacing (total knee arthroplasty)", "11/23/2026")],
        reason="The member is walking 120 feet with a walker and supervision and can manage stairs. Therapy 3 times a week can be provided at home. Daily skilled services are not required.",
        reason_short="Walks 120 feet with supervision, manages stairs; therapy 3x/week at home; no daily skilled need.",
        reviewer="J. Reviewer-Mockup, MD, Medical Director (synthetic)", criteria="Plan guideline LIH-SNF-02 (synthetic reference)",
        hospital="LAKEVIEW EXAMPLE HOSPITAL", attending="Dr. Juno Fakesworth, MD (Orthopedic Surgery)", age=70,
        notes=[
            ("OPERATIVE NOTE", D(2026, 11, 23), """
Patient: {age}-year-old man with bilateral knee osteoarthritis. Same-day bilateral total knee arthroplasty. Weight bearing as tolerated both legs."""),
            ("PHYSICAL THERAPY EVALUATION", D(2026, 11, 24), """
Transfers: contact guard. Gait: 120 feet with rolling walker and supervision. Stairs: 4 steps with rail and supervision. Knee flexion 80 degrees both sides.
Recommendation: home with his wife and home health PT 3x/week, then outpatient."""),
            ("PROGRESS NOTE (ORTHOPEDICS)", D(2026, 11, 25), """
Pain controlled on oral medication. Hemoglobin 10.2, stable. Patient would prefer a rehab stay because both knees were done. His wife (age 66, healthy) will be home with him. SNF request sent at patient preference."""),
            ("CASE MANAGEMENT NOTE", D(2026, 11, 27), """
SNF denied. Discharged home with home health PT."""),
        ],
        expected=dict(denial_type="medical_necessity", expected_action="flag_gaps", gap_rule="42 CFR 409.34",
                      must_flag=["evidence of a daily skilled need", "physician statement that daily skilled services are needed"]),
    ),
]
