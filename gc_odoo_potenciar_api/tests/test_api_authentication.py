import json

from odoo.tests import HttpCase, tagged

URL = '/api/v1/account-moves'
UNKNOWN_OPERATION = 'NO_EXISTE'


@tagged('post_install', '-at_install')
class TestApiAuthentication(HttpCase):
    """Un token válido llega hasta la búsqueda del tipo de operación; uno
    inválido se rechaza antes."""

    def setUp(self):
        super().setUp()
        self.user = self.env['res.users'].create({
            'name': 'Usuario API',
            'login': 'usuario_api_test',
            'groups_id': [(4, self.env.ref('account.group_account_manager').id)],
        })

    def _api_key(self, scope='rpc'):
        return self.env['res.users.apikeys'].with_user(self.user)._generate(scope, 'test')

    def _post(self, token=None, path=URL):
        payload = {
            'database': self.env.cr.dbname,
            'operation_type_code': UNKNOWN_OPERATION,
            'amount': 100,
            'date': '2026-01-01',
        }
        if path.endswith('/batch'):
            payload = {'database': payload.pop('database'), 'moves': [payload]}
        headers = {'Content-Type': 'application/json'}
        if token is not None:
            headers['Authorization'] = f'Bearer {token}'
        self.env.flush_all()
        response = self.url_open(path, data=json.dumps(payload), headers=headers)
        return json.dumps(response.json()['result'])

    def assertAuthenticated(self, result):
        self.assertIn(UNKNOWN_OPERATION, result)
        self.assertNotIn('uthentication failed', result)

    def assertRejected(self, result):
        self.assertIn('uthentication failed', result)
        self.assertNotIn(UNKNOWN_OPERATION, result)

    def test_native_api_key(self):
        self.assertAuthenticated(self._post(self._api_key()))

    def test_native_api_key_without_scope(self):
        self.assertAuthenticated(self._post(self._api_key(scope=None)))

    def test_native_api_key_batch(self):
        self.assertAuthenticated(self._post(self._api_key(), path=f'{URL}/batch'))

    def test_oauth_token_still_works(self):
        self.user.oauth_access_token = 'token-oauth-de-prueba'
        self.assertAuthenticated(self._post('token-oauth-de-prueba'))

    def test_api_key_of_other_scope_is_rejected(self):
        self.assertRejected(self._post(self._api_key(scope='browser')))

    def test_api_key_of_inactive_user_is_rejected(self):
        key = self._api_key()
        self.user.active = False
        self.assertRejected(self._post(key))

    def test_removed_api_key_is_rejected(self):
        key = self._api_key()
        self.env['res.users.apikeys'].search([('user_id', '=', self.user.id)]).unlink()
        self.assertRejected(self._post(key))

    def test_invalid_token_is_rejected(self):
        self.assertRejected(self._post('token-invalido'))

    def test_missing_token_is_rejected(self):
        self.assertIn('Missing Authorization header', self._post())
