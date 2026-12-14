from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


def _default_user_department(env, company):
    employee = env["hr.employee"].sudo().search([
        ("user_id", "=", env.uid), ("company_id", "=", company.id),
    ], order="id", limit=1)
    return employee.department_id


class SaleOrder(models.Model):
    _inherit = "sale.order"

    # Keep old database-level inherited sale views valid during upgrades.
    # This field is no longer used by the current addon views or logic.
    x_non_standard_sale = fields.Boolean(
        string="Non-Standard Sale",
        help="Legacy compatibility field for an older inherited Sales Order view.",
    )

    budget_department_id = fields.Many2one(
        "hr.department", string="Budget Department", check_company=True,
        default=lambda self: _default_user_department(self.env, self.env.company),
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        tracking=True,
        help="Department responsible for this sale; defaults from your employee profile.")

    @api.onchange("budget_department_id")
    def _onchange_budget_department_id(self):
        for order in self:
            for line in order.order_line:
                if (line.budget_line_id and order.budget_department_id
                        and line.budget_line_id.department_id != order.budget_department_id):
                    line.budget_line_id = False


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    budget_line_id = fields.Many2one(
        "acme.department.budget.line", string="Budget Line", check_company=True,
        domain="[('department_id', '=', order_id.budget_department_id), "
               "('plan_type', '=', 'revenue'), ('budget_id.state', '=', 'approved'), "
               "('company_id', '=', company_id)]",
        help="Revenue budget line for this sale. The line must belong to the order's department and an approved budget.")
    budget_category = fields.Char(
        related="budget_line_id.category", store=True)
    budget_business_type = fields.Selection(
        related="budget_line_id.business_type", store=True)
    budget_line_description = fields.Char(
        related="budget_line_id.description", store=True)
    budget_currency_id = fields.Many2one(
        related="budget_line_id.currency_id", store=True)
    budget_amount = fields.Monetary(
        related="budget_line_id.revised_budget", store=True,
        currency_field="budget_currency_id")
    budget_remaining = fields.Monetary(
        compute="_compute_budget_remaining",
        currency_field="budget_currency_id")

    @api.depends("budget_line_id.remaining_amount")
    def _compute_budget_remaining(self):
        for line in self:
            line.budget_remaining = line.budget_line_id.remaining_amount

    @api.constrains("budget_line_id", "order_id")
    def _check_acme_budget_line(self):
        for line in self.filtered("budget_line_id"):
            budget_line = line.budget_line_id
            if budget_line.plan_type != "revenue":
                raise ValidationError(_("A sale line must use a revenue budget line."))
            if budget_line.budget_id.state != "approved":
                raise ValidationError(_("Sales can only use lines from an approved budget."))
            if budget_line.department_id != line.order_id.budget_department_id:
                raise ValidationError(_("The budget line must belong to the sale order's department."))
            if budget_line.company_id != line.company_id:
                raise ValidationError(_("The budget line and sale order must belong to the same company."))


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    budget_department_id = fields.Many2one(
        "hr.department", string="Budget Department", check_company=True,
        default=lambda self: _default_user_department(self.env, self.env.company),
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help="Department responsible for this purchase; defaults from your employee profile.")

    @api.onchange("budget_department_id")
    def _onchange_budget_department_id(self):
        for order in self:
            for line in order.order_line:
                if (line.budget_line_id and order.budget_department_id
                        and line.budget_line_id.department_id != order.budget_department_id):
                    line.budget_line_id = False


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    budget_line_id = fields.Many2one(
        "acme.department.budget.line", string="Budget Line", check_company=True,
        domain="[('department_id', '=', order_id.budget_department_id), "
               "('plan_type', '=', 'cost'), ('budget_id.state', '=', 'approved'), "
               "('company_id', '=', company_id)]",
        help="Cost or stock-purchase budget line for this purchase. The line must belong to the order's department and an approved budget.")
    budget_category = fields.Char(
        related="budget_line_id.category", store=True)
    budget_business_type = fields.Selection(
        related="budget_line_id.business_type", store=True)
    budget_line_description = fields.Char(
        related="budget_line_id.description", store=True)
    budget_currency_id = fields.Many2one(
        related="budget_line_id.currency_id", store=True)
    budget_amount = fields.Monetary(
        related="budget_line_id.revised_budget", store=True,
        currency_field="budget_currency_id")
    budget_remaining = fields.Monetary(
        compute="_compute_budget_remaining",
        currency_field="budget_currency_id")

    @api.depends("budget_line_id.remaining_amount")
    def _compute_budget_remaining(self):
        for line in self:
            line.budget_remaining = line.budget_line_id.remaining_amount

    @api.constrains("budget_line_id", "order_id")
    def _check_acme_budget_line(self):
        for line in self.filtered("budget_line_id"):
            budget_line = line.budget_line_id
            if budget_line.plan_type != "cost":
                raise ValidationError(_("A purchase line must use a cost budget line."))
            if budget_line.budget_id.state != "approved":
                raise ValidationError(_("Purchases can only use lines from an approved budget."))
            if budget_line.department_id != line.order_id.budget_department_id:
                raise ValidationError(_("The budget line must belong to the purchase order's department."))
            if budget_line.company_id != line.company_id:
                raise ValidationError(_("The budget line and purchase order must belong to the same company."))


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    budget_line_id = fields.Many2one(
        "acme.department.budget.line", string="Budget Line",
        compute="_compute_acme_budget_line", store=True, index=True,
        help="Budget line carried through from the linked sales or purchase order line.")
    budget_category = fields.Char(
        related="budget_line_id.category", store=True)
    budget_business_type = fields.Selection(
        related="budget_line_id.business_type", store=True)
    budget_line_description = fields.Char(
        related="budget_line_id.description", store=True)
    budget_currency_id = fields.Many2one(
        related="budget_line_id.currency_id", store=True)
    budget_amount = fields.Monetary(
        related="budget_line_id.revised_budget", store=True,
        currency_field="budget_currency_id")
    budget_remaining = fields.Monetary(
        compute="_compute_budget_remaining",
        currency_field="budget_currency_id")

    @api.depends("budget_line_id.remaining_amount")
    def _compute_budget_remaining(self):
        for line in self:
            line.budget_remaining = line.budget_line_id.remaining_amount

    @api.depends(
        "sale_line_ids.budget_line_id", "purchase_line_id.budget_line_id")
    def _compute_acme_budget_line(self):
        for line in self:
            budget_lines = line.sale_line_ids.mapped("budget_line_id")
            if line.purchase_line_id.budget_line_id:
                budget_lines |= line.purchase_line_id.budget_line_id
            line.budget_line_id = (
                budget_lines if len(budget_lines) == 1 else False)
