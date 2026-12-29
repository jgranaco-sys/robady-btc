"""₿ Robady Bitcoin — aceptación fuera del área de valor del día anterior (perfil de volumen), a favor de la tendencia.

Regla (probada ene 2024 – dic 2026 con BTC/USDT de Binance, costos reales de Capital.com: spread 50 USD y
financiamiento nocturno; corridas cada 30 min): 301 operaciones, 32 % ganadoras, +0.31R por operación, 9 de 12
trimestres positivos.
  1. Perfil del día UTC anterior (velas de 30 min con volumen de Binance): PoC, VAH, VAL (70 %).
  2. Hoy abrió DENTRO del área de valor. La primera vela de 30 min (que empiece antes de las 20:00 UTC) que cierra
     fuera del área marca la señal: sobre el VAH → compra; bajo el VAL → venta. Solo cuenta la primera del día.
  3. Tendencia: cierre diario de ayer sobre su EMA 50 → solo compras; debajo → solo ventas. Si la primera señal va
     contra la tendencia, ese día no se opera.
  4. Entra en la corrida siguiente al cierre de esa vela; stop en el PoC de ayer (queda puesto en Capital.com); sin
     objetivo; cierra a las 23:30 UTC. Una operación por día como máximo.
Ajustes (secrets): ROBOT_BTC (1/0), ROBOT_BTC_RIESGO_PCT (por defecto CAPITAL_RIESGO_PCT o 1), BTC_EPIC (BTCUSD),
CAPITAL_ENTORNO (demo). Modo prueba: PRUEBA=1 (no manda órdenes ni avisos).
Los registros de GitHub son públicos: aquí nunca se imprimen claves, saldos ni tamaños."""
from __future__ import annotations

import json, math, os, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

import capital_api as CA
import telegram as TG
from perfil import perfil, ema

