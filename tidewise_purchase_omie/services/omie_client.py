# -*- coding: utf-8 -*-
import json
import logging
import re
from urllib.parse import urljoin

import requests
from odoo.tools import mute_logger

_logger = logging.getLogger(__name__)


class OmieClient:
    @staticmethod
    def _sanitize_payload_cplaca(payload):
        try:
            param0 = (payload or {}).get("param", [{}])[0]
            frete = param0.get("frete_incluir") or param0.get("frete") or {}
            if "cPlaca" in frete and frete["cPlaca"] is not None:
                raw = str(frete["cPlaca"])
                norm = re.sub(r"[^0-9A-Za-z]", "", raw)[:7]
                frete["cPlaca"] = norm
        except Exception:
            pass
        return payload

    @staticmethod
    def _strip_empty_frete(payload):
        try:
            param0 = (payload or {}).get("param", [{}])[0]
            if isinstance(param0, dict) and "frete_incluir" in param0:
                frete = param0.get("frete_incluir") or {}
                if not any(bool(v) for v in frete.values()):
                    param0.pop("frete_incluir", None)
        except Exception:
            pass
        return payload

    def __init__(self, env, base_url, path_po, app_key, app_secret, dry_run=False, timeout=30):
        self.env = env
        self.base_url = (base_url or "").rstrip("/")
        self.path_po = path_po if path_po.startswith("/") else ("/" + path_po)
        self.app_key = app_key
        self.app_secret = app_secret
        self.dry_run = bool(dry_run)
        self.timeout = timeout
        if not self.base_url or not self.path_po:
            raise ValueError("OmieClient: 'base_url' e 'path_po' são obrigatórios.")
        if not self.app_key or not self.app_secret:
            raise ValueError("OmieClient: 'app_key' e 'app_secret' são obrigatórios.")

    def _endpoint(self):
        return urljoin(self.base_url + "/", self.path_po.lstrip("/"))

    def _build_payload(self, call_name, param0):
        return {
            "call": call_name,
            "app_key": self.app_key,
            "app_secret": self.app_secret,
            "param": [param0 or {}],
        }

    def call(self, call_name, param0):
        url = self._endpoint()
        payload = self._build_payload(call_name, param0)
        payload = self._sanitize_payload_cplaca(payload)
        payload = self._strip_empty_frete(payload)

        if self.dry_run:
            _logger.info("[OMIE DRY-RUN] POST %s\n%s", url, json.dumps(payload, ensure_ascii=False, indent=2))
            return {"_dry_run": True, "url": url, "request": payload}

        headers = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"}
        _logger.info("[OMIE] POST %s\n%s", url, json.dumps(payload, ensure_ascii=False, indent=2))

        with mute_logger("urllib3.connectionpool"):
            resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=self.timeout)

        text = resp.text or ""
        data = None
        try:
            data = resp.json()
        except Exception:
            pass

        if resp.status_code >= 400:
            if isinstance(data, dict):
                fault = data.get("faultstring") or data.get("message") or data.get("error") or data
                raise RuntimeError(f"Omie HTTP {resp.status_code}: {fault}")
            else:
                raise RuntimeError(f"Omie HTTP {resp.status_code}: {text[:800]}")

        if isinstance(data, dict) and any(k in data for k in ("faultstring", "faultcode", "error", "message")):
            raise RuntimeError("Omie retornou erro: %s" % json.dumps(data, ensure_ascii=False))

        if data is None:
            raise RuntimeError("Omie respondeu sem JSON válido.")

        return data
