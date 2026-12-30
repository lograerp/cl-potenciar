import copy
import json
import os

from odoo.tests.common import TransactionCase

from ..services.invoice_importer import InvoiceImporter
from ..services.payload_validator import PayloadValidator

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), 'fixtures')


def _load_fixture(name):
    with open(os.path.join(FIXTURES_DIR, name), encoding='utf-8') as fh:
        return json.load(fh)


class TestInvoiceImporter(TransactionCase):
    """Tests de integración (contrato v0.1) contra el ORM real. Los ids
    *.odoo.* del fixture base se sobreescriben acá con records creados en
    setUpClass, tal como pide el ticket: nunca se hardcodean ids reales."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ICP = cls.env['ir.config_parameter'].sudo()
        cls.ICP.set_param('gc_odoo_purchase_invoice_import_api.total_tolerance', '1.0')

        cls.company = cls.env.company

        cls.journal = cls.env['account.journal'].search([
            ('type', '=', 'purchase'), ('company_id', '=', cls.company.id),
        ], limit=1)
        if not cls.journal:
            cls.journal = cls.env['account.journal'].create({
                'name': 'Compras Test Import API',
                'type': 'purchase',
                'code': 'PIIA',
                'company_id': cls.company.id,
            })

        cls.partner = cls.env['res.partner'].create({
            'name': 'WFLUCAR',
            'vat': '33718285289',
            'company_type': 'company',
            'supplier_rank': 1,
            'l10n_latam_identification_type_id': cls.env.ref('l10n_ar.it_cuit').id,
        })

        cls.expense_account = cls.env['account.account'].search([
            ('company_id', '=', cls.company.id),
            ('deprecated', '=', False),
            ('account_type', '=', 'expense'),
        ], limit=1)
        if not cls.expense_account:
            cls.expense_account = cls.env['account.account'].create({
                'name': 'Gastos Test Import API',
                'code': 'PIIATST',
                'account_type': 'expense',
                'company_id': cls.company.id,
            })

        cls.product = cls.env['product.product'].create({
            'name': 'Servicios de consultoria externa',
            'type': 'consu',
            'purchase_ok': True,
        })

        cls.tax_21 = cls.env['account.tax'].create({
            'name': 'IVA Compras 21% Test Import API',
            'type_tax_use': 'purchase',
            'amount_type': 'percent',
            'amount': 21,
            'company_id': cls.company.id,
        })
        # Alícuota distinta a la declarada en el payload (21%), usada solo en
        # el test de mismatch de odoo_total post-creación.
        cls.tax_10_5 = cls.env['account.tax'].create({
            'name': 'IVA Compras 10.5% Test Import API',
            'type_tax_use': 'purchase',
            'amount_type': 'percent',
            'amount': 10.5,
            'company_id': cls.company.id,
        })

        # Percepciones sufridas: patrón AR de impuesto fijo 1,00 cuyo importe
        # real se pisa en la línea de impuesto.
        cls.tax_perc_iva = cls.env['account.tax'].create({
            'name': 'Percepción IVA Sufrida Test Import API',
            'type_tax_use': 'purchase',
            'amount_type': 'fixed',
            'amount': 1,
            'company_id': cls.company.id,
        })
        cls.tax_perc_iibb = cls.env['account.tax'].create({
            'name': 'Percepción IIBB CABA Sufrida Test Import API',
            'type_tax_use': 'purchase',
            'amount_type': 'fixed',
            'amount': 1,
            'company_id': cls.company.id,
        })

        analytic_plan = cls.env['account.analytic.plan'].search([], limit=1)
        if not analytic_plan:
            analytic_plan = cls.env['account.analytic.plan'].create({'name': 'Plan Test Import API'})
        cls.analytic_account = cls.env['account.analytic.account'].create({
            'name': 'Analítica Test Import API',
            'plan_id': analytic_plan.id,
            'company_id': cls.company.id,
        })

        cls.document_type = cls.env.ref('l10n_ar.dc_a_f')  # FACTURAS A

    def _importer(self):
        return InvoiceImporter(self.env)

    def _payload(self):
        payload = copy.deepcopy(_load_fixture('valid_v01_single_line.json'))
        payload['target']['company_id'] = self.company.id
        payload['target']['journal_id'] = self.journal.id
        payload['partner']['odoo']['partner_id'] = self.partner.id
        payload['document']['odoo']['document_type_id'] = self.document_type.id
        payload['document']['odoo']['currency_id'] = self.company.currency_id.id
        payload['lines'][0]['odoo']['product_id'] = self.product.id
        payload['lines'][0]['odoo']['account_id'] = self.expense_account.id
        payload['lines'][0]['odoo']['tax_ids'] = [self.tax_21.id]
        payload['lines'][0]['odoo']['uom_id'] = self.product.uom_id.id
        payload['lines'][0]['odoo']['analytic_distribution'] = {str(self.analytic_account.id): 100}
        return payload

    def _move_count(self):
        return self.env['account.move'].search_count([
            ('move_type', '=', 'in_invoice'), ('partner_id', '=', self.partner.id),
        ])

    # 1. Happy path: creada en borrador con todos los campos mapeados
    def test_created_happy_path(self):
        payload = self._payload()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertEqual(outcome.http_status, 201)
        move = outcome.move
        self.assertTrue(move)
        self.assertEqual(move.state, 'draft')
        self.assertEqual(move.move_type, 'in_invoice')
        self.assertEqual(move.partner_id, self.partner)
        self.assertEqual(str(move.invoice_date_due), '2026-06-23')
        self.assertIn('CAE 86251025478576', move.narration or '')
        self.assertEqual(move.gc_import_source_invoice_id, payload['source']['invoice_id'])
        self.assertEqual(move.gc_import_idempotency_key, payload['source']['idempotency_key'])

        self.assertEqual(len(move.invoice_line_ids), 1)
        line = move.invoice_line_ids[0]
        self.assertEqual(line.gc_import_product_code, '00001')
        self.assertIn('00001', line.name)
        self.assertEqual(line.product_id, self.product)
        self.assertEqual(line.analytic_distribution, {str(self.analytic_account.id): 100.0})

        self.assertTrue(move.message_main_attachment_id)
        self.assertEqual(move.message_main_attachment_id.mimetype, 'application/pdf')

        log = outcome.log
        self.assertEqual(log.state, 'created')
        self.assertEqual(log.created_move_id, move)
        self.assertEqual(log.partner_id, self.partner)
        self.assertTrue(log.attachment_id)
        self.assertFalse(log.has_observations)

        body = outcome.to_dict()
        self.assertTrue(body['success'])
        self.assertEqual(body['status'], 'created')
        self.assertEqual(body['document_id'], payload['source']['invoice_id'])
        self.assertEqual(body['idempotency_key'], payload['source']['idempotency_key'])
        self.assertEqual(body['warnings'], [])
        self.assertEqual(body['move_id'], move.id)
        self.assertTrue(body['checks'])

    # 2. Duplicado -> no crea segunda factura, responde 200
    def test_duplicate_does_not_create_second_invoice(self):
        payload = self._payload()
        first = self._importer().import_payload(copy.deepcopy(payload))
        self.assertEqual(first.status, 'created')

        second = self._importer().import_payload(copy.deepcopy(payload))

        self.assertEqual(second.status, 'duplicate')
        self.assertEqual(second.http_status, 200)
        self.assertEqual(second.move, first.move)
        self.assertEqual(second.log.state, 'duplicate')
        self.assertEqual(self._move_count(), 1)

    # 3. Id referenciado inexistente -> 400, nada se crea
    def test_nonexistent_referenced_id_returns_400(self):
        payload = self._payload()
        payload['lines'][0]['odoo']['account_id'] = 999999999
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertFalse(outcome.move)
        self.assertEqual(self._move_count(), count_before)
        self.assertTrue(any('account_id' in detail for detail in outcome.details))

    # 4. Partner ausente + policy_if_missing=create -> crea contacto con CUIT y responsabilidad
    def test_missing_partner_with_policy_create_creates_partner(self):
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = '20111111112'
        payload['partner']['name'] = 'Nuevo Proveedor SA'
        payload['partner']['odoo']['afip_responsibility_code'] = '1'
        payload['partner']['odoo']['state_id'] = self.env.ref('base.state_ar_x').id

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        new_partner = outcome.move.partner_id
        self.assertNotEqual(new_partner, self.partner)
        self.assertEqual(PayloadValidator.normalize_cuit(new_partner.vat), '20111111112')
        self.assertEqual(new_partner.name, 'Nuevo Proveedor SA')
        self.assertTrue(new_partner.l10n_ar_afip_responsibility_type_id)
        self.assertEqual(new_partner.l10n_ar_afip_responsibility_type_id.code, '1')
        self.assertTrue(any('Contacto creado' in warning for warning in outcome.warnings))

    # 4b. Partner ausente + policy_if_missing=create pero YA existe por CUIT -> lo reusa, no crea otro
    def test_missing_partner_with_policy_create_reuses_existing_by_cuit(self):
        existing = self.env['res.partner'].create({
            'name': 'Ya existe SA',
            'vat': '27333444445',
            'company_type': 'company',
        })
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = existing.vat
        count_before = self.env['res.partner'].search_count([])

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertEqual(outcome.move.partner_id, existing)
        self.assertEqual(self.env['res.partner'].search_count([]), count_before)
        self.assertFalse(any('Contacto creado' in warning for warning in outcome.warnings))

    # 4c. El CUIT coincide con la empresa y con un contacto hijo (Odoo copia
    # el vat a los hijos) -> se usa la empresa (commercial partner), no el hijo
    def test_missing_partner_with_policy_create_resolves_commercial_partner(self):
        company = self.env['res.partner'].create({
            'name': 'Empresa Con Contactos SRL',
            'vat': '30999999995',
            'company_type': 'company',
        })
        # Nombre que ordena antes que la empresa: el resolver no puede
        # depender del orden de búsqueda para elegir.
        child = self.env['res.partner'].create({
            'name': 'AAA Contacto Administración',
            'parent_id': company.id,
            'type': 'contact',
        })
        self.assertEqual(child.vat, company.vat)
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = '30-99999999-5'
        count_before = self.env['res.partner'].search_count([])

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertEqual(outcome.move.partner_id, company)
        self.assertEqual(self.env['res.partner'].search_count([]), count_before)

    # 4d. El CUIT coincide con DOS empresas distintas -> pending_review: no se
    # elige una al azar ni se crea un tercer contacto
    def test_missing_partner_with_policy_create_ambiguous_cuit_returns_pending_review(self):
        for name in ('Duplicada Uno SA', 'Duplicada Dos SA'):
            self.env['res.partner'].create({
                'name': name,
                'vat': '30888888884',
                'company_type': 'company',
            })
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = '30888888884'
        partners_before = self.env['res.partner'].search_count([])
        moves_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'pending_review')
        self.assertEqual(outcome.http_status, 422)
        self.assertIn('30888888884', outcome.message)
        self.assertEqual(outcome.log.state, 'pending_review')
        self.assertEqual(self.env['res.partner'].search_count([]), partners_before)
        self.assertEqual(self._move_count(), moves_before)

    # 4e. El CUIT coincide con una empresa y con personas sueltas (sin
    # parent_id) -> se usa la única empresa
    def test_missing_partner_with_policy_create_prefers_only_company(self):
        self.env['res.partner'].create({
            'name': 'AAA Persona Suelta',
            'vat': '30777777773',
            'company_type': 'person',
        })
        company = self.env['res.partner'].create({
            'name': 'Unica Empresa SA',
            'vat': '30777777773',
            'company_type': 'company',
        })
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = '30777777773'
        count_before = self.env['res.partner'].search_count([])

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertEqual(outcome.move.partner_id, company)
        self.assertEqual(self.env['res.partner'].search_count([]), count_before)

    # 4f. Varias personas sueltas y ninguna empresa -> no hay criterio para
    # elegir: pending_review
    def test_missing_partner_with_policy_create_only_persons_returns_pending_review(self):
        for name in ('Persona Uno', 'Persona Dos'):
            self.env['res.partner'].create({
                'name': name,
                'vat': '20666666661',
                'company_type': 'person',
            })
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'create'
        payload['partner']['cuit'] = '20666666661'
        moves_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'pending_review')
        self.assertEqual(outcome.http_status, 422)
        self.assertEqual(self._move_count(), moves_before)

    # 5. Partner ausente + policy_if_missing=review -> pending_review, no crea factura
    def test_missing_partner_with_policy_review_returns_pending_review(self):
        payload = self._payload()
        payload['partner']['odoo']['partner_id'] = None
        payload['partner']['odoo']['policy_if_missing'] = 'review'
        payload['partner']['cuit'] = '20222222223'
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'pending_review')
        self.assertEqual(outcome.http_status, 422)
        self.assertFalse(outcome.move)
        self.assertEqual(outcome.log.state, 'pending_review')
        self.assertEqual(self._move_count(), count_before)

    # 6. Montos fuera de tolerancia con action_if_exceeded=observation -> crea con flag
    def test_amount_beyond_tolerance_with_observation_creates_with_flag(self):
        payload = self._payload()
        payload['totals']['net_amount'] = payload['totals']['net_amount'] + 1000
        payload['validation']['action_if_exceeded'] = 'observation'

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertTrue(outcome.warnings)
        self.assertTrue(outcome.log.has_observations)

    # 7. Montos fuera de tolerancia con action_if_exceeded=reject -> 400, nada se crea
    def test_amount_beyond_tolerance_with_reject_returns_400(self):
        payload = self._payload()
        payload['totals']['net_amount'] = payload['totals']['net_amount'] + 1000
        payload['validation']['action_if_exceeded'] = 'reject'
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertFalse(outcome.move)
        self.assertEqual(self._move_count(), count_before)

    # 8a. Mismatch odoo_total (impuesto real distinto al declarado) + observation -> crea con warning
    def test_odoo_total_mismatch_with_observation_creates_with_warning(self):
        payload = self._payload()
        payload['lines'][0]['odoo']['tax_ids'] = [self.tax_10_5.id]
        payload['validation']['action_if_exceeded'] = 'observation'

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertTrue(outcome.move)
        self.assertTrue(outcome.log.has_observations)
        self.assertTrue(any('odoo_total' in warning for warning in outcome.warnings))

    # 8b. Mismatch odoo_total + reject -> rollback, 400, nada persiste
    def test_odoo_total_mismatch_with_reject_rolls_back(self):
        payload = self._payload()
        payload['lines'][0]['odoo']['tax_ids'] = [self.tax_10_5.id]
        payload['validation']['action_if_exceeded'] = 'reject'
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertFalse(outcome.move)
        self.assertEqual(self._move_count(), count_before)
        # el rollback es solo del savepoint de creación, no de toda la transacción
        self.assertTrue(self.partner.exists())

    # 9. Adjunto inválido (base64 corrupto) -> 400, nada se crea
    def test_invalid_attachment_returns_400_without_creating_anything(self):
        payload = self._payload()
        payload['attachment']['content_base64'] = 'no-es-base64-valido-!!!'
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertFalse(outcome.move)
        self.assertEqual(self._move_count(), count_before)

    # 10. schema_version incorrecto -> 400
    def test_schema_version_wrong_returns_400(self):
        payload = self._payload()
        payload['schema_version'] = '9.9'
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertEqual(self._move_count(), count_before)

    # 11. raw_payload redacta el base64 del adjunto
    def test_raw_payload_redacts_base64_content(self):
        payload = self._payload()

        outcome = self._importer().import_payload(payload)

        raw = json.loads(outcome.log.raw_payload)
        redacted_content = raw['attachment']['content_base64']
        self.assertNotEqual(redacted_content, payload['attachment']['content_base64'])
        self.assertIn('omitted', redacted_content)
        self.assertIn('bytes', redacted_content)

    # 12. final_state != draft -> sigue creando en borrador, con advertencia
    def test_final_state_not_draft_still_creates_draft_with_warning(self):
        payload = self._payload()
        payload['target']['final_state'] = 'posted'

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created')
        self.assertEqual(outcome.move.state, 'draft')
        self.assertTrue(any('final_state' in warning for warning in outcome.warnings))

    def _payload_with_perceptions(self):
        payload = self._payload()
        payload['taxes']['perceptions'] = [
            {'type': 'iva', 'amount': 3500.00, 'odoo_tax_id': self.tax_perc_iva.id},
            {'type': 'iibb', 'jurisdiction': 'CABA', 'amount': 6000.00,
             'odoo_tax_id': self.tax_perc_iibb.id},
        ]
        payload['totals']['perceptions_amount'] = 9500.00
        payload['totals']['total_amount'] = round(15888154.99 + 9500.00, 2)
        return payload

    # 14. Percepciones -> una línea de impuesto por percepción, con el importe
    #     del payload, base = neto completo (descuentos incluidos) y total correcto
    def test_perceptions_are_registered_with_payload_amounts(self):
        payload = self._payload_with_perceptions()
        # Primera línea negativa (descuento) y varias unidades:
        # ni el signo ni la cantidad deben afectar importe ni base.
        discount = copy.deepcopy(payload['lines'][0])
        discount.update({'sequence': 0, 'quantity': 1, 'unit_price': -30706.60, 'subtotal': -30706.60})
        payload['lines'][0].update({'quantity': 2, 'unit_price': 6580706.60, 'subtotal': 13161413.20})
        payload['lines'].insert(0, discount)

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        move = outcome.move
        perceptions = self.tax_perc_iva | self.tax_perc_iibb
        perception_lines = move.line_ids.filtered(lambda l: l.tax_line_id in perceptions)
        self.assertEqual(len(perception_lines), 2)
        self.assertEqual(
            {line.tax_line_id: line.balance for line in perception_lines},
            {self.tax_perc_iva: 3500.00, self.tax_perc_iibb: 6000.00},
        )
        for line in perception_lines:
            self.assertAlmostEqual(line.tax_base_amount, 13130706.60, places=2)
        self.assertAlmostEqual(move.amount_total, payload['totals']['total_amount'], places=2)
        for line in move.invoice_line_ids:
            self.assertEqual(line.tax_ids, self.tax_21 | perceptions)
        self._assert_payable_follows_total(move, payload['totals']['total_amount'])

    def _assert_payable_follows_total(self, move, total):
        """La línea a pagar tiene que acompañar el importe pisado de las
        percepciones: asiento balanceado y saldo = total del comprobante."""
        self.assertAlmostEqual(sum(move.line_ids.mapped('balance')), 0.0, places=2)
        payable = move.line_ids.filtered(lambda l: l.display_type == 'payment_term')
        self.assertAlmostEqual(abs(sum(payable.mapped('balance'))), total, places=2)
        self.assertAlmostEqual(move.amount_residual, total, places=2)

    # 14b. Si Odoo genera varias líneas para la misma percepción (impuesto
    #      analítico + distribuciones distintas) el importe se reparte y cierra
    def test_perception_split_across_tax_lines_sums_exactly(self):
        self.tax_perc_iibb.analytic = True
        other_analytic = self.analytic_account.copy({'name': 'Analítica 2 Test Import API'})
        payload = self._payload_with_perceptions()
        second = copy.deepcopy(payload['lines'][0])
        second['odoo']['analytic_distribution'] = {str(other_analytic.id): 100}
        second.update({'sequence': 2, 'unit_price': 1000.0, 'subtotal': 1000.0})
        payload['lines'].append(second)
        payload['totals']['net_amount'] += 1000.0
        payload['taxes']['vat'][0]['amount'] += 210.0
        payload['totals']['vat_amount'] += 210.0
        payload['totals']['total_amount'] = round(payload['totals']['total_amount'] + 1210.0, 2)

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        iibb_lines = outcome.move.line_ids.filtered(lambda l: l.tax_line_id == self.tax_perc_iibb)
        self.assertEqual(len(iibb_lines), 2)
        self.assertAlmostEqual(sum(iibb_lines.mapped('balance')), 6000.00, places=2)
        self.assertAlmostEqual(outcome.move.amount_total, payload['totals']['total_amount'], places=2)

    # 15. Percepciones en nota de crédito -> mismo importe, signo invertido
    def test_perceptions_on_refund(self):
        payload = self._payload_with_perceptions()
        payload['target']['move_type'] = 'in_refund'
        payload['document']['odoo']['document_type_id'] = self.env.ref('l10n_ar.dc_a_nc').id

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        self.assertAlmostEqual(outcome.move.amount_total, payload['totals']['total_amount'], places=2)
        self.assertFalse(outcome.log.has_observations, outcome.warnings)
        self._assert_payable_follows_total(outcome.move, payload['totals']['total_amount'])

    # 15b. El 1,00 fijo se cancela (1,00 × 1 + 1,00 × -1 = 0): Odoo 16 igual
    #      deja la línea de impuesto en 0 y la percepción se registra completa
    def test_perception_registered_when_fixed_amount_cancels_out(self):
        payload = self._payload_with_perceptions()
        reverse = copy.deepcopy(payload['lines'][0])
        reverse.update({'sequence': 2, 'quantity': -1, 'unit_price': 0, 'subtotal': 0})
        payload['lines'].append(reverse)

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        self.assertFalse(outcome.log.has_observations, outcome.warnings)
        self._assert_payable_follows_total(outcome.move, payload['totals']['total_amount'])

    # 16b. Percepción con impuesto de ventas -> 400 con el path
    def test_perception_with_sale_tax_returns_400(self):
        sale_tax = self.tax_perc_iibb.copy({'name': 'Perc venta Test Import API', 'type_tax_use': 'sale'})
        payload = self._payload_with_perceptions()
        payload['taxes']['perceptions'][1]['odoo_tax_id'] = sale_tax.id

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertTrue(any('no es de compras' in d for d in outcome.details))

    # 16. Percepción con impuesto inexistente -> 400 con el path, nada se crea
    def test_perception_with_nonexistent_tax_returns_400(self):
        payload = self._payload_with_perceptions()
        payload['taxes']['perceptions'][1]['odoo_tax_id'] = 999999999
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(self._move_count(), count_before)
        self.assertTrue(any('taxes.perceptions[1].odoo_tax_id' in d for d in outcome.details))

    # --- Moneda: document.currency (ISO) + document.exchange_rate ---
    # Caso real (Medina Barrondo FC 2-147): Radiant manda "currency": "USD" y
    # "exchange_rate": 1617 sin odoo.currency_id; antes se ignoraban y la
    # factura quedaba en ARS por el importe en dólares.

    def _foreign_currency(self):
        code = 'EUR' if self.company.currency_id.name == 'USD' else 'USD'
        currency = self.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', code)], limit=1,
        )
        currency.active = True
        return currency

    def _payload_foreign(self, rate=1617):
        payload = self._payload()
        payload['document']['odoo'].pop('currency_id', None)
        payload['document']['currency'] = self._foreign_currency().name
        payload['document']['exchange_rate'] = rate
        return payload

    def test_foreign_currency_from_iso_code_uses_payload_rate(self):
        payload = self._payload_foreign()
        foreign = self._foreign_currency()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        move = outcome.move
        self.assertEqual(move.currency_id, foreign)
        self.assertEqual(move.l10n_ar_currency_rate, 1617)
        total = payload['totals']['total_amount']
        self.assertAlmostEqual(move.amount_total, total, places=2)
        net_line = move.invoice_line_ids[0]
        self.assertAlmostEqual(net_line.balance, net_line.amount_currency * 1617, places=2)
        # Odoo calcula el IVA en pesos sobre la base ya convertida (no IVA USD x
        # cotización): se tolera el redondeo de 1 centavo de la moneda extranjera.
        self.assertAlmostEqual(abs(move.amount_total_signed), total * 1617, delta=1617 * 0.01)

    def test_foreign_currency_without_exchange_rate_returns_400(self):
        payload = self._payload_foreign()
        payload['document'].pop('exchange_rate')
        count_before = self._move_count()

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(self._move_count(), count_before)
        self.assertTrue(any('document.exchange_rate' in d for d in outcome.details))

    def test_foreign_currency_by_odoo_id_also_requires_rate(self):
        payload = self._payload()
        payload['document']['odoo']['currency_id'] = self._foreign_currency().id
        payload['document'].pop('currency', None)
        payload['document'].pop('exchange_rate', None)

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertTrue(any('document.exchange_rate' in d for d in outcome.details))

    def test_unknown_currency_code_returns_400(self):
        payload = self._payload()
        payload['document']['odoo'].pop('currency_id', None)
        payload['document']['currency'] = 'XYZ'

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertTrue(any('document.currency' in d for d in outcome.details))

    def test_currency_code_and_odoo_id_mismatch_returns_400(self):
        payload = self._payload()  # odoo.currency_id = moneda de la compañía
        payload['document']['currency'] = self._foreign_currency().name
        payload['document']['exchange_rate'] = 1617

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'validation_error')
        self.assertTrue(any('no coincide' in d for d in outcome.details))

    def test_company_currency_with_rate_other_than_one_warns(self):
        payload = self._payload()
        payload['document']['odoo'].pop('currency_id', None)
        payload['document']['currency'] = self.company.currency_id.name
        payload['document']['exchange_rate'] = 1617

        outcome = self._importer().import_payload(payload)

        self.assertEqual(outcome.status, 'created', outcome.message)
        self.assertEqual(outcome.move.currency_id, self.company.currency_id)
        self.assertTrue(any('exchange_rate' in w for w in outcome.warnings))
        self.assertTrue(outcome.log.has_observations)

    # 13. JSON inválido (no parseable) -> log_invalid_json, 400
    def test_invalid_json_body_is_logged(self):
        outcome = self._importer().log_invalid_json('{esto no es json')

        self.assertEqual(outcome.status, 'validation_error')
        self.assertEqual(outcome.http_status, 400)
        self.assertEqual(outcome.log.state, 'validation_error')
