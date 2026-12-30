from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestAccountMoveApiLink(TransactionCase):
    """El account.move creado desde la API apunta a su api.account.move."""

    def setUp(self):
        super().setUp()
        self.journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        self.account = self.env['account.account'].search([
            ('company_id', '=', self.env.company.id),
            ('deprecated', '=', False),
        ], limit=1)
        self.api_move = self.env['api.account.move'].create({
            'api_uuid': 'test-link-uuid',
            'name': 'TEST-LINK',
            'journal_code': self.journal.code,
            'date': '2026-01-01',
            'line_ids': [
                (0, 0, {'account_id': self.account.id, 'name': 'Debe', 'debit': 100.0}),
                (0, 0, {'account_id': self.account.id, 'name': 'Haber', 'credit': 100.0}),
            ],
        })

    def test_processed_move_links_back_to_api_move(self):
        move = self.api_move.action_process_move(auto_process=True)

        self.assertEqual(self.api_move.state, 'done', self.api_move.error_message)
        self.assertEqual(move.api_move_id, self.api_move)
        self.assertEqual(self.api_move.created_move_id, move)
