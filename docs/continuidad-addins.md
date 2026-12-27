# Continuidad de add-ins y proyecto compartido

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

### Orden de trabajo

- **REV-01 · P0 · Revit y Blender.** Probar en Windows 2027 con un RVT local y otro de Autodesk Docs, selección y vista de más de 5.000 piezas. Interrumpir bloque y confirmación, reiniciar, reabrir el archivo y repetir. **Cierre.** Cero duplicados y bajas falsas, tres puntos de control, norte, escala, materiales y propiedades coincidentes. Registrar tiempos, memoria y disco.
- **REV-02 · P1 · Revisión.** Persistir decisiones pendientes entre equipos. Separar ramas, copias y vínculos de un RVT. Ensayar modificaciones simultáneas, cambio de muro, válvula y derivación con puerto ocupado. **Cierre.** Cancelar conserva ambos modelos. Un conflicto fuera del lote impide una actualización parcial inadvertida.
- **REV-03 · P1 · Nativos.** Probar purga de familia y tipo, anotaciones en acopladores, restricciones sin vista, barras libres y cadenas mixtas. **Cierre.** Comparar tipos, fórmulas, cotas, etiquetas, anfitrión y puertos, verificar deshacer y listar excepciones de generadores externos. Distinguir restauración nativa de una representación de malla.

## 15 · Fase 2. AutoCAD y coordinación con Civil 3D

### AutoCAD a Revit y Blender

El paquete CAD–BIM `.lcbx` y su manifiesto `.json` pasan por el mismo lector en ambos paneles. Se comprueban esquema, unidades, referencias y, en LCBX, contenido y huellas del paquete. En **Modelos** de Revit, guardar el proyecto activo y usar **Plano desde Archivos** para revisar tipos y equivalencias en el diálogo nativo. El flujo de entrega contractual conserva su recibo independiente.

En **Plano AutoCAD** de Blender se puede abrir un archivo local o elegirlo en Archivos. Se conservan los identificadores de dibujo, revisión, entidad y anfitrión, las referencias de AutoCAD, planta y transformación en metros. Los muros se agrupan por sección y nivel. Revisar espesores y desfases de losa porque el manifiesto solo contiene su perímetro. El formato `.lumora-plan.json` de `LUMORABLENDER` conserva su flujo propio para geometría, bloques y MEP. El lector común admite hasta dos niveles y 2.000 elementos por manifiesto. La lectura directa de DWG y el reconocimiento siguen en AutoCAD.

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
