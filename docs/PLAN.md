# Plan por fases

Estado: aprobado por Gavo el 14 de diciembre de 2026.

Mientras dura el trabajo, el proyecto original sigue funcionando en su carpeta y no se modifica. La versión nueva se
puede usar con la interfaz actual desde la fase 6.

| Fase | Rama | Perfil | Resultado | Termina cuando |
|---|---|---|---|---|
| 0 | `feature/fase-0-arquitectura` | Arquitecto | Este análisis y el plan | Gavo lo aprueba |
| 1 | `feature/fase-1-base-pruebas` | Tester y backend | Esqueleto del backend, herramientas y resultados de referencia tomados del original | Las referencias se generan siempre igual |
| 2 | `feature/fase-2-dominio` | Backend | Indicadores, patrones, zonas, niveles, salidas, probabilidad, backtest y lector de Telegram | Mismo resultado que el original |
| 3 | `feature/fase-3-persistencia` | Backend | Repositorios de JSON, CSV y Excel, e importador que copia tus datos | Los datos actuales se leen completos |
| 4 | `feature/fase-4-broker` | Backend | Interfaz del broker, MetaTrader en proceso aparte y broker falso | Pruebas de órdenes en verde con el broker falso |
| 5 | `feature/fase-5-servicios` | Backend | Señales, órdenes, salidas, agentes y Telegram. Corrige F1 y R1 | Las reglas coinciden, salvo esas correcciones |
| 6 | `feature/fase-6-api` | Backend | API, WebSocket, control de origen (F2) e interfaz actual servida de forma temporal | La interfaz actual funciona sobre el backend nuevo |
| 7 | `feature/fase-7-frontend-operar` | Frontend | React: gráfica, señales, agentes, cuenta y avisos | Paridad en la vista principal |
| 8 | `feature/fase-8-frontend-consultar` | Frontend | React: historial, análisis, Fibonacci y aprendizaje | Paridad completa; se borra la interfaz temporal |
| 9 | `release/1.0.0` | Tester | Prueba en cuenta demo, guía de uso y cambio definitivo | Gavo confirma el cambio |

La fase 5 se entrega en dos partes: primero señales, órdenes, salidas y agentes; después Telegram, backtest, historial y
la lectura en vivo.

Orden: 1 a 6 son consecutivas. Las fases 7 y 8 dependen del contrato de la 6.

## Cambios de comportamiento previstos

Todo lo demás se conserva igual.

1. F1: un parcial ya cerrado no se repite si falla el movimiento del SL.
2. F2: se rechazan órdenes que lleguen desde otra web.
3. R1: si se pierde la respuesta de una orden, se comprueba en MetaTrader y nunca se envía otra sola. Si en 5 minutos no
   aparece la de apertura, la señal ya no se puede abrir. Detalle en `ARCHITECTURE.md`, sección 6.
4. El modo simulado es el valor por defecto.
5. Se deja de seguir señales de M5 anteriores a la v60.
6. Un JSON de datos dañado se copia como `<nombre>.danado-<fecha>` y queda en el registro antes de seguir sin sus datos.
   El original lo sobrescribía al guardar. También:
   - si solo fallan algunos registros, los demás se conservan; el original no arrancaba;
   - si el archivo no se puede leer o copiar, el programa no arranca, para no acabar sobrescribiéndolo.
7. Una orden sin respuesta clara (por ejemplo, tiempo agotado o ejecutada en parte) ya no se da por rechazada: se avisa
   de que no se sabe si entró.
8. En una cuenta que no sea demo, cada orden se rechaza si no está `ALLOW_REAL_ACCOUNT=true`.
9. El modo simulado tiene su propia cuenta, de 10.000 USD al empezar. No muestra las posiciones ni el historial reales.
   Las señales abiertas en un modo no se gestionan ni se muestran en el otro.
10. Cerrar la página mientras se envía una orden no impide que quede registrada.
11. Si MetaTrader acepta un cierre y la posición sigue abierta, su tarjeta vuelve a verse. El original la dejaba oculta.
12. Si se pierde la conexión a mitad de un cierre en grupo, las posiciones ya cerradas se registran igualmente.
13. Lo que se escribe en modo simulado va a `DATA_DIR/simulado/`. No cambia los datos con los que se opera.
14. Telegram, órdenes con respuesta perdida:
    - el original daba la señal por omitida aunque la orden hubiera entrado, y nadie gestionaba la posición. Ahora queda
      en duda y se busca en MetaTrader, también tras un reinicio;
    - mientras haya una en duda, otra señal de Telegram se omite con el motivo.
15. Telegram, aviso completado en otro mensaje: si después se edita el aviso, ya no se abre una segunda operación.
16. La conexión con MetaTrader se recupera aunque no haya ninguna página abierta. El original la esperaba.
17. Un nombre vacío en `TELEGRAM_CHANNELS` se ignora. En el original valdría para cualquier chat.
18. La página solo se abre escribiendo su dirección o desde un favorito. Un enlace desde otra web se rechaza.
19. La página dice siempre si está en modo simulado u operando. Una señal con la orden en duda no se puede aceptar ni
    rechazar.
20. Si el puerto está ocupado, el programa no arranca ni se conecta a MetaTrader.
21. Interfaz nueva: sin conexión no se pueden enviar órdenes, y los datos se ven atenuados con su hora.
22. Interfaz nueva: si no se sabe si una orden entró, no se puede repetir hasta pulsar «Ya lo comprobé» o hasta que cambie
    la operación.
23. Interfaz nueva: entre los dos clics de cualquier confirmación tienen que pasar 0,4 segundos.
24. Interfaz nueva: en modo simulado no se llama «de MetaTrader» ni «real» a lo simulado. Quedan por cambiar las notas que
    escribe el backend.

## Requisitos y riesgos

| Tema | Situación | Propuesta |
|---|---|---|
| Node.js | Instalado (26.15.0 LTS). Hace falta para compilar la interfaz, no mientras se usa el bot | Resuelto |
| Control inteligente de aplicaciones de Windows | Está activo. Bloquea el compilador de Vite 8 (Rolldown) | Vite 7 con Rollup en WebAssembly, sin desactivar la protección. Revisarlo al actualizar Vite |
| Dos bots a la vez | El original está en marcha en el puerto 8000 | Puerto 8010 y modo simulado hasta la fase 9 |
