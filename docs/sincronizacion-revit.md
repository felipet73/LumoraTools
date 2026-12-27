# Blender 0.150 y Revit 2027 · sincronización local

Actualiza ambos complementos y reinicia los programas. En una copia del modelo, abre Blender en **Modo Objeto → N → Lumora → Copiar código**. En Revit elige **Lumora → Enviar a Blender** o **Recibir de Blender** y selecciona las piezas o el modelo visible en 3D. El código temporal da acceso al vínculo local. Cierra el vínculo al terminar.
Consulta la [guía del entorno común de datos](lumora-cde.md) para exportar los datos de familia, comparar identidades IFC y GLB y revisar las integraciones pendientes.


## Revisar varias instancias de una familia

- Activa **Vista previa 3D → Encuadrar todo** para ver las posiciones del conjunto. La pieza actual aparece en naranja intenso y las demás en ámbar. El dibujo temporal usa una muestra de la geometría para los conjuntos grandes. **Solo actual** aísla la vista previa de la pieza enfocada. El panel indica el ID de Revit y el centro de su caja en metros.
- **Marcar nuevas** selecciona las instancias nuevas del filtro. Pulsa **Aplicar piezas** y confirma la cantidad. La lupa centra la cámara. **Aplicar solo ubicación** actualiza las coordenadas del vínculo sin insertar geometría.
- Si falla una malla, un material o la actualización de una instancia, se aplican las demás piezas independientes. Se conserva el estado anterior de la pieza afectada y de las que dependen de ella, como el muro con sus vanos o un ramal con sus accesorios. Las bajas se aplazan hasta una revisión completa. El resumen muestra totales y ejemplos con su ID y el motivo. El listado completo queda disponible en Revit.
- Un cambio de escena, escala, historial común o ubicación, o una identidad ambigua, requiere revisar el conjunto. **Actualizar comparación** vuelve a leer la escena frente al envío recibido y descarta las decisiones afectadas por cambios locales. Para cargar modificaciones posteriores del RVT hace falta otro envío.

## Reparación automática de mallas

En **Aplicar piezas** y en el envío rápido, Blender comprueba la topología y el área de las caras. Si la primera construcción falla, hace un segundo intento sobre datos temporales. Descarta triángulos sin área y vértices sueltos, separa las esquinas de las caras superpuestas y conserva ambos lados de los paneles. Reasigna el material y las coordenadas UV de cada cara conservada. No modifica el RVT, no rellena huecos ni une vértices cercanos por distancia.

El contador **Mallas reparadas** forma parte de las piezas nuevas o actualizadas. Una reparación cuenta solo después de guardar el conjunto y su historial. Si queda alguna pieza sin superficies utilizables o si falla la segunda validación, se conserva la versión anterior y se informa **REVIT_MESH**. Los componentes vinculados que deban volver juntos figuran como **REVIT_RELATED**. El resto continúa. Cuando una pieza reparada vuelve a llegar sin cambios, se conserva la instancia existente.

Para comprobarlo en una escena temporal, ejecuta `blender --background --factory-startup --python-exit-code 1 -P tests/check_blender_revit_mesh_repair.py` desde la raíz de LumoraTools.

## Retriangulación en Revit y reenvío automático

Actualiza ambos complementos a 0.150. Usa el mismo equipo y usuario de Windows. Mantén abierto el vínculo, deja Blender en modo Objeto en la escena original y conserva el RVT abierto. En el envío rápido la recuperación empieza al terminar de aplicar. Si elegiste revisión, marca los objetos, pulsa **Aplicar piezas** y vuelve al RVT original. Cierra el diálogo de envío y termina cualquier comando activo para que Revit pueda atender el informe. No hace falta volver a copiar el código.

1. Solo participan las mallas aceptadas que Blender no logró reparar y las piezas pendientes de ese mismo conjunto, por ejemplo un vano y su muro. Cancelar la revisión o dejar una pieza sin marcar no autoriza el reenvío. Los fallos de materiales, permisos y almacenamiento siguen su propio diagnóstico.
2. Revit vuelve a obtener la geometría y triangula las caras con detalle fino (1,00), medio (0,50) y grueso (0,15). Los vecinos conservan su detalle habitual. La barra indica el intento, la pieza y la etapa. El proceso se detiene para cada conjunto en cuanto se confirma. Algunas familias cambian de representación al bajar el detalle. Las mallas ya trianguladas por el proveedor pueden resultar idénticas en todos los niveles. Revisa visualmente el resultado.
3. Cada intento conserva el identificador y la huella del envío inicial. Repetir la misma revisión mantiene la geometría recuperada. Si cambió el original, la escena, el emplazamiento o una pieza protegida, revisa el pendiente antes de decidir qué versión conservar. Los reintentos pendientes caducan tras una hora y se interrumpen al cerrar el vínculo o sustituir el envío.
4. El panel de Blender indica el último intento. Revit resume la recuperación y permite seleccionar los pendientes. Después de tres niveles, corrige las instancias restantes en el RVT y usa **Reenviar solo pendientes**. Si se corta la comunicación, reanuda con la misma escena y el mismo vínculo o descarta la copia interrumpida y revisa los pendientes. El código de enlace solo se mantiene en memoria.

## Envíos parciales y recuperación de piezas

1. Si falla la extracción o la validación de una pieza, Revit continúa con las demás. En **N → Lumora → Comparar con Revit**, el aviso **Envío parcial** indica el número de fallos. Las filas ausentes no se marcan para eliminar. Termina la revisión abierta antes de iniciar otro envío.
2. En Revit, pulsa **Seleccionar pendientes en Revit** o **Ver motivos y elegir piezas**. Corrige el elemento original conservando su identidad. Puedes volver a abrir la lista desde **Enviar a Blender → Ver y seleccionar pendientes en Revit**.
3. Con la misma escena y el código vigente del vínculo, elige **Enviar a Blender → Reenviar solo pendientes**. Selecciona filas con Ctrl o Mayús, o pulsa **Reenviar todas**. Solo se vuelven a leer esas piezas del RVT. La opción de selección habitual sigue añadiendo anfitriones y ramales.
4. Después de **Aplicar piezas**, vuelve a **Enviar a Blender → Ver y seleccionar pendientes en Revit**. La etapa **Aplicar en Blender** distingue estos fallos de los de exportación. Selecciona los originales y corrígelos. Si ves **REVIT_RELATED**, incluye las piezas vinculadas en el mismo reintento. Para **REVIT_STALE**, compara la edición local con la de Revit antes de sustituirla.
5. Blender identifica cada pieza por documento y clave de origen. Al reenviar se crea la que falte o se actualiza la existente. Una revisión cancelada o una modificación sin marcar mantienen el pendiente. Si ya coinciden puedes pulsar **Confirmar sin cambios**. En envío rápido, las ediciones locales en conflicto se conservan.

Los dos complementos deben estar actualizados y ejecutarse con la misma cuenta local de Windows. El resultado se cruza con el registro del envío en %LOCALAPPDATA%/Lumora/Transfers/Revit-v1. Blender devuelve claves y códigos de resultado. Solo Revit resuelve el UniqueId original para seleccionar las piezas. Si el disco impide entregar el informe, pulsa **Reintentar informe** en Blender antes de cerrar el resumen o iniciar otro envío. Esta acción no vuelve a aplicar el modelo.

