# 0005. Sin históricos en CSV ni Excel

Estado: aceptada. Sustituye la parte del CSV de la 0002.

**Contexto.** El original apuntaba cada señal terminada en un CSV y regeneraba dos Excel. Quien usa el bot consulta el
historial en MetaTrader, y la página ya muestra el de la cuenta.

**Decisión.** No escribir ni importar CSV ni Excel. El resultado por día de las señales operadas se calcula con las que
ya se guardan en JSON.

**Consecuencias.** Ya no hay archivos que Excel pueda bloquear. MetaTrader solo tiene las operaciones abiertas: de las
señales que no se aceptaron quedan las últimas 300 de cada símbolo, en JSON.
