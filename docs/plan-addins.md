# Plan de los complementos de Lumora

**0.263 · Abastecimiento de nudos.** [Vínculo con Bodega, MRP y Compras](catalogo-nudos.md#de-blender-a-bodega-mrp-y-compras) desde la selección comercial aplicada, con conciliación por modelo, revisión y lote. Pendiente la adjudicación automática de las respuestas y la conciliación con rubros ya importados.

[Bibliotecas de nudos y suministro · 0.262](catalogo-nudos.md) · Reutilizar fichas y comparar ofertas de cabezas y acopladores por precio, existencias y entrega. Separar los ensayos y requisitos de cada obra. Pendientes la disponibilidad en vivo, reservas y enlace a MRP, fletes fijos y tarifas por volumen.

[Rediseño comercial de nudos · 0.261](catalogo-nudos.md) · Lectura asistida por IA de fichas y ensayos de LumoraCloud por página, revisión de unidades y lote, alternativas físicas en Blender con vista previa y recálculo. Pendientes la validación con documentos de proveedores reales, la lectura de tablas entre páginas y la revisión sísmica especializada.

[Catálogos y ensayos de nudos · 0.260](catalogo-nudos.md) · Verificar fichas y ensayos por proyecto desde LumoraCloud, revisar lotes por grupo y conservar evidencia en Blender e IFC. Quedan por cubrir lotes distintos dentro de un mismo grupo, autenticidad de certificados, protocolos cíclicos completos e inspección en obra.

[Rediseño de nudos · 0.259](nudos-columnas.md) · En Blender, coordinar filas de vigas, ganchos, cabezas de anclaje y acopladores de columnas con vista previa y recálculo. Consultar conflictos por línea en Lumora y dispositivos por separado en IFC4. Pendientes la calificación sísmica de cada producto, las transiciones de sección y los encuentros no ortogonales.

[Continuidad de columnas entre pisos · 0.258](continuidad-columnas.md) · En Blender, proponer barras continuas o traslapes alternados por línea, revisar arranques y confinamiento en cada junta y consultar los pendientes en Lumora. En IFC, distinguir barras de la sección y piezas físicas.

[Optimización de columnas de hormigón · 0.257](espectro-espacial.md#optimización-de-columnas) · Comparar secciones X/Y, longitudinales, cercos y trabas en Blender. Verificar P–Mx–My y derivas estáticas y espectrales por piso y dirección antes de aplicar. Consultar el cambio por columna en Lumora y en la memoria. En el ensayo armado de una planta se resolvieron los cuatro excesos. Siguen abiertos los controles profesionales del detalle, la continuidad entre pisos y la comprobación externa del diseño.

[Dimensionamiento espectral y corrección de derivas · 0.256](espectro-espacial.md#dimensionamiento-y-derivas) · En Blender, revisar vigas, columnas y muros macizos con las envolventes CQC, recalcular secciones y aprobar la propuesta. En Lumora, consultar el cambio de deriva y los controles pendientes. Quedan el contraste de esfuerzos espectrales de diseño con ETABS nativo, los muros con vanos y la revisión de torsión resistente.

[Torsión accidental, P-Δ y direcciones · 0.255](espectro-espacial.md#torsión-accidental-y-estabilidad) · Recalcular masas desplazadas y comparar los resultados por piso mediante las flexibilidades de Blender, ETABS y OpenSees. Quedan la componente vertical, las curvas de sitio completas, la verificación nativa en ETABS y las envolventes espectrales para dimensionar miembros.

[Espectro espacial y masa participante · 0.254](espectro-espacial.md) · Extraer modos por objetivo en los dos ejes con matrices dispersas en Blender, revisar CQC y SRSS por piso y contrastar la respuesta con OpenSees.

[Derivas, cortante y respuesta modal · 0.253](respuesta-lateral.md) · Comparar cada par de motores, identificar los pisos y modos fuera de margen y priorizar las comprobaciones del modelo.

[Comparación por combinación de carga · 0.252](comparacion-3d.md) · Revisar en Blender y Lumora las diferencias entre Blender, ETABS y OpenSees. Enfocar el apoyo, nudo, corte o lámina con el mayor exceso sobre las tolerancias del proyecto.

[Coordinación de barras y terreno en Lumora · 0.251](control-estructura-terreno.md) · Contrastar ETABS y Tekla por planta, fase y posición sobre la superficie y el eje de Civil 3D en Blender. Revisar diferencias en 3D y exportar el control por abscisa.

[Contacto y cortes comunes · 0.243](verificacion-puente.md) · Recalcular la comparación con OpenSees. La lectura de tensiones 0.242 quedó sustituida.

[Submodelo jerárquico Q9 · 0.241](submodelo-q9.md) · Detalle de cortes, equilibrio local y contraste de mallas con los ejes finales.

[Refinamiento por errores de torsión y fatiga · 0.240](refinamiento-dirigido.md) · Cortes pendientes, paneles intervenidos y nuevas posiciones de ejes móviles.

[Lámina Q9 y puntos de Gauss · 0.239](lamina-q9.md) · Torsión y rangos de fatiga por vano con integración 3×3 y control de malla.

[Cortes físicos de la unión · 0.238](cortes-union.md) · Acoplamiento sobre el ancho del alma y recuperación de esfuerzos y rangos en cinco cortes por viga y vano.

[Uniones losa–viga · 0.237](lamina-local.md) · Matrices dispersas, refinamiento local independiente y recuperación equilibrada para comparar esfuerzos y fatiga.

[Apoyo parcial y barrido vehicular · 0.236](apoyo-parcial.md) · Contacto sin tracción, refinamiento por bordes y verificación conjunta.

[Contacto y refinamiento adaptativo · 0.235](contacto-tablero.md) · Huellas de neumáticos, placas de apoyo y convergencia por alternativa.

[Tablero de lámina · 0.234](tablero-lamina.md) · Continuidad, radio, esviaje, fatiga y redimensionamiento de apoyos y cimentaciones.

[Parrilla espacial de puentes · 0.233](puente-espacial.md) · Cargas móviles, torsión, espectro multimodal CQC y redimensionamiento de vigas y cabezales.

[Estructura de puentes · 0.232](estructura-puente.md) · Anteproyecto de hormigón armado con trenes móviles, interacción suelo–estructura y ejes de barras en Blender y Civil 3D.

[Estribos y cimentaciones · 0.231](cimentaciones-puente.md) · Predimensionamiento de estribos, encepados, pilotes perforados, enrocado y filtro. Pendientes el estudio geotécnico por apoyo, las verificaciones estructurales y sísmicas y el ensayo en DWG real.

[Puentes · 0.230](puentes-acoplados.md) · Comparación de luces y pilas, socavación preliminar, transporte de fondo y retorno del cauce a las alcantarillas. Pendientes la calibración de campo, la verificación de estribos y la validación normativa del proyecto.

[Cauces 2D · 0.229](cauces-2d.md) · Envolvente de diseño por período, obstrucción por cruce y recálculo hidráulico del puente en Blender y Civil 3D.

[Red de drenaje · 0.228](drenaje-integral.md) · Cunetas, bajantes, disipación, enrocado y simulación de desbordes sobre el terreno.

[Hidrología vial · 0.227](hidrologia-vial.md) · Cuencas en TIN, IDF, control de alcantarillas, socavación y obras físicas de anteproyecto.

[Obras viales · 0.226](obras-transversales.md) · Alcantarillas, muros y estabilización por alternativa. Guías 3D de anteproyecto y costos por tramo.

[Planta y rasante · 0.225](proyecto-vial.md) · LUMORAPREDIOS, costos por tramo, drenaje, estabilidad e interferencias. Pendiente validación con DWG real.

**Actualización 0.224 · CIV-02.** [Alineamiento y articulados](eje-articulado.md). Pendientes pruebas en Civil 3D 2027, ejes asimétricos, doble articulación, optimización con predios y servicios, drenaje por lado y estabilidad de taludes.

**Actualización 0.223 · CIV-02.** [Clotoides, sobreanchos y camión rígido](clotoides.md). Se incorporan espirales del eje original y objetivos por región. Pendientes el contraste en DWG y en campo, diseño de nuevos ejes, semirremolques, drenaje por lado y estabilidad de taludes.

**Actualización 0.222 · CIV-02.** [Peraltes y transiciones](peraltes.md) en arcos circulares. Pendientes prueba nativa en DWG, clotoides, sobreanchos, objetivos automáticos, drenaje por lado y estabilidad de taludes.

**Actualización 0.221 · CIV-02.** [Visibilidad en 3D](visibilidad-3d.md) por carril y sentido contra la calzada, los taludes, el TIN y obstáculos marcados. Pendientes el contraste en DWG y en campo, peraltes y transiciones, estabilidad de taludes y redes de drenaje.

**Actualización 0.220 · CIV-02.** [Controles NEVI-12](rasante-nevi.md) para rasantes pavimentadas. Pendientes la prueba de creación en Civil 3D, visibilidad con obstáculos en 3D, estabilidad de laderas, peraltes y redes completas de drenaje.

**Actualización 0.219 · CIV-02.** [Optimización de rasante](rasante.md) con aprovechamiento por suelo, equipos y ventana de obra. Pendientes de validación en Civil 3D, curvas verticales, estratos y nivelación de flotas.

**Actualización 0.218 · CIV-02.** [Diagrama de masas](diagrama-masas.md). Compensación, préstamos, botaderos y transporte por tramo con Presupuestos y Planificación. Pendientes de campo y materiales heterogéneos en la guía.

**Actualización 0.217 · CIV-02.** [Materiales del corredor y Mediciones](materiales-corredor.md). Áreas por código, volúmenes por progresiva, transporte y asociación con rubros. Queda contrastar las cantidades con un DWG nativo.

**Actualización 0.216 · CIV-02.** [Secciones, sólidos, tierras y coordinación](secciones-corredores.md). Se incorporan los ensamblajes por progresiva, las cantidades por tramo y los cruces con redes y cimentaciones. Queda contrastar el resultado con las tablas de Civil 3D en un DWG real, ampliar códigos y capas de materiales y comprobar holguras de proyecto.

**Actualización 0.215 · CIV-02.** [Obra lineal y redes](obra-lineal.md). El enlace de terreno compara también alineamientos, perfiles, rasantes, líneas características de corredores, tuberías, pozos y accesorios. Prueba sintética de dos revisiones en Blender. Pendiente contraste con un DWG nativo en Windows.

**Entrega 0.214 · Coordinación de los cuatro conectores.** [Tres hitos, barras y control de cotas](hitos-y-cotas.md). Se ensayaron dos revisiones de terreno y CAD, giros entre barras, conflictos y relectura de JSON en Blender. Falta contrastar el circuito con un proyecto real en los cuatro programas de Windows.

**Piloto 0.192.** [Sólidos y Xref de AutoCAD, retorno de superficies y datos de Revit en Bonsai](coordinar-terreno.md). Próxima validación en Windows con AutoCAD y Civil 3D 2027, un RVT real y la interfaz instalada de Bonsai. Comprobar dos empresas, las cantidades contra la tabla de Revit y la preservación de ediciones. Queda pendiente el retorno paramétrico ACIS y Toposolid.

**Piloto 0.191.** El [primer piloto transversal](coordinar-terreno.md) reúne en Blender el terreno LandXML de Civil 3D, una estructura DXF 3D, una planta ya interpretada y una losa del conector Revit. Próximo paso del piloto en Windows. Abrir la devolución en Revit 2027, comprobar tres hitos sobre un DWG real, revisar el datum vertical y validar la publicación en Archivos desde dos contextos. [Historial, versiones y límites de cada entrega](continuidad-addins.md).

En la fase 3 ya se pueden ensayar los encuentros volumétricos y contrastar el borde con OpenSees, ETABS o SAP2000. Siguen pendientes la validación de las tensiones locales, las dimensiones reales de obra y el cotejo con una formulación 3D independiente. [Alcance de 0.190](../structures/README.md#encuentro-completo-3d-y-contraste-de-borde).

## Prioridades

| Frente | Base disponible | Próxima evidencia de cierre |
| --- | --- | --- |
| INT-01 · LumoraCloud y Archivos | Apertura y guardado en contexto de empresa, publicación opcional | Dos empresas editan copias internas y publican con permiso. Verificar autor, origen, contrato si corresponde, historial, actividad y reintento idempotente. |
| REV-01 a 03 · Revit ↔ Blender | Lotes, recuperación de errores por pieza, comparación y recuperación nativa parcial | Probar RVT local y Autodesk Docs con más de 5.000 objetos en Revit 2027. Interrumpir y reanudar, mover y borrar en ambos lados, resolver por lote. Verificar PBR, unidades, norte, anfitriones, cotas, familias purgadas, armaduras, acopladores y conectividad MEP. |
| CAD-01 y 02 · AutoCAD 2D → Revit y Blender | Lectura de plantas, bloques dinámicos, referencias externas y asistencia de clasificación | Usar dos versiones DWG con unidades distintas. Revisar niveles, ejes, vanos, estructura, instalaciones, cambios locales, armado y pasos. Repetir el envío sin duplicar. |
| CAD3D-01 a 03 · AutoCAD 3D | DXF 3D y sólidos teselados .lmcad con identidad de inserción, Xref, comparación y control de bases en Blender. | Validar cambios de vaciados y Xref en un DWG real, materiales y retorno de geometría nativa ACIS. |
| CIV-01 y 02 · Civil 3D | LandXML, superficies TIN, balance con triangulación común, hitos y control de barras por cota y abscisa. | Contrastar el datum y las revisiones en obra. Validar PK y conectividad en Civil 3D. Completar secciones transversales, subensamblajes, curvas de tuberías y coberturas. |
| MEP-01 · Instalaciones | Alternativas de recorrido, hidráulica y calibración compartida | Verificar derivaciones, pendientes, accesorios comerciales, costos y resultados con un proyecto real. Separar calibración y validación independiente con curvas y ensayos de LumoraCloud. |
| ETA-01 y 02 · Blender, ETABS, SAP2000 y OpenSees | Barras con planta de origen, resultados con ejes coordinados en Blender, reacciones, desplazamientos y esfuerzos con alertas 3D, derivas, cortante basal, períodos, masa efectiva XY y recortes HEX8. | Comparar apoyos, reacciones y esfuerzos de un edificio real con ETABS y OpenSees. Verificar por separado los tres apoyos y dos esquinas de muro. |
| TEK-01 · Tekla Structures | Barras con GUID y fase de origen, comparación con ETABS y ubicación por cota y abscisa. | Actualizar en taller por GUID y fase. Revisar placas, cartelas, pernos, soldaduras, anclajes y armaduras, planos y cantidades. |
| BIM-01 · Blender, Bonsai, Revit y visores | Intercambio IFC, GLB y datos de familia | Comprobar Categoría, Familia, Tipo, propiedades con unidad, fabricante, autor y licencia. Validar familias privadas y publicadas en Biblioteca, materiales y recorridos en Interiorismo y LumoraScene. Revisar originales BLEND y JSON. |
| MED-01 · Mediciones y planificación | Cuantificación y vinculación de partidas | Trazar hasta el elemento o medición independiente y el rubro. Probar la capa gráfica sin alterar el BIM, avance 4D, acero en kg, traslapes, corte y retales hacia MRP. Las compras se gestionan fuera de Presupuestos. |

## Civil 3D ↔ Revit ↔ Blender ↔ Lumora

**CIV-01 · Implantación y movimiento de tierras.** Partir del [complemento Civil 3D 2027](../civil3d/README.md). Su salida actual de alineamientos usa una polilínea muestreada por progresiva. Registrar ese carácter aproximado donde corresponda.

1. Preparar dos superficies TIN con perímetro, huecos y líneas de quiebre. Registrar CRS horizontal, datum y unidad vertical, proyección, norte, origen local y tres hitos no colineales. Acordar tolerancias del proyecto y guardar la transformación de ida y vuelta.
2. Publicar la revisión en Archivos y contrastar cotas, extensión y triangulación en Blender, Revit y Modelos BIM. Registrar qué conserva cada vía nativa, LandXML o IFC 4.3. Evitar aplicar dos veces la transformación.
3. Cambiar una plataforma, conservar una edición local y repetir. Identificar las superficies de origen y destino. Comparar corte, relleno y balance sobre la misma huella y con la misma convención de signos. Llevar las cantidades aprobadas a Mediciones sin duplicarlas.
4. Ensayar el retorno de una modificación aprobada. Registrar cualquier pérdida de topología, metadatos o parametrización y conservar la fuente.

**CIV-02 · Obra lineal y redes.** Reproducir alineamientos, perfiles longitudinales, rasante, progresivas, secciones, corredores y redes de gravedad y presión. Cambiar una pendiente y verificar cotas de solera, pozos, cobertura, interferencias, cantidades y efecto en cimentaciones antes de aceptar. Contrastar las consultas de Dynamo Civil con la paleta nativa.

## AutoCAD 3D ↔ Blender y Revit ↔ Lumora

**CAD3D-01 · Lectura e identidad.** Preparar un DWG en milímetros y una referencia externa en metros con sólidos ACIS, vaciados, superficies, mallas, caras, polilíneas 3D y un bloque anidado repetido, girado y reflejado. Registrar documento, identificador de entidad, ruta de instancia, estado dinámico, transformaciones locales y globales, capas, propiedades y materiales. Verificar que cada inserción conserve su ubicación. Mantener el DWG original en Archivos.

**CAD3D-02 · Edición y semántica.** Priorizar representación de contorno cuando el destino la soporte. Registrar tolerancia, geometría y motivo si requiere teselación. En Blender comprobar contornos, normales, mallas cerradas, huecos y material. En Revit proponer familias y elementos nativos solo si los parámetros, ejes, anfitriones y dimensiones se pueden reconstruir. Identificar geometría de referencia o DirectShape. La IA propone equivalencias revisables por pieza o lote.

**CAD3D-03 · Segunda revisión y retorno.** Mover una inserción, cambiar un vaciado, sustituir una Xref y borrar un sólido. Editar otra pieza simultáneamente en destino. Comparar ambas revisiones, aislar conflictos y devolver únicamente cambios aprobados. Medir desviaciones de coordenadas, áreas y volúmenes por sólido válido. Comprobar que un segundo envío idéntico no crea objetos y que las geometrías abiertas no se contabilizan como volumen. Registrar conversiones irreversibles antes de publicar.

## Otros conectores que siguen pendientes de prueba

- **Dynamo Revit y Civil 3D, Navisworks.** Validar consultas por revisión, federación, selección e incidencias vinculadas a los elementos y al responsable.
- **SketchUp y Archicad.** Contrastar instancias, materiales, propiedades, unidades y cantidades contra Archivos y Modelos BIM.
- **Excel, Project y Primavera P6.** Verificar correspondencia de rubros, calendarios, línea base, avance y reimportación XER. Documentar la diferencia entre panel nativo y conversión.
- **Power BI y automatizaciones.** Verificar permisos de lectura, aislamiento por empresa, eventos repetidos y conciliación con las revisiones publicadas.

## Registro de prueba por proyecto

Guardar versiones de complementos y programas, archivo de origen y revisión, aplicación de destino, rol, unidades, tolerancias acordadas, conteos y diferencias, evidencias y responsable de revisión. Registrar avisos corregibles. Si una capacidad no está disponible, dejar explícita la parte pendiente. Una compilación satisfactoria no acredita un intercambio bidireccional en el programa de escritorio.

### Blender 0.265 · Cotizaciones de nudos
Comparación de respuestas de proveedores para el faltante neto de cabezas y acopladores, con reparto por costo puesto en obra o plazo, IVA, fletes, escalas de descuento, mínimos y revisión en Compras. Véase [el flujo y sus supuestos](catalogo-nudos.md#costo-puesto-en-obra-en-blender-0265).

### Blender 0.266 · Entregas parciales de nudos
Asignación de dispositivos a actividades y comparación de entregas por semana con consolidación de órdenes y fletes. Véase [el flujo por actividad](catalogo-nudos.md#entregas-por-actividad-en-blender-0266).

### Blender 0.267 · Bodega y entregas de nudos
El costo de anticipar entregas y el espacio ocupado se contrastan con el cronograma antes de preparar pedidos en Compras. Véase [capacidad y costo de almacenamiento](catalogo-nudos.md#capacidad-y-costo-de-almacenamiento-en-blender-0267).

### MRP, Bodega y Contabilidad · Seguimiento de nudos

Tras la aprobación en Compras, consulta las [reservas y el costo real en Lumora](catalogo-nudos.md#reservas-y-costo-real-en-lumora). Blender conserva el cálculo previo al pedido. La disponibilidad de las siguientes propuestas refleja las entradas pendientes y las existencias físicas por lote de fabricante.

### MRP · Entregas según el avance real

Desde las actividades y los lotes vinculados en Blender, MRP [reprograma las entregas y las reservas de espacio](catalogo-nudos.md#reprogramación-por-avance-real). Para los saldos emitidos, [el proveedor confirma la entrega o propone otra fecha en Lumora](catalogo-nudos.md#acordar-la-nueva-fecha-con-el-proveedor). MRP [envía correos y recordatorios al proveedor](catalogo-nudos.md#correos-y-plazos-de-respuesta) y alerta a Compras ante la falta de respuesta. Compras decide las contrapropuestas y puede registrar acuerdos externos. La recepción y el egreso siguen siendo la fuente de ocupación real y de los asientos de almacenamiento.
