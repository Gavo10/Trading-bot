# 0004. Modo simulado por defecto

Estado: sustituida por la 0006

**Contexto.** El programa puede abrir operaciones reales y el original sigue en marcha sobre la misma cuenta.

**Decisión.** Las órdenes van a un broker falso salvo que se active el modo de operación. Una cuenta real exige una segunda
confirmación en la configuración.

**Consecuencias.** Las pruebas no mueven dinero. Al hacer el cambio definitivo hay que activar el modo a propósito.
