import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Drop NOT NULL constraint on code to allow duplicating operation types."""
    _logger.info("gc_odoo_potenciar_api 16.0.2.2.5: dropping NOT NULL on api_operation_type.code")

    cr.execute("""
        ALTER TABLE api_operation_type
            ALTER COLUMN code DROP NOT NULL;
    """)

    _logger.info("gc_odoo_potenciar_api 16.0.2.2.5: migration complete")
