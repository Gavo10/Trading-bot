# Estudio: estrategia ICT

Fecha: 28/12/2026. Pedido: explicar ICT en Aprendizaje, comprobar si es rentable y, si lo es aunque sea en un
instrumento, añadirla a los agentes. **Resultado: no es rentable en ninguno; no se añadió como agente.** La lección
«ICT» de Aprendizaje explica las reglas y estos resultados.

## Reglas probadas (compra; la venta es al revés)

1. Barrida: una vela pasa por debajo del mínimo de las 20 velas anteriores.
2. Cambio de estructura: en las 6 velas siguientes, una cierra por encima del máximo de las 5 velas anteriores a la
   barrida, y esa vela deja un FVG (su mínimo por encima del máximo de la de dos antes). Si antes vuelve a perforar la
   barrida, no vale.
3. Entrada: en las 8 velas siguientes, la primera vela que toca el FVG y cierra alcista, al cierre. Se descarta si el
   precio cierra por debajo del FVG o vuelve bajo la barrida, o si el spread pasa del 10 % del ATR.
4. SL 0,2 ATR por debajo de la barrida; riesgo entre 0,5 y 4 ATR. TP a 1R, 2R y 5R, con la gestión del bot (parciales,
   break even y trailing).
5. Variante «kill zones»: solo entradas entre las 7 y las 10 y entre las 12 y las 15 UTC.

## Cómo se probó

Con el backtest y el Monte Carlo del bot (`app/domain/backtest.py`: mismo spread, una posición a la vez, comparación con
entradas al azar y las dos mitades del historial), lotaje 0,01, con las velas M5 de la cuenta demo de Vantage:
XAUUSD y EURUSD desde julio-agosto de 2025, BTCUSD desde enero de 2026, hasta el 28/12/2026.

## Resultados (todo el día)

| Símbolo | TF | Trades | Total | Veredicto |
|---|---|---|---|---|
| XAUUSD | M15 | 81 | −90,64 $ | no rentable |
| XAUUSD | M30 | 31 | +77,96 $ | sin confirmar: 59 % de remuestreos, perdió en la 2.ª mitad |
| XAUUSD | H1 | 13 | −441,30 $ | no rentable |
| BTCUSD | M15 | 52 | +49,43 $ | sin confirmar: 70 % de remuestreos, azar igual o mejor en el 17 % |
| BTCUSD | M30 | 30 | +52,36 $ | sin confirmar: 76 % de remuestreos, azar igual o mejor en el 27 % |
| BTCUSD | H1 | 13 | −42,59 $ | no rentable |
| EURUSD | todas | 0-1 | — | el spread pasa del 10 % del ATR |

## Temporalidades bajas (pedido el mismo día)

M5 se simula con velas de M5 (10 días como mucho por trade) y M1 con las de M1 (1 día). De M1 el terminal solo da
100.000 velas: unos 104 días de XAUUSD y EURUSD y 70 de BTCUSD.

| Símbolo | TF | Filtro | Trades | Total | Veredicto |
|---|---|---|---|---|---|
| XAUUSD | M5 | todo el día | 223 | +299,18 $ | sin confirmar: 77 % de remuestreos, perdió en la 2.ª mitad |
| XAUUSD | M5 | kill zones | 81 | −25,42 $ | no rentable |
| BTCUSD | M5 | todo el día | 45 | −82,29 $ | no rentable |
| BTCUSD | M5 | kill zones | 12 | +7,75 $ | sin confirmar: pocos trades |
| XAUUSD | M1 | todo el día | 81 | −65,55 $ | no rentable |
| XAUUSD | M1 | kill zones | 29 | +72,70 $ | sin confirmar: 29 trades, 82 % de remuestreos, azar igual o mejor en el 5 % |
| BTCUSD | M1 | — | 0-2 | — | casi sin trades |
| EURUSD | M5 y M1 | — | 0 | — | spread |

Tampoco hay ninguna «rentable». XAUUSD M1 en kill zones ganó en las dos mitades y se queda cerca, pero con solo 104 días
de datos. Además, el bot solo busca señales en M15, M30 y H1: un agente en M1 o M5 necesitaría cambiar el escáner.

Con kill zones, menos trades y peor en todos (XAUUSD M15: −108,92 $ en 28). Con el SL de 2 ATR del bot en lugar de bajo
la barrida, menos de 20 trades por combinación. Para ser «rentable» hacen falta 30 trades, ganar en el 95 % de los
remuestreos, superar al azar en el 95 % y ganar en las dos mitades.

Lo único a vigilar es BTCUSD en M15 y M30 y XAUUSD M1 en kill zones: ganaron en las dos mitades, pero con pocos datos. Repetir la prueba cuando haya
más historial antes de convertirla en agente.

## La versión del video de Alex Ruiz («La Mejor Estrategia De Trading Con ICT En El Oro»)

Pasos del video, tal como se programaron: solo oro y un trade al día, entre las 20 y las 22 hora de Nueva York; antes,
el último máximo y mínimo de swing en M15 (2 velas a cada lado); cuando el precio rompe uno, en la temporalidad baja
se espera un cierre más allá del swing anterior al extremo de la ruptura (cambio de estructura) con un order block (la
última vela contraria antes del extremo). Forma 1: a mercado al cierre del cambio de estructura. Forma 2: límite en la
apertura del order block, antes de las 22. SL más allá del extremo de la ruptura, TP a 2R y break even en 1R, nada más.
La comparación con el azar entra en la misma franja, en la misma dirección y con el mismo riesgo.

| Entrada | Periodo | Forma | Trades | Total | Remuestreos con ganancia | Azar igual o mejor | Mitades |
|---|---|---|---|---|---|---|---|
| M1 (como el video) | 15/09–28/12/2026 | 1, a mercado | 68 | +37,66 $ | 61 % | 32 % | +23,68 / +13,98 |
| M1 (como el video) | 15/09–28/12/2026 | 2, order block | 39 | +44,48 $ | 91 % | 5,3 % | +23,09 / +21,39 |
| M5 (aproximación) | 30/07/2025–28/12/2026 | 1, a mercado | 190 | +593,01 $ | 94 % | 9,2 % | +276,10 / +316,91 |
| M5 (aproximación) | 30/07/2025–28/12/2026 | 2, order block | 70 | +84,43 $ | 82 % | 13,8 % | +50,87 / +33,56 |

Es la mejor de todas las versiones probadas: gana en todas las pruebas y en las dos mitades, sin ajustar nada. Pero
ninguna llega a «rentable» (hace falta el 95 % de remuestreos con ganancia y que el azar iguale como mucho en el 5 %).
La más cerca es la entrada en M5 a mercado (94 % y 9,2 %). Con lotaje 0,01.

## Decisión: agente «ICT del oro» con la forma 2 (28/12/2026)

Gavo pidió añadir la forma 2 a los agentes aunque esté sin confirmar. Está en `backend/app/domain/ict.py` y se busca al
cerrar cada vela de M1 del oro. Como el bot no deja órdenes pendientes, entra a mercado al cierre de la vela de M1 que
toca la apertura del order block (en lugar de una orden límite en ella). Con esa entrada, el backtest del propio bot
(`backtest.run_ict`) da +44,96 $ en 36 trades en 104 días, 91 % de remuestreos con ganancia, azar igual o mejor en el
0,6 % y las dos mitades positivas: «sin confirmar», que el filtro «no perdedora» deja operar. Su salida no usa la
escalera del bot: TP a 2R y break even en 1R, sin parciales ni trailing. Empieza apagado.
