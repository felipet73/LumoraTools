# Armado y expediente estructural en Blender 0.61

Este flujo prepara un borrador para revisión técnica. El profesional responsable verifica las hipótesis y la normativa aplicable al predio, completa los detalles, firma y tramita la documentación ante el GAD. El ejemplo incluye requisitos ilustrativos sin validez oficial.

## Del anfitrión al acero

1. En modo Objeto, selecciona la pieza y abre **N → Lumora → Estructuras · NEC y ACI → Acero**. Se reconocen la clase BIM y los nombres habituales. Un nervio o vigueta usa IfcBeam. Para una pieza sin clase, revisa la sugerencia por proporciones y confirma en Datos BIM. La clase explícita tiene prioridad.
2. Comprueba la escala de la escena. Cada anfitrión debe ser una malla prismática rectangular maciza, horizontal o vertical, con Z local vertical. Se admiten retículas giradas alrededor de Z. El acero se define en milímetros. En vigas, el eje largo en planta determina el sentido. En columnas, el inicio está al pie.
3. Ajusta recubrimiento libre hasta la cara exterior del estribo. En vigas y nervios se eligen independientemente cantidad y diámetro de las barras superiores e inferiores. En columnas se cuentan las esquinas en las dos filas paralelas a X. Las dos caras paralelas a Y reciben solo las barras intermedias. Con 3 por cara X y 1 adicional por cara Y hay 8 verticales.
4. Elige diámetro de estribo, distancia de cara a primer y último eje y los dos grupos de extremos. Por ejemplo, en una pieza de 4000 mm con ejes a 50 mm, 3 al inicio cada 100 mm y 4 al final cada 125 mm, los grupos ocupan 50, 150, 250 y 3575, 3700, 3825, 3950 mm. Un máximo central de 180 mm reparte los 3325 mm en 19 intervalos iguales de 175 mm, con 18 estribos intermedios. Total de 25.
5. Pulsa **Aplicar a este anfitrión** o **Aplicar propuesta a la selección**. El lote se valida antes de reemplazar armados. Elige solo piezas compatibles. Los valores del formulario corresponden a la propuesta. Para modificar una existente, usa **Copiar parámetros a la propuesta**. Seleccionando una barra se reconoce su anfitrión.
6. Cada grupo de barras se guarda como curvas dependientes del anfitrión y es visible a través de la pieza. El acero acompaña sus transformaciones. Tras cambiar dimensiones, usa **Reajustar a dimensiones actuales** o **Reajustar selección con sus valores**. El exportador comprueba que las curvas coincidan con la disposición guardada. Para retirar el armado usa **Quitar armado de esta pieza**.
7. Guarda el .blend. Evita editar o eliminar las curvas por separado. Si se han movido, reconstrúyelas desde su anfitrión. Se admite hasta 2000 estribos por pieza y 30 000 barras por lote y expediente.

## Preparar la entrega

1. Usa **Pórtico → 1 · Generar y revisar → 2 · Calcular edificio**. Comprueba nudos, apoyos, cargas y modelos excluidos con la [guía de cálculo](portico.md). Repite tras cambiar el pórtico. El acero se cuantifica aparte, sin cambiar masa o rigidez del análisis.
2. Despliega **Expediente municipal**, dentro de Estructuras. Escribe la obra y el responsable. Selecciona la modalidad y crea un perfil o importa un JSON de Lumora. Guarda una configuración por municipio, trámite y edición. Indica la fuente consultada, agrega controles comunes y específicos y comprueba las dos pestañas de entrega.
3. Una referencia indica dónde revisar un respaldo. Se incluye como texto en el expediente generado desde Blender. El perfil reutilizable y la exportación solicitada por la web omiten esas notas. Adjunta y verifica los respaldos por separado.
4. Pulsa **Generar expediente ZIP**. También puedes usar **Aplicaciones → Integraciones → ETABS o SAP2000 → Municipios** en LumoraNet. Importa o crea tu perfil, guárdalo y después selecciónalo en la sección del vínculo. Pega el código de Blender y permite el acceso al equipo local en el navegador para conectar. El ZIP se genera en Blender sin abrir CSI ni exigir una licencia comercial.
5. Revisa primero **00-control.pdf** y los avisos en la memoria. Los perfiles, planos y documentos son borradores. Una referencia de pago o firma carece de verificación automática.

| Archivo | Contenido |
|---|---|
| planos.pdf | Láminas A3 vectoriales. Plantas, elevaciones por ejes, secciones y desarrollos agrupados por armado. Imprimir al 100 % y comprobar la línea de 40 mm. |
| memoria.pdf y memoria.html | Resumen A4, inventario, cargas, combinaciones, reacciones, envolventes, respuesta sísmica si se calculó, planilla de acero y consulta interactiva. |
| armado.json y acero.csv | Cuando hay armados, geometría nominal y cantidades por marca con longitud al eje y masa teórica a 7850 kg/m³. |
| perfil-municipal.json y expediente.json | Reglas portátiles, referencias de la entrega, identificación de la revisión del cálculo y del expediente. |
| estructura.ifc y analisis.json | Exclusivos del paquete openBIM. IFC4 con pórtico y elementos IfcReinforcingBar agregados al anfitrión. |

El exportador de IFC del pórtico también incluye el acero. Usa esta vía para el intercambio estructural. La exportación general de escena sigue su propio flujo.

## Límites de uso

La herramienta dibuja los diámetros y separaciones que indica el usuario. Comprueba interferencias geométricas básicas dentro de la sección y entre tramos de estribos. Las barras rectas terminan al recubrimiento y los estribos son anillos ideales. Los grupos de extremo corresponden a la pieza física completa. Para confinar por piso modela columnas separadas por tramo. Una división analítica interna no cambia los extremos físicos.

Revisar por separado la resistencia, mínimos y máximos normativos, demandas sísmicas, confinamiento en nudos, separación libre, recubrimientos, interferencias entre anfitriones, ganchos, radios de doblado, anclajes, conexiones, empalmes, pérdidas y desperdicio. El detalle de refuerzo de losas y cimentaciones queda fuera de esta versión. Revisar legibilidad de cotas y rótulos en retículas densas. Los documentos requieren revisión antes de su uso y no son órdenes de fabricación, autorización de obra ni permisos municipales.