Los pendientes se conservan en el equipo y usuario de Revit, separados por documento. Una pieza eliminada y recreada en Revit tiene otra identidad. El reenvío excluye las piezas que ya no existen. Una desconexión se recupera con **Reanudar** y la copia original. Si necesitas incorporar correcciones posteriores, termina o descarta la copia interrumpida primero.

## Parámetros de instancia y tipo desde Modelos BIM

Actualiza Lumora para Blender a **0.142.0** y el complemento de Revit 2027 de la misma entrega. Haz un envío nuevo y usa el exportador IFC de Lumora en Revit para incluir la identidad del documento y del tipo y los datos de acero disponibles.

1. Abre el IFC en **Modelos BIM → Elementos → Revit → Parámetros por lote**. Elige la selección filtrada o todo el filtro. Crea un campo o elige un parámetro de Lumora sincronizado. Una edición de tipo alcanza todas las instancias del tipo identificado aunque estén fuera del filtro.
2. Revisa las diferencias y pulsa **Aplicar en Modelos BIM**. Comprueba los valores en **Propiedades**. El lote se mantiene en la sesión. Guarda un JSON local o en LumoraCloud antes de cambiar de archivo. Usa **Abrir lote** para recuperarlo y revisarlo. El IFC original permanece intacto.
3. Para Blender, activa el vínculo, pega el código si es necesario, pulsa **Revisar en Blender** y confirma el número de objetos. Si la escena cambia hay que volver a revisar. Guarda el archivo .blend. Los campos de tipo se gestionan desde Modelos BIM. En escenas Bonsai los datos se escriben en la copia exportada a IFC.
4. Para Revit, descarga el lote y abre **Lumora → Importar parámetros BIM** en el RVT correspondiente. Confirma el resumen. Cada tipo nativo recibe el valor una sola vez. Vuelve a exportar el IFC para leer en la web lo guardado en el proyecto.

Los campos numéricos admiten mm, cm, m, m², m³, kg y t, además de decimales sin unidad. Las medidas se convierten a las unidades internas de Revit y se conserva la unidad elegida para el intercambio. El proyecto puede mostrar otra unidad equivalente. Se conservan los parámetros compartidos de Lumora por nombre normalizado y ámbito. Cambia de nombre si hay una definición ajena o incompatible. Los campos de otros autores se consultan en Propiedades. Se requieren GlobalId únicos y una identificación verificable para editar tipos. Los lotes aceptan hasta 50.000 valores y 8 MiB, con hasta 128 campos por objeto.

## Acero de refuerzo en kg

En **Elementos → Revit → Acero · kg** revisa el filtro o la selección. Se consideran barras IfcReinforcingBar. Se usa el diámetro nominal y la longitud desarrollada por posición, incluidos dobleces. Para un IFC externo revisa la unidad del proyecto y los datos faltantes. Solo completa una longitud manual cuando el elemento representa una pieza.

El exportador consulta empalmes nativos de Revit con longitud positiva. Un traslape identificado ya está incluido en la longitud. Si no hay evidencia, revisa planos y despiece antes de elegir **Usar longitud original** o **Añadir faltantes**. No se infieren traslapes por mera proximidad de sólidos. Configura los mm de traslape del proyecto y el mínimo de empalmes por pieza, por lote o por fila. Con mínimo cero se estiman solo los necesarios para el largo comercial. Una barra ya modelada que supera el largo comercial requiere revisar el despiece.

### Del modelo al plano de corte y al APU

1. Abre **Modelos BIM → Elementos → Revit → Acero · kg**. Revisa el diámetro, las longitudes desarrolladas y los traslapes de cada posición. Elige 3 m, 6 m o ambos largos. Indica el ancho de corte en mm y el mínimo de retal útil. Usa 0 de retal cuando no exista un plan de recuperación. Una pieza sin confirmar deja el CSV parcial y bloquea el plano y el envío.
2. En **Plano de corte**, identifica cada barra comercial por su código B. Sigue las medidas desde el extremo libre, corta por el lado del sobrante y etiqueta los tramos por elemento IFC, posición dentro del conjunto exportado y orden de montaje. Comprueba el grado si el IFC solo trae el tipo. Imprime en A4, elige «Guardar como PDF» o descarga el HTML autónomo. El responsable estructural debe revisar las posiciones de los empalmes, anclajes y dobleces antes de cortar.
3. Con el IFC guardado en LumoraCloud, abre **Presupuestos** dentro del mismo diálogo. Busca un presupuesto de construcción de tu contexto o crea uno BIM. Selecciona un rubro en kg o crea uno. Verifica el precio y la cantidad anterior. Al confirmar, la cantidad del rubro pasa a la suma de mediciones y se crea una versión del presupuesto. El IFC queda intacto.
4. **Solo recomendar** conserva el APU actual. Para aplicar la merma elige explícitamente el insumo de acero con consumo base de 1 kg/kg. El porcentaje sustituye al anterior. Un análisis compartido se copia para el rubro. Para un rubro nuevo puedes indicar USD/kg y crear el APU inicial de material. Completa los demás costos en Presupuestos. No vuelvas a cargar merma en el precio de compra.
5. En **Presupuestos → Mediciones → Acero · Cuantificación y despiece**, revisa los kg y la merma teórica del APU. Los acumulados históricos son de consulta. Vincula los rubros a actividades de **Planificación** para programar y seguir su ejecución. Un corte confirmado en bodega no acredita acero instalado.
6. En **MRP → Acero y retales**, elige una bodega activa del proyecto y el rubro. Verifica la fecha de necesidad. Se propone el inicio más temprano de las actividades vinculadas y se muestra su avance. Para un presupuesto sin cronograma, comprueba tú el destino. Se planifica el lote completo por rubro. Separa lotes por proyecto o por entrega antes de cuantificar.
7. Completa el grado si falta. Pulsa **Calcular con retales**. Se prueban primero los lotes disponibles del mismo diámetro y grado en la bodega elegida, con el menor largo que permita el corte. Se conserva la identificación de cada pieza. La simulación no mueve existencias. Revisa los largos y pulsa **Reservar retales y planificar barras**. La reserva fija el plano y aparta cada retal. Solo las barras restantes de 3 y 6 m aparecen como demanda. En **Ver necesidades netas en MRP** se descuentan existencias y suministros previstos. No se emiten pedidos ni órdenes de compra.
8. Usa las fichas de barra comercial creadas por diámetro, grado y longitud para las recepciones y entregas en unidades. Revisa su costo antes de valorar el abastecimiento. El inventario genérico en kg no acredita barras de un largo determinado. Al importar demanda desde presupuesto o cronograma, se separa el material de acero identificado del APU para evitar duplicar el despiece. Si se importaron kg con anterioridad, actualiza la importación y revisa cualquier entrega parcial.
9. En **Almacenes → Movimientos**, registra la entrega de las barras completas a la obra desde la bodega elegida. En **Almacenes → Acero y retales**, abre el plano reservado. Imprime el plano con los lotes y ubicaciones. Tras medir los sobrantes físicos, usa **Confirmar corte realizado y registrar retales** solo si coinciden con el plano. El kardex registra la salida de los retales utilizados y la entrada de un lote por cada cola útil. La etiqueta incluye el identificador del plano y la marca B de la barra. Si las medidas difieren, concilia las diferencias en bodega antes de reutilizar el acero. Un sobrante previsto no se puede reservar.
10. Antes de la primera entrega puedes **Anular reserva** en MRP y recalcular. Una reserva en otra bodega o un corte del mismo rubro bloquea la duplicación. Un plano cortado queda como histórico. Para otra etapa crea otro rubro con las barras correspondientes.

