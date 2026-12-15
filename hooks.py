import base64
import json
from pathlib import Path

from odoo import fields
from odoo.modules.module import get_module_path


DEMO_PREFIX = "ACME-DEMO-EFY2019"
CORPORATE_DEMO_NAME = "ACME-CORP-EFY2019-DEMO"


def _demo_payload():
    module_path = Path(get_module_path("acme_integrated_budget"))
    return module_path, json.loads(
        (module_path / "data" / "efy2019_demo.json").read_text(encoding="utf-8"))


def _round_etb(value):
    return round(float(value or 0) * 1000, 2)


def _months_commands(accrual, cash, cash_basis):
    return [fields.Command.create({
        "month_number": number,
        "use_quantity_rate": False,
        "manual_amount": _round_etb(accrual[number - 1]),
        "cash_schedule_basis": cash_basis,
        "manual_cash_amount": _round_etb(cash[number - 1]),
    }) for number in range(1, 13)]


def _business_stage(source_stage):
    return {
        "Planning": "pipeline",
        "Bidding": "bidding",
        "On Hold": "on_hold",
        "Committed": "committed",
        "Awarded": "awarded",
        "Lost": "lost",
    }.get(source_stage, "pipeline")


def _find_or_create_department(env, names, fallback):
    Department = env["hr.department"].sudo()
    company = env.company
    for name in names:
        department = Department.search([
            ("name", "ilike", name),
            "|", ("company_id", "=", False), ("company_id", "=", company.id),
        ], limit=1)
        if department:
            return department
    return Department.create({"name": fallback, "company_id": company.id})


def _department_budget_vals(env, dept, budget_name, department):
    return {
        "name": f"{DEMO_PREFIX}-{dept}",
        "budget_name": budget_name,
        "company_id": env.company.id,
        "fiscal_year": "2026/27 (Demo)",
        "date_from": "2026-07-08",
        "date_to": "2027-07-07",
        "department_id": department.id,
        "owner_id": env.user.id,
        "prepared_by_id": env.user.id,
        "state": "draft",
        "approval_reference": "DEMO ONLY — source workbook says FOR MANAGEMENT APPROVAL",
        "assumptions": (
            "EFY 2019 source workbook demo plan. Amounts are ETB thousands "
            "converted to ETB. This is sample data, not management approval."
        ),
    }


def _project_line(project):
    code = project["code"]
    description = project["description"]
    line_values = {
        "description": description,
        "plan_type": "revenue",
        "category": project["category"],
        "business_type": project["business_type"],
        "planning_item_code": code,
        "forecast_stage": _business_stage(project["status"]),
        "planning_basis": "manual",
        "contract_reference": f"Source row {project['metadata_row']}; ETB {project['contract_value']:,.0f}",
        "notes": (
            f"Source workbook: {project['source_workbook_sheet']} row {project['metadata_row']}; "
            f"work type: {project['work_type'] or 'not specified'}; "
            f"client: {project['client'] or 'not specified'}. "
            "Amounts from source rows are ETB thousands × 1,000. DEMO ONLY."
        ),
        "month_plan_ids": _months_commands(
            project["revenue"], project["receipts"],
            "manual" if any(project["receipts"]) else "same"),
    }
    return line_values


def _cost_line(cost, project=None, business_type="project", cash_only=False):
    if cash_only:
        accrual, cash = cost["monthly"], cost["monthly"]
        line_description = cost["description"]
        code = cost["code"]
        category = "Stock Purchases"
        cost_category = "Inventory Build"
        line_notes = cost["notes"]
    elif project:
        accrual, cash = cost["monthly"], cost["cash_monthly"]
        line_description = cost["category"]
        code = project["code"]
        category = "Direct Project Costs"
        cost_category = cost["category"]
        cash_basis = cost["cash_basis"]
        line_notes = (
            f"Source workbook: {project['source_workbook_sheet']} row {cost['source_row']}; "
            f"cash schedule row {cost.get('cash_row') or 'non-cash'}; "
            "source amounts are ETB thousands × 1,000. DEMO ONLY."
        )
    else:
        accrual, cash = cost["monthly"], cost["cash_monthly"]
        line_description = cost["description"]
        code = False
        category = cost["category"]
        cost_category = cost["category"]
        cash_basis = cost["cash_basis"]
        line_notes = (
            f"Source workbook: Admin & Overhead rows {cost['source_row']}"
            + (f" and cash row {cost['cash_row']}" if cost.get("cash_row") != cost["source_row"] else "")
            + "; amounts are ETB thousands × 1,000. DEMO ONLY."
        )
    if cash_only:
        cash_basis = "manual"
    return {
        "description": line_description,
        "plan_type": "cost",
        "category": category,
        "business_type": business_type,
        "planning_item_code": code,
        "cost_category": cost_category,
        "cash_only": cash_only,
        "planning_basis": "manual",
        "notes": line_notes,
        "month_plan_ids": _months_commands(accrual, cash, cash_basis),
    }


