# -*- coding: utf-8 -*-
{
    'name': "LograERP Account Comerciales",
    'version': '16.0.1.0.0',
    'summary': "Grupo de seguridad 'Comerciales': solo lectura de clientes, recibos e informes",
    'author': 'LograERP',
    'website': 'https://www.lograerp.com/',
    'category': "Accounting",
    'depends': [
        'account',
        'account_payment_group',
        'account_financial_report',
    ],
    'data': [
        'security/comerciales_security.xml',
        'security/ir.model.access.csv',
        'security/comerciales_menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'application': False,
    'installable': True,
    'license': 'LGPL-3',
}