**Cómo se calcula.** El peso usa sección circular nominal y densidad de 7.850 kg/m³. Se agrupa por diámetro y grado o, en su ausencia, por familia y tipo. Se redondea el corte hacia arriba al mm. Se ordenan las piezas de mayor a menor, se prueba el espacio libre más ajustado y se comparan redistribuciones con búsqueda acotada por grupos de hasta 24 cortes. Se prioriza comprar menos metros, después descartar menos y finalmente reducir el número de barras. Es una propuesta de corte y puede existir otra combinación mejor.

- **A ejecutar** suma los kg modelados y solo los traslapes adicionales confirmados. Se conservan seis decimales por medición. El presupuesto redondea el total del rubro a dos decimales.
- **Desperdicio previsto** equivale al peso de barras y retales de entrada menos los kg a ejecutar y los retales recuperables. Incluye la sierra y el redondeo. El último extremo a ras no requiere otro corte.
- **Merma del APU** equivale a 100 × desperdicio previsto / kg a ejecutar. Usa los pesos totales del lote, sin promediar porcentajes de diámetros. La planificación con retales de bodega no modifica la medición ni el APU.

**Ejemplo de prueba.** Con Ø16, dos posiciones de 2.500 y 5.500 mm, un empalme adicional de 400 mm, disco de 3 mm y recuperación desde 400 mm, corta 2.950 y 2.500 mm de la barra de 6 m y 2.950 mm de la barra de 3 m. Aparta 544 mm para reutilizar. Se pierden 9 mm de sierra y 47 mm de cola. Se recomienda 0,667 % sobre los 8.400 mm a ejecutar. Si no se recupera material, considera 7,143 %. Los 400 mm son ilustrativos y no constituyen una prescripción estructural.

**Al actualizar.** Conserva la versión del IFC vinculada y los GlobalId. Selecciona el mismo rubro e incluye todo su lote anterior para recalcular el patrón de corte. Se conservan las mediciones adicionales y los registros históricos. No se aplica la merma a un rubro con otras mediciones ni por encima del 100 %. Si cambió la versión, revisa el vínculo en Presupuestos y vuelve a medir. La lectura genérica de propiedades no actualiza este despiece. El límite por rubro es de 1.000 elementos enlazados y 2.000 mediciones. Para más elementos separa lotes sin repetir barras. Los documentos exportados e importados como copia manual .pres no conservan el vínculo BIM.

## Parámetros personalizados y cantidades IFC

1. En Blender usa **Lumora → Propiedad BIM** o agrega una propiedad personalizada escalar al objeto. Al recibir desde Blender, Revit muestra los nombres, los tipos y los valores de cada pieza antes de aplicar. Si solo cambiaron estos campos en un elemento previamente enviado con 0.142, revisa la fila **Solo parámetros**. Para recuperar originales eliminados completa la restauración nativa primero y vuelve a comparar las ediciones pendientes.
2. En el panel de Lumora para Revit abre **Editor de parámetros → Parámetro personalizado de instancia**. Escribe el nombre, elige texto, entero, decimal o sí/no, selecciona los elementos y previsualiza. El modo inicial conserva los valores ya asignados. Usa el reemplazo solo si lo necesitas.
3. En ambos flujos se crea un parámetro compartido de instancia para las categorías de los elementos aceptados. Las demás instancias de esas categorías también tendrán el campo, sin recibir el valor del lote. Se reutiliza la identidad de Lumora al repetir. Los campos homónimos ajenos, los de otro tipo y los campos protegidos requieren revisión. No se eliminan definiciones al quitar una propiedad en Blender.
4. Exporta el IFC desde **Lumora** en Revit. Las instancias con GlobalId inequívoco incluyen la identidad en `Lumora_Revit`, los valores adicionales de instancia en `Lumora_Instancia` y los de tipo en `Lumora_Tipo`. Una propiedad con el mismo nombre en ambos ámbitos conserva sus dos valores. Las medidas con unidad usan la presentación de Revit. Las referencias se exportan como texto. Se transfieren valores, no fórmulas ni vínculos editables de IFC. Revisa los datos personalizados antes de compartir el archivo.
5. Abre el IFC local o de LumoraCloud en **Modelos BIM → Elementos → Revit**. Filtra por categoría, familia y tipo o escribe un nombre o identificador. Pulsa una rama para seleccionarla, combina con Ctrl, Mayús o Cmd y usa **Aislar** o **Mostrar todo**. En **Cuantificar** elige resultados filtrados o la parte seleccionada de esos resultados. El recuento incluye elementos con geometría aunque estén ocultos. Las medidas se leen de cantidades IFC de instancia, separadas por conjunto y nombre. Se indica la cobertura cuando faltan datos o unidades verificables. **Exportar CSV** desglosa por tipo.

El vínculo de Blender admite hasta 128 campos personalizados por pieza, nombres de hasta 120 caracteres y valores de hasta 512. Los nombres reservados y los campos internos no crean parámetros. Los decimales personalizados son números sin unidad. Actualiza ambos complementos antes de probar sobre copias. La creación de campos, su vinculación por categoría y Deshacer se deben verificar en Revit 2027 para Windows.

## Restaurar originales nativos en Revit

1. **Antes de eliminar**, actualiza ambos complementos a 0.142. Desde Revit envía las piezas, sus muros y los elementos MEP relacionados a Blender. Acepta la revisión. Con una pieza activa en **N → Lumora → Revisar respaldo nativo de Revit** consulta la familia y el tipo almacenados. Guarda el `.blend`. Los archivos anteriores necesitan un envío nuevo mientras todavía existan los originales.
2. Si se eliminó una instancia en el RVT, conserva la copia en Blender. Si primero revisas las bajas en Blender, evita aceptar la eliminación de esa copia. En Revit elige **Lumora → Recibir de Blender → Solo nativos y familias**, con la pieza y sus dependencias visibles o seleccionadas.
3. Filtra por bajas. Revisa el tipo, el nivel, el anfitrión y los puertos. Usa **Aceptar conjunto** si faltan el muro, los tramos o los accesorios en el RVT. Los vecinos que todavía existen se deben mantener sin cambios en este lote. Comprueba los recuentos de originales, mallas y bajas antes de **Aplicar cambios**. Si también editaste la malla, la vista muestra Blender. La restauración recupera el original y deja esos cambios locales pendientes de otra revisión.
4. Revit asigna un nuevo ID físico. Lumora conserva el vínculo lógico. Comprueba la edición de instancia, la apertura del muro, la orientación y el sistema MEP. Guarda los dos archivos. Vuelve a enviar las piezas relacionadas desde Revit con revisión para actualizar los ejes y relaciones de edición. Repite la recepción y comprueba que el recuento de instancias permanece estable.

Se admiten muros básicos verticales rectos sin perfil editado ni adjuntos, puertas y ventanas hospedadas en muro, familias puntuales por nivel, columnas verticales, vigas y diagonales rectas compatibles, tuberías y ductos rectos con dos puertos, y accesorios de familia compatibles con conectores físicos de tubería o climatización. El registro viaja dentro de la escena de Blender por documento, identidad y revisión. Incluye parámetros de instancia editables de familia y proyecto, campos integrados compatibles, posición, orientación y referencias originales. Los valores numéricos de parámetros conservan las unidades internas de Revit.

