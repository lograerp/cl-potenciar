from odoo import SUPERUSER_ID, _, api
from odoo.exceptions import UserError

# No se usa el nombre del módulo como prefijo: al desinstalarlo, Odoo borraría
# estas cuentas y el diario, que pueden ser anteriores al módulo.
XMLID_PREFIX = '__import__.gc_odoo_potenciar_api_'

# Registros que usan los tipos de operación de data/api_operation_type_data.xml
# y que no vienen en el plan contable de l10n_ar: (xmlid, modelo, valores)
REQUIRED_RECORDS = [
    ('account_banco_coinag_cr_ars', 'account.account', {
        'code': '1.1.1.02.005', 'name': 'Banco Coinag CR ARS',
        'account_type': 'asset_cash'}),
    ('account_banco_coinag_ci_ars', 'account.account', {
        'code': '1.1.1.02.006', 'name': 'Banco Coinag CI ARS',
        'account_type': 'asset_cash'}),
    ('account_brisbane_recaudadora', 'account.account', {
        'code': '2.1.1.01.015', 'name': 'Brisbane Recaudadora',
        'account_type': 'liability_payable', 'reconcile': True}),
    ('account_impuesto_credito_a_pagar', 'account.account', {
        'code': '2.1.3.05.010', 'name': 'Impuesto al Credito a Pagar',
        'account_type': 'liability_payable', 'reconcile': True}),
    ('account_impuesto_debito_a_pagar', 'account.account', {
        'code': '2.1.3.05.012', 'name': 'Impuesto al Debito a Pagar',
        'account_type': 'liability_payable', 'reconcile': True}),
    ('account_servicios_mantenimiento_cuenta', 'account.account', {
        'code': '4.1.1.01.030', 'name': 'Servicios por Mantenimiento de Cuenta',
        'account_type': 'income'}),
    ('journal_brisbane_recaudadora', 'account.journal', {
        'code': 'BRISB', 'name': 'Brisbane Recaudadora', 'type': 'general'}),
]


def _normalize(name):
    return ' '.join((name or '').split()).casefold()


def pre_init_hook(cr):
    """Vincula las cuentas y el diario existentes, y crea solo los que faltan.

    Un registro existente se reutiliza sin modificarlo si coincide el nombre
    (con preferencia por el que además coincide en código). Si el código está
    ocupado por un registro con otro nombre se corta la instalación: usarlo
    haría contabilizar en una cuenta equivocada.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.ref('base.main_company')
    conflicts = []
    for xmlid, model, vals in REQUIRED_RECORDS:
        full_xmlid = f'{XMLID_PREFIX}{xmlid}'
        if env.ref(full_xmlid, raise_if_not_found=False):
            continue
        Model = env[model].with_company(company).with_context(active_test=False)
        candidates = Model.search([('company_id', '=', company.id)])
        same_name = candidates.filtered(
            lambda r: _normalize(r.name) == _normalize(vals['name']))
        same_code = candidates.filtered(lambda r: r.code == vals['code'])
        record = (same_name & same_code) or same_name
        if len(record) > 1:
            conflicts.append(_('- Hay más de un registro llamado "%s": códigos %s') % (
                vals['name'], ', '.join(record.mapped('code'))))
            continue
        if not record and same_code:
            conflicts.append(_('- %s: se esperaba "%s" y existe "%s"') % (
                vals['code'], vals['name'], same_code[0].name))
            continue
        if not record:
            record = Model.create(dict(vals, company_id=company.id))
        env['ir.model.data']._update_xmlids([
            {'xml_id': full_xmlid, 'record': record, 'noupdate': True}])
    if conflicts:
        raise UserError(_(
            'No se pueden crear los tipos de operación porque hay cuentas o '
            'diarios que no coinciden con los esperados:\n%s'
        ) % '\n'.join(conflicts))
