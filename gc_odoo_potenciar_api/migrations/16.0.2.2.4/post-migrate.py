import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Drop orphaned tax structures after embedded-tax removal."""
    _logger.info("gc_odoo_potenciar_api 16.0.2.2.4: dropping orphaned tax DB structures")

    cr.execute("""
        ALTER TABLE api_account_move_line
            DROP COLUMN IF EXISTS tax_line_id,
            DROP COLUMN IF EXISTS tax_base_amount;
    """)

    cr.execute("DROP TABLE IF EXISTS api_operation_tax_line CASCADE;")

    _logger.info("gc_odoo_potenciar_api 16.0.2.2.4: migration complete")
