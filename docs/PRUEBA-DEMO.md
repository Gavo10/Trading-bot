# Prueba en una cuenta demo

Lo que las pruebas automáticas no cubren: cómo responde el broker de verdad. Las órdenes las da quien prueba.

## Antes de empezar

1. Cierra el bot original. Los dos a la vez gestionarían las mismas operaciones.
2. En MetaTrader, inicia sesión en la cuenta **demo** y comprueba que «Trading algorítmico» esté activado.
3. Deja `ALLOW_REAL_ACCOUNT=false`: si la cuenta abierta no fuera demo, el programa rechazaría cada orden.

## Arrancar

En PowerShell, desde `backend`. Los datos de la prueba quedan en `data/`: al importar después los del bot original,
`--replace` los aparta en una copia.

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Al terminar, pulsa Ctrl+C y cierra la ventana.

## Qué probar

| # | Qué hacer | Qué debe pasar |
|---|---|---|
| 1 | Abrir http://127.0.0.1:8010 | Pone «Modo operar», sin «cuenta REAL». El capital es el de MetaTrader |
| 2 | Abrir a mano 0,01 lotes de EURUSD en MetaTrader | En EURUSD aparece en «Abiertas fuera del bot» |
| 3 | Cerrarla desde la página | Desaparece también en MetaTrader y sale en el Historial con el mismo resultado |
| 4 | Guardar un lotaje de 0,03 en XAUUSD y aceptar una señal cuando salga | Una sola posición en MetaTrader, con los mismos lotes, SL y TP que la tarjeta |
| 5 | En esa operación, subir el TP en la gráfica (arrastrando su línea) y pulsar Cancelar; volver a subirlo y pulsar Confirmar; luego pulsar «Cerrar todo en» TP2 y otra vez TP2 | Al soltar no cambia nada en MetaTrader. Cancelar devuelve la línea. Confirmar cambia el TP. Al quitar TP2 vuelve el TP confirmado |
| 5b | Bajar un poco el SL y subir el TP en la gráfica, y confirmar una vez; luego subir el SL por encima del precio y confirmar | Los dos cambian a la vez en MetaTrader. El segundo no se acepta: la tarjeta dice por qué y la línea vuelve a su sitio |
| 6 | Con la operación abierta, cerrar el programa con Ctrl+C y volver a arrancarlo | Se cierra sin errores. Al volver, la operación sigue en su tarjeta |
| 7 | Con la operación abierta, cerrar MetaTrader medio minuto y volver a abrirlo | La página avisa y no deja enviar órdenes. Se recupera sola |
| 8 | Dejarla hasta TP1 | Se cierra una parte, una sola vez, y el SL sube a la entrada |
| 9 | Cerrar lo que quede | Sin posiciones en MetaTrader |

Las señales salen cuando se cumple su patrón: pueden tardar horas.

## Resultados

| Fecha | Comprobación | Resultado |
|---|---|---|
| 15/12/2026 | Sin enviar órdenes, con el MetaTrader real (cuenta demo): conexión, tres símbolos, precios en vivo, backtest, consultas y las cuatro secciones | Correcto, sin errores en el registro ni en el navegador |
| Pendiente | Pruebas 1 a 9 (con la 5b) | |
| Pendiente | Telegram real | |
