import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def post_init_hook(cr, registry):
    """Migra el grupo 'Comerciales' creado a mano en prod al grupo del módulo.

    1. Pasa sus usuarios al grupo nuevo.
    2. Borra sus reglas de registro y permisos de acceso. Orden obligatorio:
       una ir.rule sin grupos se vuelve GLOBAL y los ACL tienen
       ondelete='restrict', así que van antes que el grupo.
    3. Borra el grupo viejo.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    new_group = env.ref("lograerp_account_comerciales.group_comerciales")

    old_groups = env.ref("__custom__.group_51", raise_if_not_found=False)
    if not old_groups:
        _logger.info("Comerciales: no existe __custom__.group_51, nada que migrar")
        return
    for old in old_groups:
        users = old.with_context(active_test=False).users
        new_group.write({"users": [(4, uid) for uid in users.ids]})
        _logger.info(
            "Comerciales: %s usuarios migrados del grupo %s: %s",
            len(users), old.id, users.mapped("login"),
        )

        rules = env["ir.rule"].with_context(active_test=False).search(
            [("groups", "in", old.ids)]
        )
        shared = rules.filtered(lambda r: r.groups - old)
        # Las reglas compartidas con otros grupos solo pierden el viejo;
        # las exclusivas se borran para que no queden globales.
        shared.write({"groups": [(3, old.id)]})
        (rules - shared).unlink()

        env["ir.model.access"].with_context(active_test=False).search(
            [("group_id", "=", old.id)]
        ).unlink()

        old.unlink()
        _logger.info("Comerciales: grupo viejo %s eliminado", old.id)
