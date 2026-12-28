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

Con kill zones, menos trades y peor en todos (XAUUSD M15: −108,92 $ en 28). Con el SL de 2 ATR del bot en lugar de bajo
la barrida, menos de 20 trades por combinación. Para ser «rentable» hacen falta 30 trades, ganar en el 95 % de los
remuestreos, superar al azar en el 95 % y ganar en las dos mitades.

Lo único a vigilar es BTCUSD en M15 y M30: ganó en las dos mitades, pero con pocos trades. Repetir la prueba cuando haya
más historial antes de convertirla en agente.
