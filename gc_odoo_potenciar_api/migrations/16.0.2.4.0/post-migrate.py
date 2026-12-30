import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Vincular los asientos ya creados con su registro de la API."""
    cr.execute("""
        UPDATE account_move am
           SET api_move_id = aam.id
          FROM api_account_move aam
         WHERE aam.created_move_id = am.id
           AND am.api_move_id IS NULL
    """)
    _logger.info("gc_odoo_potenciar_api 16.0.2.4.0: %s asientos vinculados a su api.account.move", cr.rowcount)
