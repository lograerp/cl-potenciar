class InvoiceMapper:
    """Arma los vals de account.move / account.move.line desde el payload
    normalizado del contrato v0.1.

    A diferencia del prototipo anterior (que usaba producto/cuenta/impuesto
    de configuración para TODAS las líneas), acá se confía en los IDs de
    Odoo que manda el proveedor por línea (`line.odoo.product_id`,
    `account_id`, `tax_ids`, `uom_id`, `analytic_distribution`) — ya
    verificados como existentes por InvoiceImporter antes de llegar acá.
    Ver DECISIONES.md.
    """

    def __init__(self, env):
        self.env = env

    def build_move_vals(self, partner, document_type, document_number, normalized,
                         move_type, journal_id, company_id, currency_id=False):
        source = normalized['source']
        document = normalized['document']
        doc_odoo = document.get('odoo') or {}

        line_vals = [
            self._build_line_vals(idx, line)
            for idx, line in enumerate(normalized['lines'])
        ]
        self._add_perception_taxes(line_vals, normalized.get('perceptions') or [])
        lines = [(0, 0, vals) for vals in line_vals]

        vals = {
            'move_type': move_type,
            'partner_id': partner.id,
            'company_id': company_id,
            'journal_id': journal_id,
            'invoice_date': document.get('invoice_date'),
            'date': doc_odoo.get('accounting_date') or document.get('invoice_date'),
            'l10n_latam_document_type_id': document_type.id,
            'l10n_latam_document_number': document_number,
            'ref': document_number,
            'invoice_line_ids': lines,
            'gc_import_source_invoice_id': source.get('invoice_id'),
            'gc_import_idempotency_key': source.get('idempotency_key'),
        }
        if document.get('due_date'):
            vals['invoice_date_due'] = document['due_date']
        if currency_id:
            vals['currency_id'] = currency_id
        if doc_odoo.get('narration'):
            vals['narration'] = doc_odoo['narration']
        return vals

    # ------------------------------------------------------------------
    # Percepciones (taxes.perceptions[])
    # ------------------------------------------------------------------
    #
    # Patrón AR de "percepción sufrida": el impuesto es de monto fijo (1,00)
    # y se agrega a TODAS las líneas de la factura; después se pisa el importe
    # de la línea de impuesto generada con el valor real del comprobante.
    # Se aplica a todas (y no a una sola) para que `tax_base_amount` sea el
    # neto completo del comprobante, descuentos incluidos: lo usa el Informe
    # de IVA (account_financial_report). El 1,00 × cantidad × líneas que
    # calcula Odoo no importa porque se reemplaza. Odoo 16 conserva el importe
    # pisado mientras no cambien las líneas base que lo generan.

    @staticmethod
    def perception_amounts_by_tax(perceptions):
        """Suma importes por odoo_tax_id (dos percepciones del payload pueden
        mapear al mismo impuesto de Odoo)."""
        amounts = {}
        for perception in perceptions:
            tax_id = int(perception['odoo_tax_id'])
            amounts[tax_id] = amounts.get(tax_id, 0.0) + float(perception['amount'])
        return amounts

    def _add_perception_taxes(self, line_vals, perceptions):
        tax_ids = list(self.perception_amounts_by_tax(perceptions))
        if not tax_ids:
            return
        for vals in line_vals:
            current = vals['tax_ids'][0][2] if vals.get('tax_ids') else []
            vals['tax_ids'] = [(6, 0, current + [t for t in tax_ids if t not in current])]

    def apply_perception_amounts(self, move, perceptions):
        """Pisa el importe de las líneas de impuesto de percepción con el
        valor informado en el payload. Se llama después de crear el move.

        Normalmente hay UNA línea de impuesto por percepción. Si Odoo generó
        varias para el mismo impuesto (p. ej. impuesto analítico con líneas
        de distinta distribución), el importe se reparte en proporción a la
        base de cada una y el redondeo va a la última, así el total cierra
        exacto.

        Devuelve los ids de impuesto para los que Odoo NO generó línea de
        impuesto (p. ej. cantidades que se cancelan y el 1,00 fijo da 0): esa
        percepción no se pudo registrar y el importer lo reporta como
        observación en vez de perderla en silencio."""
        amounts = self.perception_amounts_by_tax(perceptions)
        missing = []
        if not amounts:
            return missing
        sign = move.direction_sign
        currency = move.currency_id
        company_currency = move.company_currency_id
        commands = []
        for tax_id, total in amounts.items():
            tax_lines = move.line_ids.filtered(lambda l, t=tax_id: l.tax_line_id.id == t)
            if not tax_lines:
                missing.append(tax_id)
                continue
            weights = [abs(line.tax_base_amount) for line in tax_lines]
            if not sum(weights):
                weights = [1.0] * len(tax_lines)
            remaining = total
            for idx, line in enumerate(tax_lines):
                if idx == len(tax_lines) - 1:
                    part = currency.round(remaining)
                else:
                    part = currency.round(total * weights[idx] / sum(weights))
                    remaining -= part
                amount_currency = sign * part
                # Misma tasa que el resto de las líneas del move (currency_rate
                # de la propia línea), no una conversión con otra fecha.
                balance = company_currency.round(amount_currency / (line.currency_rate or 1.0))
                commands.append((1, line.id, {'amount_currency': amount_currency, 'balance': balance}))
        if commands:
            move.write({'line_ids': commands})
        return missing

    def _build_line_vals(self, idx, line):
        odoo = line.get('odoo') or {}
        product_code = line.get('product_code')
        description = line.get('description') or ''
        # Traceability del código de artículo del proveedor: se mantiene en el
        # texto de la línea (como en el prototipo anterior) Y en el campo
        # dedicado `gc_import_product_code`, para no depender solo de parsear
        # el nombre si el producto/cuenta mapeados cambian con el tiempo.
        name = "[%s] %s" % (product_code, description) if product_code else description

        vals = {
            'sequence': line.get('sequence') or (idx + 1),
            'name': name,
            'quantity': float(line['quantity']),
            'price_unit': float(line['unit_price']),
            'gc_import_product_code': product_code,
        }

        if odoo.get('product_id'):
            vals['product_id'] = int(odoo['product_id'])
        if odoo.get('account_id'):
            vals['account_id'] = int(odoo['account_id'])
        if odoo.get('tax_ids'):
            vals['tax_ids'] = [(6, 0, [int(tax_id) for tax_id in odoo['tax_ids']])]
        if odoo.get('uom_id'):
            vals['product_uom_id'] = int(odoo['uom_id'])
        if odoo.get('analytic_distribution'):
            vals['analytic_distribution'] = {
                str(account_id): float(percentage)
                for account_id, percentage in odoo['analytic_distribution'].items()
            }

        return vals
