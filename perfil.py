"""Perfil de volumen de una sesión (día UTC) como el script «PoC / Value Area por sesión» de tu amigo:
el volumen de cada vela se reparte por igual entre las filas de su mínimo a su máximo; el PoC es la fila con más
volumen y el área de valor se expande desde el PoC hacia el lado con más volumen hasta cubrir el 70 %.
Filas: automático, el rango del día dividido en 100 (prueba: igual que los bins fijos de 25 USD)."""
import collections


def perfil(velas, filas=100, pct=70.0):
    """velas: [(t, o, h, l, c, v)] de una sesión. Devuelve {poc, vah, val} o None."""
    hi = max(v[2] for v in velas); lo = min(v[3] for v in velas)
    if hi <= lo:
        return None
    bs = (hi - lo) / filas
    vp = collections.defaultdict(float); tot = 0.0
    for t, o, h, l, c, v in velas:
        a, z = int((l - lo) / bs), min(filas - 1, int((h - lo) / bs)); a = min(a, z)
        for k in range(a, z + 1):
            vp[k] += v / (z - a + 1)
        tot += v
    if tot <= 0:
        return None
    pb = max(vp, key=lambda k: vp[k]); acc = vp[pb]; up = dn = pb
    while acc < tot * pct / 100 and (up < filas - 1 or dn > 0):
        vu = vp.get(up + 1, 0) if up < filas - 1 else -1
        vd = vp.get(dn - 1, 0) if dn > 0 else -1
        if vu >= vd:
            up += 1; acc += vu
        else:
            dn -= 1; acc += vd
    return {"poc": lo + (pb + 0.5) * bs, "vah": lo + (up + 1) * bs, "val": lo + dn * bs}


def ema(x, n):
    k = 2 / (n + 1); out = []; e = None
    for v in x:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out
