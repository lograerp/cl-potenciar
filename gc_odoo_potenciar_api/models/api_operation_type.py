from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class ApiOperationType(models.Model):
    _name = 'api.operation.type'
    _description = 'Tipo de Operación para API'
    _order = 'name'

    name = fields.Char(
        string='Nombre',
        required=True,
        help='Nombre del tipo de operación (ej: Venta, Compra, Pago, etc.)'
    )
    
    code = fields.Char(
        string='Código',
        copy=False,
        help='Código único para identificar el tipo de operación'
    )
    
    description = fields.Text(
        string='Descripción',
        help='Descripción detallada del tipo de operación'
    )
    
    journal_id = fields.Many2one(
        'account.journal',
        string='Diario Contable',
        required=True,
        help='Diario contable que se utilizará para crear los asientos'
    )
    
    line_ids = fields.One2many(
        'api.operation.line',
        'operation_type_id',
        string='Líneas de Operación',
        help='Líneas que definen las cuentas contables y movimientos'
    )

    partner_required = fields.Boolean(
        string='Partner Requerido',
        default=False,
        help='Si está activo, el campo partner_vat es obligatorio en el payload de la API'
    )

    active = fields.Boolean(
        string='Activo',
        default=True,
        help='Si está desactivado, no se podrá usar en la API'
    )

    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        default=lambda self: self.env.company,
        help='Compañía a la que pertenece este tipo de operación'
    )

    _sql_constraints = [
        ('code_company_unique', 'UNIQUE(code, company_id)', 'El código debe ser único por compañía.'),
    ]

    @api.constrains('line_ids')
    def _check_lines_balance(self):
        """Verificar que se tengan líneas definidas"""
        for record in self:
            if not record.line_ids:
                raise ValidationError(_('Debe definir al menos una línea de operación.'))

    def copy(self, default=None):
        default = dict(default or {})
        default['code'] = False
        default.setdefault('name', _('%s (copia)') % self.name)
        default['line_ids'] = [
            (0, 0, {k: v for k, v in line.copy_data()[0].items() if k != 'operation_type_id'})
            for line in self.with_context(active_test=False).line_ids
        ]
        return super().copy(default)

    def name_get(self):
        result = []
        for record in self:
            name = f"[{record.code}] {record.name}"
            result.append((record.id, name))
        return result

    @api.model
    def name_search(self, name='', args=None, operator='ilike', limit=100):
        args = args or []
        domain = []
        if name:
            domain = ['|', ('name', operator, name), ('code', operator, name)]
        return self._search(domain + args, limit=limit, order='name').name_get()