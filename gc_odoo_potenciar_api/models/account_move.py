from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    api_move_id = fields.Many2one(
        'api.account.move',
        string='API Move',
        readonly=True,
        copy=False,
        index='btree_not_null',
        ondelete='set null',
        help='Registro de la API que generó este asiento.',
    )