def post_init_hook(env):
    """Load the EFY 2019 workbook demo on every clean module installation."""
    company = env.company
    Corporate = env["acme.corporate.budget"].sudo()
    if Corporate.search_count([
            ("company_id", "=", company.id), ("name", "=", CORPORATE_DEMO_NAME)]):
        return

    module_path, payload = _demo_payload()
    expected = {
        "EMD": (491630.4, 341858.754, 467130.4, 242992.4),
        "ALD": (30955.0, 13619.45, 30875.0, 11707.2),
    }
    for dept, (revenue, costs, receipts, cash_costs) in expected.items():
        projects = payload["departments"][dept]["projects"]
        actual = (
            sum(sum(project["revenue"]) for project in projects),
            sum(sum(cost["monthly"]) for project in projects for cost in project["costs"]),
            sum(sum(project["receipts"]) for project in projects),
            sum(sum(cost["cash_monthly"]) for project in projects for cost in project["costs"]),
        )
        if any(abs(a - b) > 0.00001 for a, b in zip(actual, (revenue, costs, receipts, cash_costs))):
            raise ValueError(f"The packaged EFY 2019 {dept} demo data failed its workbook reconciliation: {actual}")
    departments = {
        "EMD": _find_or_create_department(
            env, ["Electromechanical Department", "EMD"],
            "Electromechanical Department"),
        "ALD": _find_or_create_department(
            env, ["Agriculture & Laboratory Department", "Agriculture and Laboratory Department", "ALD"],
            "Agriculture & Laboratory Department"),
        "Admin": _find_or_create_department(
            env, ["HRM&D/Administration Service", "Administration & Finance", "Administration"],
            "Administration & Finance"),
    }
    Budget = env["acme.department.budget"].sudo()
    budget_records = {}

    for dept in ("EMD", "ALD"):
        project_lines = []
        for project in payload["departments"][dept]["projects"]:
            project["source_workbook_sheet"] = f"{dept} — Project Breakdown"
            project_lines.append(_project_line(project))
            project_lines.extend(
                _cost_line(cost, project=project, business_type=project["business_type"])
                for cost in project["costs"])
        project_lines.extend(
            _cost_line({
                "description": stock["description"],
                "code": f"{dept}-STOCK-{number:02d}",
                "monthly": stock["monthly"],
                "notes": stock["notes"],
            }, business_type="stock", cash_only=True)
            for number, stock in enumerate(
                (item for item in payload["stock_purchases"] if item["department"] == dept), 1)
        )
        budget_records[dept] = Budget.create(
            _department_budget_vals(
                env, dept, f"EFY 2019 {dept} Annual Plan (Demo)", departments[dept]))
        budget_records[dept].write({
            "line_ids": [fields.Command.create(line) for line in project_lines],
        })
        budget_records[dept].write({"state": "approved"})

    admin_lines = [
        _cost_line(line, business_type="support")
        for line in payload["admin"]["lines"]
    ]
    source_admin_accrual = round(sum(
        sum(line["monthly"]) for line in payload["admin"]["lines"]) * 1000, 2)
    source_admin_cash = round(sum(
        sum(line["cash_monthly"]) for line in payload["admin"]["lines"]) * 1000, 2)
    rounded_admin_accrual = round(sum(
        _round_etb(value)
        for line in payload["admin"]["lines"] for value in line["monthly"]), 2)
    rounded_admin_cash = round(sum(
        _round_etb(value)
        for line in payload["admin"]["lines"] for value in line["cash_monthly"]), 2)
    accrual_rounding = round(source_admin_accrual - rounded_admin_accrual, 2)
    cash_rounding = round(source_admin_cash - rounded_admin_cash, 2)
    if accrual_rounding or cash_rounding:
        admin_lines.append({
            "description": "ETB currency rounding reconciliation",
            "plan_type": "cost",
            "category": "Source Rounding",
            "business_type": "support",
            "cost_category": "Workbook precision rounding",
            "planning_basis": "manual",
            "notes": (
                f"Demo-only bridge to reconcile currency rounding to the Admin & Overhead "
                f"workbook totals: accrual ETB {accrual_rounding:.2f}; "
                f"cash ETB {cash_rounding:.2f}. This is not a source expense line."
            ),
            "month_plan_ids": [fields.Command.create({
                "month_number": month,
                "use_quantity_rate": False,
                "manual_amount": accrual_rounding if month == 12 else 0.0,
                "cash_schedule_basis": "manual",
                "manual_cash_amount": cash_rounding if month == 12 else 0.0,
            }) for month in range(1, 13)],
        })
    budget_records["Admin"] = Budget.create(
        _department_budget_vals(
            env, "Admin", "EFY 2019 Administration Plan (Demo)", departments["Admin"]))
    budget_records["Admin"].write({
        "line_ids": [fields.Command.create(line) for line in admin_lines],
    })
    budget_records["Admin"].write({"state": "approved"})

    Receipt = env["acme.budget.order.receipt"].sudo()
    for dept in ("EMD", "ALD"):
        budget = budget_records[dept]
        for project in payload["departments"][dept]["projects"]:
            line = budget.line_ids.filtered(
                lambda record: record.plan_type == "revenue"
                and record.planning_item_code == project["code"])
            if len(line) != 1:
                raise ValueError(f"Demo project line {project['code']} did not resolve uniquely")
            plans = {plan.month_number: plan for plan in line.month_plan_ids}
            booking = project["orders_received"]
            for month_number, amount in enumerate(booking["monthly"], 1):
                Receipt.create({
                    "budget_id": budget.id,
                    "month_plan_id": plans[month_number].id,
                    "source_sheet": "Orders Received",
                    "source_row": booking["source_row"],
                    "source_label": booking["label"],
                    "amount": _round_etb(amount),
                })

    assumptions = [
        f"SOURCE WORKBOOK: {payload['source_workbook']} (generated 18 Sep 2026; marked FOR MANAGEMENT APPROVAL).",
        "This EFY 2019 dataset is DEMO ONLY and has not been approved by management.",
        "The complete source workbook is attached. Its 17 sheets remain available for audit, including the Index, P&L, cash-flow, department split, project, stock purchase, assumptions, and audit-trail schedules.",
        "All workbook amounts are ETB thousands and are converted to ETB in the budget lines.",
        "Orders Received records are loaded separately from revenue recognition and cash receipts.",
        "Stock purchase plans are cash-only inventory build outflows; project Materials (Stock) costs remain accrual costs.",
        "Source Audit Trail reports zero differences for its listed cross-sheet checks.",
        f"Currency-rounding reconciliation in Admin: ETB {accrual_rounding:.2f} accrual and ETB {cash_rounding:.2f} cash. This Odoo-only bridge aligns the two-decimal currency totals to the workbook totals.",
        "SOURCE RECONCILIATION: detailed Company Cash Flow calculates net cash flow of ETB 118,589,951.04, while Budget Summary reports ETB 143,169,951.04, a source-workbook difference of ETB 24,580,000. Consolidation follows the detailed monthly cash-flow sheet.",
        "\nWORKBOOK ASSUMPTIONS (source row values):",
    ]
    assumptions.extend(
        f"Row {row['row']}: " + " | ".join(row["values"])
        for row in payload["source_assumptions"])
    corporate = Corporate.create({
        "name": CORPORATE_DEMO_NAME,
        "budget_name": "EFY 2019 Corporate Integrated Budget (Demo)",
        "company_id": company.id,
        "fiscal_year": payload["fiscal_year"],
        "date_from": payload["date_from"],
        "date_to": payload["date_to"],
        "opening_cash_balance": payload["opening_cash"] * 1000,
        "department_ids": [fields.Command.set([d.id for d in departments.values()])],
        "department_budget_ids": [fields.Command.set([b.id for b in budget_records.values()])],
        "source_assumptions": "\n".join(assumptions),
        "state": "draft",
    })

    workbook_path = module_path / "static" / "demo" / payload["source_workbook"]
    raw_workbook = workbook_path.read_bytes()
    env["ir.attachment"].sudo().create({
        "name": payload["source_workbook"],
        "type": "binary",
        "datas": base64.b64encode(raw_workbook),
        "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "res_model": corporate._name,
        "res_id": corporate.id,
        "description": "Exact source workbook retained for audit review.",
    })

    env["acme.budget.month.plan"].sudo()._refresh_integrated_monitoring(
        budgets=Budget.browse([budget.id for budget in budget_records.values()]))


def uninstall_hook(env):
    """Remove only the addon-owned sample budgets and attachment on uninstall."""
    corporate = env["acme.corporate.budget"].sudo().search([
        ("name", "=", CORPORATE_DEMO_NAME)])
    env["ir.attachment"].sudo().search([
        ("res_model", "=", "acme.corporate.budget"),
        ("res_id", "in", corporate.ids),
        ("name", "=", "AcmeEngTrading_Plan_EFY2019_2026-09-18.xlsx"),
    ]).unlink()
    env.flush_all()
    corporate.unlink()
    budgets = env["acme.department.budget"].sudo().search([
        ("name", "like", f"{DEMO_PREFIX}-%")])
    budgets.with_context(acme_demo_cleanup=True).write({"state": "draft"})
    budgets.unlink()
    env.transaction.tocompute.clear()
    env.invalidate_all()
