# ₿ Robady Bitcoin

Robot de Bitcoin (CFD BTC/USD en Capital.com, **cuenta demo**) que corre solo en GitHub Actions cada 30 minutos,
todos los días. Es un grupo aparte de Robady: este repositorio es **público** (los minutos de GitHub son gratis
en repositorios públicos); el escáner de acciones sigue en tu repositorio privado.

## Estrategia: aceptación fuera del área de valor (perfil de volumen)
Basada en el script «PoC / Value Area por sesión» (volumen real de BTC/USDT en Binance).
1. Con las velas de 30 min del **día UTC anterior** arma el perfil de volumen: **PoC** (precio con más volumen),
   **VAH** y **VAL** (bordes del 70 % del volumen; 100 filas).
2. Si **hoy abrió dentro** del área de valor, espera la **primera vela de 30 min que cierre fuera** (antes de las
   20:00 UTC): sobre el VAH → **compra**; bajo el VAL → **venta**. Solo cuenta la primera del día.
3. **Tendencia:** cierre diario de ayer sobre su EMA 50 → solo compras; debajo → solo ventas. Si la primera señal
   va contra la tendencia, ese día no opera.
4. Entra en la corrida siguiente; **stop en el PoC de ayer** (queda puesto en Capital.com, protege aunque el bot no
   corra); **sin objetivo**; **cierra a las 23:30 UTC** (6:30 p. m. Colombia). Máximo una operación por día.
5. Tamaño: arriesga `ROBOT_BTC_RIESGO_PCT` % del saldo hasta el stop (incluye el spread).

**Prueba** (ene 2024 – dic 2026, BTC/USDT Binance, costos reales de Capital.com: spread 50 USD y financiamiento
nocturno; corridas cada 30 min): 301 operaciones, 32 % ganadoras, **+0.31R por operación**, +93R, peor caída −24R,
9 de 12 trimestres positivos; ganan tanto compras como ventas. Es una estrategia de tendencia: pierde seguido
y gana poco veces pero más.

## Seguridad
- Las claves van solo como **secrets** de GitHub (cifrados; nadie los puede leer, ni en un repositorio público).
  El `.env` nunca se sube.
- Los registros de Actions son públicos: el bot **nunca imprime** claves, saldos ni tamaños.
- Usa una **clave de API de Capital.com solo para este bot** (si algo pasa, la desactivas sin tocar Robady de acciones).
- El workflow solo puede escribir en este repositorio (rama `estado`) y solo usa acciones oficiales de GitHub.
- Ten activada la verificación en dos pasos de GitHub.

## Instalar (Termux)
```
mkdir -p ~/storage/downloads/robady-btc && cd ~/storage/downloads/robady-btc
unzip -o ../robady-btc-NNN.zip
cp .env.example .env     # la primera vez: llénalo (nano .env)
bash subir_a_github.sh
```
El script crea el repositorio público `robady-btc` (la primera vez), sube el código y carga el `.env` como secrets.
Prueba sin órdenes: `gh workflow run 'Robady Bitcoin' --repo TU_USUARIO/robady-btc -f prueba=true`.

## Archivos
- `robady_btc.py` — la estrategia y la conexión con Capital.com.
- `perfil.py` — perfil de volumen (PoC / VAH / VAL) y EMA.
- `capital_api.py` — cliente de Capital.com (el mismo de Robady).
- `telegram.py` — avisos (mismo bot y chat que Robady).
- Rama `estado` — `estado.json`: posición abierta, operaciones cerradas y niveles de cada día.
