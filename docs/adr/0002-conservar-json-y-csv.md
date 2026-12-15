# 0002. Conservar JSON y CSV por ahora

Estado: propuesta

**Contexto.** Los datos son pequeños: unas 300 señales por símbolo. El CSV y el Excel se abren a mano.

**Decisión.** Mantener los formatos actuales detrás de repositorios. No introducir SQLite en esta reestructuración.

**Consecuencias.** Se puede comparar con el original y volver atrás. Si el volumen crece, solo cambia el repositorio.
