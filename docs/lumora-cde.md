# Lumora como entorno común de datos

Lumora administra el contexto, proyecto, participantes, revisiones, actividades y permisos. Los conectores editan representaciones de la misma información. Los originales se conservan. Los derivados sirven para consultar, coordinar o intercambiar. Esta guía distingue las funciones disponibles de los requisitos para cerrar el flujo en Lumora.

**Para retomar el trabajo** consultar [Continuidad de add-ins y proyecto compartido](continuidad-addins.md). Empezar por la identidad de la revisión autorizada y la prueba de Revit en Windows. La guía distingue el vínculo de escritorio del permiso para publicar en el proyecto de la contratante.

## Hoja de ruta y pendientes por conector

[Revit](#fase-1--revit-y-blender) · [AutoCAD](#fase-2--autocad) · [ETABS](#fase-3--etabs) · [Tekla](#fase-4--tekla) · [Civil 3D](#civil-3d) · [Mediciones](#capas-de-mediciones-en-los-visores-web)

Las cuatro fases conservan la prioridad original. Lumora es el entorno común de datos para todas ellas. Mediciones, Planificación, Familias y coordinación civil avanzan en paralelo. Cada prueba de aceptación debe identificar archivo, revisión de origen, participante y proyecto de Lumora. Las casillas marcadas indican pruebas locales. La validación en obra sigue pendiente.

### Fase 1 · Revit y Blender

[Parámetros personalizados y cantidades IFC](sincronizacion-revit.md#parámetros-personalizados-y-cantidades-ifc)

**Disponible para probar** en [sincronización local 0.142](sincronizacion-revit.md). Comparación visual, decisiones por pieza o conjunto, actualización de instancias compatibles, anfitriones y redes MEP.

- [x] Transmitir en ambas direcciones con identidad por documento y pieza, reabrir el vínculo con un código nuevo y continuar por bloques sin publicar geometría parcial.
- [x] Simular una respuesta perdida al guardar un lote y al confirmar el envío. Comprobar una única aplicación y la descarga de la copia original aun cuando cambien la selección y la escena. Verificar unidades, posición, materiales por cara, texto Unicode y recuentos con 5.001 piezas.
- [x] Recuperar en pruebas locales el marco compartido por documento, el norte real, el sistema de referencia, seis canales PBR y UV por esquina tras tres cortes. Comprobar en Blender la selección parcial, el guardado del archivo con imágenes y los conflictos por cambios de material.
- [x] [Comparar cambios y bajas en ambas direcciones](sincronizacion-revit.md#resolver-cambios-y-eliminaciones-en-0142). Registro de piezas aplicadas por escena y documento, conflictos de edición y eliminación, restauración selectiva y decisiones filtradas. Pruebas con el conector C# y Blender en segundo plano.
- [x] [Respaldar originales nativos](sincronizacion-revit.md#restaurar-originales-nativos-en-revit) por revisión en el archivo de Blender. Se probó el intercambio de datos con Blender y el cliente C#.
- [x] [Guardar en Blender las familias RFA y las anotaciones compatibles](sincronizacion-revit.md#familias-purgadas-cotas-y-etiquetas). Se verificó el transporte y la persistencia con archivos sintéticos.
- [x] [Transportar cotas angulares, radios, diámetros, etiquetas múltiples y restricciones sin vista](sincronizacion-revit.md#cotas-etiquetas-múltiples-y-restricciones-sin-vista). Selección de referencias en Blender y propuesta de vista en Revit.
- [x] [Transportar armaduras y anotaciones compuestas, cotas de elevación y etiquetas de material](sincronizacion-revit.md#armaduras-elevaciones-y-materiales) en el respaldo por revisión. Se probó guardar y abrir un .blend con datos de prueba.
- [x] [Respaldar barras libres, distribución por posición, empalmes y acopladores](sincronizacion-revit.md#barras-variables-empalmes-y-acopladores). Prueba de selección y persistencia de cadenas con Blender.
- [x] Conservar reglas del generador y sus referencias en el archivo de Blender. Preparar la reconstrucción por grupos de cortes para cadenas mixtas y la sustitución con aprobación expresa de tramos existentes.
- [x] Revisar en Blender las referencias compartidas de la cadena y capturar en el RVT las cotas, etiquetas, restricciones compatibles y acopladores actuales de los tramos que se sustituyen.
- [ ] Validar en Revit 2027 para Windows la regeneración al modificar el anfitrión, la reconstrucción parcial, los cortes mixtos y el deshacer del lote. Ampliar las reglas de terceros y las secciones de trayectoria complejas.
- [x] Respaldar las anotaciones directas de acopladores con las barras conectadas y revisar el tipo y las referencias antes de reconstruirlas.
- [x] Guardar con las barras las RFA recuperables de acopladores y la orientación por posición de los conjuntos libres doblados. Conservar las clases IFC de barras y acopladores y el conjunto de propiedades `Lumora_Revit` al pasar por Blender.
- [ ] Probar en Revit 2027 para Windows la purga de un tipo, la purga de la familia completa y las posiciones invertidas con dos tipos distintos. Revisar individualmente uniones que requieran dividir el conjunto.
- [ ] Validar en Revit 2027 para Windows una cota bloqueada y una etiqueta sobre el mismo acoplador, también con varias posiciones y con solo un extremo.
- [ ] Validar en Revit 2027 la restauración de un conjunto de barras con su anfitrión, la cota superior e inferior y la etiqueta de una cara pintada. Probar también las anotaciones compuestas que sobreviven parcialmente.
- [ ] Validar en un RVT la creación de cotas curvas, la ampliación de una etiqueta superviviente y la recuperación de un bloqueo tras eliminar su vista.
- [ ] Probar en Revit 2027 con una familia propia y una etiqueta purgadas. Confirmar fórmulas internas, planos de referencia, cotas encadenadas y bloqueadas, igualdad, parámetros globales, alineaciones y directrices. Contrastar con la vista original y verificar que un conflicto revierte el lote.
- [ ] Validar en Revit la recreación de una ventana con y sin su muro, una viga, una válvula, un codo y una derivación con sus tramos. Repetir con otro tipo, conector ocupado y revisión incompatible. Verificar reversión completa, nuevo ID físico, mismo ID Lumora y ausencia de duplicados.
- [ ] **Siguiente validación en Revit 2027.** Revisar las bajas en un proyecto con anotaciones, dependencias y conexiones MEP. Verificar que una baja con efectos fuera del lote revierte toda la operación. Repetir los cortes con un RVT local y otro de Autodesk Docs, incluyendo un reinicio con el archivo de Blender guardado. Comprobar los dos sentidos en una selección y una vista completa. Contrastar los mismos puntos de control, niveles, anfitriones, puertos, materiales y parámetros antes y después. Registrar consumo de memoria, disco y tiempo.
- [ ] Integrar el identificador permanente de proyecto, modelo, elemento y revisión de Lumora. Distinguir copias de un mismo RVT, ramas y modelos vinculados. Verificar origen compartido, norte real y georreferenciación contra tres puntos de control.
- [ ] Conservar decisiones de una revisión pendiente al cerrar ambos programas. Sincronizar el historial en Lumora, gestionar edición simultánea entre usuarios y ampliar la cobertura a restricciones de generadores de barras libres, familias basadas en caras y tipos de sistema purgados. Incorporar pausa voluntaria y progreso sin bloquear la interfaz.
- [ ] Validar proyección en caras curvas, recursos procedurales, pinturas y asignaciones por tipo. Ampliar la cobertura de parámetros de instancia y tipo a referencias y fórmulas compatibles. Comprobar el lote de valores de 0.142 en un proyecto real. Verificar las restricciones nativas de cada familia. Conectar la cuantificación y las actividades con Presupuestos y Planificación.

### Fase 2 · AutoCAD

**Base disponible.** Lectura de planos y bloques, modelado asistido en Blender, actualización de vanos y ajuste de recorridos MEP.

- [ ] Adoptar el transporte reanudable de la fase 1. Asociar identificador de dibujo, referencia externa, bloque dinámico, entidad y revisión a los objetos de Blender.
- [ ] Reconocer con IA muros, puertas, ventanas, ejes, columnas, vigas, tuberías, ductos y circuitos por planta. Mostrar confianza y solicitar revisión de clasificaciones ambiguas.
- [ ] Comparar revisiones de un DWG, aprobar cambios por planta o disciplina y proteger las ediciones manuales. Conservar unidades, coordenadas, visibilidad de bloques, perforaciones y conectividad.
- [ ] **Prueba de aceptación.** Mover un vano y un accesorio y retirar una entidad en la segunda versión de la planta. Verificar que las piezas aceptadas cambian una sola vez, que se conservan las demás y que los metrajes coinciden en Lumora.

### Fase 3 · ETABS

**Base disponible.** [Complemento experimental de ETABS 22](../structures/README.md) e intercambio de barras. El cálculo dentro de Blender y la ruta openBIM se mantienen.

- [ ] Ampliar el intercambio a nudos, apoyos, liberaciones, diafragmas, muros, losas y masas. Conservar secciones, materiales, ejes locales, excentricidades, cargas y combinaciones.
- [ ] Contrastar Blender, ETABS y OpenSees con un caso común. Acordar unidades, signos, hipótesis sísmicas y tolerancias por proyecto. Comparar reacciones, desplazamientos, derivas, períodos y esfuerzos por elemento y combinación.
- [ ] **Prueba de aceptación.** Registrar versiones de los motores, archivos de entrada y resultado, máximos y divergencias en Lumora. Exigir revisión del especialista ante discrepancias antes de emitir planos o memorias.
- [ ] Verificar el flujo con licencia propia de la empresa y el servicio de cálculo con especialista según las condiciones de licencia aplicables.

### Fase 4 · Tekla

**Base disponible.** [Complemento experimental de Tekla Structures 2025](../structures/README.md) e intercambio de elementos estructurales.

- [ ] Conservar GUID, perfiles, materiales, orientación, fases y numeración de piezas y conjuntos en los dos sentidos. Proteger cambios de taller al actualizar Blender.
- [ ] Completar placas, cartelas, pernos, anclajes, soldaduras, cortes y armaduras con diámetros, ganchos y empalmes. Revisar interferencias y tolerancias de fabricación.
- [ ] Generar despieces, pesos, cantidades y planos de taller por revisión. Vincularlos a compras, montaje, inspecciones y actividades de Lumora.
- [ ] **Prueba de aceptación.** Modificar una conexión en un pórtico de referencia y verificar que se mantiene la numeración de piezas sin cambios. Conciliar cantidades por conjunto entre Tekla, Blender y Presupuestos.

### Civil 3D

**Civil 3D ↔ Revit ← Blender → Lumora · pendiente**

El conector de Civil 3D y los nodos de Dynamo ya permiten consultar alineamientos, superficies y cantidades de movimiento de tierras. El intercambio coordinado entre las cuatro aplicaciones requiere estas comprobaciones.

- **Civil 3D ↔ Revit.** Coordinar terreno existente y propuesto, ejes, progresivas, perfiles, corredores y redes con la implantación del edificio. Devolver referencias y cambios aprobados con sus identificadores de origen. Revisar qué geometría puede seguir siendo nativa y qué necesita una representación de intercambio, por ejemplo LandXML o IFC 4.3.
- **Blender → Revit.** Reutilizar el protocolo de la fase 1. Aplicar la transformación de la obra una sola vez y revisar diferencias de cota y orientación antes de aceptar la actualización.
- **Blender → Lumora.** Publicar la revisión coordinada y enlazar sus cantidades con Presupuestos, Planificación y Actividades. Mostrar excavaciones y obras temporales en capas auxiliares. Evitar medir dos veces corte o relleno al recibir tanto las superficies de Civil 3D como su representación BIM.
- **Piloto.** Configurar sistema de referencia, datum horizontal y vertical, unidades, norte, origen local y tolerancias del proyecto. Contrastar tres puntos de control no colineales y una cota conocida. Modificar un tramo del terreno, revisar el cambio de volumen y verificar que se conserva el edificio, el historial y los vínculos con las mediciones.

## Entrega 0.128

- En el editor de familias de Revit abre tu RFA y pulsa **Lumora → Datos y licencia de familia**. Confirma los parámetros faltantes y completa **Fabricante**, **Derecho de Autor** y **Tipo de Licencia** en **Tipos de familia**. Guarda y vuelve a cargar la familia. Se conservan las definiciones y valores existentes. Una licencia vacía queda pendiente de revisión.
- La exportación IFC de **Lumora en Revit** agrega el conjunto de propiedades `Lumora_Revit` a las instancias reconocidas por su GlobalId. Contiene `Categoria`, `Familia`, `Tipo`, `Fabricante`, `Derecho de Autor` y `Tipo de Licencia`. Los nombres de la familia y del tipo proceden del modelo. Se respeta el idioma del valor de categoría. Los vínculos, los elementos descompuestos y las identidades ambiguas requieren revisión. La orden de exportación propia de Autodesk sigue su configuración habitual.
- Para el recorrido por Blender, instala ambos complementos y actualiza las piezas desde Revit una vez. En un IFC nuevo, los dos exportadores de Lumora emplean las mismas identidades del proyecto, edificio, niveles y objetos. Las copias reciben otra identidad. Guarda el .blend tras exportar para conservar los identificadores generados. Al actualizar una copia de un IFC con Bonsai se respetan los objetos existentes del IFC. Un nivel local renombrado recibe otra clave de nivel.
- El GLB del modelo lleva `Lumora.IfcProject` en la escena y `GlobalId`, `lumoraClass`, `lumoraLevel` y los campos `Lumora_Revit.*` en cada nodo aplicable. Los GLB de selección destinados a publicar familias mantienen la exclusión de datos privados del proyecto. La licencia comercial de la biblioteca se asigna por separado.
- Para probarlo ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_ifc_identity.py`. Comprueba en un RVT de prueba una familia propia con dos tipos, exporta por Lumora, abre el IFC en Modelos BIM y compara los seis campos con Revit. Repite tras mover la instancia y tras duplicarla. El objeto movido debe conservar su identidad y el duplicado debe ser distinto.

## Trabajo pendiente por aplicación

| Destino | Base disponible | Siguiente comprobación de extremo a extremo |
| --- | --- | --- |
| LumoraCloud y Actividades | Archivos, contexto, proyectos y permisos de grupos | Registrar una entrega con sus originales y derivados. Abrir la misma revisión desde la actividad con cada rol permitido y comprobar que una revocación impide descargarla. |
| Modelos BIM | Lectura de IFC y GLB, consulta de propiedades | Resolver la selección por modelo y GlobalId en las dos representaciones. Conservar también las claves de Revit, IFC y Autodesk por revisión. |
| Presupuesto y Planificación | Flujos de modelo y cantidades | Vincular elemento, medición, rubro y tarea. Al mover una puerta conservar las asignaciones. Al dividir un tubo mostrar el origen y los nuevos tramos y codos. Revisar las cantidades antes de consolidar el cambio. |
| Interiorismo | Importación IFC/GLB, catálogo, permisos de uso, precio y condiciones | Insertar la representación compatible y registrar qué familia, tipo, versión y licencia usa cada instancia. Mantener los originales de autor bajo control de acceso. |
| Lumora Scene | Lectura de escenas GLB y herramientas IFC | Abrir la revisión y devolver una propuesta con su JSON, cámaras, animaciones y referencias. Para modelar plantas completas harán falta ejes, niveles, restricciones, vistas y láminas asociados a los elementos. |

## Prioridad para la biblioteca de familias

1. Una ficha privada del autor por familia, con versiones y tipos. Separar autor, titular de derechos, fabricante, editor, organización y participante que sube el archivo. Evitar inferir la autoría a partir del usuario que exporta.
2. Admitir RVT solo, RVT con IFC y GLB. Una familia cargable de Revit se edita como RFA. Conservar también ese original cuando esté disponible. Permitir generar un IFC por tipo desde una instancia aislada en una copia de trabajo y cargarlo junto al original. Mostrar y confirmar el contenido antes de publicar para evitar revelar el proyecto o elementos vinculados.
3. Verificar archivos, derechos de redistribución y términos antes de ofrecer la ficha. Reutilizar clasificación, visibilidad privada, acceso gratuito o de pago y adquisición existentes. Guardar precio, moneda, texto, versión de licencia y alcance autorizado por formato. Una compra de uso visual puede excluir los archivos fuente.
4. Guardar en Lumora la revisión origen, el identificador de archivo y la versión de cada representación. Las claves del modelo identifican ocurrencias, no pagos ni permisos. Autorizar en el servidor cada apertura, descarga e importación. Evitar enlaces permanentes a archivos privados.

## Cuantificación y creación de Mediciones en Presupuestos · pendiente

**Objetivo.** Desde Revit y desde Blender, elegir una selección, una vista o el modelo completo y abrir **Cuantificar en Lumora → Presupuestos → Mediciones**. El participante elige proyecto, presupuesto, capítulo y rubro de destino, revisa las filas propuestas y confirma cuáles crear o actualizar. La selección de un rubro o una medición debe enfocar sus piezas en Modelos BIM y en el conector de origen.

**Base disponible.** Presupuestos ya calcula, agrupa y recalcula filas con `BudgetTakeoff`, `BudgetMeasurement`, `measureElements` y `recalculateMeasurements`. El exportador de Blender con IfcOpenShell escribe superficie bruta y, cuando está disponible, volumen en `Qto_LumoraCantidades`. Para acero ya se puede [crear la medición desde el IFC en Modelos BIM](sincronizacion-revit.md#del-modelo-al-plano-de-corte-y-al-apu). Falta conectar directamente ambos programas al flujo general de creación y revisión de mediciones en Lumora.

| Origen | Información y controles previstos |
| --- | --- |
| Revit | Leer cantidades nativas, cómputos por material y parámetros de ejemplar y tipo. Conservar documento, UniqueId, GlobalId IFC cuando exista, fase, categoría, familia, tipo y nivel. Convertir las unidades internas con la API de Revit. Distinguir instancias de vínculos repetidos. |
| Blender con Bonsai | Leer cantidades IFC y sus unidades, reglas del proyecto, tipo, contenedor espacial y GlobalId. Presentar por separado los valores del IFC y los obtenidos al recalcular la geometría. |
| Blender sin Bonsai | Medir la geometría evaluada con modificadores, transformaciones y unidades de escena. Identificar instancias y material. Señalar mallas abiertas o medidas ambiguas y dejar en revisión los volúmenes sin respaldo. |

1. Aplicar las reglas de metrado del BEP y del rubro. Admitir unidades, longitudes, superficies, volúmenes y masa cuando exista densidad o peso unitario documentado. Distinguir magnitudes brutas, netas y descuentos por vanos. Una superficie total de malla puede incluir caras que no corresponden al rubro.
2. Previsualizar por elemento la descripción, unidad original y de destino, propiedad o fórmula, cantidad y parcial. Permitir cantidad directa o número × largo × ancho × alto. Agrupar por nivel, zona, clase, familia, tipo y material. Vincular al rubro y a su APU sin modificar precios automáticamente.
3. Resolver en Lumora la identidad entre revisiones y formatos. Reutilizar la misma línea lógica por presupuesto, rubro, modelo de origen, ocurrencia, regla y partida parcial. Registrar la revisión y el envío por separado. No sumar de nuevo una puerta recibida desde Revit, Blender y su IFC. Una misma puerta puede participar en varios rubros. Pedir revisión si no hay equivalencia segura o se divide una pieza.
4. Mostrar altas, cambios, bajas y diferencias con el total aprobado. Preservar filas manuales, descuentos y líneas de otros modelos. Validar permisos, unidades y revisión en el servidor antes de confirmar. Registrar actividad, autor, participantes, fuente, regla, valores anterior y nuevo y vínculo a la medición. Proponer la actualización de cantidades en Planificación sin sobrescribir la línea base ni el avance ejecutado.

**Prueba de aceptación.** Enviar un muro de 5 × 3 m con una puerta de 1 × 2 m. Para un rubro de enlucido de una cara con deducción completa, comprobar 15 m² brutos, 2 m² de descuento y 13 m² netos. Para carpintería contar una puerta. Repetir desde Blender sin duplicar las filas. Ampliar el vano a 1,20 × 2 m y mostrar 12,60 m² netos como propuesta. Conservar el valor anterior hasta la aprobación y verificar la trazabilidad desde Presupuestos, Modelos BIM, Planificación y Actividades.

## Capas de Mediciones en los visores web

**Regla de separación.** Lumora conserva el dibujo y la medición en una capa del presupuesto vinculada a la revisión del modelo. Cada aplicación web autorizada compone la capa sobre la vista al abrirla. Activar, ocultar, editar o borrar el dibujo deja intactos el archivo de origen, la geometría BIM, sus propiedades, sus identificadores y las cantidades nativas. Al exportar o sincronizar el modelo, excluir la capa de IFC, RVT, GLB, escenas de autor y derivados de Autodesk. Mantener la acción explícita de enviar una copia a Blender separada de la visualización web.

### Primera entrega web

1. Guarda el presupuesto y vincula un modelo IFC de LumoraCloud o una vista 3D de Autodesk al rubro. En **Mediciones**, abre el visor de la partida y pulsa **Mediciones → Dibujar o guardar una capa**.
2. Para un volumen libre elige **Sin anfitrión**. Ajusta el centro de la base y la cota en metros. Traza las dos esquinas sobre el plano de esa cota o introduce largo, fondo, alto y giro. Para una referencia BIM selecciona una pieza en el visor, elige **Elemento BIM** y comprueba la posición propuesta en la base de la pieza. La referencia queda ligada a la revisión leída.
3. Para publicar encofrados y otros sistemas calculados usa **Obra temporal → Ver en el modelo**. Elige **Obra temporal visible** en el panel del visor. Los sólidos publicados son una instantánea. Al mostrar la capa en otro equipo no se ejecuta un nuevo cálculo.
4. Revisa el nombre, el alcance de la carpeta y las dimensiones. **Guardar capa** crea un archivo de datos independiente en la carpeta de documentos autorizada de LumoraCloud. En los volúmenes manuales puedes añadir una fila para unidades compatibles, según el largo, la base, el volumen o el conteo. Confirma el total y guarda también el presupuesto. Ver u ocultar una capa nunca añade filas.
5. Abre el mismo archivo en el mismo ámbito de LumoraCloud. En Modelos BIM, Presupuestos, Planificación, Planillas e Interiorismo usa **Mediciones** en los visores compatibles. En Lumora Scene importa el IFC o GLB desde **Modelos de Lumora** y abre **Mediciones** para el último modelo importado. Autodesk usa el identificador de conexión y nodo de la vista 3D. Elige capas, ajusta la opacidad y actualiza para volver a consultar permisos.

El formato `lumora.measurement/1` conserva referencias, rótulo y sólidos, sin precios, APU ni archivos fuente. Para archivos se comprueban el identificador y la huella SHA-256 del contenido. Para Autodesk se comprueba el nodo y la versión cuando está disponible. Se exige coincidencia de unidades y eje vertical. Una representación distinta, como un GLB derivado de un IFC, requiere un enlace de equivalencia antes de reutilizar automáticamente las capas. El control de acceso es el de los archivos de la carpeta. Usar nombres sin datos reservados.

Límites iniciales de lectura por vista de 4 MB por archivo y 5.000 sólidos acumulados. La aplicación permite consultar más páginas del catálogo. La selección de anfitrión fija la posición inicial. Quedan pendientes la regeneración ante cambios del anfitrión, la edición colaborativa, el tratamiento de conflictos, los roles específicos de capas, el enlace inverso desde el dibujo a la medición y el registro completo en Actividades. Hay que ensayar los permisos y las coordenadas del proyecto real antes de publicar entregables.

### Siguientes mejoras

| Tipo de rubro | Referencia espacial y comportamiento previsto |
| --- | --- |
| Independiente, sin elemento BIM | Permitir medir sin asociar una pieza ficticia. Dibujar por punto, línea, polígono, volumen o familia, con posición, nivel, orientación, cotas y unidades del proyecto. Si solo hay una cantidad, ofrecer **Ubicar en la vista** y conservar la medición mientras siga sin ubicación. |
| Complementario a elementos reales | Referenciar una o varias piezas y, cuando proceda, sus caras. Para encofrados mostrar las superficies de contacto, aberturas, caras excluidas, paneles y repeticiones. El metrado del complemento se registra en su rubro. La columna o el muro conserva sus propias cantidades. |
| Obra de sitio o elementos colocados | Conservar contornos, ejes, separaciones, repeticiones y posiciones de bodegas, cercos, andamios, señalética y demás familias. Permitir definir el emplazamiento manualmente sin depender de la caja envolvente de un objeto. |

**Criterios de evolución de la capa.**

1. Guardar en LumoraCloud el identificador propio del dibujo, proyecto, presupuesto, rubro, fila de medición, modelo y revisión, referencias opcionales a anfitriones, coordenadas locales, transformación al proyecto, parámetros, regla, estilo y versión. Reconstruir la vista desde esos datos. Evitar que una malla auxiliar se mida de nuevo como un elemento BIM.
2. Mostrar la capa automáticamente al cuantificar el rubro en Presupuestos. Permitir dibujar, ajustar vértices y dimensiones, ajustar a caras y ejes, deshacer, duplicar y comparar el resultado antes de confirmar. Separar **Ocultar dibujo**, **Eliminar dibujo** y **Eliminar medición**. Cambiar solo la visibilidad nunca altera un total.
3. Reutilizar una capa con **Mostrar mediciones** en Modelos BIM (IFC, GLB y Autodesk), Planificación 4D, Planillas, Interiorismo y Lumora Scene. Filtrar por rubro, fecha, nivel, actividad y responsable. Permitir aislar, enfocar, ajustar transparencia y abrir la medición al pulsar el dibujo. Respetar permisos de edición y separar acceso visual de acceso a precios y costos.
4. Mantener la alineación con origen, unidades, ejes, georreferenciación y transformaciones de cada visor. Ante cambios de anfitrión proponer el ajuste y el nuevo metrado. Si desaparece o hay varias coincidencias, marcarlo para revisión y preservar la última posición aprobada. Los dibujos independientes conservan su emplazamiento. Registrar revisiones, autores, participantes y decisiones en Actividades.
5. Revisar los límites de lectura de la selección. Actualmente el panel recoge hasta 1.000 identificadores para consultar geometría y propiedades. Procesar selecciones grandes por lotes, informar faltantes y evitar aprobar un cálculo parcial como si estuviera completo.

**Casos reproducidos con el motor de Presupuestos.** Una bodega provisional de 4 × 6 m sin selección genera 24 m² y un sólido de vista previa centrado en el punto de interés de la cámara. Una columna de 0,40 × 0,40 × 3 m produce 4,80 m² de encofrado de madera con una representación auxiliar. Deben mantenerse separados el área medida, el número de representaciones visuales y las piezas de la lista de materiales.

**Prueba de aceptación.** Ubicar la bodega, guardar los dos rubros, cerrar la sesión y abrir la misma revisión desde otro equipo en los visores compatibles. Verificar 24 m² y 4,80 m² una sola vez, las ubicaciones, el filtro por rubro y el enlace desde cada dibujo a su medición. Ocultar, reactivar y retirar las capas. Confirmar que los archivos originales y el número de objetos BIM no cambiaron. Probar también un usuario sin acceso a precios y otro sin permiso para la capa.

## Planificación 4D con Blender y Bonsai · pendiente

**Prioridad 1. Editar el cronograma de Lumora junto al modelo de Blender.** Reutilizar el editor web de Planificación, su vista de modelo, los rubros, las mediciones y la simulación que ya existen en Lumora. Abrirlo desde el panel vinculado de Blender o en el navegador con el mismo contexto, proyecto, modelo y revisión. El vínculo local transmite la selección y el estado visual. El servidor de Lumora comprueba los permisos de cada operación y conserva el cronograma aprobado.

- Crear o editar una actividad a partir de la selección en Blender. Admitir EDT, fechas, duración, calendario, predecesoras, responsables, rubros, cantidades, avance y recursos. Permitir varias actividades sobre una pieza y asignaciones parciales sin duplicar el metrado.
- Seleccionar una actividad en la web para enfocar, aislar o colorear los elementos en Blender. Al seleccionar una pieza, mostrar sus mediciones y actividades. Simular el avance por fecha y restaurar visibilidad y materiales al salir.
- Resolver cada vínculo por proyecto, modelo, revisión y GlobalId, con una tabla de equivalencias para los identificadores locales del visor. No usar el nombre, el número de línea STEP o el índice de una malla como identificador entre revisiones. Mostrar piezas sin correspondencia, duplicadas, divididas o retiradas para revisión.
- Guardar cambios con versión de origen, autor, participantes, hora y clave de operación. Si otra persona modificó el cronograma, mostrar diferencias antes de confirmar. Separar la línea base aprobada de la programación actual y del avance ejecutado. Enviar cada cambio al registro de actividades con enlace a la revisión autorizada.

**Prioridad 2. Intercambio con Bonsai en IFC4.** Permitir preparar la secuencia en Bonsai, importarla como propuesta en Lumora y devolver una revisión aceptada al IFC activo. Conservar el IFC original y respetar las entidades y relaciones existentes al actualizar. Documentar las limitaciones de cada versión de Bonsai.

| Información | Representación IFC4 a contrastar en el piloto |
| --- | --- |
| Cronograma, estructura de tareas y fechas | IfcWorkSchedule, IfcTask, IfcRelAssignsToControl, IfcRelNests e IfcTaskTime |
| Dependencias, desfases y calendarios | IfcRelSequence, IfcLagTime e IfcWorkCalendar |
| Insumos y productos de una tarea | IfcRelAssignsToProcess para entradas e IfcRelAssignsToProduct para salidas |
| Costos, recursos y responsables | IfcCostItem, IfcConstructionResource e IfcRelAssignsToActor, según el BEP y los permisos |

**Prueba para aceptar ambos recorridos.** Vincular una puerta y dos muros a tareas con una dependencia y un rubro. Mover la puerta, volver a exportar, cambiar una fecha en Bonsai y registrar avance en Lumora con otro participante. Confirmar la revisión sin perder los vínculos ni duplicar cantidades. Verificar el historial, la apertura desde Actividades, el rechazo de escrituras sin autorización, los calendarios y el manejo de datos sin equivalente IFC. Conservar en Lumora los datos comerciales y personales que el BEP no autorice compartir.

## Criterio de cierre para futuros cambios

Cada flujo debe demostrar, con un proyecto y dos participantes de permisos distintos, que se puede guardar en Lumora, reabrir en el módulo compatible y localizar los mismos elementos. La actividad debe registrar actor, organización, participantes autorizados, fecha, aplicación de origen, revisión anterior y nueva, elementos afectados y decisión. Una repetición del mismo envío debe reutilizar la entrega. La revocación debe aplicarse incluso a enlaces anteriores.

Conforme al BEP de cada proyecto, definir coordenadas, unidades, nomenclatura, requisitos de información, responsables, formatos y tolerancias. Diferenciar el cambio local, la revisión compartida, la publicación autorizada y el archivo. Revisar las propuestas de IA y las incidencias de coordinación antes de emitir entregables. Estas son recomendaciones de implementación basadas en los capítulos de BEP, Nomenclatura y Norma BIM del material de BIM Forum Ecuador. Queda validar el cumplimiento contractual y normativo de cada proyecto.
