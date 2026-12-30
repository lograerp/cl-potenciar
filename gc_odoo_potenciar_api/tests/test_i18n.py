import os
import tempfile

from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, tagged
from odoo.tools.translate import PoFileReader


@tagged('post_install', '-at_install')
class TestI18n(TransactionCase):
    """es.po se tiene que poder leer sin el .pot al lado (el repo no versiona *.pot)."""

    def test_es_po_loads_without_pot(self):
        po_path = os.path.join(get_module_path('gc_odoo_potenciar_api'), 'i18n', 'es.po')
        with open(po_path, 'rb') as po, tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, 'i18n', 'es.po')
            os.makedirs(os.path.dirname(copy))
            with open(copy, 'wb') as out:
                out.write(po.read())
            rows = list(PoFileReader(copy))

        sources = {row['src'] for row in rows}
        self.assertIn('Error processing move: %s', sources)
        self.assertIn('API Move', sources)
