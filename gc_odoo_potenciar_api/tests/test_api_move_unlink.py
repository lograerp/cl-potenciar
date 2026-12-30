from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestApiMoveUnlink(TransactionCase):
    """Un registro de la API procesado con éxito no se puede eliminar."""

    def _api_move(self, state):
        return self.env['api.account.move'].create({
            'api_uuid': f'test-unlink-{state}',
            'name': f'TEST-UNLINK-{state}',
            'state': state,
        })

    def test_done_move_cannot_be_deleted(self):
        api_move = self._api_move('done')
        with self.assertRaises(UserError):
            api_move.unlink()

    def test_not_done_moves_can_be_deleted(self):
        for state in ('received', 'processing', 'error', 'retry'):
            api_move = self._api_move(state)
            api_move.unlink()
            self.assertFalse(api_move.exists(), state)
