# -*- coding: utf-8 -*-
import json
import logging
from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    omie_id = fields.Char(string='Omie ID', copy=False, index=True, readonly=True)
    omie_status = fields.Selection(
        [('not_sent', 'Não enviado'), ('sent', 'Enviado'), ('accepted', 'Aceito'), ('error', 'Erro')],
        string='Status Omie', default='not_sent', copy=False, index=True,
    )
    omie_last_error = fields.Text(string='Último erro Omie', copy=False)
    omie_request_json = fields.Text(string='Omie Requisição (JSON)', copy=False)
    omie_response_json = fields.Text(string='Omie Resposta (JSON)', copy=False)
    omie_last_sync = fields.Datetime(string='Última Sincronização Omie', copy=False)

    def _check_preconditions_for_omie(self):
        self.ensure_one()
        if self.state != "purchase":
            raise UserError(_("A OC precisa estar Confirmada para envio ao Omie."))
        if not self.partner_id:
            raise UserError(_("Selecione um fornecedor."))
        lines = self.order_line.filtered(lambda l: not l.display_type)
        if not lines:
            raise UserError(_("Inclua ao menos uma linha de produto/serviço."))
        if self.omie_status in ("sent", "accepted") and self.omie_id:
            raise UserError(_("Esta OC já foi enviada ao Omie (ID: %s).") % self.omie_id)

    def _build_omie_param_incluir(self):
        self.ensure_one()
        fornecedor_key = {}
        if getattr(self.partner_id, "x_omie_ncodfor", False):
            try:
                fornecedor_key["nCodFor"] = int(self.partner_id.x_omie_ncodfor)
            except Exception:
                raise UserError(_("Campo x_omie_ncodfor do fornecedor deve ser numérico."))
        elif self.partner_id.ref:
            fornecedor_key["cCodIntFor"] = self.partner_id.ref
        else:
            fornecedor_key["cCodIntFor"] = f"odoo-partner-{self.partner_id.id}"

        data_prevista = fields.Date.to_string((self.date_planned or fields.Datetime.now()).date())
        cabecalho = {
            "cCodIntPed": self.name,
            "dDtPrevisao": data_prevista,
            "nQtdeParc": 1,
            "cObs": (self.notes or f"Pedido enviado pelo Odoo ({self.name})")[:1000],
        }
        cabecalho.update(fornecedor_key)

        itens = []
        seq = 1
        for line in self.order_line:
            if line.display_type:
                continue
            item = {
                "cCodIntItem": f"L{seq:03d}",
                "nQtde": float(line.product_qty or 0.0),
                "nValUnit": float(line.price_unit or 0.0),
            }
            if getattr(line.product_id, "x_omie_ncodprod", False):
                try:
                    item["nCodProd"] = int(line.product_id.x_omie_ncodprod)
                except Exception:
                    raise UserError(_("Campo x_omie_ncodprod do produto deve ser numérico."))
            elif line.product_id.default_code:
                item["cCodIntProd"] = line.product_id.default_code
            else:
                item["cProduto"] = (line.name or line.product_id.display_name or "")[:120]
            itens.append(item)
            seq += 1

        if not itens:
            raise UserError(_("Não há produtos válidos para enviar ao Omie."))

        return {"cabecalho_incluir": cabecalho, "produtos_incluir": itens}

    def action_send_to_omie(self):
        self.ensure_one()
        self._check_preconditions_for_omie()

        icp = self.env['ir.config_parameter'].sudo()
        base_url = (icp.get_param('omie.api.url') or '').strip()
        path_po = (icp.get_param('omie.api.path.po') or '').strip()
        app_key = (icp.get_param('omie.api.app_key') or '').strip()
        app_sec = (icp.get_param('omie.api.app_secret') or '').strip()
        dry_run = bool(int(icp.get_param('omie.api.dry_run', '1')))
        call_nm = (icp.get_param('omie.api.call.po_create') or 'IncluirPedCompra').strip()

        if not base_url or not path_po or not app_key or not app_sec:
            raise UserError(_("Parâmetros Omie ausentes."))

        param0 = self._build_omie_param_incluir()
        self.sudo().write({
            "omie_request_json": json.dumps({"call": call_nm, "param": [param0]}, ensure_ascii=False),
            "omie_last_error": False,
        })

        try:
            from ..services.omie_client import OmieClient
            client = OmieClient(self.env, base_url, path_po, app_key, app_sec, dry_run=dry_run)
            resp = client.call(call_nm, param0)
            self.sudo().write({
                "omie_response_json": json.dumps(resp, ensure_ascii=False),
                "omie_last_sync": fields.Datetime.now(),
            })
            if resp and isinstance(resp, dict) and not resp.get('_dry_run'):
                omie_id = resp.get("id") or resp.get("codigo") or resp.get("numero") or resp.get("nCodPed")
                if omie_id:
                    self.sudo().write({"omie_id": str(omie_id), "omie_status": "sent"})
                else:
                    self.sudo().write({"omie_status": "sent"})
                self.message_post(body=_("Envio ao Omie concluído."))
            else:
                self.message_post(body=_("DRY-RUN: payload preparado; nenhum envio foi feito."))
        except Exception as e:
            _logger.exception("Erro ao enviar OC %s ao Omie", self.name)
            self.sudo().write({
                "omie_status": "error",
                "omie_last_error": str(e),
                "omie_last_sync": fields.Datetime.now(),
            })
            raise UserError(_("Falha no envio ao Omie: %s") % e)