### Familias purgadas, cotas y etiquetas

Antes de purgar, selecciona una instancia en Blender y abre **N → Lumora → Revisar respaldo nativo de Revit**. Comprueba que indica **Familia RFA incluida**, el número de cotas, restricciones y etiquetas y cuántas familias de etiqueta están respaldadas. Revisa también los avisos de omisión al enviar desde Revit. Conserva el RVT original y guarda el archivo de Blender. El respaldo de una familia editable incluye su definición paramétrica completa. **Comparte el archivo de Blender solo con personas autorizadas** a recibir esas familias.

En Revit elige **Recibir de Blender → Solo nativos y familias**. Si se purgó la familia, comprueba los nombres RFA en la revisión y confirma únicamente archivos de procedencia conocida. Se carga el tipo solicitado para el modelo o la etiqueta desde el respaldo y se valida su categoría, familia, tipo y los valores escalares registrados. Si existe una definición distinta con el mismo nombre, se bloquea la recuperación para proteger las instancias actuales. Los tipos de sistema, los niveles y los materiales referenciados que no estén en el RFA deben seguir disponibles. Los respaldos anteriores a 0.133 necesitan un nuevo envío desde una copia del RVT que todavía contenga las familias y anotaciones.

### Cotas, etiquetas múltiples y restricciones sin vista

**Envía una revisión nueva con ambos complementos actualizados antes de eliminar piezas.** Un archivo antiguo solo permite recuperar lo que guardó. En Blender, activa una pieza y abre **N → Lumora → Revisar respaldo nativo de Revit**. Usa **Seleccionar referencias de cotas y etiquetas** en Modo Objeto. Se añaden las piezas visibles directamente relacionadas del mismo RVT. El recuento de referencias no disponibles incluye piezas ocultas o ausentes. En Revit usa **Aceptar conjunto** para incluir las dependencias eliminadas.

- **Cotas.** Se conserva la vista, el tipo y el texto editable de las lineales, angulares y de radio o diámetro compatibles. La angular guarda el arco y los ángulos en radianes. Para una radial hace falta una única referencia circular identificable. Si la medición difiere, el lote se revierte antes de consolidar los bloqueos.
- **Etiquetas múltiples.** Una etiqueta independiente con varias referencias se recupera una sola vez con su cabeza y las directrices visibles. Si sobrevivió con parte de las referencias, se revisa antes de completarla. Si se movió la cabeza, se cambió una directriz visible o hay un destino ajeno, revisa el conflicto en el RVT.
- **Restricciones.** Se prioriza la vista original. Para una alineación, bloqueo, igualdad o vínculo a un parámetro global existente sin vista original se comprueba la compatibilidad del nivel, eje y plano registrados. Se propone la vista activa compatible o la única candidata. Si hay varias, activa la planta, sección o alzado deseado en Revit y repite la revisión. Si solo se conoce el eje hace falta una vista activa compatible. Sin candidatas, para un nivel y una orientación horizontal compatibles se puede proponer una planta de recuperación. Comprueba la vista indicada antes de confirmar. Si falla la restauración se revierte también la planta nueva. Las etiquetas y las cotas sin restricción requieren su vista original.

### Armaduras, elevaciones y materiales

Guarda una revisión con la versión 0.142 mientras las anotaciones aún existan. En **N → Lumora → Revisar respaldo nativo de Revit** comprueba los recuentos con cada pieza activa. **Seleccionar referencias de cotas y etiquetas** incluye los conjuntos de barras relacionados y sus anfitriones visibles en Blender. Si solo envías una selección, incluye todos los originales eliminados. Usa **Solo nativos y familias → Aceptar conjunto** al recibir en Revit.

- **Armaduras.** Se conservan las barras planas definidas por forma con líneas y arcos, los ganchos compatibles y la distribución individual, por número fijo, número con separación, separación máxima o separación libre mínima. La anotación compuesta se vuelve a crear una sola vez a partir de su cota y etiqueta. Mantén la forma, los tipos de barra, ganchos, anotación, cota y etiqueta en el RVT. El anfitrión debe existir o poder restaurarse en el conjunto. Si la anotación original sobrevive parcialmente, revisa el conflicto en Revit. Consulta más abajo las condiciones para barras libres y conectadas.
- **Cotas de elevación.** Se requiere la vista, el estilo y una referencia geométrica identificable. Revisa el punto medido, la directriz, los textos y los valores superior e inferior disponibles. Las cotas de coordenadas y pendientes quedan fuera de este flujo.
- **Etiquetas de material.** La referencia debe identificar una cara compatible y el material debe conservar su identidad y revisión en el RVT. Si era pintura, se puede reponer sobre la cara de la instancia recién restaurada. Una cara distinta o un material incompatible bloquean el lote. El respaldo del tipo de etiqueta usa las mismas reglas de confianza que las demás familias.

### Barras variables, empalmes y acopladores

1. Actualiza los dos complementos antes de eliminar piezas. Envía desde un RVT que todavía conserve las barras y conexiones. Al enviar una selección desde Revit incluye las barras y el anfitrión. Conserva los tipos de barra, forma, empalme y acoplador originales en Revit.
2. En Blender selecciona una barra y abre **N → Lumora → Revisar respaldo nativo de Revit**. Comprueba posiciones, fórmula de distribución, exclusiones, desplazamientos, empalmes y acopladores. Usa **Seleccionar referencias de cotas y etiquetas** para recorrer también las conexiones y añadir los anfitriones visibles. Revisa las piezas ausentes y guarda el archivo.
3. En **Recibir de Blender → Solo nativos y familias** usa **Aceptar conjunto**. Revisa los avisos antes de aplicar. Si falta un tramo, cambia un tipo, un extremo está ocupado o las medidas finales difieren, conserva el RVT y revisa el conflicto.

