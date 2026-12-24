# Armado y expediente estructural en Blender 0.62

Este flujo prepara un borrador para revisión técnica. El profesional responsable verifica las hipótesis y la normativa aplicable al predio, completa los detalles, firma y tramita la documentación ante el GAD. El ejemplo incluye requisitos ilustrativos sin validez oficial.

## Del anfitrión al acero

1. En modo Objeto, selecciona la pieza y abre **N → Lumora → Estructuras · NEC y ACI → Acero**. Se reconocen la clase BIM y los nombres habituales. Un nervio o vigueta usa IfcBeam. Las losas macizas y las zapatas aisladas usan IfcSlab e IfcFooting. Para una pieza sin clase, revisa la sugerencia por proporciones y confirma en Datos BIM. La clase explícita tiene prioridad.
2. Comprueba la escala de la escena. Cada anfitrión debe ser una malla prismática rectangular maciza, horizontal o vertical, con Z local vertical. Se admiten retículas giradas alrededor de Z. El acero se define en milímetros. En vigas, el eje largo en planta determina el sentido. En columnas, el inicio está al pie.
3. Ajusta recubrimiento libre hasta la cara exterior del estribo. En vigas y nervios se eligen independientemente cantidad y diámetro de las barras superiores e inferiores. En columnas se cuentan las esquinas en las dos filas paralelas a X. Las dos caras paralelas a Y reciben solo las barras intermedias. Con 3 por cara X y 1 adicional por cara Y hay 8 verticales.
4. Elige diámetro de estribo, distancia de cara a primer y último eje y los dos grupos de extremos. Por ejemplo, en una pieza de 4000 mm con ejes a 50 mm, 3 al inicio cada 100 mm y 4 al final cada 125 mm, los grupos ocupan 50, 150, 250 y 3575, 3700, 3825, 3950 mm. Un máximo central de 180 mm reparte los 3325 mm en 19 intervalos iguales de 175 mm, con 18 estribos intermedios. Total de 25.
5. Pulsa **Aplicar a este anfitrión** o **Aplicar propuesta a la selección**. El lote se valida antes de reemplazar armados. Elige solo piezas compatibles. Los valores del formulario corresponden a la propuesta. Para modificar una existente, usa **Copiar parámetros a la propuesta**. Seleccionando una barra se reconoce su anfitrión.
6. Cada grupo de barras se guarda como curvas dependientes del anfitrión y es visible a través de la pieza. El acero acompaña sus transformaciones. Tras cambiar dimensiones, usa **Reajustar a dimensiones actuales** o **Reajustar selección con sus valores**. El exportador comprueba que las curvas coincidan con la disposición guardada. Para retirar el armado usa **Quitar armado de esta pieza**.
7. Guarda el .blend. Evita editar o eliminar las curvas por separado. Si se han movido, reconstrúyelas desde su anfitrión. Se admite hasta 2000 estribos por pieza y 30 000 barras por lote y expediente.

## Verificar y corregir el armado

1. En **Acero → Verificar armado · NEC y ACI**, revisa el modelo aplicado en modo Objeto. Es posible hacerlo antes de resolver el pórtico. La propuesta de la interfaz solo entra en la revisión después de aplicarla. Si se cambia la geometría, reajusta y vuelve a verificar.
2. Recorre las piezas con el selector numérico. El diálogo abre la pieza activa y permite mostrar todas las comprobaciones o solo las alertas. **Seleccionar anfitrión** marca la pieza visible en la escena. Para editarla, copia sus parámetros a la propuesta, ajusta y aplica. Repite la verificación.
3. **FUERA** señala una magnitud fuera del criterio indicado. **REVISAR** pide datos adicionales o una decisión profesional. **OK** se refiere exclusivamente al control de esa fila. Los totales cuentan controles y pueden incluir varios por pieza. El expediente se conserva como borrador incluso cuando no quedan valores fuera de límite.
4. Las recetas 0.61 mantienen su geometría. Al copiarlas, activa los ganchos y revisa los diámetros antes de aplicar el cambio. La propuesta inicial de un archivo nuevo usa estribos de 10 mm. Un estribo de 8 mm queda señalado en la revisión.

### Retornos, anclajes y traslapes

