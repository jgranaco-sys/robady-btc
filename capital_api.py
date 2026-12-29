"""Cliente mínimo de la API pública de Capital.com (https://open-api.capital.com), solo con la biblioteca estándar.

Claves (en .env y como secrets de GitHub; nunca en el código ni en los zips):
    CAPITAL_API_KEY        la clave que se genera en Capital.com → Configuración → Integraciones API (pide 2FA)
    CAPITAL_IDENTIFICADOR  el usuario (correo) con el que entras a Capital.com
    CAPITAL_CLAVE_API      la contraseña personalizada que defines al crear la clave de API
    CAPITAL_ENTORNO        "demo" (por defecto) o "real"
    CAPITAL_CUENTA         opcional: id de la cuenta a usar si tienes varias (si no, la preferida)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

URL = {"demo": "https://demo-api-capital.backend-capital.com/api/v1",
       "real": "https://api-capital.backend-capital.com/api/v1"}


class ErrorCapital(Exception):
    def __init__(self, estado: int, texto: str):
        super().__init__(f"HTTP {estado}: {texto}")
        self.estado = estado
        self.texto = texto


def configurado() -> bool:
    return all(os.environ.get(k) for k in ("CAPITAL_API_KEY", "CAPITAL_IDENTIFICADOR", "CAPITAL_CLAVE_API"))


def entorno() -> str:
    e = (os.environ.get("CAPITAL_ENTORNO") or "demo").strip().lower()
    return "real" if e in ("real", "live", "produccion", "producción") else "demo"


class Capital:
    def __init__(self, entorno_: str | None = None):
        self.entorno = entorno_ or entorno()
        self.base = URL[self.entorno]
        self.cst = self.token = None
        self.info: dict = {}
        self._ultima = 0.0

    # -- bajo nivel ---------------------------------------------------------------------------------------------
    def _pedir(self, metodo: str, ruta: str, cuerpo: dict | None = None, params: dict | None = None,
               reintentar: bool = True) -> dict:
        url = self.base + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
        cab = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.cst:
            cab.update({"CST": self.cst, "X-SECURITY-TOKEN": self.token})
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        espera = 0.12 - (time.time() - self._ultima)          # límite: 10 pedidos por segundo
        if espera > 0:
            time.sleep(espera)
        self._ultima = time.time()
        req = urllib.request.Request(url, data=datos, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                txt = r.read().decode() or "{}"
                return json.loads(txt)
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="replace")
            if e.code == 401 and reintentar and ruta != "/session":
                self.entrar()
                return self._pedir(metodo, ruta, cuerpo, params, reintentar=False)
            if e.code == 429 and reintentar:
                time.sleep(2)
                return self._pedir(metodo, ruta, cuerpo, params, reintentar=False)
            raise ErrorCapital(e.code, txt[:300]) from None

    # -- sesión y cuenta ----------------------------------------------------------------------------------------
    def entrar(self) -> dict:
        req = urllib.request.Request(
            self.base + "/session", method="POST",
            data=json.dumps({"identifier": os.environ["CAPITAL_IDENTIFICADOR"],
                             "password": os.environ["CAPITAL_CLAVE_API"], "encryptedPassword": False}).encode(),
            headers={"Content-Type": "application/json", "X-CAP-API-KEY": os.environ["CAPITAL_API_KEY"]})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                self.cst = r.headers.get("CST")
                self.token = r.headers.get("X-SECURITY-TOKEN")
                self.info = json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            raise ErrorCapital(e.code, e.read().decode(errors="replace")[:300]) from None
        cuenta = (os.environ.get("CAPITAL_CUENTA") or "").strip()
        if cuenta and cuenta != self.info.get("currentAccountId"):
            self._pedir("PUT", "/session", {"accountId": cuenta})
            self.info["currentAccountId"] = cuenta
        return self.info

    def salir(self) -> None:
        try:
            self._pedir("DELETE", "/session", reintentar=False)
        except Exception:
            pass

    def cuenta(self) -> dict:
        """{accountId, currency, balance: {balance, deposit, profitLoss, available}}"""
        cuentas = self._pedir("GET", "/accounts").get("accounts") or []
        actual = self.info.get("currentAccountId")
        for c in cuentas:
            if c.get("accountId") == actual:
                return c
        return next((c for c in cuentas if c.get("preferred")), cuentas[0] if cuentas else {})

    # -- mercados -----------------------------------------------------------------------------------------------
    def mercado(self, epic: str) -> dict:
        return self._pedir("GET", "/markets/" + urllib.parse.quote(epic))

    def buscar(self, texto: str) -> list[dict]:
        return self._pedir("GET", "/markets", params={"searchTerm": texto}).get("markets") or []

    def velas(self, epic: str, resolucion: str, cuantas: int = 60) -> list[dict]:
        """Velas de Capital.com: [{"h", "l", "c"}] (promedio de compra y venta), de la más vieja a la más nueva."""
        r = self._pedir("GET", "/prices/" + urllib.parse.quote(epic), params={"resolution": resolucion, "max": cuantas})
        out = []
        for p in r.get("prices") or []:
            def m(k):
                v = p.get(k) or {}
                b, a = v.get("bid"), v.get("ask")
                return (b + a) / 2 if b is not None and a is not None else (b if b is not None else a)
            h, l, c = m("highPrice"), m("lowPrice"), m("closePrice")
            if None not in (h, l, c):
                out.append({"h": h, "l": l, "c": c})
        return out

    # -- posiciones ---------------------------------------------------------------------------------------------
    def posiciones(self) -> list[dict]:
        return self._pedir("GET", "/positions").get("positions") or []

    def ordenes(self) -> list[dict]:
        return self._pedir("GET", "/workingorders").get("workingOrders") or []

    def confirmar(self, referencia: str) -> dict:
        for i in range(6):
            try:
                c = self._pedir("GET", "/confirms/" + referencia)
                if c.get("dealStatus") or c.get("status"):
                    return c
            except ErrorCapital as e:
                if e.estado != 404:
                    raise
            time.sleep(0.5 * (i + 1))
        return {}

    def abrir(self, epic: str, direccion: str, tam: float, stop: float, objetivo: float | None) -> dict:
        cuerpo = {"epic": epic, "direction": direccion, "size": tam, "guaranteedStop": False, "trailingStop": False,
                  "stopLevel": stop}
        if objetivo is not None:
            cuerpo["profitLevel"] = objetivo
        resp = self._pedir("POST", "/positions", cuerpo)
        ref = resp.get("dealReference")
        c = self.confirmar(ref) if ref else {}
        if not c:
            # Sin confirmación: devuelve lo que contestó Capital.com para el registro (el robot luego revisa si la
            # posición se abrió de todas formas).
            return {"_sin_confirmar": True, "_respuesta": resp, "_ref": ref}
        return c

    def cambiar(self, deal_id: str, stop: float, objetivo: float | None) -> dict:
        cuerpo = {"guaranteedStop": False, "trailingStop": False, "stopLevel": stop}
        if objetivo is not None:
            cuerpo["profitLevel"] = objetivo
        ref = self._pedir("PUT", "/positions/" + deal_id, cuerpo).get("dealReference")
        return self.confirmar(ref) if ref else {}

    def cerrar(self, deal_id: str) -> dict:
        ref = self._pedir("DELETE", "/positions/" + deal_id).get("dealReference")
        return self.confirmar(ref) if ref else {}

    def crear_orden(self, epic: str, direccion: str, tam: float, nivel: float, tipo: str, vence_utc: str,
                    stop: float, objetivo: float | None) -> dict:
        """Orden pendiente: tipo "STOP" (entra si el precio llega a nivel rompiendo) o "LIMIT" (entra en un retroceso).
        vence_utc = "YYYY-MM-DDTHH:MM:SS" en UTC."""
        cuerpo = {"epic": epic, "direction": direccion, "size": tam, "level": nivel, "type": tipo,
                  "goodTillDate": vence_utc, "guaranteedStop": False, "trailingStop": False, "stopLevel": stop}
        if objetivo is not None:
            cuerpo["profitLevel"] = objetivo
        ref = self._pedir("POST", "/workingorders", cuerpo).get("dealReference")
        return self.confirmar(ref) if ref else {}

    def borrar_orden(self, deal_id: str) -> dict:
        return self._pedir("DELETE", "/workingorders/" + deal_id)

    def actividad(self, deal_id: str, segundos: int = 86400) -> list[dict]:
        try:
            return self._pedir("GET", "/history/activity",
                               params={"lastPeriod": min(86400, segundos), "detailed": "true",
                                       "dealId": deal_id}).get("activities") or []
        except ErrorCapital:
            return []