- **Generadores de forma libre**. Con ambas aplicaciones actualizadas, comprueba que en Blender aparezcan el generador, su distribución y el número de reglas. El respaldo guarda el identificador del servidor, los controles y sus destinos, las distancias de recubrimiento, el ciclo, la orientación, la fórmula y los parámetros compartidos compatibles. Las reglas pueden apuntar a caras, aristas del anfitrión o de otras barras y destinos personalizados. Conserva los parámetros y el generador instalado en Revit. El archivo de Blender no incluye el programa de terceros.
- **Regeneración**. Revit crea primero las referencias necesarias. Recupera los conjuntos de superficie, alineados, adaptados o por trayectoria 3D cuando el servidor admite reconstruir sus reglas. La sección de cálculo de trayectoria admite líneas y arcos. Tras regenerar se comparan las reglas y los ejes físicos. Cambiar el generador o perder un destino puede impedir la operación.
- **Solo curvas**. Los respaldos antiguos, barras libres sin servidor, longitudes variables por forma y reglas que el conector no pudo capturar pueden conservar únicamente los trazados 3D con rectas, arcos y NURBS. Si ves este aviso, conserva el RVT original. Los trazados por sí solos no contienen las reglas. Un fallo al aplicar un generador respaldado revierte la operación.
- **Distribución por forma**. Se mantienen la fórmula en unidades internas, las posiciones excluidas y los desplazamientos individuales compatibles.
- **Empalmes mixtos**. El respaldo requiere un proyecto editable. Revit lee la barra continua mediante una unificación temporal que revierte antes de enviar. Para reconstruirla, el complemento agrupa los cortes consecutivos que comparten tipo y posición, luego aplica cada grupo sobre el tramo restante. Verifica planos, extremos, tipo, longitud y escalonamiento. La API de Revit 2027 admite barras por forma compatibles y, de las libres, solo las adaptadas («Morphed»).
- **Cadenas parciales**. Conserva en Blender la cadena completa de la misma revisión. En **Revisar respaldo nativo de Revit** comprueba los totales de la cadena. Cada cota o etiqueta compartida cuenta una vez. **Seleccionar referencias de cotas y etiquetas** incluye los testigos de los demás tramos y las barras conectadas. En Revit usa **Recibir de Blender → Solo nativos y familias**, selecciona una baja y pulsa **Aceptar conjunto**. Revisa las filas **Recrear tramo** y los ID antes de autorizar la sustitución. La API exige reconstruir la cadena completa. Se conserva la clave Lumora de cada tramo y cambian los ID físicos de las barras y dependencias recreadas. Comprueba los vínculos externos.
- **Referencias vigentes**. El conector consulta el RVT antes de sustituir tramos. Conserva las cotas y etiquetas compatibles añadidas o modificadas en los supervivientes, sus bloqueos y los acopladores activos. En una etiqueta múltiple conserva la posición actual y recupera del respaldo las ramas de los tramos faltantes. Comprueba también las restricciones preferidas de las barras por forma hacia caras, recubrimiento y otras barras. Los totales en Blender describen el respaldo y pueden diferir del proyecto actual.
- **Cuándo revisar en Revit**. Si la cadena está incompleta, un tramo está fijado, agrupado o modificado, una referencia es ambigua, una cara del acoplador no se puede identificar de forma unívoca o una restricción carece de un destino equivalente, conserva el original. Un conflicto con el respaldo, la eliminación de dependencias imprevistas o un fallo de verificación impiden confirmar la operación. Prueba la reconstrucción y **Deshacer** en una copia del RVT.
- **Cotas y etiquetas de acopladores**. Envía de nuevo las barras con ambos complementos actualizados antes de borrar piezas. El respaldo incluye los testigos del acoplador, aunque no tenga malla independiente en Blender. En **Revisar respaldo nativo de Revit** busca **En acopladores** en la barra conectada. Para un acoplador de dos extremos incluye ambas barras y los demás testigos de la cota. Revit repone primero la unión y después vincula sus etiquetas, cotas, bloqueos y alineaciones compatibles. Una referencia compartida se reconstruye una sola vez. Si el acoplador sigue presente, se leen sus anotaciones actuales antes de autorizar la sustitución. Una copia antigua no puede recuperar por sí sola anotaciones ya eliminadas. Revisa en Revit las referencias no identificables y los acopladores integrados en conjuntos.
- **Familias de acopladores**. Antes de purgar, envía los extremos conectados con ambos complementos actualizados. En **Revisar respaldo nativo de Revit**, revisa **Con RFA**, los nombres de familia y tipo y guarda el .blend. Solo los tipos con respaldo pueden recuperarse tras purgar. Si aparece **Sin RFA**, conserva el tipo en Revit. La recepción nativa pide autorización para cargar tipos ausentes, comprueba su categoría y sus parámetros y rechaza definiciones incompatibles. Acepta archivos RFA únicamente de fuentes de confianza y con autorización para compartirlos.
- **Posiciones del conjunto**. Revit define una unión por extremo lógico. En conjuntos de forma libre con instrucciones de taller de doblado, algunas barras coinciden con su forma en sentido inverso. Blender muestra los extremos y las posiciones invertidas numerados desde 1. Revit crea cada unión una vez, verifica el acoplador y la terminación en cada posición incluida y revierte el lote si difieren. La API 2027 no permite elegir un tipo arbitrario por índice en el mismo extremo lógico. Si hace falta una unión distinta de las dos admitidas, se requiere dividir el conjunto en Revit.
- **IFC**. En las exportaciones desde Blender las barras y los acopladores con geometría e identidad de Revit conservan `IfcReinforcingBar` e `IfcMechanicalFastener` y los campos `Categoria`, `Familia`, `Tipo`, `Fabricante`, `Derecho de Autor` y `Tipo de Licencia` en `Lumora_Revit`. El archivo .blend conserva el respaldo RFA para la restauración nativa.

**Límites del respaldo.** Máximo 16 MiB por RFA y 192 MiB de familias por transferencia. La escena guarda una sola copia por documento y contenido. Blender comprueba la integridad con SHA-256. El resumen señala las omisiones detectadas. El registro admite hasta 256 anotaciones por pieza y 240 KiB de metadatos nativos. La integridad del archivo no acredita su procedencia. Si falta un respaldo, conserva la definición original en el RVT. Una malla DirectShape solo recupera geometría.

La restauración requiere referencias identificables. Quedan pendientes los vínculos externos, grupos, familias in situ, basadas en caras o planos de trabajo, perfiles curvos, redes eléctricas y tipos de sistema purgados. No se recuperan los ID físicos originales. Se probó el transporte con Blender y datos sintéticos. La creación de anotaciones y la carga de familias reales requieren validación dentro de Revit 2027 en Windows.

## Resolver cambios y eliminaciones en 0.142

1. Actualiza ambos complementos. Termina antes las transferencias pendientes de otra versión. Abre una copia de prueba del RVT y su escena de Blender. Activa el vínculo en **Modo Objeto → N → Lumora → Copiar código**. Si el archivo viene de una versión anterior, vuelve a enviar el modelo con revisión para establecer la referencia. Guarda el `.blend` después de sincronizar en cualquier sentido.
2. En Revit entra en **Lumora → Enviar a Blender** para decidir en Blender o **Recibir de Blender** para decidir en Revit. Elige **Modelo visible en 3D · revisar bajas del vínculo**. Deja desactivado el envío rápido. Las selecciones parciales actualizan piezas concretas. La comparación de bajas del documento requiere el modo de modelo visible con revisión.
3. Revisa la geometría y los datos de la fila. Busca por nombre, clase, nivel o ID y filtra por conflictos o bajas. En Blender usa **N → Lumora → Comparar con Revit** y la lupa. El rojo identifica una pieza que se eliminaría. En Revit usa Ctrl o Mayús para seleccionar varias filas.
4. Elige la versión por elemento o aplica la decisión a los filtrados. **Aceptar sin bajas** en Blender y **Aceptar sin bajas** en Revit, con todos los estados visibles, excluyen eliminaciones y restauraciones. Filtra por estado para aceptarlas por lote. Las marcas permanecen al cambiar de filtro. Revisa el total de todas las páginas antes de confirmar.
5. La aplicación de destino cambia solo lo aceptado. Al conservar la versión local se mantiene la otra copia para una revisión posterior. Para llevar la versión elegida al otro programa inicia el envío de vuelta. Cancelar deja intacta la revisión del modelo. Las decisiones sin aplicar se descartan al cerrar el diálogo o finalizar el vínculo.

