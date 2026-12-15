# Prueba en una cuenta demo

Lo que las pruebas automáticas no cubren: cómo responde el broker de verdad. Las órdenes las da quien prueba.

## Antes de empezar

1. Cierra el bot original. Los dos a la vez gestionarían las mismas operaciones.
2. En MetaTrader, inicia sesión en la cuenta **demo** y comprueba que «Trading algorítmico» esté activado.
3. Deja `ALLOW_REAL_ACCOUNT=false`: si la cuenta abierta no fuera demo, el programa rechazaría cada orden.

## Arrancar en modo operar

En PowerShell, desde `backend`. Solo vale para esa ventana: no cambia `.env`. Los datos de la prueba quedan en `data/`: al
importar después los del bot original, `--replace` los aparta en una copia.

```powershell
$env:TRADING_MODE = "operar"
.\.venv\Scripts\python.exe -m app.main
```

Al terminar, pulsa Ctrl+C y cierra la ventana. El siguiente arranque vuelve al modo simulado.

## Qué probar

| # | Qué hacer | Qué debe pasar |
|---|---|---|
| 1 | Abrir http://127.0.0.1:8010 | Pone «Modo operar», sin «cuenta REAL». El capital es el de MetaTrader |
| 2 | Abrir a mano 0,01 lotes de EURUSD en MetaTrader | En EURUSD aparece en «Abiertas fuera del bot» |
| 3 | Cerrarla desde la página | Desaparece también en MetaTrader y sale en el Historial con el mismo resultado |
| 4 | Guardar un lotaje de 0,03 en XAUUSD y aceptar una señal cuando salga | Una sola posición en MetaTrader, con los mismos lotes, SL y TP que la tarjeta |
| 5 | En esa operación, pulsar «Cerrar todo en» TP2 | Cambia el TP de la posición en MetaTrader. Pulsarlo otra vez lo devuelve |
| 6 | Con la operación abierta, cerrar el programa con Ctrl+C y volver a arrancarlo | Se cierra sin errores. Al volver, la operación sigue en su tarjeta |
| 7 | Con la operación abierta, cerrar MetaTrader medio minuto y volver a abrirlo | La página avisa y no deja enviar órdenes. Se recupera sola |
| 8 | Dejarla hasta TP1 | Se cierra una parte, una sola vez, y el SL sube a la entrada |
| 9 | Cerrar lo que quede | Sin posiciones en MetaTrader |

Las señales salen cuando se cumple su patrón: pueden tardar horas.

## Resultados

| Fecha | Comprobación | Resultado |
|---|---|---|
| 15/12/2026 | Modo simulado con el MetaTrader real (cuenta demo): conexión, tres símbolos, precios en vivo, backtest, consultas y las cuatro secciones | Correcto, sin errores en el registro ni en el navegador |
| Pendiente | Modo operar, pruebas 1 a 9 | |
| Pendiente | Telegram real | |
