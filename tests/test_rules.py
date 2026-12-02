from app.models import Business
from app.rules.engine import evaluate, get_rules
from app.services import fit, matching


def test_rule_pack_loads_and_validates():
    rules = get_rules()
    assert len(rules.programmes) >= 20
    assert {p["agency"] for p in rules.programmes} >= {"DBJ", "MIIC", "EXIM Bank", "TAJ", "JSEZA", "JAMPRO", "JBDC"}


def test_size_classes_follow_msme_policy():
    r = get_rules()
    assert fit.size_class(4, 9_000_000, r) == "micro"
    assert fit.size_class(4, 40_000_000, r) == "small"
    assert fit.size_class(30, 10_000_000, r) == "medium"


def test_soft_conditions_give_likely():
    ev = evaluate([{"field": "x", "op": "is_true", "hard": False, "reason": "r"}], {"x": False})
    assert ev.status == "likely"


def test_non_hurricane_manufacturer_gets_orbit_not_m5():
    b = Business(sector="manufacturing", parish="Kingston", registration_type="company", business_model="b2b",
                 years_operating=5, employees=12, annual_revenue_cents=50_000_000_00, monthly_inflow_cents=5_000_000_00,
                 monthly_outflow_cents=3_500_000_00, existing_debt_monthly_cents=0, collateral_value_cents=0,
                 credit_history="good", tax_compliant=True, jamaican_owned_pct=100, exporter=False,
                 women_owned=False, youth_owned=False, digital_payments=True, hurricane_affected=False,
                 damage_estimate_cents=0, funding_need_cents=15_000_000_00, funding_purpose="equipment")
    rules = get_rules()
    m = {x["id"]: x for x in matching.match(fit.build_profile(b, rules), rules)}
    assert m["dbj-orbit"]["status"] == "eligible"
    assert m["dbj-m5-rebuild"]["status"] == "not_eligible"
    assert m["taj-msme-tax-credit"]["status"] == "eligible"