| Situación desde la última revisión aplicada | Decisión |
| --- | --- |
| Solo cambió el origen | Revisar y aceptar los cambios compatibles. |
| Ambos modificaron la pieza | Comparar y escoger una versión. Se pide confirmación adicional antes de sobrescribir. |
| El origen eliminó la pieza y el destino la conserva | Aceptar la baja explícitamente o conservar la pieza. Una edición local aparece como conflicto. |
| La pieza se eliminó en destino | Mantener la baja o restaurar la copia del origen. En Revit revisa la opción nativa y las dependencias. Elige Mallas DirectShape solo si quieres recuperar la geometría. |
| Ambos la eliminaron | No se crea ninguna pieza. |
| Elemento protegido | Revisar el motivo y corregir la dependencia antes de repetir la comparación. |

### Qué protege la comparación

El registro por escena y documento guarda el identificador y la revisión de cada pieza aplicada. Recupera los vínculos anteriores que aún existen al iniciar el vínculo. Una pieza eliminada antes de establecer esa referencia no se puede deducir. Revit comprueba la existencia en el documento completo, incluidos reemplazos y conversiones de Lumora. Blender comprueba los objetos del archivo, incluidos los ocultos y los de otras escenas. Una pieza fuera del encuadre, excluida de una vista o ausente de una selección parcial no se considera eliminada.

Antes de aplicar se vuelve a comprobar el estado local. Revit consulta de nuevo a Blender antes de borrar y revierte la transacción si la eliminación arrastra otros identificadores. Los elementos fijados, agrupados, anotados o conectados pueden requerir una revisión conjunta. Las mallas de Blender compartidas, con armaduras o modificadores se protegen. Aceptar la versión de Revit en una pieza editable puede sustituir las propiedades BIM editadas en Blender.

La comparación usa una instantánea del origen. Evita editarlo durante la revisión. Si Revit confirma una transacción y se interrumpe el registro en Blender, repite **Enviar a Blender** con revisión y guarda ambos archivos. Las decisiones de un diálogo cancelado o cerrado se deben repetir. Mantén escenas independientes para copias de un RVT que conserven el mismo GUID.

**Prueba pendiente en Windows.** Repetir en Revit 2027 con una copia local y otra de Autodesk Docs. Probar un elemento oculto, dos ediciones simultáneas, una baja frente a una edición, una pieza anotada y una red conectada. Confirmar solo parte del lote y verificar el resultado al reabrir ambos modelos.

## Reanudar una transferencia

1. Actualiza los dos complementos y reinicia ambos programas. Antes de iniciar una transferencia grande, guarda el archivo de Blender. Usa el mismo equipo y usuario de Windows en los dos programas.
2. Si se corta el vínculo, abre el mismo RVT y el mismo archivo de Blender, con la misma escena y escala. Una escena sin guardar solo se reconoce durante su sesión de Blender. En Modo Objeto, pulsa **N → Lumora → Copiar código · Revit / AutoCAD**.
3. En Revit repite **Lumora → Enviar a Blender** o **Recibir de Blender**, según el sentido original. El cuadro muestra fecha, alcance, modalidad y MiB confirmados localmente. Elige **Reanudar desde el último lote confirmado**. No necesitas repetir la selección.
4. La copia de origen queda fija al empezar el transporte. Si quieres incluir cambios posteriores, elige **Descartar la copia** e inicia otra transferencia. **Cancelar** conserva el avance. Si se perdió una respuesta, el receptor puede haber guardado un bloque más que los indicados en el cuadro.
5. Comprueba la revisión habitual antes de aceptar. Si aparece una confirmación incierta, revisa primero el destino. Si hace falta otro envío, descarta el avance y usa el modo de comparación para proteger ediciones locales.

Se guarda una copia local por documento y sentido, en el perfil del usuario bajo `%LOCALAPPDATA%\Lumora\Transfers` en Windows. Reserva espacio para una copia por extremo, además de los modelos abiertos. Los archivos contienen datos del modelo en claro, sin código de vínculo. El cierre del vínculo invalida el código. Los avances caducan tras 24 horas de inactividad y se limpian al volver a utilizar el conector. El descarte sin conexión borra la copia de Revit y la otra caduca de forma independiente.

La recuperación cubre el transporte de una instantánea completa. La extracción inicial, la revisión de decisiones y la transacción nativa tienen ciclos independientes. Si se interrumpe la extracción inicial, hay que generarla de nuevo. Si ya se abrió la revisión, termínala antes de cerrar el programa.

La malla mantiene coordenadas internas en metros, escala de Blender, triángulos, nombre y color RGB por material, asignación por cara, nivel, propiedades del intercambio y vínculos compatibles. DirectShape admite el material por cara. En modo nativo prevalecen las restricciones de familia y tipo de Revit. El formato admite hasta 256 materiales y 64 propiedades escalares por pieza.

## Ubicación compartida y texturas PBR

1. Actualiza los dos complementos a la revisión 0.142. Si tienes una transferencia anterior en curso, termínala antes de actualizar. Para añadir los nuevos datos a un vínculo existente, envía desde Revit una revisión nueva con el emplazamiento activo correcto.
2. En Blender elige las piezas en **N → Lumora → Comparar con Revit**. Si cambia la ubicación, revisa los valores antes de confirmar. **Aplicar ubicación** actualiza el marco de todas las piezas del mismo documento en esa escena, incluso si dejas la geometría intacta. El envío directo actualiza el marco al confirmar la transferencia.
3. Selecciona una pieza vinculada. **N → Lumora** muestra el emplazamiento, sistema de referencia, ángulo de norte real de Revit, dirección del norte en XY local, latitud y longitud en grados. Consulta **Este, Norte y Cota** del origen del objeto o del cursor 3D en metros. Para revisar un vértice coloca el cursor con el ajuste a vértices.
4. Activa **Vista previa de material** o **Renderizado** para evaluar las texturas. Guarda el `.blend` para llevarte las imágenes empaquetadas y los marcos de los distintos documentos.
5. Para regresar elige **Recibir de Blender** en el RVT de origen. La comparación valida la ubicación antes de aplicar cambios. Si se modificó la escala de la escena, restáurala. Si cambió el emplazamiento de Revit, revisa primero un envío nuevo desde ese proyecto.

### Cómo se conserva la ubicación

Las mallas trabajan en coordenadas internas. Para obtener las compartidas se suman al origen compartido los desplazamientos locales según los ejes X e Y medidos con `GetProjectPosition` y la altura local. Así se evita redondear coordenadas geográficas grandes al almacenarlas en vértices de Blender. Se guardan también los puntos base y topográfico, la definición del sistema, su identificador y el EPSG cuando se identifica de forma explícita, elevación y zona horaria. No se inventa un datum ni se modifica el sistema del RVT. Un modelo nuevo de Blender sin vínculo utiliza coordenadas locales. La sincronización no reproyecta modelos de otros sistemas ni gira el sol o la vista.

### Alcance de los materiales