- **Ganchos sísmicos alternos** genera retornos nominales de 140° en esquinas alternas con diámetro interior de 4 veces el diámetro del estribo. Las colas quedan separadas axialmente un diámetro. Cero en el campo de cola calcula el mayor entre 6 diámetros y 75 mm. Una cola positiva se contrasta con ese límite. Verifica en taller el amarre, el sentido y la cabida.
- **Anclaje 90°** permite una proyección por extremo de viga, desde su cara física hasta el exterior del doblez superior. Cero deja esa punta recta. La rama inferior se retranquea dos diámetros de la barra más grande y cada cola mide 12 diámetros de la barra respectiva. Comprueba el retorno contra la columna. El control usa el hormigón de la columna y mide la proyección desde la cara de contacto. Revisa en detalle la cara opuesta del núcleo y los cruces con otras barras.
- **Empalmes declarados** comprueba una longitud de traslape a tracción clase B, el porcentaje de acero que participa y hasta dos inicios en mm, desde el pie o extremo inicial de la pieza. La segunda posición en cero queda sin declarar. Mantén como máximo 50 % por grupo y una distancia libre entre grupos mayor de 30 diámetros. Se verifica cada zona contra la luz libre de su piso o vano. Esta información describe una propuesta de empalme. Las barras longitudinales permanecen continuas en la geometría y sus longitudes no incluyen las superposiciones.
- En columnas continuas se agrupan las vigas que comparten el mismo volumen de nudo y se revisan las caras de cada piso. En vigas continuas se comprueba el primer estribo a cada lado de los apoyos interiores. Los grupos de extremo de la herramienta siguen el anfitrión físico. Para definir pasos distintos por piso o vano, separa los anfitriones y revisa la continuidad de sus barras.

### Losas y cimentaciones

Selecciona una losa maciza o una zapata aislada rectangular y configura diámetros y pasos máximos en X e Y. X es la capa exterior de cada cara. La losa propone dos mallas y la zapata una inferior. Puedes cambiarlo por tipo. Los recubrimientos iniciales son 25 y 75 mm respectivamente. Confirma la exposición real de la pieza.

Indica el área requerida en mm² por metro, cara y dirección. **Ajustar paso a mínimos y As indicada** reduce la separación para atender el mayor de la demanda y 0,0018 del área bruta de la franja. Controla también la cantidad total en el ancho bruto. Si se deja As en cero, la malla propuesta solo atiende el mínimo geométrico. Una malla uniforme requiere verificar negativos, bandas, apoyos y refuerzos locales.

**Calcular As con cargas de Pieza** recalcula la sección existente del anfitrión activo y sustituye los objetivos de la propuesta. La losa se evalúa como franja unidireccional biapoyada de un metro. Para la zapata se necesitan carga centrada, dimensiones del apoyo y presión admisible del estudio geotécnico. Revisa los ejes, las unidades y la carga antes de aplicar. Las cargas proceden de Pieza. Las reacciones globales y los momentos de placa no se importan automáticamente. Al cambiar las acciones, diámetros o dimensiones, recalcula la propuesta. Un lote comparte los objetivos introducidos. Utilízalo solo en piezas que requieran la misma disposición.

### Controles parciales y fuentes

Se adoptan los criterios de la [NEC-SE-HM 2015](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/5.-NEC-SE-HM-Estructuras-de-Hormigon-Armado.pdf) y ACI 318S-14 en unidades métricas, edición utilizada en la [guía ecuatoriana](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-Guia-practica-para-el-diseno-de-estructuras-de-hormigon-armado.pdf). Confirmar la edición exigida, el sistema resistente y las hipótesis antes de utilizar resultados. Se supone pórtico especial, hormigón normal, acero corrugado sin recubrimiento epóxico y fy = fyt = 420 MPa. Para barras horizontales se aplica el factor superior según profundidad de hormigón bajo la barra, suponiendo un solo vaciado.

| Control | Criterio de revisión |
|---|---|
| Diámetros, recubrimiento y separación | NEC tabla 13, ACI 20.6 y 25.2. Barras de 8 a 36 mm y estribos de 10 a 16 mm. Interior en vigas, columnas y losas. Zapata contra terreno. |
| Vigas | NEC 4.2 y ACI 18.6. Armado por cara, cuantías, geometría, primer estribo a 50 mm como máximo, paso en 2h limitado por d/4, 6 diámetros y 150 mm. Fuera de esas zonas se revisa d/2. |
| Columnas y nudos | NEC 4.3 y ACI 18.7–18.8. Cuantía 1 a 3 %, longitud confinada mayor o igual a la sexta parte de la luz libre, lado mayor y 450 mm. Se comprueban pasos y área transversal base en las dos direcciones con dos ramas, sin reducción por vigas concurrentes. Se revisa la luz ocupada por cada nudo y la zona contigua. |
| Desarrollo y empalmes | ACI 18.8.5, 25.3, 25.4 y 25.5, NEC 3.4.7 y 4.2.7–8. Se toma Ktr igual a cero. Para traslape se evalúa la condición más exigente de las barras del anfitrión. Comprobar rótulas, puntos de corte, arranques y continuidad por separado. |
| Losas y zapatas | NEC 7 y ACI 7, 8, 13 y 24.4. Se adopta un límite de paso conservador de 2h y 450 mm para toda la malla. En zapatas con una única columna se compara la longitud recta disponible desde cada cara con el desarrollo a tracción. |

