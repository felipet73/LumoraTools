# Lumora para Primavera P6

Primavera P6 no necesita complemento. El intercambio usa archivos **XER**, que el panel web convierte (`/tools/primavera/` en LumoraFrontEnd, `src/app/tools/xer.ts`).

## De P6 a Lumora

1. En P6 exporta el proyecto con **Archivo › Exportar › Primavera PM (XER)**.
2. En el panel **Lumora para Primavera P6**, elige el archivo. Si trae varios proyectos, eliges cuál.
3. Revisa la vista previa y guárdalo como cronograma nuevo o actualiza uno existente en Gestión de Proyectos.

| P6 | Lumora |
| --- | --- |
| Nodo EDT (`PROJWBS`) | Fase |
| Actividad (`TASK`) | Actividad; los hitos `TT_Mile` y `TT_FinMile` pasan a hitos |
| Duración en horas | Días, según las horas por día del calendario |
| Relaciones `PR_FS`, `PR_SS`, `PR_FF`, `PR_SF` y su demora | Predecesoras FC, CC, FF y CF con demora en días |
| `phys_complete_pct` o estado `TK_Complete` | Avance |
| Recursos (`TASKRSRC` + `RSRC`) | Responsable |

## De Lumora a P6

En **Exportar a Primavera P6** elige un cronograma. El panel crea un XER con estos datos:

- proyecto y calendario (horas por día);
- EDT, con las fases convertidas en nodos;
- actividades con fechas, avance y estado;
- relaciones con demora en horas;
- recursos.

Se puede descargar o guardar en Archivos. En P6 se importa con **Archivo › Importar**.

P6 solo vincula actividades. Si una predecesora apunta a una fase, ese vínculo se omite y el panel lo avisa.

## Siguiente paso posible

Con P6 EPPM (web) se puede sincronizar directamente por su API REST, sin archivos.