UTC = timezone.utc
ESTADO = os.environ.get("ESTADO", "estado/estado.json")
BINANCE = ["https://data-api.binance.vision", "https://api.binance.us"]
SPREAD_MAX = 0.35          # no entra si el spread se come más del 35 % del riesgo
SALIDA = (23, 30)          # cierre diario (UTC)
ULTIMA_SENAL = 20          # la vela de la señal debe empezar antes de las 20:00 UTC


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "robady-btc"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def binance(intervalo: str, limite: int, inicio_ms: int | None = None):
    err = None
    for base in BINANCE:
        try:
            q = f"{base}/api/v3/klines?symbol=BTCUSDT&interval={intervalo}&limit={limite}" + (f"&startTime={inicio_ms}" if inicio_ms else "")
            return [(datetime.fromtimestamp(k[0] / 1000, UTC), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                    for k in _get(q)]
        except Exception as e:
            err = e
    raise RuntimeError(f"Binance no respondió ({type(err).__name__})")


def decidir(v30, diarias, ahora: datetime) -> dict:
    """v30: velas de 30 min (t inicio UTC, o, h, l, c, v) que cubran ayer y hoy; diarias: velas de 1 día (>= 120).
    Solo usa velas CERRADAS a la hora `ahora`. Devuelve la situación del día."""
    hoy = ahora.date(); ayer = hoy - timedelta(days=1)
    cerr = [v for v in v30 if v[0] + timedelta(minutes=30) <= ahora]
    v_ayer = [v for v in cerr if v[0].date() == ayer]
    v_hoy = [v for v in cerr if v[0].date() == hoy]
    out = {"dia": hoy.isoformat(), "estado": "esperando"}
    if len(v_ayer) < 48:
        return dict(out, estado="sin_datos", nota=f"faltan velas de ayer ({len(v_ayer)}/48)")
    P = perfil(v_ayer)
    if not P:
        return dict(out, estado="sin_datos", nota="perfil vacío")
    cl = [d[4] for d in diarias if d[0].date() < hoy]
    if len(cl) < 60 or diarias and [d for d in diarias if d[0].date() == ayer] == []:
        return dict(out, estado="sin_datos", nota="faltan velas diarias")
    e50 = ema(cl, 50)[-1]
    tend = 1 if cl[-1] > e50 else -1
    out.update(poc=round(P["poc"], 2), vah=round(P["vah"], 2), val=round(P["val"], 2), tendencia=tend,
               ema50=round(e50, 2), cierre_ayer=cl[-1])
    if not v_hoy:
        return out
    op = v_hoy[0][1]; out["apertura"] = op
    if not (P["val"] < op < P["vah"]):
        return dict(out, estado="abrio_fuera")
    for i, v in enumerate(v_hoy):
        if v[0].hour >= ULTIMA_SENAL:
            break
        sg = 1 if v[4] > P["vah"] else -1 if v[4] < P["val"] else 0
        if not sg:
            continue
        out.update(lado=sg, t_senal=v[0].isoformat(), cierre_senal=v[4], velas_despues=len(v_hoy) - 1 - i)
        if sg != tend:
            return dict(out, estado="contra_tendencia")
        return dict(out, estado="senal")
    if ahora.hour >= ULTIMA_SENAL:
        return dict(out, estado="sin_senal")
    return out


# ---------------------------------------------------------------------------------------------------------------
def cargar():
    try:
        return json.load(open(ESTADO))
    except Exception:
        return {"posicion": None, "cerradas": [], "dias": {}}


def guardar(e):
    os.makedirs(os.path.dirname(ESTADO) or ".", exist_ok=True)
    e["cerradas"] = e.get("cerradas", [])[-500:]
    e["dias"] = dict(sorted(e.get("dias", {}).items())[-60:])
    json.dump(e, open(ESTADO, "w"), indent=1, ensure_ascii=False, default=str)


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def _regla(m, nombre):
    r = (m.get("dealingRules") or {}).get(nombre) or {}
    return r.get("unit", ""), _num(r.get("value"))


def _deal_id(conf: dict) -> str | None:
    for a in conf.get("affectedDeals") or []:
        if a.get("dealId"):
            return a["dealId"]
    return conf.get("dealId")


def _precio_cierre(cap, deal_id, lado, respaldo):
    for a in cap.actividad(deal_id, 86400 * 2):
        det = a.get("details") or {}
        lvl = _num(det.get("level")) if det else math.nan
        if a.get("type") == "POSITION" and det.get("actions") and math.isfinite(lvl):
            if any((x.get("actionType") or "").startswith(("POSITION_CLOSED", "STOP_LOSS", "POSITION_DELETED")) for x in det["actions"]):
                return lvl
    return respaldo


def _f(x):
    return f"{x:,.0f}" if x is not None and math.isfinite(x) else "—"


def correr(ahora: datetime | None = None, cap=None, v30=None, diarias=None) -> dict:
    ahora = ahora or datetime.now(UTC)
    prueba = os.environ.get("PRUEBA", "0") == "1"
    activo = os.environ.get("ROBOT_BTC", "1") != "0"
    e = cargar(); hoy = ahora.date().isoformat()
    if v30 is None:
        ini = int(datetime.combine(ahora.date() - timedelta(days=1), datetime.min.time(), UTC).timestamp() * 1000)
        v30 = binance("30m", 200, ini)
    if diarias is None:
        diarias = binance("1d", 400)
    d = decidir(v30, diarias, ahora)
    e.setdefault("dias", {})[hoy] = {k: d.get(k) for k in ("estado", "poc", "vah", "val", "tendencia", "lado", "t_senal", "apertura", "nota")}
    e["ultima_corrida"] = ahora.isoformat(timespec="minutes")
    print(f"{ahora:%Y-%m-%d %H:%M} UTC · {d['estado']} · PoC {_f(d.get('poc'))} · VAH {_f(d.get('vah'))} · VAL {_f(d.get('val'))} · "
          f"tendencia {'alcista' if d.get('tendencia') == 1 else 'bajista' if d.get('tendencia') == -1 else '—'}")
    if prueba or not activo or not CA.configurado():
        if not CA.configurado() and not prueba:
            print("Capital.com no configurado: solo registro la señal.")
        guardar(e); return d
    cap = cap or CA.Capital()
    cap.entrar()
    epic = os.environ.get("BTC_EPIC", "BTCUSD")
    try:
        # ---- 1) posición abierta: ¿sigue? ¿toca cerrar? ----
        p = e.get("posicion")
        if p:
            vivas = {x["position"]["dealId"]: x for x in cap.posiciones() if (x.get("position") or {}).get("dealId")}
            sg = 1 if p["lado"] == "BUY" else -1
            salida = datetime.fromisoformat(p["salida"])
            if p["deal_id"] not in vivas:
                px = _precio_cierre(cap, p["deal_id"], p["lado"], p["stop"])
                motivo = "stop en el PoC" if abs(px - p["stop"]) <= abs(p["entrada"] - p["stop"]) * 0.25 else "cerrada en Capital.com"
                cerrar_registro(e, p, px, ahora, motivo)
            elif ahora >= salida:
                c = cap.cerrar(p["deal_id"])
                px = _num(c.get("level")) if c else math.nan
                if not math.isfinite(px):
                    snap = cap.mercado(epic).get("snapshot") or {}
                    px = _num(snap.get("bid") if sg > 0 else snap.get("offer"))
                cerrar_registro(e, p, px, ahora, "cierre de las 23:30 UTC")
        # ---- 2) señal del día ----
        if (activo and not e.get("posicion") and d["estado"] == "senal" and e.get("operado") != hoy
                and d.get("velas_despues", 99) <= 1):
            abrir(cap, e, d, ahora, epic)
        elif d["estado"] == "senal" and e.get("operado") != hoy and not e.get("posicion") and d.get("velas_despues", 99) > 1:
            e["operado"] = hoy
            TG.mensaje(f"₿ <b>Robady Bitcoin</b>: hubo señal de {'compra' if d['lado'] > 0 else 'venta'} hoy, pero la vi tarde "
                       f"({d['velas_despues']} velas de 30 min después). No entro.", silencioso=True)
    finally:
        cap.salir()
        guardar(e)
    return d


def cerrar_registro(e, p, px, ahora, motivo):
    sg = 1 if p["lado"] == "BUY" else -1
    r = sg * (px - p["entrada"]) / abs(p["entrada"] - p["stop"]) if math.isfinite(px) else math.nan
    e.setdefault("cerradas", []).append({**{k: p[k] for k in ("lado", "entrada", "stop", "abierta", "dia")},
                                          "salida_px": px, "cerrada": ahora.isoformat(timespec="minutes"), "r": round(r, 2), "motivo": motivo})
    e["posicion"] = None
    print(f"Cerrada: {'compra' if sg > 0 else 'venta'} · {motivo} · {r:+.2f}R")
    TG.mensaje(f"₿ <b>Robady Bitcoin</b> cerró la {'compra' if sg > 0 else 'venta'}: {motivo}\n"
               f"Entrada {_f(p['entrada'])} → salida {_f(px)} · <b>{r:+.2f}R</b>")


def abrir(cap, e, d, ahora, epic):
    hoy = ahora.date().isoformat()
    try:
        m = cap.mercado(epic)
    except CA.ErrorCapital:
        cand = [x for x in cap.buscar("Bitcoin") if (x.get("instrumentName") or "").upper().startswith(("BITCOIN / USD", "BTC/USD"))]
        if not cand:
            print("No encontré el mercado de Bitcoin en Capital.com (revisa BTC_EPIC)."); return
        epic = cand[0]["epic"]; m = cap.mercado(epic)
    snap = m.get("snapshot") or {}; ins = m.get("instrument") or {}
    if (snap.get("marketStatus") or "") != "TRADEABLE":
        print("Mercado de BTC cerrado en Capital.com ahora; reintento en la próxima corrida."); return
    sg = d["lado"]; bid, ofr = _num(snap.get("bid")), _num(snap.get("offer"))
    px = ofr if sg > 0 else bid
    dec = int(snap.get("decimalPlacesFactor") or 2)
    stop = round(d["poc"], dec); dist = sg * (px - stop); spread = ofr - bid
    e["operado"] = hoy
    if not (dist > 0 and dist / px >= 0.001):
        print("El precio ya está del otro lado del PoC o demasiado cerca: no entro."); return
    if spread > SPREAD_MAX * dist:
        print("Spread demasiado grande para este stop: no entro."); return
    _, dmin = _regla(m, "minStopOrProfitDistance")
    u, _ = _regla(m, "minStopOrProfitDistance")
    dmin = px * dmin / 100 if u == "PERCENTAGE" and math.isfinite(dmin) else (dmin if math.isfinite(dmin) else 0)
    if dist < dmin:
        print("Stop más cerca que la distancia mínima de Capital.com: no entro."); return
    cta = cap.cuenta(); bal = (cta.get("balance") or {}); moneda = cta.get("currency")
    if moneda and ins.get("currency") and moneda != ins.get("currency"):
        print("La cuenta no está en USD: no calculo el tamaño."); return
    riesgo = float(os.environ.get("ROBOT_BTC_RIESGO_PCT") or os.environ.get("CAPITAL_RIESGO_PCT") or 1)
    lote = _num(ins.get("lotSize")) or 1.0
    tam = _num(bal.get("balance")) * riesgo / 100 / ((dist + spread) * (lote if math.isfinite(lote) else 1))
    mf_u, mf = ins.get("marginFactorUnit"), _num(ins.get("marginFactor"))
    if math.isfinite(mf) and mf > 0:
        margen_1 = px * (mf / 100 if mf_u == "PERCENTAGE" else 1 / mf)
        tam = min(tam, 0.5 * _num(bal.get("available")) / margen_1)
    _, paso = _regla(m, "minSizeIncrement"); _, minimo = _regla(m, "minDealSize")
    paso = paso if math.isfinite(paso) and paso > 0 else 0.0001
    tam = math.floor(tam / paso + 1e-9) * paso
    tam = round(tam, max(0, -int(math.floor(math.log10(paso)))))
    if tam <= 0 or (math.isfinite(minimo) and tam < minimo):
        print("El saldo no alcanza para el tamaño mínimo: no entro."); return
    lado = "BUY" if sg > 0 else "SELL"
    c = cap.abrir(epic, lado, tam, stop, None)
    if c.get("_sin_confirmar") or (c.get("dealStatus") or "").upper() not in ("ACCEPTED", ""):
        print("Capital.com no confirmó la orden:", c.get("reason") or c.get("dealStatus") or "sin respuesta")
        TG.mensaje(f"₿ Robady Bitcoin: Capital.com no aceptó la {'compra' if sg > 0 else 'venta'} ({c.get('reason') or 'sin confirmación'}).")
        return
    pe = _num(c.get("level")) if math.isfinite(_num(c.get("level"))) else px
    salida = datetime.combine(ahora.date(), datetime.min.time(), UTC).replace(hour=SALIDA[0], minute=SALIDA[1])
    e["posicion"] = {"deal_id": _deal_id(c), "lado": lado, "entrada": pe, "stop": stop, "dia": hoy,
                     "abierta": ahora.isoformat(timespec="minutes"), "salida": salida.isoformat(), "vah": d["vah"], "val": d["val"]}
    print(f"Abierta: {'compra' if sg > 0 else 'venta'} · stop en el PoC · cierra a las 23:30 UTC")
    TG.mensaje(f"₿ <b>Robady Bitcoin</b> {'compró' if sg > 0 else 'vendió'} BTC\n"
               f"El precio cerró {'sobre el VAH' if sg > 0 else 'bajo el VAL'} de ayer a favor de la tendencia "
               f"(perfil de volumen).\nEntrada {_f(pe)} · stop {_f(stop)} (PoC de ayer) · cierra hoy a las 23:30 UTC (6:30 p. m. Colombia)")


if __name__ == "__main__":
    try:
        correr()
    except CA.ErrorCapital as e:
        print("Capital.com respondió con error", e.estado); sys.exit(1)
