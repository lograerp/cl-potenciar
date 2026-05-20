from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class ApiOperationTaxLine(models.Model):
    _name = 'api.operation.tax.line'
    _description = 'Mapeo de Impuesto para Tipo de Operación API'
    _order = 'operation_type_id, external_tax_code'

    operation_type_id = fields.Many2one(
        'api.operation.type',
        string='Tipo de Operación',
        required=True,
        ondelete='cascade',
    )
    name = fields.Char(
        string='Nombre',
        required=True,
        help='Nombre descriptivo del impuesto (ej: IVA 21%, IIBB Buenos Aires)',
    )
    external_tax_code = fields.Char(
        string='Código Externo',
        required=True,
        help='Código del impuesto tal como lo envía la billetera o sistema externo',
    )
    tax_id = fields.Many2one(
        'account.tax',
        string='Impuesto Odoo',
        required=True,
        help='Impuesto de Odoo al que corresponde este código externo. '
             'Se usa para vincular la línea al sistema de reportes fiscales (IVA, retenciones, etc.)',
    )
    account_id = fields.Many2one(
        'account.account',
        string='Cuenta Contable',
        required=True,
        help='Cuenta donde se registrará este impuesto. '
             'Puede coincidir o no con la cuenta definida en el impuesto de Odoo.',
    )
    debit_credit = fields.Selection([
        ('debit', 'Débito'),
        ('credit', 'Crédito'),
    ], string='Débito/Crédito', required=True,
       help='Lado del asiento donde va este impuesto',
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('tax_code_operation_unique',
         'UNIQUE(operation_type_id, external_tax_code)',
         'El código de impuesto debe ser único por tipo de operación.'),
    ]

    @api.constrains('account_id', 'operation_type_id')
    def _check_account_company(self):
        for record in self:
            if record.account_id.company_id and record.account_id.company_id != record.operation_type_id.company_id:
                raise ValidationError(_(
                    'La cuenta contable debe pertenecer a la misma compañía que el tipo de operación.'
                ))

    def name_get(self):
        result = []
        for record in self:
            side = 'Débito' if record.debit_credit == 'debit' else 'Crédito'
            name = f"[{record.external_tax_code}] {record.name} → {record.account_id.code} ({side})"
            result.append((record.id, name))
        return result
