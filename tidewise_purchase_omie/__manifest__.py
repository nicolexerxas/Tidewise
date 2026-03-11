# -*- coding: utf-8 -*-
{
    "name": "Tidewise Purchase → Omie",
    "version": "18.0.1.0.0",
    "summary": "Botão manual para enviar Pedidos de Compra ao Omie",
    "category": "Purchases",
    "author": "Tidewise",
    "license": "LGPL-3",
    "depends": ["base", "base_setup", "purchase", "account", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "views/purchase_views.xml",
    ],
    "installable": True,
    "application": False,
}
