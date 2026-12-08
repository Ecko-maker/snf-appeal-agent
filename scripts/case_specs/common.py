"""Shared bits for case specs: fictional plans, rule sets. All names are fictional."""

SNF_RULES = ["42 CFR 409.31", "42 CFR 409.33", "42 CFR 409.34", "42 CFR 409.35", "42 CFR 422.101"]
URGENT_RULES = SNF_RULES + ["42 CFR 422.584"]
PAYMENT_RULES = ["42 CFR 409.31", "42 CFR 409.33"]

PLANS = {
    "willowbrook": dict(plan="Willowbrook Pretend Health Medicare Advantage HMO", plan_short="Willowbrook Pretend Health",
                        plan_kind="HMO", dept="Utilization Management", address="11 Example Road, Mockville, ZZ 00000",
                        phone="1-800-555-1100", fax="1-800-555-1199"),
    "harborline": dict(plan="Harborline Sample Health Medicare Advantage PPO", plan_short="Harborline Sample Health",
                       plan_kind="PPO", dept="Clinical Review Department", address="12 Example Pier, Faketon, ZZ 00000",
                       phone="1-800-555-1200", fax="1-800-555-1299"),
    "granite": dict(plan="Granite Fictional Care Medicare Advantage HMO", plan_short="Granite Fictional Care",
                    plan_kind="HMO", dept="Prior Authorization Department", address="13 Example Quarry, Notreal, ZZ 00000",
                    phone="1-800-555-1300", fax="1-800-555-1399"),
    "lantern": dict(plan="Lantern Imaginary Health Medicare Advantage PPO", plan_short="Lantern Imaginary Health",
                    plan_kind="PPO", dept="Medical Management", address="14 Example Light, Pretendburg, ZZ 00000",
                    phone="1-800-555-1400", fax="1-800-555-1499"),
    "sunnybrook": dict(plan="Sunnybrook Fictional Health Plan Medicare Advantage HMO",
                       plan_short="Sunnybrook Fictional Health Plan", plan_kind="HMO",
                       dept="Utilization Management Department", address="100 Example Parkway, Testville, ZZ 00000",
                       phone="1-800-555-0100", fax="1-800-555-0199"),
    "meadowlark": dict(plan="Meadowlark Sample Care Medicare Advantage HMO", plan_short="Meadowlark Sample Care",
                       plan_kind="HMO", dept="Medical Management Department", address="700 Example Circle, Fakesburg, ZZ 00000",
                       phone="1-800-555-0700", fax="1-800-555-0799"),
}