- El vínculo transmite los PNG y JPEG por contenido. Una imagen compartida viaja una vez por envío aunque se apruebe solo la última pieza que la usa. Máximo de 16 MiB por archivo, 192 MiB y 2.048 imágenes por transferencia. También se aplican los límites de cada pieza y de la transferencia completa.
- En Blender usa **Principled BSDF**, la capa UV activa, **Image Texture** plana con repetición y, opcionalmente, **Mapping** en modo punto con giro Z, **Invert**, separación RGB, alfa, **Normal Map** tangente y **Bump**. Se conservan color base, rugosidad, metalicidad, opacidad, normal y relieve compatibles. Guarda o empaqueta las imágenes y convierte procedimientos y grupos complejos a mapas antes del envío.
- Desde Revit se leen mapas de apariencia compatibles con UnifiedBitmap. Coloca las imágenes en rutas locales accesibles, junto al RVT o en la biblioteca de Autodesk. La triangulación nativa no expone las UV del motor de render. Se proyecta por la cara dominante en metros y se aplican escala, giro y desplazamiento del mapa. Revisa visualmente las juntas, las caras curvas y la orientación.
- Para traer una malla nueva desde Blender con varias texturas utiliza **DirectShape**. Se guardan los mapas originales en el RVT y las UV por esquina cuando se puede reconocer la triangulación. Revit usa su propia proyección y puede simplificar la apariencia. La caché de render de Windows se guarda en `%LOCALAPPDATA%\Lumora\Textures`. Una edición posterior del recurso de apariencia en Revit tiene prioridad. En instancias nativas se respetan las restricciones de la familia y sus parámetros. La herramienta evita cambiar tipos compartidos, pinturas por cara y materiales existentes del proyecto.

**Validación pendiente en Revit 2027 para Windows.** En una copia local y otra de Autodesk Docs, contrasta tres puntos no colineales y una cota conocida, con norte girado y desplazamientos grandes. Compara las caras texturizadas en modo realista, guarda y reabre ambos modelos, cambia solo el emplazamiento y comprueba el bloqueo del retorno desactualizado. Repite con una transferencia interrumpida y una selección parcial.


## Reenrutar ramales y actualizar vanos en 0.127

Instala los dos complementos y vuelve a enviar los elementos desde Revit. El vínculo utiliza los identificadores de cada puerto, las revisiones y los ejes originales. Trabaja primero en una copia del RVT.

**Ramales MEP**

1. Envía la red o selecciona el accesorio en Revit. Se necesitan sus tubos o ductos rectos y los elementos del extremo opuesto. En Blender selecciona el accesorio y muévelo con **G**. Usa **X**, **Y** o **Z** para limitar el movimiento a un eje global.
2. Los tramos colineales se estiran. Un extremo libre acompaña el desplazamiento lateral. Si el extremo opuesto está conectado y fijo, Blender crea un desvío con dos codos de 90°. Para un ducto rectangular con dos desplazamientos transversales usa cuatro codos para conservar la orientación. En una te existente se revisa el conjunto de ramales antes de cambiar las mallas. Vuelve al punto inicial para recuperar las mallas originales.
3. En **Recibir de Blender → Selección de Blender** el accesorio desplazado incluye los tramos afectados. Revisa sus longitudes y pulsa **Aceptar conjunto**. Se verifican las posiciones de los puertos, el sistema, la sección y las conexiones recíprocas. Para trasladar toda la red utiliza **Seleccionar conjunto** antes de moverla.

Se requieren tramos rectos de dos puertos, con sección circular o rectangular transmitida por el complemento actualizado. La vista previa usa un radio de 1,5 veces la dimensión mayor y al menos 10 mm de recta libre entre curvas. Si falta espacio, corrige el movimiento. Revit divide los tramos y usa las familias de codo de sus preferencias de enrutamiento. Los radios finales pueden variar. Si faltan familias compatibles o se pierde una conexión, se revierte la operación. Se conservan las derivaciones existentes. La creación de tomas nuevas y la detección de obstáculos quedan fuera de este ajuste. Revisa interferencias y pendientes y sincroniza la red resultante para trabajar con los nuevos identificadores.

**Puertas y ventanas**

1. Envía la abertura con el muro actual y el de destino, incluso si este todavía no tiene vanos. Ambos deben ser muros básicos rectos y verticales del mismo nivel.
2. Con la abertura activa, abre **N → Lumora → Cambiar muro anfitrión**. Busca el nombre del muro de destino o selecciónalo antes de activar la abertura. Proyecta su posición o indica la distancia en metros desde el inicio del eje de destino. Puedes pulsar **Restaurar posición original** antes de enviar.
3. Revisa el cambio en Revit en modo nativo. Revit crea otra instancia de la misma familia y tipo, con un **ElementId y UniqueId nuevos**. Lumora conserva su clave de intercambio. Las referencias externas a los ID de Revit deben revisarse. La sustitución requiere confirmación. Se verifican el nivel, el antepecho, la orientación y los parámetros de instancia transferibles. Las dependencias incompatibles impiden la sustitución.
4. Blender mide el hueco en las dos caras del muro y actualiza el corte mientras desplazas la abertura en modo Objeto, al cambiar de muro y al restaurar. Conserva el resto de los huecos y la geometría original para el intercambio. No necesitas reenviar los muros para ver el resultado. Se admiten muros prismáticos verticales con vanos rectangulares independientes. Si hay solapes, perfiles complejos o ediciones locales incompatibles, revisa el aviso del panel. Se mantiene la última vista válida.

## Revisar en Blender

1. En **Enviar a Blender** deja desmarcada la opción de envío rápido. En Blender abre **N → Lumora → Comparar con Revit**. El intercambio queda pendiente hasta que apliques o canceles.
2. Pulsa la lupa de una fila para encuadrar ambas geometrías en el visor. El cian identifica Blender y el naranja identifica Revit. Puedes girar y acercar la vista. Las medidas mostradas son extensiones en los ejes globales, en metros. Las mallas muy grandes se simplifican solo para dibujar la comparación.
3. Busca por nombre, clase, nivel o identificador y filtra por estado. Marca por pieza o usa **Usar Revit · filtrados**. La selección del filtro cubre todas sus páginas. **Conservar** desmarca las filas del filtro. El total incluye las decisiones de otros filtros.
4. Pulsa **Aplicar** y confirma el total. Se reemplazan los datos de las piezas marcadas con la versión de Revit. Las demás conservan Blender. El aviso distingue cuántas ediciones locales se sobrescribirían. Si una pieza marcada cambió después de comparar, cancela y vuelve a enviar.
5. Las piezas sin una base fiable, con modificadores, armaduras, UV personalizadas sin base de sincronización o mallas compartidas quedan protegidas. La revisión pendiente es temporal. Se cierra al cancelar, deshacer, cargar otro archivo o cerrar el vínculo. El envío rápido conserva automáticamente los conflictos.

## Revisar en Revit

En **Recibir de Blender**, elige el modo de creación y revisa la tabla. Selecciona una o varias filas con Ctrl o Mayús, o filtra y aplica una decisión al conjunto visible. La columna **Elegido** identifica qué versión quedará. Las marcas de los filtros anteriores se conservan. Activa o desactiva cada geometría, arrastra para girar y usa la rueda para el zoom. Los conflictos compatibles requieren una segunda confirmación. Puedes cancelar antes de abrir la transacción.

En modo nativo se proponen cambios sobre la misma instancia. El resumen identifica los parámetros y ejes editables. Los demás datos BIM, materiales y geometría se muestran como referencia. En modo DirectShape se protegen los nativos. El cambio de tipos compartidos y la reconstrucción de conexiones nativas al restaurar una malla quedan fuera de este flujo.

| Elemento | Edición sobre la instancia existente |
| --- | --- |
| Muro básico recto | Altura libre y eje. Misma base y espesor, eje centrado, sin perfil ni huecos. Para desplazar los extremos desactiva las uniones. |
| Losa plana | Desfase vertical con el mismo perímetro y espesor. |
| Tubería recta sin conectar | Eje y diámetro. |
| Ducto rectangular recto sin conectar | Eje, ancho y alto. |
| Familia rectangular creada por Lumora | Largo, ancho y altura si existen los tres parámetros editables. Mantiene origen y orientación. |

