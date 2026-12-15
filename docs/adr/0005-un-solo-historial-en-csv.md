# 0005. Un solo historial en CSV

Estado: aceptada. Sustituye la parte del CSV de la 0002.

**Contexto.** El original apuntaba en un CSV las señales terminadas, se operaran o no, en otro las de Telegram, y
regeneraba dos Excel. Ninguno coincidía con la sección «Historial». MetaTrader guarda las operaciones, pero no lo que
solo sabe el programa: la estrategia o el canal y la probabilidad al abrir.

**Decisión.** Guardar un único CSV con las columnas de «Historial» y una fila por operación cerrada. Quitar los otros dos
y los Excel. El resultado por día de las señales operadas se calcula con las que ya se guardan en JSON.

**Consecuencias.** Las señales que no se operaron no quedan en ningún CSV: se conservan las últimas 300 de cada símbolo,
en JSON. Si Excel tiene abierto el archivo, las filas esperan.