## Preparar la entrega

1. Usa **Pórtico → 1 · Generar y revisar → 2 · Calcular edificio**. Comprueba nudos, apoyos, cargas y modelos excluidos con la [guía de cálculo](portico.md). Repite tras cambiar el pórtico. El acero se cuantifica aparte, sin cambiar masa o rigidez del análisis.
2. Despliega **Expediente municipal**, dentro de Estructuras. Escribe la obra y el responsable. Selecciona la modalidad y crea un perfil o importa un JSON de Lumora. Guarda una configuración por municipio, trámite y edición. Indica la fuente consultada, agrega controles comunes y específicos y comprueba las dos pestañas de entrega.
3. Una referencia indica dónde revisar un respaldo. Se incluye como texto en el expediente generado desde Blender. El perfil reutilizable y la exportación solicitada por la web omiten esas notas. Adjunta y verifica los respaldos por separado.
4. Pulsa **Generar expediente ZIP**. También puedes usar **Aplicaciones → Integraciones → ETABS o SAP2000 → Municipios** en LumoraNet. Importa o crea tu perfil, guárdalo y después selecciónalo en la sección del vínculo. Pega el código de Blender y permite el acceso al equipo local en el navegador para conectar. El ZIP se genera en Blender sin abrir CSI ni exigir una licencia comercial.
5. Revisa primero **00-control.pdf**, **verificacion-acero.pdf** y los avisos en la memoria. En LumoraNet también puedes descargar el control de armado directamente al comprobar el vínculo y añadir sugerencias de revisión al perfil municipal antes de guardarlo. Los perfiles, planos y documentos son borradores. Una referencia de pago o firma carece de verificación automática.

| Archivo | Contenido |
|---|---|
| verificacion-acero.pdf y verificacion-acero.json | Índice por marca y controles con referencia, resultado y valor o acción por anfitrión. |
| planos.pdf | Láminas A3 vectoriales. Plantas, elevaciones por ejes, secciones y desarrollos agrupados por armado. Imprimir al 100 % y comprobar la línea de 40 mm. |
| memoria.pdf y memoria.html | Resumen A4, inventario, cargas, combinaciones, reacciones, envolventes, respuesta sísmica si se calculó, planilla de acero y consulta interactiva. |
| armado.json y acero.csv | Cuando hay armados, geometría nominal y cantidades por marca con longitud al eje y masa teórica a 7850 kg/m³. |
| perfil-municipal.json y expediente.json | Reglas portátiles, referencias de la entrega, identificación de la revisión del cálculo y del expediente. |
| estructura.ifc y analisis.json | Exclusivos del paquete openBIM. IFC4 con pórtico y elementos IfcReinforcingBar agregados al anfitrión. |

El exportador de IFC del pórtico también incluye el acero. Usa esta vía para el intercambio estructural. La exportación general de escena sigue su propio flujo.

## Límites de uso

Las longitudes corresponden a los ejes poligonales dibujados con sus retornos. No incluyen traslapes declarados, tolerancias de corte ni desperdicio. El cálculo del edificio no incorpora la masa ni la rigidez de las armaduras. Los sólidos deben ser prismáticos, sin huecos. La revisión cubre el acero generado por este complemento. Las barras libres o de herramientas externas requieren revisión aparte.

El profesional responsable debe comprobar la resistencia, cortante del nudo, efectos axiales y sísmicos, diseño por capacidad, rótulas, amarres suplementarios, anclajes verticales, cruces entre piezas, punzonamiento, suelo y cimentaciones especiales. Las referencias de proyecto y requisitos sugeridos tampoco certifican el cumplimiento municipal. Verifica cotas y rótulos en retículas densas. Los documentos requieren revisión y firma antes del uso. Carecen de validez como orden de fabricación o permiso de construcción.
