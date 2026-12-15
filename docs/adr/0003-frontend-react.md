# 0003. Frontend en React, después del backend

Estado: propuesta

**Contexto.** La interfaz es necesaria: desde ella se aceptan y cierran operaciones. `app.js` tiene 4.514 líneas con estado
global.

**Decisión.** Reescribirla con React, TypeScript y Vite por features, en las fases 7 y 8. Hasta entonces se sirve la
interfaz actual sobre el backend nuevo.

**Consecuencias.** Backend e interfaz no cambian a la vez, así que un fallo se localiza antes. Hace falta Node.js para compilar.

**Alternativa.** Conservar la interfaz actual y dividirla en módulos de JavaScript. Es menos trabajo, pero queda sin tipos.
