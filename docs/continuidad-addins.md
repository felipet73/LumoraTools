# Continuidad de add-ins y proyecto compartido

**[Plan vigente y pruebas por conector](plan-addins.md)**. Civil 3D (CIV-01 y 02), AutoCAD 3D (CAD3D-01 a 03) y AutoCAD 2D (CAD-01 y 02) se verifican por separado.

Entrega coordinada con [Lumora #131](https://github.com/felipet73/Lumora/pull/131) y [LumoraFrontEnd #207](https://github.com/felipet73/LumoraFrontEnd/pull/207). El documento `docs/traspaso-proyectos-de-terceros.md` de Lumora recoge la operación contractual y las pruebas del piloto. Esta guía se puede ejecutar por separado. La numeración continúa la del traspaso.

## 13 · Primer cambio compartido con Lumora

### Archivos de la empresa y publicación opcional

La empresa puede trabajar en Archivos desde su contexto, con o sin proyecto local. No necesita que la contratante tenga cuenta en Lumora. Cuando hay un proyecto compartido, el selector incorpora las revisiones que ese usuario puede consultar. El proyecto externo conserva su identificador y nunca se usa como `activeProjectId` local.

1. En **Modelos**, elegir la carpeta de Archivos o una revisión compartida. En **Abrir en Revit** se abre una copia editable de RVT o se convierte IFC en un RVT de trabajo. Un RVT colaborativo se desvincula de la central de origen. **Importar en Revit** sigue disponible para vincular. Guardar con Ctrl+S antes de enviar un RVT.
2. En **Abrir en Blender**, guardar antes los cambios y pasar a modo Objeto. BLEND se abre sin ejecutar scripts del archivo ni cargar su interfaz. Para GLB e IFC el complemento prepara una escena separada. IFC requiere Bonsai y cerrar cualquier proyecto IFC anterior.
3. Usar **Guardar revisión en Archivos** y una carpeta interna con permiso de carga. Se crea un archivo nuevo en el formato de entrada. El original se conserva. Se comprueban el documento activo y la sesión de edición. Si solo falla el registro del origen, **Reintentar registro** reutiliza el archivo guardado durante la sesión.
4. Con una relación vigente, usar **Publicar revisión en el proyecto** en la copia guardada o volver a seleccionarla en Modelos. Elegir un entregable habilitado, revisar el destino y confirmar. La publicación queda en el historial del entregable y en el Libro de Obra. Una base común superada exige revisar los cambios antes de volver a entregar. La copia interna sigue en Archivos.

Instalar el complemento de Blender 0.143 y el de Revit 2027 actualizados, aplicar la migración `1790021500000` y desplegar API y paneles correspondientes. `GET /works/model-revisions` consulta la generación desde el archivo autorizado. `POST /works/model-revisions` vincula archivo y origen. La exportación interna y el registro son dos peticiones. El registro guarda contexto, autor, versión y huellas de ambos extremos. La publicación usa `PUBLISH_DELIVERY` con control de versiones. Un vínculo no concede acceso a los archivos privados.

### Validación y pendientes

- Probar en Windows un RVT local y uno colaborativo, IFC con Bonsai y un BLEND con recursos empaquetados, primero sin contrato y luego con un entregable. Comprobar acceso de lectura, cambio de documento, permiso revocado, doble envío y dos empresas que parten de la misma revisión. El límite del transporte de modelos es 200 MiB.
- El intercambio IFC y GLB vuelve a exportar el modelo. Revisar las propiedades y los materiales de ese formato. Conservar aparte los originales nativos y empaquetar recursos externos antes de intercambiar un BLEND.
- **INT-01 · P0.** Falta decidir con el frente de proyectos la transferencia futura de información común cuando se incorpore la contratante, con selección, aprobación y conservación de versiones. No se trasladan archivos automáticamente. Pendientes la comparación de cambios por pieza dentro de este flujo y la recuperación del registro tras cerrar la sesión.

## 14 · Fase 1. Revit y Blender

Base de [LumoraTools #17](https://github.com/felipet73/LumoraTools/pull/17) (`e1e3f7b`) y [LumoraRevitAPI #31](https://github.com/felipet73/LumoraRevitAPI/pull/31) (`05a1646`). Blender 0.142 y Revit 2027. Ver [sincronización y pruebas](sincronizacion-revit.md).

### En código

- Identidad local por documento y pieza, envío en ambos sentidos, reanudación por bloques de 4 MiB, comprobación de huella y revisión antes de aplicar. Reutilizar `connector_resume.py`, `connector_sync.py`, `ConnectorTransfer.cs` y `ConnectorInbox<T>`. El resto de conectores mantiene sus protocolos.
- Comparación de cambios y bajas, decisiones individuales o por lote, origen compartido, norte real, coordenadas, UV, materiales PBR y propiedades. La ausencia en una selección parcial no implica eliminación.
- Herramientas para puertas, ventanas, cambio de anfitrión, actualización de vanos, vigas, columnas, conectores y ajuste de ramales, codos y derivaciones MEP. Los cambios incompatibles requieren revisión.
- Respaldos nativos de familias recuperables y tipos, cotas, etiquetas, restricciones, armaduras, generadores, cadenas parciales, empalmes y acopladores con referencias. La prueba de transporte y persistencia no demuestra la regeneración completa en un RVT real.

### Recuperación en LumoraTools #18 y LumoraRevitAPI #32

Con 0.150, Blender intenta reparar cada malla y Revit puede volver a triangular los conjuntos fallidos en tres niveles. El ensayo .NET con Blender verifica la cola de pendientes, el reenvío selectivo y la repetición de la revisión original con geometrías de prueba. La validación en Windows sigue abierta en REV-01. Incluir Snowdon Towers, seis pérgolas, una familia de detalle variable, una malla irrecuperable y un cambio de escena antes del reintento. Contrastar geometría, coordenadas, acabados, recuentos y pendientes por ID con el RVT.

### Orden de trabajo

- **REV-01 · P0 · Revit y Blender.** Probar en Windows 2027 con un RVT local y otro de Autodesk Docs, selección y vista de más de 5.000 piezas. Interrumpir bloque y confirmación, reiniciar, reabrir el archivo y repetir. **Cierre.** Cero duplicados y bajas falsas, tres puntos de control, norte, escala, materiales y propiedades coincidentes. Registrar tiempos, memoria y disco.
- **REV-02 · P1 · Revisión.** Persistir decisiones pendientes entre equipos. Separar ramas, copias y vínculos de un RVT. Ensayar modificaciones simultáneas, cambio de muro, válvula y derivación con puerto ocupado. **Cierre.** Cancelar conserva ambos modelos. Un conflicto fuera del lote impide una actualización parcial inadvertida.
- **REV-03 · P1 · Nativos.** Probar purga de familia y tipo, anotaciones en acopladores, restricciones sin vista, barras libres y cadenas mixtas. **Cierre.** Comparar tipos, fórmulas, cotas, etiquetas, anfitrión y puertos, verificar deshacer y listar excepciones de generadores externos. Distinguir restauración nativa de una representación de malla.

## 15 · Fase 2. AutoCAD y coordinación con Civil 3D

### AutoCAD a Revit y Blender

El paquete CAD–BIM `.lcbx` y su manifiesto `.json` pasan por el mismo lector en ambos paneles. Se comprueban esquema, unidades, referencias y, en LCBX, contenido y huellas del paquete. En **Modelos** de Revit, guardar el proyecto activo y usar **Plano desde Archivos** para revisar tipos y equivalencias en el diálogo nativo. El flujo de entrega contractual conserva su recibo independiente.

En **Plano AutoCAD** de Blender se puede abrir un archivo local o elegirlo en Archivos. Se conservan los identificadores de dibujo, revisión, entidad y anfitrión, las referencias de AutoCAD, planta y transformación en metros. Los muros se agrupan por sección y nivel. Revisar espesores y desfases de losa porque el manifiesto solo contiene su perímetro. El formato `.lumora-plan.json` de `LUMORABLENDER` conserva su flujo propio para geometría, bloques y MEP. El lector común admite hasta dos niveles y 2.000 elementos por manifiesto. AutoCAD sigue leyendo el DWG. Los dos paneles pueden interpretar su JSON de entidades con el mismo asistente opcional de IA.

#### Revisar el mismo dibujo en ambas aplicaciones

1. Ejecutar **LUMORABLENDER** en AutoCAD para extraer un dibujo guardado. Usar el mismo DWG y conservar los identificadores al editar. Abrir el JSON local o desde Archivos de empresa en **Plano AutoCAD** de Blender 0.145.0 o **Modelos → De AutoCAD a Revit** con el panel actualizado. La entrega al propietario es independiente.
2. Indicar una revisión positiva creciente para el JSON. El manifiesto y LCBX ya traen la suya. La IA recibe hasta 40 resúmenes de grupos por llamada con nombres de capa, bloque y parámetros, dimensiones, recuentos, geometría agregada e instrucciones. Revisar las propuestas y la confianza. El panel conserva las reglas manuales durante el análisis y omite los grupos de baja confianza. Confirmar medidas, unidades y si el punto del bloque es central. Las medidas dinámicas y los pares de líneas se pueden desactivar.
3. En Blender pulsar **Comparar en Blender**. Elegir altas y actualizaciones por filtro o conjunto conectado. Los vanos se revisan junto con sus muros. Una planta anterior intacta puede registrarse al abrir el JSON original con las mismas opciones. Guardar el .blend tras aplicar. La referencia de comparación se guarda en la escena, con el origen inicial, la escala de unidades, los identificadores del dibujo y las huellas de cada elemento. Si el modelo cambia durante la comparación se requiere comparar de nuevo.
4. En Revit confirmar las medidas, elegir niveles y tipos nativos compatibles en la vista previa y revisar la correspondencia. Los muros rectos, suelos de contorno simple y vanos con anfitrión inequívoco pasan al flujo nativo. Usar **Mover vanos seleccionados** para desplazamientos sobre el mismo muro y **Crear solo altas independientes** para conjuntos nuevos sin dependencia de los modificados. Volver a comparar después de cada operación. Las entregas con recibo contractual conservan el flujo anterior.
5. Probar con [R1](planta-r1.lumora-plan.json) y [R2](planta-r2.lumora-plan.json) indicando 1 y 2 respectivamente, sin IA y con emparejamiento activo. En R1 se esperan dos muros de 15 cm y una puerta de 90 × 210 cm. Mover localmente el muro D y guardar. En R2 verificar que D se conserva, la puerta C cambia su centro de 1,50 a 3,00 m y solo se añade el muro E. En Revit aplicar el desplazamiento y el alta en dos comparaciones. Repetir R2 para verificar que las altas no vuelven a ofrecerse.

#### Revisión de la planta en Blender · 0.157.0

Después de aceptar una revisión CAD, abrir **Guía IA → Planta** en Blender para armar anfitriones. En las siguientes revisiones se muestra la cantidad de barras antes y después. El cambio de geometría y las curvas del armado se confirman juntos. La revisión comprueba grupos completos, diámetros, trayectorias, recubrimientos y parámetros guardados. Si el anfitrión está editado, hay cambios manuales en barras, faltan grupos o la sección es incompatible, se conserva la pieza y se pueden actualizar los grupos independientes. No se recalculan cargas, nudos, interferencias entre anfitriones ni armados MEF. Validar el diseño con el responsable estructural.

`tests/check_blender_cad_geometry.py` prueba cambio de sección, altura y planta, viga girada, losa, zapata, edición manual, reenvío y reversión ante un fallo. Retomar CAD-01 y CAD-02 con dos revisiones de un DWG real, referencias anidadas y varios niveles. Quedan la migración de armados especiales y MEF, la persistencia de decisiones pendientes entre sesiones y la coordinación constructiva de encuentros. Mantener REV-01 como validación en Windows con modelos reales.

#### Plantas de AutoCAD · 0.152.0

Exportar de nuevo con LUMORABLENDER al recargar la referencia. En el panel elegir la planta o el conjunto, revisar ambientes y ejes, mantener vacío el nivel manual para respetar los nombres detectados y comparar con una revisión mayor del mismo dibujo. Mantener el origen de trabajo. Los ambientes se representan con volúmenes de alambre editables, área en m² y etiqueta. Los ejes rectos también se ocultan del render. Las cotas de los puntos siguen en metros.

Al aplicar se conservan el objeto, sus materiales y los metadatos propios. Revisar juntos anfitrión y vano, o los tramos conectados. Un cambio local de posición, malla, nivel o datos CAD protege la pieza. La ausencia en una planta filtrada o referencia descargada no ordena borrar. Verificar manualmente entidades recreadas con otros identificadores y trazados con modificadores o enrutamiento activo.

#### Referencias externas y estados dinámicos · 0.151.0

1. En AutoCAD 2027, carga los DWG referenciados y ejecuta **LUMORABLENDER**. Sin selección se recorre el espacio modelo. Al seleccionar una inserción Xref se incluyen sus entidades visibles compatibles. Las referencias descargadas, anidadas en ciclo, recortadas, con transformación no compatible o más allá de ocho niveles pueden quedar fuera. Revisa el contador antes de interpretar ausencias. Una superposición anidada se omite.
2. Abre el mismo plano en **Plano AutoCAD** de Blender y **Modelos → De AutoCAD a Revit**. Verifica nombres de Xref y cadenas de inserción en el selector, activa medidas dinámicas y emparejamiento, pulsa **Reconocer con IA** y confirma las reglas. La IA recibe por grupo indicios de disciplina, clase del estado y reflexión, nombres de capas, bloques y parámetros y medidas agregadas. Las rutas, nombres de archivo de las Xref, valores de atributos, valores literales de estado y puntos quedan fuera de esos perfiles. Sin IA puedes revisar y ajustar las mismas reglas.
3. Compara [R1](xrefs-r1.lumora-plan.json) y [R2](xrefs-r2.lumora-plan.json). El mismo bloque A01 representa una puerta y una ventana en dos inserciones del mismo dibujo. La segunda está anidada, girada y reflejada. En R1 se esperan cuatro muros y dos vanos. Edita localmente un muro independiente. R2 desplaza la puerta y agrega un muro. Repite R2 y comprueba que conserva la edición local y las siete identidades. Revisa en Blender las propiedades `CAD.Xref.Instance`, `CAD.Xref.Name` y `CAD.Xref.Handles`.
4. Las claves dependen de la cadena de inserciones y el identificador original de la entidad. Mover o renombrar una referencia conserva esas claves. Reinsertar, explotar o sustituir un DWG puede cambiar o reutilizar identificadores. Revisa coincidencias, bajas y conflictos antes de aceptar. Los vanos buscan el anfitrión en su propia inserción. Las redes se comprueban en coordenadas transformadas. Se mantienen los límites de entidades, niveles y familias de cada destino. Los cambios de muro, giro o tipo incompatibles requieren revisión.

#### Reconocimiento sin nombres de capas · 0.145.0

Con **LUMORABLENDER** exporta líneas, polilíneas y bloques en metros. Usa **Reconocer con IA** para contrastar las formas con las instrucciones del proyecto. La vista previa destaca cada grupo. Una sección rectangular compacta repetida sugiere una columna. Un eje o contorno alargado entre apoyos sugiere una viga. Una serie regular de 5 a 30 líneas transversales sugiere un tramo recto de escalera. Confirma ancho, desnivel y sentido de subida. En Blender el último peldaño tiene un remate de 3 cm. El descanso se modela aparte.

Los extremos comunes, derivaciones y giros identifican redes posibles. Se excluyen los cruces sin extremo común y los que están a diferente cota. Confirma la especialidad, la sección y el desfase. Un trazado sin evidencia de servicio aparece como **Red por confirmar**. Se puede indicar a la IA, por ejemplo, «La red con una derivación es de agua fría de 50 mm, eje a 0,25 m». Los nombres genéricos de bloques se pueden suplir con dimensiones dinámicas o puertos exportados. Un punto de inserción aislado es insuficiente para recuperar el contenido interno del bloque.

Prueba reproducible con [el plano de capa 0](geometria-capa-0.lumora-plan.json). Sin IA, elige **IfcPipeSegment** para la red, confirma un diámetro de 0,05 m y deja el resto de las propuestas geométricas. Hay cuatro columnas, dos vigas, una escalera recta de 16 contrahuellas con 2,72 m de desnivel y cuatro tramos. Repite la revisión para comprobar que no se ofrecen altas duplicadas.

- Blender genera mallas editables con clase IFC y referencias a los trazos. **Invertir sentido de subida** conserva la identidad del tramo. Las piezas agrupadas retienen todos los identificadores de AutoCAD.
- Revit separa **Revisar estructura, escaleras y MEP** del lote arquitectónico. Elige el nivel correspondiente a Z = 0 y los tipos cargados para cada sección. Las familias seleccionadas definen las dimensiones finales. La creación de niveles de apoyo es opcional. Las redes se crean con tipos y sistemas elegidos en Revit. Las uniones dependen de las reglas de enrutamiento y accesorios cargados. Las propuestas de cable se representan por tubos eléctricos o bandejas, según la elección. El registro en el RVT protege los elementos ya creados y las bajas locales. Los cambios posteriores de estos nuevos tipos quedan para revisión manual.

#### Límites y pendientes

La referencia de cambios es independiente en cada modelo. El JSON de entidades de AutoCAD lleva el identificador del DWG y sus handles. Si se explota, se redibuja o se copia el dibujo con otros identificadores, comprobar manualmente la correspondencia. Mantener el mismo formato de intercambio entre revisiones. Las ausencias y conflictos se conservan para revisión. Una exportación parcial no acredita una baja. En Blender quedan protegidas las mallas con UV editadas, modificadores, datos compartidos o rutas automáticas. En Revit siguen pendientes el movimiento general de muros, la reasignación automática de anfitrión y tipos, actualización incremental de redes y estructura, escaleras curvas y con descansos, más tipos simultáneos para arquitectura y nuevos comprobantes para movimientos. Validar con AutoCAD, Revit 2027 y el proveedor IA configurado en Windows antes de un piloto de producción.

La base de [LumoraAutoCADAPI #53](https://github.com/felipet73/LumoraAutoCADAPI/pull/53) (`c0d3223`, fusionado) incluye lectura del DWG, bloques dinámicos, atributos, revisión de candidatos y entrega CAD–BIM. Hay herramientas para enriquecer una copia y trabajar con paquetes `.lcbx`. Blender dispone de generación de plantas, vanos, continuidad MEP, accesorios, rutas, interferencias y herramientas de cálculo hidráulico.

El objetivo comercial es convertir planos 2D en una planta editable y poder recibir otra revisión sin perder correcciones. Distinguir entidades observadas, inferencias de IA y decisiones aprobadas. Mostrar origen, unidad y confianza de cada propiedad, especialmente cargas, resistencia y presión admisible. Revisar cada dato de cálculo con el especialista.

- **CAD-01 · P1 · AutoCAD y Blender.** Persistir modelo, espacio, referencia externa, bloque, entidad, planta y revisión. Comparar dos DWG con bloques renombrados, atributos, cambios de visibilidad y unidades. **Cierre.** Al desplazar un vano y un accesorio y eliminar una entidad solo se aplican cambios aceptados. Mantener ediciones manuales, perforaciones, conectividad y metrajes.
- **CAD-02 · P1 · Reconocimiento.** Completar clasificación asistida de muros, ejes, columnas, vigas, redes sanitarias, ductos y circuitos eléctricos. **Cierre.** Dos plantas con escalas y convenciones distintas muestran ambigüedades, admiten corrección por lote y publican propuestas revisables. No inferir que un cruce en planta es una conexión física.

### Civil 3D, frente transversal

En LumoraTools, [Civil 3D 2027](../civil3d/README.md) ofrece panel WebView2, lectura de alineamientos y superficies, cantidades y exportación LandXML 1.2 a Archivos. Los alineamientos se muestrean por progresiva. La equivalencia paramétrica de una curva reconstruida requiere verificación.

- **CIV-01 · P1 · Civil 3D, Revit, Blender y Lumora.** Coordinar terreno existente y propuesto, datum vertical, sistema de coordenadas, unidades, norte y tres hitos. Definir tolerancias por proyecto y documentar si cada intercambio usa geometría nativa, LandXML o IFC 4.3. **Cierre.** Repetir dos revisiones en ambos sentidos sin aplicar dos veces la transformación. Comparar cotas, progresivas, corte y relleno, justificar diferencias y enlazar la revisión en Lumora.
- **CIV-02 · P2 · Infraestructura.** Ampliar a perfiles, corredores y redes. **Cierre.** Un cambio de rasante conserva el origen y presenta el efecto en implantación, interferencias y cantidades antes de aceptar.

## 16 · Fases 3 y 4. ETABS y Tekla

La [guía de complementos estructurales](../structures/README.md) distingue el vínculo local de la importación JSON. Hay adaptadores experimentales para ETABS 22 y Tekla Structures 2025. Conservar el cálculo dentro de Blender y el intercambio openBIM junto a los formatos comerciales.

### Base y límites

El vínculo local compara hasta 500 barras seleccionadas. Permite devolver traslaciones y cambios de longitud compatibles, sin giro. Cuenta con asignaciones parciales de perfiles, materiales, cargas uniformes, combinaciones compatibles y lectura de esfuerzos por estación. La clave actual usa la aplicación, una huella de ruta y GUID. Cambiar de ruta puede crear otra identidad. No hay una transacción común entre aplicaciones.

El JSON de intercambio admite hasta 5.000 barras y 8 MiB. El retorno de selección permite localizar las originales. En Tekla las combinaciones guardadas como referencia de proyecto no cambian el cálculo. Los resultados dependen de un análisis disponible en origen. Conservar ausencias como datos faltantes, sin convertirlas a cero.

- **ETA-01 · P1 · Cálculo.** Preparar un pórtico y un edificio de referencia. Homologar nudos, apoyos, liberaciones, masas, diafragmas, muros, losas, ejes, excentricidades, cargas y combinaciones. **Cierre.** Comparar Blender, ETABS y OpenSees por caso y estación, con signos, unidades, reacciones, desplazamientos, derivas, períodos y esfuerzos. Documentar tolerancias, divergencias y revisión profesional.
- **ETA-02 · P1 · Servicio y licencias.** Verificar condiciones comerciales actuales para licencia propia o cálculo a cargo de un especialista contratado por Lumora. Mantener SAP2000 en el alcance de interoperabilidad. **Cierre.** Identificar responsable, versión autorizada, evidencia y entregables de cada encargo antes de ofertar un servicio.
- **TEK-01 · P1 · Taller.** Conservar GUID, fases, orientación, marcas y numeración. Completar placas, pernos, cartelas, soldaduras, recortes, anclajes y armaduras. **Cierre.** Cambiar una conexión sin renumerar piezas intactas. Comparar pesos, cantidades, interferencias y planos de taller con Blender y Presupuestos.

### Reserva de ingeniería

El ejemplo de [acero espacial](acero-espacial.md) mantiene **cuatro apoyos pendientes y doce controles históricos**. El prediseño y la optimización de nervios necesitan ensayos cíclicos representativos, geotecnia, comprobación de fabricación y revisión bajo las ediciones aplicables de NEC, AISC y ACI. Mantener esas salvedades al intercambiar resultados. El ejemplo no acredita una conexión precalificada ni un permiso municipal.

## 17 · Entregables BIM y continuidad web

### En código

El exportador IFC de Lumora en Revit incorpora `Lumora_Revit` para instancias inequívocas, con `Categoria`, `Familia`, `Tipo`, `Fabricante`, `Derecho de Autor` y `Tipo de Licencia`. `Lumora_Instancia` y `Lumora_Tipo` separan parámetros de usuario. Se transfieren valores. Verificar por separado fórmulas y referencias nativas. Modelos BIM permite filtrar, cuantificar y preparar lotes de parámetros con unidades. Guardar el lote antes de cerrar la sesión.

Las capas `lumora.measurement/1` guardan dibujos de medición aparte del original con o sin anfitrión. Los visores compatibles de Presupuestos, Modelos BIM, Planificación, Planillas, Interiorismo y [Lumora Scene #17](https://github.com/felipet73/LumoraSceneEditor/pull/17) tienen integración de consulta. La versión inicial admite 4 MB por archivo y 5.000 sólidos acumulados por vista. Visibilidad y acceso a costos se deben comprobar por separado.

### Pendiente transversal

- **BIM-01 · P1 · Mediciones.** Ampliar cuantificación directa desde Revit y Blender a más disciplinas, asociar piezas a varios rubros, comparar cambios de anfitrión y abrir la medición desde el dibujo. **Cierre.** Validar bodega independiente de 4 × 6 m y encofrado lateral de columna de 0,40 × 0,40 × 3 m. Obtener 24 m² y 4,80 m² una vez, sin alterar los objetos del modelo.
- **BIM-02 · P1 · Familias.** Completar ficha privada por defecto, clasificación, titular, fabricante, licencia y opción de publicar gratis o con precio. Conservar RVT, RFA cuando proceda, IFC por tipo y GLB. **Cierre.** Una familia propia de dos tipos llega a Interiorismo con versión y licencia verificables, sin exponer el proyecto de origen.
- **BIM-03 · P1 · Planificación 4D.** Integrar el editor web y la selección en Blender. Evaluar intercambio de tareas IFC con Bonsai. **Cierre.** Actualizar la actividad aprobada y reproducir el corte sin duplicar cronogramas ni sobreescribir la línea base.
- **BIM-04 · P2 · Escenas y Autodesk.** Probar apertura y retorno de versiones en Autodesk Docs, derivados SVF2, IFC y GLB, originales `.blend` y JSON, recursos, recorridos y conflictos. **Cierre.** Una edición conserva trazabilidad y animaciones del original. Validar permisos también sobre mapas, capas, miniaturas y enlaces a Actividades.

## 18 · Cómo retomar las pruebas de conectores

### Evidencia reproducida en este traspaso

En el entorno de LumoraTools con IfcOpenShell se ejecutaron 47 pruebas Python. Pasaron las siete de sincronización y reanudación, 36 de conexiones y cálculo CAD y cuatro de intercambio de barras. En Blender 4.3.2 se ejecutaron ocho guiones en segundo plano. Cubrieron revisión, parámetros, reanudación, relaciones, cambio de anfitrión, desvío de ramales, conectividad y rutas CAD. Los guiones usan escenarios controlados.

Desde la raíz de LumoraTools usar el intérprete del entorno con las dependencias del proyecto y ejecutar las tres órdenes.

- `python -B -m unittest discover -s tests -p "test_connector_*.py"`
- `python -B -m unittest discover -s tests -p "test_cad_*.py"`
- `python -B -m unittest discover -s tests -p "test_member_exchange.py"`

Para Blender, ejecutar `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_review.py`. Repetir sustituyendo `revit_review` por `revit_parameters`, `revit_resume`, `revit_relations`, `revit_adaptive`, `revit_routing`, `cad_connections` y `cad_routing`.

### Lo que queda por demostrar

Las pruebas locales no ejecutaron los programas propietarios ni acreditan una transferencia integral con Autodesk Docs o con el almacenamiento de producción. En la máquina de destino registrar compilación del add-in, aplicación anfitriona, archivo sanitizado y revisión, tamaño, memoria, duración, decisiones y conteos antes y después. Incluir cancelación, repetición, desconexión y recuperación. Evitar adjuntar secretos y modelos de clientes sin autorización.

Acordar por proyecto el plan de ejecución BIM (BEP), nomenclatura, zonas, responsables, requisitos de información, origen, tolerancias, formatos y estados de trabajo, intercambio, publicación y archivo. Contrastar las guías BIM de Ecuador y preparar después la colaboración con BIM Forum Ecuador. Cualquier aval requiere confirmación expresa de la entidad.

### Punto de partida

Validar **INT-01 y REV-01** y avanzar con **CAD-01**. Una empresa externa abre un IFC autorizado desde Lumora y trabaja con una copia de prueba en Blender y Revit. Tras un corte de conexión recupera la revisión y solo publica si el permiso sigue vigente. La empresa dueña conserva una referencia común. Reusar este mismo ensayo en AutoCAD, Civil 3D, ETABS y Tekla antes de ampliar sus escrituras nativas. Para los casos detallados consultar [hoja de ruta del CDE](lumora-cde.md).

#### Encuentros de planta · 0.158.0

Los nudos se reconocen con 2 mm de tolerancia en la base y coronación de columnas del mismo dibujo y ámbito de referencia. Coinciden la cara superior de vigas y losas, el centro superior de la zapata o un extremo de tubería o ducto. Un cruce en proyección no establece conexión. Para traslaciones uniformes se mueve el conjunto. Dos apoyos con desplazamientos compatibles pueden reajustar bordes de una losa rectangular paralela a XY. Las redes conservan accesorios, tomas y vecinos mediante traslación completa. La selección comprueba tanto los contactos anteriores como la propuesta y conserva las ediciones locales. Se guardan los ejes métricos originales y ajustados para evitar deriva entre entregas.

Probar `tests/check_blender_cad_joints.py`. Quedan los apoyos excéntricos, los contactos de cara fuera de eje, las penetraciones, la resolución de interferencias y el cambio de topología MEP. La coordinación geométrica requiere revisión de cálculo y anclajes por el responsable estructural.

## Fase 2 · Cruces y reservas MEP en Blender 0.159

- Comparar el DWG completo con el mismo identificador y una revisión creciente. La revisión acepta `mepReview` (OFF, CHECK o AUTO) y `mepClearanceMm` (0 a 1000, 25 por defecto). Los clientes anteriores mantienen OFF. Los avisos permiten continuar. Un conflicto de identidad, un extremo incierto de un desvío anterior o un cambio local conservan el conjunto afectado.
- La comprobación usa geometría evaluada de la escena BIM, secciones móviles con holgura, hormigón propuesto y trazados del armado de Lumora. Los huecos físicos se consideran en las mallas. La marca de paso se acota con la caja del anfitrión y es orientativa. El botón usa la misma comparación vigente y actualiza incluso una lista vacía. Las marcas son alámbricas, sin clase BIM, y no modifican el anfitrión. Volver a marcarlas tras revisar la planta.
- El desvío automático busca cuatro giros ortogonales en un tramo recto alineado con un eje, conserva extremos y puertos, y verifica el recorrido antes de ofrecerlo. Se guarda relativo al origen del tramo. Si no hay espacio o hay derivaciones interiores, pendientes, armado no evaluable o un trazado especial, revisar manualmente. Validar radios comerciales, gálibos, aislamiento, accesibilidad, normativa y cálculo de estructura antes de ejecutar.
- Prueba `tests/check_blender_cad_passages.py` con Blender en modo de fondo. Incluye soporte armado móvil, red conectada, ducto, revisión repetida, escena modificada, bloqueo parcial y permisos de edición local.

## Fase 2 · Alternativas MEP 0.160

- Se conservan las cotas DWG y los puertos de las derivaciones. Se ensayan desvíos entre dos conexiones consecutivas, con giros de 45° en tuberías con caída y 90° en tramos horizontales. Se comprueba la pendiente local a lo largo de los arcos. Una tubería horizontal requiere definir primero las cotas sanitarias. Si el desnivel, el radio o el espacio no alcanzan se informa para revisión.
- La malla de un desvío incluye físicamente los radios, como un único objeto CAD editable con metadatos de serie, radio, ángulo y pendiente. Los datos LR son referencias dimensionales. Las derivaciones mantienen sus conexiones existentes. Validar dimensiones, uniones, catálogo y caudales antes de fabricar. Una derivación movida, varios intervalos obstruidos en una misma pieza o una edición local pueden requerir coordinación manual.
- `mepMinSlope` en porcentaje, `mepRadiusMm` de 0 a 5000 y `mepChoices` por identificador se validan en cada comparación. `routeView` requiere token y `focus`. `hideRoutes` y la confirmación eliminan el dibujo temporal. El cambio de alternativa obliga a recalcular y revisar el conjunto. Prueba de regresión en `tests/check_blender_cad_gravity.py`.

## Fase 2 · Hidráulica y costos 0.161

- Activar conexiones y comparar el DWG completo. La red de Blender usa datos de las tuberías, bombas, accesorios y condiciones de borde de la escena sobre la geometría propuesta. Para cada opción se vuelve a resolver el sistema con las demás opciones elegidas fijas. Se informan el caudal y la velocidad máximos de la pieza, la pérdida acumulada y, en redes a presión, la presión mínima de red. Las pérdidas adicionales de codos usan el caudal de cada lado de la toma.
- Sin red configurada hay escenarios de tramo. A presión se usa Darcy–Weisbach para agua a 20 °C. Con caudal impuesto este puede ser idéntico en todas las opciones. Con carga disponible para pérdidas (m, descontada la elevación y la presión residual) se resuelve el caudal por bisección. A gravedad se utiliza Manning con profundidad normal y límite de llenado. La capacidad es la del segmento más restrictivo. La pérdida estimada incluye el desnivel de rozamiento uniforme y K·v²/(2g) por codo. Comprobar energía disponible, remansos y transición de régimen por separado. No usar para certificar una instalación.
- Coeficientes iniciales orientativos de 0,35 para 45° y 0,75 para 90°. Configurar según el fabricante. Costo del tramo en USD por longitud neta recta más los codos modelados. No se vuelven a cobrar los arcos como tubo recto. Se excluyen ramales y accesorios fijos, desmontaje, indirectos e impuestos adicionales. La diferencia corresponde al trazado actual frente al alternativo en la misma revisión. El campo `CAD.MEP.ApprovedEstimate` registra el escenario al aprobar y no genera compras ni modifica el presupuesto.
- Una demanda, precio o alternativa modificados requieren nueva comparación. Los resultados ausentes requieren revisar entradas, capacidad y conectividad. Las estimaciones de tramo no reemplazan la configuración hidráulica del modelo. Para validar ejecutar `tests/test_cad_hydraulics.py` y `tests/check_blender_cad_gravity.py`.

## Equilibrio de red con Revit 0.162

El comando local autenticado `waterBalance` recibe un escenario `lumora-water/1` en `batch`. Blender vuelve a resolver continuidad y energía con su motor de redes a partir del grafo de Revit. No usa los resultados de Revit como entradas, ni lee o modifica los objetos del .blend. Esto permite aislar diferencias numéricas entre motores. Validar también la correspondencia física de los modelos por separado.

Los nodos se indexan desde cero y las cotas se expresan en metros. SOURCE fija presión manométrica en bar, FLOW impone demanda o aporte en L/s, CLOSED cierra el extremo y OUTLET identifica la descarga de gravedad. JOINT conecta tramos. Cada fila orienta el caudal de A hacia B, admite un tubo recto o cinco rectas y cuatro codos intercalados. Las longitudes y desniveles están en m, diámetro y rugosidad en mm, pérdidas en m y velocidad en m/s. El costo suma las rectas y los codos nuevos en USD. Faltando una tarifa necesaria se conserva pendiente. No se incluyen accesorios fijos ni indirectos.

Se admite un componente conectado de hasta 2.000 tubos y 64 circuitos independientes a presión, con varias alimentaciones. Las redes sanitarias necesitan un árbol con una descarga y se comprueban con Manning uniforme, sin presentar presiones ficticias. No se trasladan curvas de bombas ni controles activos al escenario común. Comprobar equipos, remanso, cavitación y transitorios aparte. Referencias de prueba en `tests/test_cad_hydraulics.py`.

## Transitorios compartidos 0.163

El intercambio `lumora-water/2` añade bombas, válvulas de control y maniobras programadas a la red a presión. Blender mantiene la lectura de la versión 1 para equilibrio estacionario. La simulación empieza en el equilibrio recalculado de cada alternativa. Para la comparación directa copia el código del vínculo de Blender y usa **Comparar con Blender** en Revit. También puedes exportar el JSON y abrirlo con **Contrastar red de Revit en Blender**. La comparación usa el grafo transferido y conserva la escena.

- En cada extremo de tubo cabe un equipo concentrado. La bomba usa H = H₀ − (H₀ − Hn)(Q/Qn)², con alturas en m y caudal nominal en L/s. Se exige el sentido correcto y un punto con altura positiva. El paro reduce linealmente la velocidad y escala la altura de cierre con el cuadrado de la velocidad relativa. Se considera retención ideal durante el transitorio. La válvula tiene característica lineal con Kv de catálogo en m³/h para agua a 1 bar y apertura inicial en porcentaje. La maniobra reduce la apertura efectiva. El objetivo es el porcentaje restante respecto del ajuste inicial.
- Configura celeridad, duración, presión admisible manométrica en bar y presiones atmosférica local y de vapor absolutas en kPa. Indica inicio y rampa en segundos para cada equipo o demanda. Sin inicio permanece constante. La demanda se calibra como orificio a la presión inicial. Se utiliza un reloj común de características con interpolación y fricción cuasiestacionaria. Las pérdidas K fijas se distribuyen por longitud y los equipos se resuelven en sus puertos. Las presiones incluyen las cotas del recorrido.
- Se comparan mínimo, máximo, instantes y sobrepresión máxima local respecto al estado inicial de cada punto. Si se alcanza la presión de vapor, la envolvente elástica pierde validez para predecir la separación de columna y el colapso de cavidades. Se advierte del riesgo. Para estudiar cavidades emplea el modelo de red de Blender con DVCM y revisa la sensibilidad de los resultados. El escenario compartido no incluye inercia real del rotor, reguladores PID, apertura no lineal ni protecciones. Comprobar datos de fabricante y cobertura temporal. Los escenarios sin condiciones válidas o por encima del límite de resolución quedan pendientes.

## Cavitación, paro libre y prediseño de protecciones · 0.164

El intercambio `lumora-water/3` añade cavidades discretas, paro con inercia y prediseño a los escenarios de agua a presión. Los formatos 1 y 2 mantienen su significado anterior. Se contrasta el mismo grafo de la red conectada. Cada alternativa parte de su propio equilibrio con las mismas maniobras y los otros desvíos elegidos.

1. En **Alternativas MEP en 3D → Equilibrio de red → Bombas y válvulas** completa la curva H₀, Hn y Qn, la dirección y los datos de la válvula. Para pérdida de energía motriz indica la hora de inicio en segundos, rampa y final en cero, J total de bomba y motor referido al eje en kg·m², velocidad inicial en rpm y eficiencia en %. No confundas J con GD². Deja vacíos los tres campos del rotor para usar la velocidad programada.
2. En **Golpe de ariete** activa **Simular** y **Dimensionar protecciones**. Introduce celeridad, duración, límites manométricos en bar y atmósfera local y presión de vapor a la temperatura de trabajo en kPa absolutos. La mínima propuesta de 0 bar es editable y debe ser mayor que la presión de vapor manométrica. Revisa las especificaciones de las tuberías, la resistencia al vacío, los requisitos sanitarios y las presiones permitidas antes de aceptar límites negativos.
3. Revisa en la tabla de tubos el máximo volumen de una cavidad, su valor residual máximo en el tramo (L), los colapsos discretos, el porcentaje de volumen de celda y las rpm finales de los puertos A y B. El volumen de un nudo afecta a todos sus tubos y cada colapso de nudo se contabiliza una sola vez, en el primer tramo adyacente. Evita sumar máximos. Los extremos de **Golpe de ariete** corresponden a la red sin la protección propuesta.
4. En **Protecciones** compara por recorrido el prediseño y los extremos recalculados de toda la red con el dispositivo. La posición es la longitud acumulada desde A expresada como porcentaje. Revisa el lado del equipo, la accesibilidad y el espacio. **Comparar con Blender** contrasta ambos cálculos antes de elegir **Ver opción en 3D**. Para repetirlos guarda el JSON de cada escenario y abre hasta ocho archivos juntos en **Contrastar red de Revit en Blender**. El vínculo requiere Blender 0.164 o posterior. Si el navegador lo solicita permite la conexión local de Lumora a Blender.
5. El registro del desvío aprobado conserva el resumen, la propuesta y el tubo de instalación. La aprobación es manual. Los equipos propuestos no se insertan ni se cotizan automáticamente. El precio sigue correspondiendo a la red y los codos.

### Método y límites del prediseño

- El modelo de cavidad de vapor discreta (DVCM) integra el balance entre flujos de entrada y salida de cada cavidad y consume el volumen residual al reunirse las columnas. Se consideran perfiles de elevación, uniones y caras de equipos. Un estado inicial a presión de vapor requiere revisar la red. Se avisa si queda vapor al final, si una cavidad supera el 10 % del volumen de celda o si tras la última maniobra falta tiempo para una ida y vuelta en el tubo más largo. Son indicadores de revisión numérica. Prolonga el horizonte hasta cubrir el paro, el cierre y las reflexiones en la red completa. Contrasta sensibilidad a discretización, celeridad y tiempos de maniobra. El conteo de colapsos y sus picos son sensibles a la malla. El DVCM en tuberías no sustituye la comprobación de NPSH y cavitación interna del impulsor.
- El paro libre integra la energía rotacional Jω²/2 con potencia hidráulica ρgQH y eficiencia constante, caudal fijo durante cada paso, curva parabólica escalada y retención ideal. Se omiten marcha inversa, arrastre mecánico en vacío, accionamiento y curvas de cuatro cuadrantes. Con caudal nulo pueden quedar rpm residuales.
- Se ensaya un dispositivo por vez en las estaciones críticas de máxima o mínima presión. Si el extremo tiene un equipo o una alimentación fija se prueba la primera celda interior. Se usa la primera opción ensayada que mantiene la envolvente dentro de ambos límites, sin cavitación, vaciado del tanque ni aire residual significativo. La búsqueda está acotada. Un prediseño pendiente puede mostrar el intento que más redujo el exceso máximo y sigue sin cumplir. Una búsqueda incompleta agotó el presupuesto de cálculo. Dentro de límites se refiere solo al intervalo y condiciones simulados.
- Hipótesis de búsqueda orientativas. Coeficiente de descarga 0,65. Alivio a la atmósfera con inicio de apertura entre la presión inicial y el máximo dividido por 1,1, apertura completa al 110 % del ajuste. Ventosa de admisión y escape si se permite presión negativa, con flujo compresible y diámetro de escape equivalente a medio diámetro de admisión. Tanques de 8 a 10 000 L, exponente politrópico 1,2 y precarga manométrica del 80 % de la presión inicial. Orificios de referencia entre 15 y 300 mm, limitados por el diámetro interior disponible. DN identifica el diámetro hidráulico de ensayo. Confirmar las curvas reales, presión nominal, disponibilidad comercial, respuesta, evacuación del alivio y riesgo de contaminación. Se requiere revisión especializada y pueden hacer falta equipos combinados.

##### Protecciones combinadas, montaje y Presupuestos · 0.165

1. En la revisión MEP de Revit, abre **Equilibrio de red → Golpe de ariete**. Define el evento, la presión admisible y la duración. Activa **Dimensionar protecciones** y **Probar pares primero**. Compara la base y los desvíos. Las filas de cada alternativa comparten la envolvente del conjunto. Cada equipo tiene su posición desde A, DN, ajuste, volumen, caudal pico y descarga. Guarda el escenario JSON de la opción elegida.
2. Para el montaje en Revit marca **Insertar al aplicar en Revit**, vuelve con **Ver opción en 3D** y confirma la revisión. Se comprueban los desvíos y el escenario antes de crear las familias con conectores y sus ramales de tubería. Si falla el montaje se conserva el trazado aceptado. Se necesitan plantilla de familias, sistema, nivel y tipo de tubería compatibles.
3. En el panel de Blender 0.165 abre **Contrastar red de Revit en Blender**. Carga los JSON y selecciona la alternativa. **Insertar en Blender** requiere coincidencia de los dos prediseños. Vuelve a calcular antes de crear los cuerpos y ramales editables. Usa los ejes internos de Revit en metros y la escala de la escena, incluso sin modelo importado. Verifica el origen y la alineación si desplazaste el modelo. Una red identificada en la escena conserva su conjunto anterior. Revisa los existentes antes de reemplazarlos.
4. Para incluir costos usa **Presupuestos · Protecciones contra golpe de ariete** desde esa alternativa o carga el mismo JSON en Presupuestos del panel de Revit. Escoge el .pres de obra del contexto activo y verifica proyecto y red. Ingresa el costo directo instalado por equipo en USD, con ramal y montaje. Los precios vacíos se registran en cero con aviso pendiente. El total se calcula con las reglas del presupuesto, incluidos los indirectos que correspondan. La simulación sigue mostrando por separado el costo de la red. Confirma para guardar una versión con mediciones por red y posición del equipo en el conjunto. Se conservan los identificadores. Un equipo retirado de un par queda con cantidad cero. Ante ediciones incompatibles o una versión concurrente revisa y vuelve a cargar. Esta acción no genera pedidos.

Con `lumora-water/4` se resuelven simultáneamente hasta dos derivaciones de protección mediante el método de las características y cavidades discretas. Se prueban primero hasta 36 pares ordenados por suma de diámetros y volumen, y luego equipos individuales si queda margen de cálculo. Si los extremos críticos coinciden, se intenta una estación interior distinta. La primera combinación que satisface los límites es un prediseño, sin optimización económica global. Desactivar la opción mantiene el cálculo individual v3. Los escenarios antiguos sin ejes sirven para comparar.

El montaje propuesto es vertical, con ramal de 0,40 m. Revisa holguras, interferencias con el resto de la obra, tomas en extremos, uniones a la tubería principal y descarga del alivio. La derivación llega al eje sin cortar la red ni ejecutar la toma. Los codos y tramos verticales requieren revisión manual. El cálculo trata las protecciones como condiciones puntuales, omite las pérdidas del ramal y requiere verificar los datos de fabricante y las maniobras críticas con un especialista antes de construir.

##### Tomas, descargas y cotizaciones de protecciones · 0.166

**Revit 2027.** En la revisión de cruces de redes de agua entra en Equilibrio de red, define las maniobras y activa Dimensionar protecciones. En Protecciones abre **Catálogos CSV / JSON**. Puedes elegir varios archivos en un solo diálogo. Una carga correcta sustituye la lista de esta red. **Sin catálogo** vuelve a la serie hidráulica genérica. Para conservar cotizaciones en el intercambio, guarda el escenario JSON. Incluye los precios del proyecto y la referencia de cada ficha. Compártelo solo con participantes autorizados.

**Formato.** Usa **Plantilla CSV** para guardar la cabecera. Cada fila representa una referencia comercial. CSV UTF-8, con separador punto y coma y coma o punto decimal, sin separador de miles. También admite coma como separador de columnas y campos entre comillas. Cada archivo puede ocupar hasta 256 KiB y el conjunto admite hasta 64 referencias únicas por fabricante y SKU. El JSON de catálogo contiene una lista de objetos.

| Campos | Contenido |
| --- | --- |
| maker, sku, source | Fabricante, referencia y fuente de la ficha o cotización con su fecha. |
| kind, dn, liters | RELIEF para alivio, AIR para ventosa o TANK para tanque. DN de conexión en mm y volumen nominal entero en litros, cero para válvulas. |
| pn, minBar, maxBar | Presión admisible de trabajo en bar y rango de apertura o precarga en bar manométricos. Para AIR usar cero en ambos ajustes. |
| cd, maxLps | Coeficiente de descarga efectivo referido al área del DN y límite de caudal del modelo en L/s. En ventosas se compara el caudal volumétrico equivalente en la conducción. Validar con la curva del fabricante para las condiciones de cálculo. |
| priceUsd, installUsd | En CSV, precio de compra positivo y costo de montaje en USD con hasta dos decimales. Incluir toma, reducción, ramal, accesorios y descarga cuando corresponda. En JSON usar priceCents e installCents en centavos enteros. |

**Selección.** El protocolo lumora-water/5 lleva las cotizaciones a ambos motores. Si hay catálogo, activar Probar pares primero habilita pares además de equipos individuales. Marca **Solo pares** para exigir dos equipos. Se ensayan las opciones por costo instalado creciente, con desempate estable según orden de generación. Se verifica diámetro, PN, ajuste, coeficiente de descarga, caudal pico, cavitación, reserva, aire residual y envolvente de presión. Se muestra la primera solución viable por tipo de combinación. El primer conjunto es el de menor costo entre los ensayados para las estaciones y ajustes considerados. Ante el límite de cómputo puede quedar una comparación parcial o una búsqueda incompleta. Las alternativas de trazado se calculan por separado. Sin catálogo se conserva el modo anterior sin optimización comercial.

**Montaje.** En Revit marca Insertar al aplicar, vuelve con Ver opción en 3D y confirma. El ramal se une mediante toma nativa interior o codo y reducción en extremo libre. Un extremo ocupado, una toma en un codo o un catálogo de accesorios incompatible requieren revisión. Si el montaje falla, la transacción revierte el conjunto de protecciones y conserva el desvío aprobado. En Blender 0.167 abre el escenario en Plano AutoCAD → Contrastar red de Revit en Blender. Inserta después de contrastar los dos motores. Se comprueba el anfitrión por ID y geometría y se crean accesorios y puertos IFC emparejados sin cortar la malla original. Si falta el tubo se puede autorizar explícitamente una referencia recta de diámetro hidráulico. Los ejes desviados requieren su tramo real. Un conjunto ya existente se conserva. Comprueba los montajes antiguos antes de sustituirlos.

**Descarga de alivio · 0.167.** En Equilibrio de red → Descarga, indica X, Y y Z de la boca libre en metros internos de Revit, la contrapresión admisible indicada por el fabricante y las condiciones del proyecto. Comprueba la seguridad del destino, la capacidad del receptor, el chorro y la separación vertical de aire antes de confirmar. Guarda el escenario JSON. En Blender revisa las coordenadas o usa el cursor 3D, confirma el receptor en la escena actual y pulsa **Verificar descarga** antes de insertar. El escenario puede compararse y cotizarse aunque falten esos datos. Si cambia el trazado, ajusta el importe de montaje en Presupuestos.

El predimensionamiento toma el mayor entre el caudal pico simulado y el de proyecto en L/s. Para agua a unos 20 °C emplea Darcy–Weisbach con 64/Re en régimen laminar y Swamee–Jain en turbulento. Considera la longitud entre vértices, K por codo, la eventual ampliación de 20 cm con pérdida por expansión, la energía cinética de salida y el desnivel positivo sin descontar sifón. Se informa la contrapresión manométrica estimada en servicio y una exigencia conservadora de llenado hasta la cresta, con todas las pérdidas. La segunda debe quedar dentro del límite indicado. El límite de velocidad corresponde al tubo dimensionado. Verifica aparte el paso interno de la válvula y sus accesorios.

Se prueba de menor a mayor DN desde la conexión, con diámetros interiores y exteriores de referencia Schedule 40 hasta DN 300. Por DN se prioriza la ruta ortogonal más corta entre cuatro alturas y desvíos laterales hasta 3 m. Se comprueban envolventes rectangulares de la geometría disponible, la holgura, los codos y el espacio libre bajo la boca. Una envolvente puede descartar un paso aprovechable. Un resultado sin cruces se limita a las geometrías evaluadas. Con más de 10 000 obstáculos próximos se solicita revisión. Repetir la comprobación al cambiar la escena o los datos. La aprobación de un receptor corresponde al responsable del proyecto.

En la versión 0.167 el cálculo estacionario al pico complementaba el transitorio con descarga ideal. Quedan por verificar el acoplamiento con la curva real bajo contrapresión, la descarga sumergida o en colectores presurizados, soportes, fuerzas de reacción y capacidad hidráulica del receptor. Validar en el modelo completo y con el fabricante antes de construir.

**Presupuestos.** Al elegir un archivo de obra se precargan los precios de los equipos seleccionados con su montaje. Revisa el total y confirma. Las mediciones guardan fabricante, SKU, fuente, PN, desglose de precio y revisión. Editar importes en Presupuestos afecta a esa medición. Para actualizar el orden de las alternativas vuelve a ejecutar el cálculo con las nuevas cotizaciones.

Los datos de [ejemplo CSV](catalogo-protecciones-ejemplo.csv) y [ejemplo JSON](catalogo-protecciones-ejemplo.json) son ficticios y representan la misma lista. Carga solo uno para probar.

### Correlación e identificabilidad local · 0.176

En **Ensayos de alivio → 5 · Calibración y validación independiente**, agrega las maniobras de ajuste y marca los parámetros que quieras estudiar. Usa **Diagnosticar parámetros** antes de ajustar o revisa el diagnóstico que se calcula automáticamente en el punto obtenido. Los ensayos reservados permanecen fuera del diagnóstico.

El motor comunica cuántas tuberías tienen rugosidad positiva, cuántos términos de pérdida local son positivos y los ciclos e instantes de apertura y cierre de la válvula. Los recuentos corresponden a las tuberías originales, incluso cuando el factor probado vale cero. No se envían lecturas de sensores al complemento. El panel compara las respuestas de presión, caudal y contrapresión en los tiempos observados y comprueba la dependencia entre pares y frente al conjunto de variables.

Si dos efectos resultan indistinguibles, mide uno por separado o agrega una maniobra que permita separarlos. Revisa las variables que conservarán el valor inicial antes de repetir el cálculo. Una respuesta local distinguible no garantiza unicidad global, precisión fuera del intervalo ensayado ni validez para diseño.

### Calibración ampliada, sensibilidad e incertidumbre · 0.175

En **Ensayos de alivio → 5 · Calibración y validación independiente** selecciona las variables a estimar y confirma los intervalos según el protocolo de la obra. La red mantiene las diferencias entre tramos al multiplicar las rugosidades y los coeficientes de pérdida local por factores comunes separados. Un coeficiente cero continúa en cero. La descarga tiene su propia rugosidad en mm y su propio K por codo. La corrección de aire en litros se suma al volumen inicial de cada maniobra. Los tiempos de apertura y cierre de la válvula de alivio son independientes, en ms. Consulta las referencias documentales antes de variarlos.

Los cambios se ensayan en memoria a partir de la red original. El protocolo `lumora-water-trial/4` devuelve los parámetros utilizados y conserva el control de malla, emplazamiento y apertura. Una alternativa inviable queda pendiente. Se conservan los protocolos anteriores.

El panel común calcula la sensibilidad con perturbaciones individuales sobre las curvas de ajuste y explora la incertidumbre de los parámetros con variaciones simultáneas sobre maniobras reservadas tras fijar el resultado. Revisa la cobertura de escenarios válidos. El intervalo observado en una muestra finita no es una garantía ni un intervalo de confianza. El lote exportado debe conservarse con las evidencias del proyecto. Verifica la aplicabilidad del modelo con el responsable técnico antes de usarlo en obra.

### Calibración de celeridades y validación independiente · 0.174

En **Ensayos de alivio** confirma la ficha, las condiciones de la maniobra y el registro temporal CSV de LumoraCloud. En el paso 5 elige **Añadir al ajuste**. Actualiza las condiciones y el CSV de otra maniobra, confirma sus datos y elige **Reservar para validar**. También puedes cargar los expedientes temporales del paso 4 por separado. Revisa las maniobras y los límites de ambos parámetros antes de pulsar **Calibrar y validar**. Para fijar una celeridad iguala los dos límites al valor inicial.

El panel común prueba candidatos dentro de los límites del proyecto. El complemento recibe `lumora-water-trial/3` con las celeridades de la red y la descarga en m/s, sin las series medidas. Recalcula en memoria con las condiciones originales de cada evento y devuelve las celeridades empleadas junto con las curvas. Mantiene las comprobaciones de los pasos 1 a 4 y admite las versiones anteriores del protocolo. Las maniobras reservadas se evalúan después de fijar los parámetros. Comprueba por separado las desviaciones de los tres canales y el resultado de validación.

El JSON del lote permite volver a comprobar los archivos del mismo proyecto y repetir el ajuste en el otro complemento. El cálculo no modifica el documento ni los costos. Los límites iniciales de ±5 % son orientativos. El responsable del proyecto debe verificar el origen independiente de las mediciones, justificar los límites y revisar el modelo antes de utilizarlo.

### Curvas temporales de alivio · 0.173

En **Ensayos de alivio** abre la misma red de Equilibrio de red con refinamiento automático en ambos paneles. Selecciona ficha, banco si corresponde y condiciones reales del proyecto. En el paso 4 elige **Curvas temporales**, descarga la plantilla, completa la identificación, los límites del protocolo y las lecturas y súbela como CSV a Archivos del proyecto. Selecciona ese archivo en LumoraCloud. El modo anterior de cuatro picos permanece disponible.

El ensayo debe usar la misma referencia temporal que la maniobra, presión manométrica en la toma, caudal positivo a través de la válvula hacia la descarga y contrapresión manométrica a su salida. Una medición al final de la tubería de descarga representa otro punto. El motor envía el estado inicial y cada paso comprometido de la malla aceptada con `lumora-water-trial/2`. Las mediciones permanecen en el panel y quedan fuera del solucionador.

La comparación usa interpolación lineal sobre la unión de los dos relojes sin ajuste de fase. Se evalúan todos los intervalos. El expediente conserva la referencia y huella del CSV para releerlo al abrirlo en el otro programa. Si faltan extremos, hay huecos mayores que el intervalo máximo declarado o no converge el cálculo, queda pendiente. Definir el muestreo y las tolerancias con el responsable del ensayo. Revisar con un especialista la respuesta de los instrumentos y la sensibilidad a la malla antes de usar el resultado en obra.

### Contraste de transitorios con LumoraCloud · 0.172

En el proyecto activo abre **Ensayos de alivio** en el panel de Revit (Presupuestos o Modelos) o en Blender (AutoCAD → Equilibrio de red). Usa el mismo escenario JSON de Revit `lumora-water/9`, con revisión, descarga trazada y válvula comercial dimensionada. Los cambios se ensayan sobre una copia en memoria.

1. Selecciona en LumoraCloud la ficha de la válvula, el registro de condiciones del proyecto y el ensayo independiente. Se comprueban permisos, proyecto, versión y huella. Revisa las páginas que enviarás al proveedor de IA configurado en Lumora. Comprueba cada lectura con su unidad, cita y página. Corrige omisiones antes de confirmar.
2. Comprueba fabricante, SKU, DN y curva de agua a descarga atmosférica, maniobra, tarado, aire, celeridades, presiones absolutas locales y condiciones de borde. Identifica el mismo caso en el registro y el ensayo. Confirma también la geometría, rugosidad, equipos y límites que conserva el escenario. Usa tolerancias absolutas del protocolo de ensayo.
3. Cada motor resuelve la red protegida con la configuración revisada. Compara las envolventes manométricas máxima y mínima de toda la red, contrapresión máxima en la salida de la válvula y caudal pico por la válvula. Un sensor aislado no representa la envolvente de una red. Un ensayo de banco con condiciones distintas sirve como referencia documental, sin justificar el contraste de la obra.
4. Guarda el expediente local para la otra aplicación y vuelve a verificarlo contra el mismo escenario y los archivos vigentes. Las mediciones quedan fuera del solucionador. El resultado queda pendiente ante cambio de emplazamiento, ventana corta, protección sin resolver o falta de convergencia. Un contraste dentro de tolerancia solo corresponde a esos cuatro indicadores y al evento revisado. Requiere revisión profesional y ensayos representativos antes de definir la instalación.

### Refinamiento automático de descargas · 0.171

En **Equilibrio de red → Descarga**, activa **Simular llenado y ondas**. Deja la tolerancia en 2 % y el máximo en 7 refinamientos para reproducir los ejemplos. La tolerancia es configurable de 0,1 a 25 % y el máximo entre 2 y 9. Revit exporta `lumora-water/9` con `surge.maxRefinements`. Blender recalcula la red y vuelve a comprobar la ruta real antes de insertar. Para conservar la reproducibilidad, los informes v8 mantienen sus tres mallas al abrirlos. Exporta de nuevo con el refinamiento activo para actualizar el escenario.

1. El cálculo inicial selecciona el conjunto y su ruta. Se mantienen válvulas, demás equipos, posiciones, características hidráulicas, cargas y duración. Cada intento comienza desde el mismo estado inicial.
2. Se multiplican simultáneamente pasos y celdas de cada tramo y de la descarga por 1, 2, 4, 8, 12, 16, 24, 32, 48 o 64 respecto de la base. La longitud de celda y el paso temporal disminuyen en la misma proporción y se conserva el número de Courant. Se detiene en cuanto ambos cambios sucesivos de las **tres últimas mallas** cumplen la tolerancia y se conservan los eventos. La ventana cubre como mínimo una duplicación de resolución. Se guarda cada variación, incluidos los intentos que no pasaron.
3. Una cavidad que abarca varias celdas puede producir múltiples colapsos locales. Se conserva ese total como diagnóstico y se comparan episodios del ramal. Un intervalo sin vapor de al menos un tiempo de viaje de la onda separa dos episodios. Se comprueban también el máximo y remanente de vapor, la integral volumen-tiempo (piso de normalización de 0,001 L·ms), aire, entrega, llegada, caudales, presiones, maniobras y los controles de red anteriores. La agrupación de episodios es un criterio numérico que debe contrastarse con la instalación.
4. Al converger se adopta la última malla en la protección, las prestaciones de cada equipo y los valores de la oferta seleccionada. Las filas sin protección, la referencia ideal y las demás ofertas conservan su cálculo base. Las comprobaciones en una ruta local diferente pertenecen a esa ruta.
5. Si se agotan los intentos (`REFINE`), se supera el presupuesto (`LIMIT`), se incumplen límites al refinar (`UNSAFE`) o hay inestabilidad (`UNSTABLE`), se mantiene la propuesta base con aviso. La auditoría admite hasta 2048 celdas de descarga refinada, 50 000 pasos, 100 millones de unidades de trabajo por malla y 180 millones acumuladas en refinamientos. Se mantiene el límite de 256 celdas para el dimensionamiento inicial. Si aparece un aviso, revisa paso, celeridad, duración, datos de válvula y recorrido antes de aceptar el prediseño.

| Ejemplo simulado | Mallas | Paso adoptado | Celdas de descarga | Contrapresión pico | Variación final |
| --- | ---: | ---: | ---: | ---: | ---: |
| 99 % lleno, 15 mL de aire | 6 | 0,0625 ms | 192 | 0,61122 bar | 0,4235 % |
| Lleno, sin bolsa, 340 m/s | 8 | 0,03125 ms | 288 | 1,63097 bar | 1,3836 % |

El segundo caso identifica tres episodios en las tres mallas finales. El recuento de colapsos de celda sigue cambiando. Los resultados indican estabilidad de las magnitudes comparadas en la ventana ensayada. No garantizan convergencia asintótica ni seguridad de la obra. Se mantienen las hipótesis de frente ventilado, bolsa localizada y reflujo estimado sobre malla llena de 0.170.

### Llenado, aire y convergencia · 0.170

En **Equilibrio de red** activa transitorios y define la tolerancia (0,1–25 %, sugerida 2 %). Para calcular la descarga configura una salida atmosférica verificada, activa **Simular llenado y ondas** e indica la celeridad de la tubería llena, el paso máximo, la longitud inicialmente mojada en porcentaje, el volumen inicial de la bolsa de aire en litros y su exponente politrópico (1 a 1,4). Exporta el escenario y ábrelo en el panel de Blender para repetir el cálculo y revisar los resultados antes de insertar. Los escenarios nuevos usan `lumora-water/8` con `surge.convergencePct` y, para el ramal, `surge.propagation.filling` (`initialPct`, `airL`, `exponent`). Los anteriores mantienen sus hipótesis al abrirlos.

- Hasta la llegada del agua se usa una columna rígida de longitud variable con inercia, resistencia y desnivel. El frente está ventilado. La bolsa de aire junto a la válvula es independiente y sigue `P_abs V^n = constante` a partir de la presión local inicial. La evaluación implícita conserva volumen y solo confirma el estado al aceptar el paso.
- Tras el primer llenado se propagan características elásticas con cavidades discretas a presión de vapor. Se separan el caudal que sale de la válvula y el volumen entregado al receptor. Un reflujo admite aire y hay que expulsarlo antes de contabilizar más agua. Se informa el vapor máximo y remanente y cuántas cavidades colapsan.
- Cada motor repite el escenario con Δt, Δt/2 y Δt/4 refinando también la malla espacial. Mantiene el emplazamiento y los equipos elegidos. Si no hay propuesta evalúa la red base. Compara los dos pares sucesivos por tramo y dispositivo, incluyendo extremos, descarga, aire, vapor y llegada del agua. La diferencia porcentual usa el mayor valor absoluto del par y un piso de 0,01 para bar y carrera normalizada, o 0,001 para L, L/s, s y porcentaje de llenado.
- `PASS` exige las tres mallas, diferencias dentro de tolerancia y los mismos recuentos de aperturas y colapsos y condición de llegada. `REFINE` indica variación excesiva o eventos distintos. Reduce el paso máximo y revisa la duración. `LIMIT` indica presupuesto insuficiente (256 celdas de descarga o dos millones de operaciones de malla por refinamiento), `UNSTABLE` un fallo numérico y `UNSAFE` una protección que falla al refinar. Las advertencias conservan los resultados de la malla inicial para revisión. Una propuesta dimensionada puede seguir pendiente de convergencia.

**Prueba de referencia.** Con un cierre en una conducción de 100 m durante una simulación de 0,38 s, descarga DN40 y celeridad de 250 m/s, la tubería vacía llega al 1,69 % sin entregar agua. Al partir del 99 % con 15 mL de aire llega agua a los 0,14674 s y se entregan 0,04102 L en la malla inicial. El segundo caso requiere refinamiento. Con el ramal lleno a 340 m/s sin bolsa aparecen 13 colapsos en la primera malla y cambia el recuento al refinar. Tiempos, celeridades y precios de demostración.

**Alcance.** Es una evaluación preliminar para una descarga ventilada. Se aproxima la elevación con una subida, una coronación y una bajada. Tras cebarse, el déficit por reflujo se contabiliza sobre una malla fija. No se resuelven interfaces múltiples, transporte de burbujas, ventilación restringida ni flujo bifásico distribuido. Revisar en particular el reflujo, las cavidades mayores al 10 % de una celda y el vapor residual. La estabilidad entre mallas no certifica la seguridad hidráulica. Contrastar con perfiles, ensayos y datos de válvula del proyecto.

### Ondas en la descarga y respuesta de la válvula · 0.169

1. En Revit 2027 activa **Simular** y **Protecciones**. Carga la ficha de cada referencia desde **Catálogos CSV / JSON**. Conserva la curva de agua y registra los tiempos de carrera completa de apertura y cierre en ms, la presión de reasiento como porcentaje del tarado y la fuente. Usa datos del ensayo para el fluido, tarado y condiciones instaladas. Sin estos datos el cálculo indica respuesta instantánea.
2. En **Descarga** configura el receptor, el caudal mínimo y el límite del fabricante. Para modelar la línea llena, marca **Propagar ondas en descarga llena**, introduce la celeridad propia del ramal en m/s y el paso máximo en ms. Si el tubo está vacío, parcialmente lleno o aspira aire, revisa el régimen de llenado por separado. Una boca abierta puede perder la columna líquida.
3. Compara el conjunto y exporta el informe. En Blender abre **Plano AutoCAD → Contrastar red de Revit en Blender**. Comprueba el tiempo de viaje, las presiones extremas, las aperturas y el estado final. Verifica la descarga en la escena. Un desvío cambia la malla y obliga a recalcular. El montaje requiere confirmación del destino. El modelo comprueba si la descarga alcanza la presión de vapor y avisa del riesgo de reflujo.
4. Repite con la mitad del paso y una ventana de tiempo mayor. Compara máximos, mínimos, volúmenes y número de maniobras. Si los valores cambian de forma relevante, el resultado requiere refinamiento y contraste con ensayos.

**Formato.** El intercambio `lumora-water/7` usa `surge.propagation` con `speed` y `stepMs` para las líneas de descarga. En cada producto RELIEF con curva se puede incluir `travel` con `openingMs`, `closingMs`, `reseatPct` y `source`. El CSV de 20 columnas agrega estos campos tras los puntos de la curva, con el nombre `travelSource` para el último. Déjalos vacíos juntos si no dispones del ensayo. Los catálogos de 13 y 16 columnas y los informes anteriores conservan sus opciones. Los tiempos medidos deben tener fuente. El programa comprueba su formato, queda a cargo del proyecto validar la procedencia.

**Modelo y límites.** El método de las características resuelve el ramal y la red sobre el mismo reloj. Se usa una línea de diámetro interior equivalente, inicialmente en reposo, con presión atmosférica en la boca, sin crédito de sifón. La resistencia de Darcy y los accesorios se distribuyen por longitud. El caudal negativo en la boca es una advertencia de posible entrada de aire. La depresión se comprueba de forma conservadora con la cota de la cresta. El modelo de columna llena deja de ser aplicable al alcanzar la presión de vapor. No simula el frente de llenado, el aire atrapado ni la separación de columna dentro del ramal. El coeficiente de Courant se mantiene hasta 1, con 2 a 256 celdas y al menos cuatro pasos por carrera completa. Si falta resolución ajusta el paso, la duración o el alcance del escenario.

La posición efectiva se aproxima con la curva de apertura normalizada por su caudal máximo y una rama de retorno desplazada hasta el reasiento. Se conserva la posición entre ambas ramas y se limita su variación con los tiempos de carrera. Por debajo del tarado el caudal residual decrece con la raíz de la presión efectiva disponible. El modelo aproxima la dinámica del obturador. Requiere contraste con la curva de cierre, el ensayo de carrera y la respuesta de la instalación antes de utilizarse para diseño definitivo.

**Ensayo reproducible.** El catálogo didáctico utiliza la curva de agua de Plast-O-Matic RVDT150T-PV del ejemplo 0.168. Los 20 ms de apertura, 45 ms de cierre, 90 % de reasiento, 250 m/s y los precios son supuestos de prueba. Las fichas revisadas de [Plast-O-Matic](https://plastomatic.com/wp-content/uploads/2023/04/rvdtcatalog0423.pdf) y [Swagelok](https://www.swagelok.com/downloads/webcatalogs/en/ms-01-141.pdf) no aportan ambas carreras para las referencias del ejemplo. Los intervalos de reasiento de RL4 de la página 3 no cubren el tarado de 50 psig.

En la red de 100 m con una demanda de 0,68 L/s que cierra en 15 ms, la descarga DN 40 mide 3,122 m. El tiempo de ida es 12,488 ms. La sensibilidad de las maniobras aconseja revisar la convergencia del ensayo antes de interpretar su frecuencia.

| Paso máximo | Celdas de descarga | Máximo de red | Contrapresión pico | Mínima junto a válvula | Aperturas |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 ms | 12 | 5,09446 bar | 0,67004 bar | −0,72741 bar | 3 |
| 0,5 ms | 24 | 5,09452 bar | 0,68893 bar | −0,73180 bar | 4 |

[Catálogo JSON para la prueba](catalogo-ondas-alivio-ejemplo.json)

### Contrapresión y curvas de alivio · Blender 0.168 y Revit 2027

Desde **Equilibrio de red → Protecciones**, carga uno o varios catálogos JSON o CSV y define el escenario y la descarga. Introduce la contrapresión permitida por el fabricante y confirma la seguridad del destino antes de montar. El caudal de proyecto es un mínimo de dimensionamiento. Comprueba el resultado en **Descarga** y exporta el JSON. En el panel de Blender, abre **Plano AutoCAD → Contrastar red de Revit en Blender**, verifica la ruta en la escena actual y revisa el nuevo transitorio antes de insertar.

**Datos de fabricante.** Cada referencia RELIEF admite un objeto opcional `curve`. Su campo `sheet` identifica la ficha, `backFactor` está entre 0 y 1 y `points` contiene entre 2 y 128 pares [bar sobre el tarado, L/s de agua] en descarga atmosférica. Empezar en [0, 0] y aumentar estrictamente ambas magnitudes sin superar maxLps. Para una curva medida con un tarado fijo usar minBar = maxBar. En la plantilla CSV ampliada las tres columnas finales son sheet, backFactor y points, con los pares en JSON. Las tres se dejan vacías para equipos sin curva. Se mantienen los catálogos de 13 columnas. El campo cd conserva su formato de compatibilidad y solo interviene en el alivio si falta la curva. Los escenarios con curvas o líneas de descarga usan `lumora-water/6` y requieren ambos complementos actualizados.

**Cálculo.** Para cada alternativa se obtiene la respuesta con salida atmosférica y se dimensiona la línea tomando como mínimo el mayor entre ese pico y el caudal indicado. En cada paso del método de las características se resuelve simultáneamente el balance del nudo o estación interior y la relación de la válvula. El caudal se obtiene por interpolación lineal de la curva a la presión de entrada menos tarado y menos backFactor × contrapresión. En el modelo Cd se utiliza la presión diferencial. La contrapresión se recalcula con el caudal instantáneo, el desnivel positivo y las pérdidas de Darcy, ampliación, accesorios y salida. La comprobación de llenado a la cresta se mantiene separada. El pico de red y el volumen descargado corresponden al conjunto acoplado. El pico de contrapresión durante el flujo tiene su propio instante. Una curva excedida, una ruta inviable o una capacidad insuficiente dejan la alternativa fuera de la selección económica.

**Alcance.** La red principal se resuelve en régimen transitorio. La descarga libre se trata como una condición de borde con pérdidas cuasiestacionarias a cada paso. La línea secundaria carece de propagación de ondas independiente, inercia explícita de columna, aire atrapado y llenado transitorio. Las curvas de apertura estáticas tampoco describen histéresis, tiempo de carrera ni cierre real. Verificar el servicio de agua, temperatura, sección real, descarga libre, venteo, reacción y comportamiento dinámico con el fabricante. La geometría BIM de la válvula es esquemática. El resultado requiere revisión profesional.

**Referencias de prueba.** Las ordenadas se leyeron aproximadamente de los gráficos y se convirtieron con 1 psi = 0,06894757293 bar y 1 US gpm = 0,0630901964 L/s. Los precios, el tanque de demostración y el cd de compatibilidad son ficticios. Sustituirlos antes de cotizar.

- [Plast-O-Matic RVDT, pp. 2 y 3](https://plastomatic.com/wp-content/uploads/2023/04/rvdtcatalog0423.pdf#page=3). RVDT150T-PV y RVDT200T-PV, 1½ y 2 pulgadas. Se tomó la porción continua recomendada de las curvas de agua hasta 11 y 13 psi de sobrepresión, respectivamente. Se aproximó el inicio en cero. El factor 1 es un supuesto de prediseño que requiere confirmación.
- [Swagelok MS-01-141 rev. S, pp. 2, 3 y 5](https://www.swagelok.com/downloads/webcatalogs/en/ms-01-141.pdf#page=5). SS-RL4M8F8 con tarado de 50 psig, curva negra de agua a 20 °C hasta 2 US gpm. Se restó el tarado al eje de presión. Se aplica el factor 0,8 indicado para la variación del tarado de RL4 como desplazamiento aproximado de la curva. Es una válvula proporcional, sin certificación de dispositivo de seguridad ASME según el catálogo.

[Catálogo de ejemplo con curvas de agua](catalogo-curvas-agua-ejemplo.json)

### Plan de ensayos complementarios · 0.177

En **Ensayos de alivio → 5 · Calibración y validación independiente**, usa **Diagnosticar parámetros** o revisa el plan que aparece al calibrar. Se basa en las maniobras de ajuste del proyecto. Configura las muestras por intervalo característico y, si la conoces, la capacidad simultánea del registrador por canal. Descarga el plan con los ensayos, las tomas y las frecuencias propuestas.

El complemento aporta los tiempos físicos de propagación en la tubería protegida y la descarga, los tiempos de apertura y cierre y la rampa positiva más corta entre los controles y nudos activos. Señala maniobras instantáneas idealizadas. El panel combina estos datos con el muestreo observado, la geometría de la revisión y el diagnóstico. La malla numérica no cuenta como lecturas adicionales.

Verifica posiciones, acceso, sincronización, ancho de banda, presión admisible y procedimiento con el responsable de la instalación. Las coordenadas son referencias de replanteo del modelo en metros. El plan no acciona equipos ni autoriza ensayos. Conserva las señales auxiliares como respaldo y vuelve a diagnosticar con mediciones reales de la estación revisada.

### ETA-01 · Comparación de referencia · 0.178

La [guía de estructuras](../structures/README.md) explica cómo ejecutar y contrastar un pórtico de un vano y un edificio de dos pisos. Blender conserva las lecturas por motor y revisión. LumoraNet permite importar los dos archivos en la integración de CSI y volver a consultar los pares guardados. Incluye esfuerzos en tres estaciones por barra, desplazamientos, reacciones, derivas, servicio D+L y períodos XY por flexibilidad en modelos pequeños. Las discrepancias y ausencias se revisan en HTML o CSV.

**Evidencia de desarrollo.** Con OpenSees 3.8.0, los dos ejemplos con y sin diafragma rígido suman 13.005 componentes contrastadas dentro de los márgenes de ejemplo. Sin diafragma se verifican además los períodos por solución modal nativa. Las pruebas de la API CSI emplean respuestas simuladas.

**Pendiente de cierre.** Correr los mismos ZIP en ETABS licenciado y registrar versión, modelos, ejes, signos, torsión, cortante, offsets, máscaras de diafragma y estaciones. Revisar las divergencias con un especialista. Extender la homologación a liberaciones, excentricidades, losas y muros discretizados, combinaciones de diseño y correspondencia de formas modales. ETA-02 y TEK-01 siguen en la hoja de ruta.

### ETA-01 · Compatibilidad de superficies, conexiones y formas · 0.179

La [guía de estructuras](../structures/README.md) incluye la preparación y las pruebas. En pórticos ortogonales lineales ya se intercambian las subestructuras de los muros Q4 con aberturas y las membranas de losas, brazos rígidos transversales constantes y liberaciones de flexión por extremo. La comparación de períodos emplea las formas XY ponderadas por masa, con revisión de subespacios cercanos. Las superficies se equilibran en dos soluciones externas y se distinguen de los esfuerzos de barra. El intercambio usa una revisión distinta al cambiar de modelo bruto a MEF y al cambiar los vanos o la configuración del estudio.

**Evidencia.** Se ejercitaron ambos estados de diafragma, rótulas y excentricidades con OpenSeesPy 3.8.0. El edificio de dos pisos de la prueba combinada tiene 108 elementos Q4 de muro, un vano, cuatro paños de losa y seis modos XY. Se recuperaron 4.353 componentes dentro del margen de referencia. El estudio del muro mantiene una advertencia de pérdida de contacto en la zapata y ocho revisiones pendientes. Acuerdo numérico y seguridad del diseño se evalúan por separado.

**Pendientes.** Validar en Windows con ETABS y SAP2000 licenciados la inserción excéntrica, reacciones, liberaciones y cargas equilibradas de cada caso. Contrastar aparte con láminas nativas de cada programa, flexión fuera del plano de losas, geometría no ortogonal, extremos con brazos distintos y combinaciones de diseño. Mantener revisión profesional y continuar ETA-02 y TEK-01.

### ETA-01 · Fase 3 · Láminas y demandas de diseño · 0.180

El pórtico admite láminas horizontales independientes por motor, con membrana, flexión y cortante transversal. La memoria incorpora el mapa de esfuerzos por celda. Lumora y Blender resumen las comparaciones por combinación activa. La guía de [estructuras](../structures/README.md) detalla el intercambio y los límites.

**Verificado localmente.** Blender 4.3.2 y OpenSeesPy 3.8.0, incluyendo losa sobre columnas sin vigas, diafragmas flexibles y rígidos, y dos niveles con 36 celdas, 62 nudos y 54 tramos. El último ejemplo produjo 11.704 comparaciones de casos simples y servicio, más 30.240 valores de diseño en 24 combinaciones, dentro del margen configurado. Para una placa cuadrada simplemente apoyada con lado/espesor 100, la diferencia de flecha frente a Navier disminuyó de 2,34 % a 0,42 % al pasar de 4×4 a 8×8.

**Pendiente de campo.** Ejecutar el mismo paquete en ETABS y SAP2000 con licencia. Documentar versión, ejes, signos, malla automática, reacciones y resultantes de cada área. Hasta entonces las pruebas CSI verifican el contrato de la API con dobles. Los muros con aberturas mantienen la formulación de membrana condensada. Quedan por ampliar las láminas a muros, huecos en losas, contornos no ortogonales y modelos de mayor escala. El acuerdo de motores no certifica el diseño.

### ETA-01 · Fase 3 · Láminas verticales, recortes y doble malla · 0.181

El usuario puede activar láminas independientes en muros con puertas y ventanas rectangulares y en losas ortogonales con huecos y retranqueos. Blender muestra la malla de tracción propuesta por cara sin modificar el modelo. Lumora expone las demandas y el origen por combinación. La memoria vincula las propuestas al mapa por celda. El IFC4 conserva las superficies y su geometría neta. Consulta [procedimiento, hipótesis y pruebas](../structures/README.md).

En el ejemplo de dos niveles se probaron 99 nudos, 59 tramos y 61 láminas. Se verificaron 15.414 valores básicos y de servicio y 37.200 de diseño en 24 combinaciones con Blender y OpenSees. El acuerdo se refiere a este modelo y las tolerancias configuradas.

**Pendiente.** Validación de ejes, esfuerzo cortante y subdivisiones en ETABS y SAP2000 licenciados. Verificar detallado en esquinas entrantes, jambas y dinteles, anclajes y cuantías normativas antes de materializar las propuestas. Quedan fuera de esta versión las geometrías oblicuas, espesor variable y análisis no lineal. Mantener la validación profesional y la continuidad de ETA-02 y TEK-01.

### ETA-01 · Fase 3 · Control de convergencia · 0.182

**Operativo.** Refinamiento sucesivo de las láminas de Blender con franjas físicas en huecos, apoyos y esquinas. La revisión identifica la malla final. LumoraNet, la vista 3D, la memoria y el ZIP distinguen las propuestas preliminares de los anfitriones pendientes. Se conservan los últimos resultados válidos para comparar en ETABS y OpenSees. Ver procedimiento y supuestos en `structures/README.md`.

**Ensayo reproducible.** En Superficies.blend de 0.181 activa el refinamiento y vuelve a generar y calcular con las tolerancias iniciales. Se obtuvieron 99, 257 y 710 nudos. El paso siguiente excedió 800. Las 51 zonas siguen pendientes. Sobre la última malla, Blender 4.3.2 y OpenSees 3.8.0 coincidieron dentro de tolerancias en 83.468 comparaciones básicas y 181.680 de diseño en 24 combinaciones. El caso separado de ventana de `test_frame_refine.py` ejercita el predimensionado con límites de prueba.

**Por continuar.** Incorporar resolución dispersa y transiciones locales para superar la propagación de líneas en edificios completos. Validar la regularización de cargas y apoyos con área real, cortes de equilibrio y ensayos independientes. Completar las verificaciones seccionales, acople sísmico, confinamiento, desarrollo y disposición 3D antes de emitir acero. Probar CSI en Windows con licencia y conservar la continuidad de ETA-02 y TEK-01.

### ETA-01 · Fase 3 · Matriz dispersa y comparación de mallas · 0.183

**Operativo.** Resolución por bloques con NumPy, partición local compatible entre muros y losas, doble control de medias y extremos, avance y localización de la celda crítica. LumoraNet y el ZIP exponen el historial. Los archivos de contraste se admiten hasta 12 MB para 800 nudos, 100 MB hasta 24.000 y 180 MB por encima. El procedimiento reproducible se encuentra en `structures/README.md`.

**Pendiente.** El ensayo de 20 pasos dejó 20 de las 51 zonas sin verificación completa. No se emitió acero. La respuesta no es monótona al seguir subdividiendo. Modelar áreas finitas de apoyo e introducción de cargas con dimensiones confirmadas, contrastar cortes por equilibrio y verificar la sensibilidad de las esquinas entrantes. Mantener las tolerancias y el historial antes de abordar capacidad, confinamiento, anclaje, cortante y detalle de jambas y vigas de acople según NEC-SE-HM y ACI 318S-14. Falta prueba en CSI con licencia. Continúan ETA-02 y TEK-01.

### ETA-01 · Fase 3 · Apoyos y zonas rígidas · 0.184

Se incorporó el [modelo de contacto monolítico](../structures/README.md) y la revisión de áreas de apoyo, enlaces y cargas en Blender, la memoria y Lumora. La validación con OpenSees 3.8.0 cubrió dos orientaciones del muro y un caso de columna con cargas de borde, cada uno con y sin diafragma rígido. En esos seis casos se compararon 77.280 resultados básicos dentro de tolerancia.

El ensayo del motor en el edificio de 51 zonas, con gradación 8 y 47.745 nudos, dio 51 medias estables y 42 controles completos. De las 20 pendientes anteriores, 16 pasaron y cuatro siguen pendientes. Otras cinco antes estables cambiaron de estado. No se habilitó refuerzo local en ninguno de los tres anfitriones. Revisar físicamente los extremos de muro, la unión de borde y las esquinas de vanos. Contrastar con un modelo local de volumen, ensayar sensibilidad de rigidez y comprobar la misma revisión en CSI con licencia antes de emitir una verificación de proyecto.

Seguir en paralelo [CIV-01 y CAD3D-01](plan-addins.md) con el piloto de implantación, pruebas de segunda revisión de sólidos y preservación de cambios locales. Continúan los demás frentes de la hoja de ruta.

### ETA-01 · Fase 3 · Sólidos en extremos, encuentros y esquinas · 0.185

La [continuación del refinamiento](../structures/README.md#fase-3--submodelos-sólidos-de-zonas-pendientes--0185) se aplica sobre la revisión abierta. Al cambiar la malla hay que repetir la comparación con el motor externo. En el edificio de 0.184 las dos subdivisiones dirigidas pasaron de 42 a 49 y 51 controles globales estables, con 48.538 nudos y 47.668 láminas. Las nueve zonas de origen conservan un control local adicional mediante sólidos, aun cuando se haya estabilizado la lámina correspondiente.

Queda contrastar la sensibilidad a la posición de los cortes y los detalles de las esquinas con la geometría del proyecto. Revisar las aristas vivas, el apoyo físico, las concentraciones y la hipótesis de unión monolítica antes de dimensionar. El contraste global con OpenSees no valida los hexaedros. Mantener los pilotos de CSI, Civil 3D, AutoCAD 3D y Tekla en el [plan de complementos](plan-addins.md).

### ETA-01 · Fase 3 · Sensibilidad de cortes y superficies de transmisión · 0.186

En el [estudio de sensibilidad](../structures/README.md#fase-3--sensibilidad-de-cortes-y-superficies-de-transmisión--0186) se mantuvo la revisión global `9e77ddc487ae5a608542ffad89ade1a9`. Los 51 controles de lámina ya estaban estables. Se ensayaron tres márgenes (1, 1,375 y 1,75 espesores), hasta seis divisiones, y un radio hipotético de 60 mm en los vanos. Las 117 mallas incluyen 18 referencias de arista recta. Se compararon las tres parejas de cortes en las dos últimas mallas de cada zona. Los resultados de 0.185 llegaban a siete divisiones. La comparación de radios que sigue usa la misma secuencia de cinco a seis divisiones en ambos casos.

| Zona | Variación del control de medias y extremos al refinar con el primer margen | Resultado |
| --- | --- | --- |
| Losa 6 · borde de vano y tres esquinas entrantes | 11,65–15,45 % con arista recta y 0,50–1,64 % con radio | Cuatro zonas estables al refinar dentro de cada dominio. Las bandas siguen cambiando entre dominios. |
| Muro X · dos esquinas | 17,80 y 15,75 % con arista recta. 41,49 y 37,34 % con radio | El radio ensayado agrava la variación. Al extender el corte se incluyen viga y losa. Revisar la transferencia de giros y esfuerzos en la unión. |
| Losas 3 y 6 · tres apoyos | 5,82–26,76 % en las superficies del modelo | Revisar los saltos de tracción entre las caras superior e inferior y el reparto de inercias. |

Ninguna de las nueve zonas resultó independiente de la posición del corte dentro de la tolerancia del 5 %. En una banda de Muro X la acción Nuu cambió de +31,17 a −30,95 kN/m en 5 EY−. No se propuso acero. Solicitar detalle acotado de radios, encuentros y apoyos, comprobar el acoplamiento por trabajo y equilibrio entre barras, láminas y sólidos y contrastar un nudo con un modelo 3D independiente. Verificar el detalle y la normativa aplicable antes de dimensionar. Siguen vigentes [los demás conectores y pilotos](plan-addins.md).

### ETA-01 · Unión local de láminas, barras y sólidos · 0.187

[Guía del cálculo acoplado](../structures/README.md#fase-3--acoplamiento-local-de-láminas-y-sólidos--0187). Dentro del perímetro fijo, el núcleo sólido y la franja exterior comparten el equilibrio y las deformaciones compatibles. En Lumora y en el CSV se distinguen residuos, ajuste de desplazamiento, sensibilidad entre cortes y fuerzas de cara. La verificación local requiere reproducir los tres márgenes y comprobar la geometría real antes del armado. El vínculo global con ETABS y OpenSees permanece independiente.

### ETA-01 · Transmisión en apoyos y esquinas de muro · 0.188

[Ensayo de transición y lectura de resultados](../structures/README.md#fase-3--transferencia-en-apoyos-y-muros--0188). Se conservan el estudio de referencia y las comprobaciones de equilibrio, compatibilidad y sensibilidad. El operador permite ensayar el encuentro de piso completo, la excentricidad y el cortante de las barras y capas finas a cada lado de la interfaz. Contrastar las hipótesis con secciones levantadas, uniones reales y un cálculo sólido independiente. Mantener pendientes los anfitriones sin convergencia o sin respaldo de obra.

### ETA-01 · Sección conjunta y tensiones equilibradas · 0.189

[Repetir y auditar el ensayo](../structures/README.md#fase-3--sección-conjunta-y-tensiones-equilibradas--0189). Se ensaya la sección neta de la viga en la franja, con ala representada por la lámina. Se contrastan las fuerzas extrapoladas y recuperadas por equilibrio nodal. Antes de cerrar la fase se necesitan la verificación independiente del detalle y la convergencia de las bandas, picos y tracciones. Continúa el plan de intercambio con ETABS, OpenSees y los demás complementos.

### ETA-01 · Encuentro completo y condiciones de borde · 0.190

Se amplía el sólido alrededor del encuentro real, incluyendo el caso de columna de esquina. [Procedimiento, hipótesis y controles](../structures/README.md#encuentro-completo-3d-y-contraste-de-borde). El contraste vuelve a imponer los movimientos de la revisión externa y estudia su efecto en las fuerzas de cara. Los resultados locales conservan su propio criterio de estabilidad. En el edificio de referencia deben seguir revisándose tres apoyos y dos esquinas. Antes de dimensionar, contrastar las tensiones por cara y su dependencia de la discretización, verificar el detalle real y comprobar la rigidez del encuentro con un modelo de referencia independiente.