Comprueba las unidades y vuelve a enviar desde Revit después de aplicar para actualizar la referencia. La verificación en Revit usa una tolerancia de 0,1 mm. Si la relectura de un cambio paramétrico falla, se revierte la transacción.

## Puertas, ventanas, estructura y redes conectadas

Actualiza los dos complementos y realiza un envío nuevo desde Revit para guardar los puntos de inserción, niveles, anfitriones y puertos del modelo original. Las mallas antiguas carecen de esos datos. Usa primero una copia del proyecto.

1. En Revit usa **Enviar a Blender → Selección de Revit**. Al elegir una puerta o ventana se incluyen el muro y sus otras puertas y ventanas. Para un sistema MEP incluye todos los ramales, accesorios y equipos. En la vista 3D solo se envía la geometría visible.
2. En Blender revisa las piezas vinculadas con **Aceptar conjunto**. El botón comprende las filas relacionadas de la revisión, incluso si están fuera del filtro. **Omitir** las desmarca. Los cambios incompatibles en un conjunto bloquean su aplicación. Una selección parcial de Revit puede incluir referencias a piezas fuera del envío.
3. En Modo Objeto, selecciona una pieza y abre **N → Lumora → Revit**. En una abertura pulsa **Ajustar en el muro** e introduce desplazamientos en metros desde su posición actual. El signo positivo sigue el eje del muro, de inicio a fin. En una red usa **Seleccionar conjunto** y mueve todo con **G**. Si falta una pieza o está oculta se conserva la selección anterior.
4. En Revit pulsa **Recibir de Blender**, elige un modo nativo y revisa el cambio. Usa **Aceptar conjunto** para una red o una unión estructural. En una traslación rígida todas las piezas deben tener el mismo desplazamiento. En un ramal basta con que coincidan los extremos unidos. Al aplicar se comprueban las relaciones y posiciones tras regenerar. Un fallo revierte el lote.
5. Tras confirmar en Revit, sincroniza las revisiones nativas antes del siguiente intercambio. La vista previa local de los vanos ya está disponible desde el movimiento en Blender.

| Instancia existente | Edición admisible |
| --- | --- |
| Puerta o ventana hospedada en muro recto | Desplazamiento longitudinal, antepecho editable o cambio explícito de muro entre familias compatibles. |
| Viga recta | Traslación y cambio de longitud sobre el eje global correspondiente si no tiene uniones. |
| Columna vertical con nivel inferior y superior | Desplazamiento y escala Z con actualización de desfases. Conserva ambos niveles. |
| Estructura con uniones detectadas | Traslación conjunta cuando todas las piezas vinculadas son compatibles y están aprobadas. |
| Red conectada de tuberías o ductos | Traslación rígida completa, estiramiento y desvíos con codos. Se cotejan puertos físicos, puntos, sistema y conexiones recíprocas, incluidos ramales. |

Se conserva la clave de Lumora de los originales. La edición de tipos compartidos, las rotaciones libres, los cambios de topología fuera de los desvíos previstos y la creación de nuevas familias hospedadas a partir de una malla libre quedan fuera de esta versión. Los vínculos se guardan con el archivo de Blender. La posición de una pieza se verifica con tolerancia de 0,1 mm. Las restricciones y familias de cada proyecto requieren una prueba en Revit 2027 en Windows.

## Qué cambia al repetir un envío

- La identidad combina el documento de Revit y el identificador de origen. Las piezas nuevas van a la colección del documento. Al cambiar la geometría de una pieza vinculada se actualiza el objeto existente. Una selección parcial deja intacto el resto de la escena.
- El modelo local usa el GUID de creación de Revit. Copias que conservan ese GUID se consideran revisiones de un mismo proyecto. Usa escenas independientes para ramas de diseño distintas. Los modelos en la nube usan el proyecto y el modelo de Autodesk.
- Se detiene el intercambio ante identidades ambiguas. Los duplicados anteriores deben revisarse manualmente. El retorno excluye las piezas vinculadas a otro documento. Los objetos locales sin documento participan en la selección o vista. La restauración de una pieza original eliminada en Revit requiere una decisión expresa.

## Transporte común y recuperación

El contrato de Lumora Link sigue usando metros y mallas trianguladas. El cliente 0.142 usa `revitTransfer12` en ambos sentidos y `revitHistory` para consultar el registro y confirmar los elementos aplicados. Los componentes comunes `connector_resume.py` y `ConnectorTransfer.cs` separan el transporte del código de cada programa. Los clientes anteriores mantienen las rutas heredadas y sus límites. Un cliente nuevo frente a un Blender antiguo solicita actualizarlo.

`connector_sync.py` separa el índice de origen y la instantánea de salida de las llamadas a Blender. En el receptor .NET, `ConnectorInbox<T>` recibe un decodificador, la clave y la función de vista previa. Otro conector puede aportar sus datos y reglas sin importar la API de Revit. AutoCAD, Tekla y ETABS conservan sus contratos actuales.

Cada fila es un elemento en JSON UTF-8 seguido de LF. Los bloques de 4 MiB pueden dividir una fila. Se comprueban transferencia, documento, secuencia, bytes, identidad y cantidad. El reintento inmediato del último bloque es idempotente. La vista previa de Revit usa un archivo temporal indexado para recuperar cada malla cuando hace falta. Antes de confirmar se puede cancelar sin aplicar. La transferencia admite 100 000 piezas y 2 GiB de JSON, con 160 MiB, 1 500 000 vértices y 2 500 000 triángulos por pieza. Reserva espacio para temporales en ambos extremos.

La copia de envío de Revit y la instantánea de salida de Blender se generan una sola vez. El receptor confirma cada bloque después de escribirlo en disco. Se verifica la huella SHA-256 del conjunto antes de publicar o preparar la revisión. Una respuesta perdida al finalizar se recupera con el mismo identificador. Ante un cierre en mitad de la aplicación se evita repetir automáticamente una operación de resultado incierto.

## Validación en Windows

1. Enviar una vista con más de 5 000 piezas dos veces y aplicar la primera revisión. Revisar que el segundo envío cree cero objetos. Guardar y reabrir el archivo de Blender.
2. Cambiar una pieza y enviar solo esa selección. Marcar el cambio, confirmar una actualización, la misma identidad y el resto intacto. Modificarla en ambos programas y comprobar el aviso de conflicto.
3. Recibir la vista en Revit. Cancelar en la vista previa, revisar que el documento siga intacto y repetir confirmando. Verificar nativos, mallas y conectores MEP.
4. Interrumpir un envío, reiniciar el vínculo y repetir. Comprobar los recuentos y tres coordenadas conocidas. Validar las revisiones con dos documentos diferentes.

Las pruebas locales se ejecutan con `python -m unittest discover -s tests -p test_connector_sync.py` y `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_batches.py`. Repite el comando de Blender con `tests/check_blender_revit_review.py` para comprobar decisiones, filtros, conflictos y cancelación.

Ejecuta también `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_relations.py` para comprobar los conjuntos, el desplazamiento sobre el muro, los ejes, las unidades y los conflictos de red.

Para probar el cambio de muro y los ramales ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_adaptive.py`.

Para comprobar los cortes locales y los desvíos en una derivación ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_routing.py`.
