from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    # Redefine solo `groups`: el resto de los atributos se hereda del core.
    invoice_payments_widget = fields.Binary(
        groups="account.group_account_invoice,"
        "account.group_account_readonly,"
        "lograerp_account_comerciales.group_comerciales",
    )
