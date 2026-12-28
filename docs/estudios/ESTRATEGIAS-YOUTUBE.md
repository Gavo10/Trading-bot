# Estrategias de los canales de El Sensei y Alex Ruiz

Estudio del 28/12/2026. Gavo pidió revisar los canales de YouTube de El Sensei (@senseiprofe) y Alex Ruiz (@AlexRuiiz),
listar las estrategias que se pueden programar y probar si son rentables. Su umbral: **rentable si gana en más del 70 %
de los remuestreos de Monte Carlo** (el bot pide el 95 % y que el azar no la iguale en más del 5 %).

## Cómo se probó

- Reglas sacadas de la transcripción de cada video. Lo que el video deja «a ojo» se fija con un número (se dice en cada
  lección de Aprendizaje).
- Velas reales del terminal en solo lectura: M5 de unos 16 meses (XAUUSD), 16 (EURUSD) y 11 (BTCUSD); M1 de unos 100
  días. M3, M15 y H1 se agregan desde ellas.
- Spread de cada vela (una compra entra al Ask y sale al Bid), lotaje 0,01, y el Monte Carlo del bot
  (`app.domain.backtest.montecarlo`): 2000 remuestreos y 2000 estrategias que entran al azar con la misma salida.

## Resultados

| Estrategia (video) | Instrumento | Trades | Resultado | Remuestreos con ganancia | Ganadores | Mitades | ¿Más del 70 %? |
|---|---|---|---|---|---|---|---|
| [1. La Caja de las 9:30](https://www.youtube.com/watch?v=4lNfirxd3DU), M3 | XAUUSD | 42 | +137,65 $ | 95 % | 57 % | +9,30 / +128,35 | Sí |
| 1. La Caja de las 9:30, M5 | XAUUSD | 154 | +210,15 $ | 86 % | 47 % | +174,92 / +35,23 | Sí |
| 1. La Caja de las 9:30, M3 | BTCUSD | 42 | +27,23 $ | 81 % | 43 % | +32,08 / −4,85 | Sí, con 69 días |
| [2. Oro 7 de cada 10](https://www.youtube.com/watch?v=ixC0N9HIwAU), M1 | XAUUSD | 73 | +52,79 $ | 75 % | 32 % | +70,46 / −17,67 | Sí, con 104 días; en M5 pierde |
| [3. Scalping de las 9:35](https://www.youtube.com/watch?v=i3083I8HkwU), M5 | XAUUSD | 224 | +271,00 $ | 88 % | 38 % | +321,61 / −50,61 | Sí |
| [4. ICT de las 9:30](https://www.youtube.com/watch?v=upzFryNwzC4), M1 | BTCUSD | 37 | +52,75 $ | 93 % | 40 % | +34,32 / +18,43 | Sí, con 69 días; en M5 pierde |
| 4. ICT de las 9:30, M5 | XAUUSD | 114 | +87,56 $ | 63 % | 41 % | +39,84 / +47,72 | No |
| [6. Barrida de Londres](https://www.youtube.com/watch?v=ipdC2Lf_T9A), se da la vuelta | XAUUSD | 252 | +110,54 $ | 66 % | 34 % | −163,49 / +274,03 | No |
| [8a. Divergencia de RSI](https://www.youtube.com/watch?v=uUZYvIfwqIo), M15 | XAUUSD | 484 | −127,03 $ | 35 % | 34 % | −406,83 / +279,80 | No |
| [8b. RSI con soporte](https://www.youtube.com/watch?v=-qdavWtU1kU), H1 | XAUUSD | 67 | +308,20 $ | 79 % | 37 % | +170,80 / +137,40 | Sí |
| [9a. VWAP con bandas](https://www.youtube.com/watch?v=gUohILvCm_Y), M5 | XAUUSD | 2996 | +54,97 $ | 52 % | 31 % | −315,54 / +370,51 | No |
| [9b. EMA 50 y pivotes](https://www.youtube.com/watch?v=_VOopnj2HlE), H1 | BTCUSD | 174 | +208,91 $ | 85 % | 24 % | +106,44 / +102,47 | Sí |
| [10. EMA 50 en H1 y pullback en M5](https://www.youtube.com/watch?v=WFBKE_3uszU) | XAUUSD | 1610 | +445,01 $ | 77 % | 32 % | +550,56 / −105,55 | Sí |

En EURUSD ninguna gana: con su spread, casi todas pierden. Las combinaciones que no salen en la tabla pierden.

Ya parecidas a algo del bot, sin probar aparte: [5. Una sola vela](https://www.youtube.com/watch?v=pM6P7mzII5c)
(order block en M5, como el agente Order Blocks + FVG) y [7. Scalping de 10 minutos](https://www.youtube.com/watch?v=qprCDXH3LdE)
(barrida y cambio de estructura en M1, el ICT de `ICT.md`).

## Siguiente paso

Las cinco que pasan con el historial largo (1 en el oro, 3, 8b, 10 y 9b en BTCUSD) están explicadas en Aprendizaje,
grupo «Estrategias de YouTube». Ninguna es agente todavía.
