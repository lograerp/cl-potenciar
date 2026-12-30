import json

from odoo.tests import HttpCase, tagged

URL = '/api/v1/account-moves'
MAIN_VAT = 'TEST-MAIN-VAT'
SECONDARY_VAT = 'TEST-SECONDARY-VAT'


@tagged('post_install', '-at_install')
class TestReversalAndSecondaryPartner(HttpCase):

    def setUp(self):
        super().setUp()
        self.user = self.env['res.users'].create({
            'name': 'Usuario API',
            'login': 'usuario_api_test',
            'groups_id': [
                (4, self.env.ref('account.group_account_manager').id),
                (4, self.env.ref('base.group_partner_manager').id),
            ],
        })
        self.token = self.env['res.users.apikeys'].with_user(self.user)._generate('rpc', 'test')
        self.journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        self.account = self.env['account.account'].search([
            ('company_id', '=', self.env.company.id),
            ('deprecated', '=', False),
            ('account_type', '=', 'income'),
        ], limit=1)
        self.partners = self.env['res.partner'].create([
            {'name': 'Principal', 'vat': MAIN_VAT},
            {'name': 'Secundario', 'vat': SECONDARY_VAT},
        ])
        self._create_type('TEST_SIMPLE', [
            {'name': 'Total', 'debit_credit': 'debit'},
            {'name': 'Parte', 'debit_credit': 'credit',
             'amount_type': 'percentage', 'percentage': 30},
            {'name': 'Resto', 'debit_credit': 'credit', 'amount_type': 'calculated'},
        ])
        self._create_type('TEST_INTER', [
            {'name': 'Origen', 'debit_credit': 'debit'},
            {'name': 'Destino', 'debit_credit': 'credit', 'partner_type': 'secondary'},
        ])

    def _create_type(self, code, lines):
        return self.env['api.operation.type'].create({
            'name': code,
            'code': code,
            'journal_id': self.journal.id,
            'line_ids': [(0, 0, dict(line, account_id=self.account.id)) for line in lines],
        })

    def _post(self, code, batch=False, **values):
        move = {
            'operation_type_code': code,
            'amount': 100,
            'date': '2026-01-01',
            'partner_vat': MAIN_VAT,
            **values,
        }
        path = URL
        payload = {'database': self.env.cr.dbname}
        if batch:
            path = f'{URL}/batch'
            payload['moves'] = [move]
        else:
            payload.update(move)
        self.env.flush_all()
        response = self.url_open(path, data=json.dumps(payload), headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.token}',
        })
        self.env.invalidate_all()
        return response.json()['result']

    def _move(self, result):
        self.assertTrue(result['success'], result)
        data = result['created_moves'][0] if 'created_moves' in result else result
        return self.env['account.move'].browse(data['move_id'])

    def _amounts(self, move):
        return {line.name: (line.debit, line.credit) for line in move.line_ids}

    def _partners(self, move):
        return {line.name: line.partner_id.vat for line in move.line_ids}

    def assertFailsWithoutMove(self, result, message):
        self.assertFalse(result['success'])
        self.assertIn(message, json.dumps(result))
        self.assertFalse(self.env['api.account.move'].search([('api_user', '=', self.user.login)]))

    # Reversión

    def test_without_reversal(self):
        for values in ({}, {'reversal': False}, {'reversal': None}):
            move = self._move(self._post('TEST_SIMPLE', **values))
            self.assertEqual(self._amounts(move), {
                'Total': (100, 0), 'Parte': (0, 30), 'Resto': (0, 70)})
            self.assertFalse(move.api_move_id.is_reversal)

    def test_reversal_swaps_debit_and_credit(self):
        for batch in (False, True):
            move = self._move(self._post('TEST_SIMPLE', batch=batch, reversal=True))
            self.assertEqual(self._amounts(move), {
                'Total': (0, 100), 'Parte': (30, 0), 'Resto': (70, 0)})
            self.assertTrue(move.api_move_id.is_reversal)

    def test_non_boolean_reversal_is_rejected(self):
        for value in ('false', 1):
            for batch in (False, True):
                self.assertFailsWithoutMove(
                    self._post('TEST_SIMPLE', batch=batch, reversal=value), 'reversal')

    # Contacto secundario

    def test_lines_use_main_partner_by_default(self):
        move = self._move(self._post('TEST_SIMPLE'))
        self.assertEqual(set(self._partners(move).values()), {MAIN_VAT})

    def test_secondary_partner_only_on_configured_line(self):
        for batch in (False, True):
            move = self._move(self._post(
                'TEST_INTER', batch=batch, secondary_partner_vat=SECONDARY_VAT))
            self.assertEqual(move.partner_id.vat, MAIN_VAT)
            self.assertEqual(self._partners(move), {
                'Origen': MAIN_VAT, 'Destino': SECONDARY_VAT})

    def test_secondary_partner_is_created_if_missing(self):
        move = self._move(self._post(
            'TEST_INTER', secondary_partner_vat='TEST-NEW-VAT', secondary_partner_name='Nuevo'))
        partner = move.line_ids.filtered(lambda l: l.name == 'Destino').partner_id
        self.assertEqual((partner.vat, partner.name), ('TEST-NEW-VAT', 'Nuevo'))

    def test_reversal_keeps_the_partner_of_each_line(self):
        move = self._move(self._post(
            'TEST_INTER', reversal=True, secondary_partner_vat=SECONDARY_VAT))
        self.assertEqual(self._amounts(move), {'Origen': (0, 100), 'Destino': (100, 0)})
        self.assertEqual(self._partners(move), {
            'Origen': MAIN_VAT, 'Destino': SECONDARY_VAT})

    def test_missing_secondary_partner_is_rejected(self):
        for batch in (False, True):
            self.assertFailsWithoutMove(
                self._post('TEST_INTER', batch=batch), 'secondary_partner_vat is required')

    def test_unused_secondary_partner_is_rejected(self):
        for batch in (False, True):
            self.assertFailsWithoutMove(
                self._post('TEST_SIMPLE', batch=batch, secondary_partner_vat=SECONDARY_VAT),
                'has no lines for a secondary partner')
