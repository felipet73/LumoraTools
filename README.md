# LumoraTools

[IFC vial · Presupuestos, Planificación y Planillas](docs/medicion-vial-ifc.md)

[Franjas de rodadura y extremos · 0.246](docs/verificacion-puente.md) · Recalcular la comparación con OpenSees. La lectura de tensiones 0.242 quedó sustituida.

[Submodelo jerárquico Q9 · 0.241](docs/submodelo-q9.md) · Detalle de cortes, equilibrio local y contraste de mallas con los ejes finales.

[Refinamiento por errores de torsión y fatiga · 0.240](docs/refinamiento-dirigido.md) · Cortes pendientes, paneles intervenidos y nuevas posiciones de ejes móviles.

[Lámina Q9 y puntos de Gauss · 0.239](docs/lamina-q9.md) · Torsión y rangos de fatiga por vano con integración 3×3 y control de malla.

[Cortes físicos de la unión · 0.238](docs/cortes-union.md) · Acoplamiento sobre el ancho del alma y recuperación de esfuerzos y rangos en cinco cortes por viga y vano.

[Uniones losa–viga · 0.237](docs/lamina-local.md) · Matrices dispersas, refinamiento local independiente y recuperación equilibrada para comparar esfuerzos y fatiga.

[Apoyo parcial y barrido vehicular · 0.236](docs/apoyo-parcial.md) · Contacto sin tracción, refinamiento por bordes y verificación conjunta.

[Contacto y refinamiento adaptativo · 0.235](docs/contacto-tablero.md) · Huellas de neumáticos, placas de apoyo y convergencia por alternativa.

[Tablero de lámina · 0.234](docs/tablero-lamina.md) · Continuidad, radio, esviaje, fatiga y redimensionamiento de apoyos y cimentaciones.

[Parrilla espacial de puentes · 0.233](docs/puente-espacial.md) · Cargas móviles, torsión, espectro multimodal CQC y redimensionamiento de vigas y cabezales.

[Estructura de puentes · 0.232](docs/estructura-puente.md) · Anteproyecto de hormigón armado con trenes móviles, interacción suelo–estructura y ejes de barras en Blender y Civil 3D.

[Estribos y cimentaciones · 0.231](docs/cimentaciones-puente.md) · Predimensionamiento de estribos, encepados, pilotes perforados, enrocado y filtro. Pendientes el estudio geotécnico por apoyo, las verificaciones estructurales y sísmicas y el ensayo en DWG real.

[Puentes · 0.230](docs/puentes-acoplados.md) · Comparación de luces y pilas, socavación preliminar, transporte de fondo y retorno del cauce a las alcantarillas. Pendientes la calibración de campo, la verificación de estribos y la validación normativa del proyecto.

[Cauces 2D · 0.229](docs/cauces-2d.md) · Envolvente de diseño por período, obstrucción por cruce y recálculo hidráulico del puente en Blender y Civil 3D.

[Red de drenaje · 0.228](docs/drenaje-integral.md) · Cunetas, bajantes, disipación, enrocado y simulación de desbordes sobre el terreno.

[Hidrología vial · 0.227](docs/hidrologia-vial.md) · Cuencas en TIN, IDF, control de alcantarillas, socavación y obras físicas de anteproyecto.

[Obras viales · 0.226](docs/obras-transversales.md) · Alcantarillas, muros y estabilización por alternativa. Guías 3D de anteproyecto y costos por tramo.

[Planta y rasante · 0.225](docs/proyecto-vial.md) · LUMORAPREDIOS, costos por tramo, drenaje, estabilidad e interferencias. Pendiente validación con DWG real.

[Ejes y vehículos articulados · 0.224](docs/eje-articulado.md) · Alternativas de trazado, seguridad y movimiento de tierras.

[Clotoides, sobreanchos y camión de diseño · 0.223](docs/clotoides.md) · Barrido por sentido y asignación de objetivos.

[Peraltes y transiciones · 0.222](docs/peraltes.md) · Curvas circulares, estabilidad lateral y drenaje.

[Visibilidad de parada en 3D · 0.221](docs/visibilidad-3d.md) · Revisión por sentido con obstáculos de la escena y terreno.

[Rasante vial de Ecuador · 0.220](docs/rasante-nevi.md) · Parábolas, parada, cunetas, taludes y estratos.

[Rasante alternativa · 0.219](docs/rasante.md) · Suelos, maquinaria y plazo de Planificación.

[Diagrama de masas · 0.218](docs/diagrama-masas.md) · Optimización de acarreos y costos por tramo.

**[Plan de complementos · Civil 3D, AutoCAD 3D, Revit, Blender, ETABS y Tekla](docs/plan-addins.md)** · [Historial de entregas](docs/continuidad-addins.md)

### Civil 3D y Blender 0.217 · Capas y Presupuestos

[Medir por material, configurar factores y vincular rubros](docs/materiales-corredor.md).

### Civil 3D y Blender 0.216 · Secciones y movimiento de tierras

[Revisa secciones por progresiva, mide el corredor y selecciona interferencias](docs/secciones-corredores.md). Exporta el desglose por tramo a CSV.

### Civil 3D y Blender 0.215 · Obra lineal

[Revisa ejes, terreno y rasante por progresiva, corredores y redes](docs/obra-lineal.md). Compara dos revisiones del mismo DWG en Blender y aplica los cambios sin conflicto.

### Blender 0.214 · Coordinación 3D

[Implanta AutoCAD 3D, Civil 3D, Tekla y ETABS por tres hitos](docs/hitos-y-cotas.md). Compara las cotas de barras y sólidos con la superficie de Civil 3D y exporta los puntos pendientes en CSV.

### Blender 0.213 · Partes diarios

En el corte de Presupuestos consulta horas de personal y equipos junto al costo ejecutado por rubro, habitación y departamento.

### Blender 0.212 · Costos por habitación y rubro

En **Costos de Presupuestos · JSON**, cambia entre departamento, habitación, rubro y detalle para contrastar el presupuesto con Bodega, mano de obra, equipos y gastos del corte.

### Blender 0.211 · Comparación con Presupuestos

Desde Habitaciones y departamentos abre **Costos de Presupuestos · JSON** para consultar el corte de Lumora por departamento. El informe es de solo lectura.

### Blender 0.210 · Acabados y costos por departamento

En **Habitaciones y departamentos** mide piso, cielo, paredes y rodapié, reparte muros, losas e instalaciones por área o por partes iguales y exporta el detalle. [Guía de medición](docs/coordinar-terreno.md#acabados-y-costos-compartidos).

### Blender 0.209 · Habitaciones y desviaciones de consumos

En **N → Lumora**, abre **Habitaciones y departamentos** para administrar IfcSpace e IfcZone. **Desviaciones IFC · Bodega** colorea las piezas por consumo y permite revisar costos, actividades y respaldos. [Guía y criterios de comparación](docs/coordinar-terreno.md#habitaciones-y-departamentos).

### Blender 0.208 · Consumo real de Bodega

En **Seguimiento**, abre la planificación de la obra y selecciona el modelo. Compara los recursos presupuestados y programados con el uso confirmado por rubro, tarea y elemento. Revisa y distribuye consumos compartidos antes de actualizar el IFC. [Guía de Bodega](docs/coordinar-terreno.md#consumo-real-de-bodega).

### Blender 0.207 · Seguimiento en Bonsai y medidas nativas

Desde **Lumora en Blender → Seguimiento**, revisa y lleva presupuestos, APU, recursos, tareas y avance al IFC de Bonsai. En el retorno a Revit se puede exigir una familia anidada con dimensiones editables sin el complemento. [Guía y límites](docs/coordinar-terreno.md#seguimiento-desde-lumora).

### Blender 0.206 · Inclinación y giro continuos en familias anidadas

En **Cuerpo de la familia → Continua · plantillas restrictivas**, el [receptor de Revit](https://github.com/felipet73/LumoraRevitAPI/pull/33) busca una solución anidada nativa. Si Revit impide la deformación por fórmulas, puede recalcular la pieza con el complemento al editar los ángulos de instancia. Comprueba la modalidad en la revisión antes de aceptar. [Configuración y límites](docs/coordinar-terreno.md#ángulos-continuos-en-plantillas-restrictivas).

### Blender 0.205 · Cuerpos anidados y conexiones de Revit

En **Generar con IA → Continua → Familia nativa de Revit** revisa **Cuerpo de la familia**. El modo automático propone un cuerpo adaptativo para una ventana o un equipo con secciones no paralelas y conserva el corte o los puertos en la familia principal. [Opciones de anidación y límites](docs/coordinar-terreno.md#cuerpos-anidados-en-revit).

### Blender 0.204 · Inclinación y giro en familias adaptativas de Revit

En **Generar con IA → Superficie → Continua** mantén activa **Familia nativa de Revit**. En **Inclinación y giro** elige **Detectar con IA** o **Exigir ángulos editables**. El [receptor de Revit](https://github.com/felipet73/LumoraRevitAPI/pull/33) vuelve a comprobar los perfiles y prueba la variación angular con los extremos necesarios fijos. [Guía de revisión](docs/coordinar-terreno.md#secciones-no-paralelas-y-ángulos-editables).

### Blender 0.203 · Plantillas automáticas para perfiles inclinados y con giro

En **Generar con IA → Superficie → Continua** deja activada **Familia nativa de Revit**. El análisis local distingue inclinación y giro. El [complemento Revit 0.203](https://github.com/felipet73/LumoraRevitAPI/pull/33) prueba bases compatibles y muestra la elegida antes de aplicar. [Alcance y configuración](docs/coordinar-terreno.md#plantillas-automáticas-en-revit).

### Blender 0.202 · Familias curvas nativas para Revit

**Familia nativa de Revit** queda activa por defecto para superficies continuas. El [receptor de Revit](https://github.com/felipet73/LumoraRevitAPI/pull/33) ensaya los parámetros, el vano y los puertos antes de ofrecer la familia. Una vez creada la RFA nativa puedes cambiar sus medidas sin Lumora. [Alcance y pruebas](docs/coordinar-terreno.md#superficies-continuas-y-vanos-libres).

### Blender 0.201 · Superficies continuas de Bonsai

En **N → Lumora → Revisar familia y tipo en Revit → Generar con IA** puedes ajustar curvas a secciones inclinadas, definir el perfil de un vano y configurar una tolerancia de ajuste. Requiere el [complemento Revit actualizado](https://github.com/felipet73/LumoraRevitAPI/pull/33). [Alcance y pasos de prueba](docs/coordinar-terreno.md#superficies-continuas-y-vanos-libres).

### Blender 0.200 · Doble curvatura y transiciones con giro

Usa **N → Lumora → Revisar familia y tipo en Revit → Generar con IA**. El análisis local reconoce sólidos con secciones horizontales que cambian de tamaño, forma o giro. El [receptor de Revit 2027.3](https://github.com/felipet73/LumoraRevitAPI/pull/33) reconstruye las conexiones entre perfiles desde las caras trianguladas. [Alcance y pruebas](docs/coordinar-terreno.md#doble-curvatura-y-transiciones-con-giro).

### Blender 0.199 · Familias con varias secciones

La IA local analiza cuerpos escalonados, huecos y transiciones entre perfiles. Usa **N → Lumora → Revisar familia y tipo en Revit → Generar con IA** y el [receptor de Revit actualizado](https://github.com/felipet73/LumoraRevitAPI/pull/33). [Ajustes de vanos, anfitriones y puertos](docs/coordinar-terreno.md#ajustes-al-cambiar-de-tamaño).

### Blender 0.198 · Generar familias con IA local

En **N → Lumora → Revisar familia y tipo en Revit** deja la búsqueda automática o usa **Generar con IA**. Instala también [Revit 2027.3 actualizado](https://github.com/felipet73/LumoraRevitAPI/pull/33). [Geometría, anfitriones y puertos](docs/coordinar-terreno.md#generación-paramétrica-local).

### Blender 0.197 · Biblioteca de Familias y plantillas

Si falta una familia en el RVT, el [receptor de Revit](https://github.com/felipet73/LumoraRevitAPI/pull/33) busca archivos RFA autorizados en la Biblioteca de Lumora y prueba bases locales. En **N → Lumora → Revisar familia y tipo en Revit** puedes indicar el origen y el código o SKU. [Preparación y límites](docs/coordinar-terreno.md#biblioteca-y-plantillas).

### Blender 0.196 · Familia y tipo de Revit

En una pieza de Bonsai vinculada, activa **N → Lumora → Revisar familia y tipo en Revit**. Puedes sugerir los nombres o elegir al recibir el cambio en el [complemento actualizado de Revit](https://github.com/felipet73/LumoraRevitAPI/pull/33). [Cómo elegir, crear y comprobar el tipo](docs/coordinar-terreno.md#familia-y-tipo-de-revit).

### Blender 0.195 · Reconstrucción nativa desde Bonsai

Actualiza también [el receptor de Revit 2027](https://github.com/felipet73/LumoraRevitAPI/pull/33). En **Recibir de Blender → Solo nativos y familias** revisa la categoría de destino y las piezas que necesitan un nuevo ID de Revit. [Alcance, dependencias y controles](docs/coordinar-terreno.md#reconstrucción-nativa).

### Blender 0.194 · Devolver ediciones de Bonsai a Revit

Con el IFC activo, confirma las ediciones en Bonsai y selecciona las piezas vinculadas. En Revit usa **Lumora → Recibir de Blender → Solo nativos y familias**. Revisa las diferencias antes de aplicar. [Flujo de trabajo y límites](docs/coordinar-terreno.md#devolver-ediciones-de-bonsai-a-revit).

### Blender 0.193 · Revit y Bonsai, AutoCAD y Civil 3D

Con Bonsai activo, **N → Lumora → Vincular a Bonsai al aplicar Revit** viene activado por escena. Aplica la revisión para vincular automáticamente las piezas aceptadas y actualizar su clase, planta, propiedades y cantidades. Las diferencias con datos locales aparecen en **Seleccionar avisos**. Para completar una importación anterior usa **Vincular Revit a Bonsai**. En AutoCAD 2027, **LUMORASOLIDOS** extrae mallas de sólidos y referencias cargadas. [Instalación, pruebas, cantidades y límites](docs/coordinar-terreno.md).

### Blender 0.191 · Terreno y CAD 3D

En **N → Lumora → Terreno y CAD 3D**, compara el LandXML de Civil 3D o el DXF ASCII con caras 3D desde Archivos o desde tu equipo. Selecciona el marco de Revit si el dibujo está en coordenadas compartidas. Revisa la planta y aplica únicamente las piezas marcadas. [Piloto de dos revisiones, cantidades y límites](docs/coordinar-terreno.md).

### Blender 0.190.1 · Progreso al aplicar revisiones de Revit

En **N → Lumora → Comparar con Revit**, marca las piezas y confirma **Aplicar piezas**. En la vista 3D y el panel verás la etapa, el porcentaje de esa etapa, la cantidad procesada, el ID actual y el tiempo transcurrido. La barra vuelve a empezar al cambiar de etapa. Blender cede el control entre tandas. Una malla compleja o el guardado final pueden tardar. **Esc** durante el procesamiento revierte la aplicación y conserva las decisiones para reintentar antes de guardar el historial.

El total examinado por Revit puede incluir elementos propios de una vista o sin geometría exportable. Compara los **registros recibidos** con el envío confirmado por Revit, incluidas las bajas. El resumen separa los marcados, las exclusiones y las fallidas comunicadas por Revit. Las mallas reparadas ya se incluyen en las piezas aplicadas. El modo sin interfaz y el envío directo sin revisión conservan el procesamiento síncrono.

### Blender 0.190 · Encuentro completo 3D y contraste de borde

En **Estructuras → Pórtico**, importa los resultados de la misma revisión y activa **Encuentro completo 3D y contraste de borde** dentro de la sección conjunta. Se resuelve la unión de hormigón con muro o columna y se vuelve a calcular con los desplazamientos y giros del motor externo. El **Expediente local ZIP** conserva las comprobaciones de borde sin duplicar las matrices de comparación global. [Uso y límites del cálculo](structures/README.md#encuentro-completo-3d-y-contraste-de-borde).

### Blender 0.189 · Sección conjunta losa–viga

En **Estructuras → Pórtico**, activa el acoplamiento y **Optimizar apoyos y muros**. La opción **Sección losa–viga y tensiones equilibradas** descuenta el hormigón común de la rigidez de las vigas y comprueba la transferencia mediante las reacciones de ambos lados de cada cara. [Procedimiento y límites](structures/README.md#fase-3--sección-conjunta-y-tensiones-equilibradas--0189).

### Blender 0.188 · Transferencia en apoyos y muros

En **Estructuras → Pórtico → Analizar sensibilidad de cortes → Acoplar láminas y sólidos**, usa **Optimizar apoyos y muros** para comparar la sensibilidad y los saltos de fuerza antes y después del ajuste. [Procedimiento, hipótesis y controles previos al armado](structures/README.md#fase-3--transferencia-en-apoyos-y-muros--0188).

### Blender 0.187 · Acoplar láminas y sólidos

En **Estructuras → Pórtico → Analizar sensibilidad de cortes**, revisa el equilibrio de fuerzas y momentos, la continuidad del desplazamiento y el efecto del corte en el sólido. La franja de transición se visualiza en Blender y los resultados se consultan en Lumora. [Uso, tolerancias y límites](structures/README.md#fase-3--acoplamiento-local-de-láminas-y-sólidos--0187).

### Blender 0.186 · Sensibilidad de los cortes

En **Estructuras → Pórtico → Analizar sensibilidad de cortes**, compara tres márgenes, el radio de los vanos frente a la arista recta y las fuerzas a ambos lados de las secciones de transmisión. Revisa las zonas en Blender, la memoria y Lumora. Sin detalle de obra, el ensayo queda marcado como hipótesis. [Campos, tolerancias e interpretación](structures/README.md#fase-3--sensibilidad-de-cortes-y-superficies-de-transmisión--0186).

### Blender 0.185 · Sólidos locales en extremos de muros y esquinas

Tras calcular con láminas y apoyos por superficie, pulsa **Resolver pendientes con sólidos 3D** en **Lumora → Estructuras → Pórtico**. Se continúa el refinamiento global y se comprueban los recortes con hexaedros. Revisa la [guía de cálculo, visualización y límites](structures/README.md#fase-3--submodelos-sólidos-de-zonas-pendientes--0185). Los controles del edificio y del sólido se presentan por separado en Blender y Lumora. Las zonas con extremos inestables mantienen pendiente el armado de su anfitrión.

### Blender 0.163 · Golpe de ariete en alternativas de Revit

Compara parada de bombas, cierres de válvulas y consumos en el vínculo local o en el panel de AutoCAD de Blender mediante escenarios JSON de Revit. [Supuestos y límites del transitorio](docs/continuidad-addins.md#transitorios-compartidos-0163).

### Blender 0.162 · Contrastar el equilibrio de red con Revit

En Blender abre el vínculo Lumora y copia el código. En la revisión 3D de Revit entra en **Equilibrio de red**, configura los extremos y elige **Comparar con Blender**. También puedes guardar el escenario y abrirlo desde el panel de planos de AutoCAD en Blender. La comprobación calcula el mismo grafo en ambos motores sin alterar la escena. [Alcance](docs/continuidad-addins.md#equilibrio-de-red-con-revit-0162).

### Blender 0.161 · Hidráulica y costos del desvío

En **Comparar en Blender → Proponer desvíos → Hidráulica y costos**, usa la red configurada con Datos hidráulicos y condiciones de borde. También puedes comparar un tramo con caudal o carga disponible definidos, o por gravedad. Indica el diámetro interior y los precios instalados en USD por metro recto y por codo. Antes de aceptar, compara cada opción con el eje original, la capacidad sanitaria y los avisos. Los precios sin definir se muestran pendientes. Ver [alcance y supuestos](docs/continuidad-addins.md#fase-2--hidráulica-y-costos-0161).


### Blender 0.160 · Vista previa 3D de redes sanitarias y ramales

En **Comparar en Blender → Proponer desvíos**, activa las conexiones MEP. Ajusta la pendiente mínima para tuberías que ya tienen caída (1 % inicial, configurable según el diseño) y el radio al eje del proveedor. Con radio 0 se usa la referencia LR si coincide el diámetro exterior, o una estimación 1,5 D. Revisa la alternativa antes de seleccionarla. **Ver en 3D** dibuja el recorrido original en rojo, la propuesta en turquesa, las tomas y envolventes de obstáculos en ámbar y el acero en rosa. Gira y acerca la vista de Blender normalmente. **Cerrar vista previa MEP** retira las guías sin guardar mallas auxiliares.


### Blender 0.159 · Pasos de instalaciones en revisiones de AutoCAD

En **Comparar en Blender**, elige **Detectar interferencias** o **Proponer desvíos** y define la holgura por lado en mm. Revisa las filas MEP y los diámetros, las secciones y los choques con barras. **Marcar pasos en Blender** sustituye las reservas de ese dibujo por contornos auxiliares en la posición propuesta. Una reserva requiere revisión de estructura y de obra antes de perforar. Confirma los desvíos junto con sus dependencias. La comparación no cambia el modelo.


### Blender 0.158 · Encuentros de planta

Para coordinar revisiones, importa primero la planta de referencia en modo Objeto. Si el archivo viene de 0.157, compara primero la revisión original y acepta **Registrar base intacta**. Mantén el identificador del dibujo y aumenta la revisión. Al mover una columna, **Comparar en Blender** propone junto con ella los extremos de vigas, vértices de losa, centros de zapata y redes de tuberías o ductos que coincidían con el nudo. Activa la conexión MEP e incluye toda la red. Selecciona el conjunto para revisar sus barras y confirma una sola vez. Un conflicto conserva el grupo y permite seguir con los demás.

### Revisiones de AutoCAD con armado

Conserva el identificador del dibujo, incrementa la revisión y compara en la misma escena. Antes de aprobar un cambio puedes ver la cantidad de barras anterior y propuesta. Al aplicar, Lumora reajusta el armado reproducible de cada anfitrión aceptado. Conserva las opciones de armado guardadas, los objetos, los materiales y las propiedades propias. Si hay barras editadas, vanos incompatibles o el acero no cabe, se mantiene el conjunto original. Revisa los encuentros y recalcula la estructura antes de emitir planos.

### Armado por niveles

1. En modo Objeto abre **N → Lumora → Guía IA → Planta**. Pulsa **Reconocer planta** para leer las mallas visibles de la capa actual o activa **Solo selección visible**. Se usa el nivel BIM o una colección identificable como planta. Si faltan ambos datos, se estima una agrupación por cota de base o coronación con una tolerancia de 25 cm, sin escribir ese nivel en el modelo.
2. Comprueba los niveles con las flechas y revisa los avisos. El reconocimiento combina clase, nombre y geometría evaluada. Admite prismas rectangulares macizos de hormigón. Identifica expresamente los muros de corte y las zapatas ambiguas. Tras corregir niveles o piezas excluidas, vuelve a leer la planta.
3. Las propuestas locales usan los ajustes del proyecto o el armado existente. Para solicitar IA conecta la guía de Lumora, indica los criterios de los planos y pulsa **Proponer armado con IA**. El envío incluye nombres, posición, materiales y opciones de los pendientes del nivel. Puedes incluir todos los niveles. Se revisan hasta 40 anfitriones por consulta, sin mezclar plantas. Si se interrumpe el envío, se conservan los borradores.
4. La vista 3D distingue activa en verde, marcadas en azul y pendientes en naranja. Enfoca con la lupa o elige una malla y pulsa **Revisar selección 3D**. Usa **Revisar y ajustar** para corregir medidas. Para ajustar varias de la misma clase se propagan solo los cambios respecto a la primera marcada.
5. Usa **Aprobar elemento** o marca piezas de un nivel y pulsa **Aprobar lote**. **Listos** y **Selección** omiten clases inferidas, armados existentes, incidencias y avisos de IA. Compruébalos individualmente. La confirmación local vuelve a validar los objetos y reemplaza solo los grupos aprobados. Límite de 30 000 barras por aplicación. Si cambia un anfitrión, vuelve a leerlo o retíralo del lote. Los pendientes se conservan en memoria hasta cerrar la revisión, deshacer o cambiar de archivo.

El asistente prepara geometría preliminar. La comprobación de cargas, anclajes entre elementos y capacidad normativa requiere revisión estructural profesional. Prueba reproducible con `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_floor_guide.py`.

### Blender 0.155 · Controles nativos y armado guiado

- En **N → Lumora → Guía IA → Ayuda** pide una guía o usa **Resaltar control de Blender** sin conexión. Sigue la flecha roja. La guía comprueba modo Objeto, ajuste, gizmos, superposiciones, rayos X y sombreado. Para ubicación, rotación, escala y cursor 3D, verifica los valores y marca la casilla. Los campos nativos editan directamente el objeto o cursor. Cancelar la guía retira la indicación. Para deshacer una edición manual usa Ctrl+Z.
- Los controles nativos visibles se señalan en la cabecera, Propiedades del objeto o Vista → Cursor 3D. Dimensiones usa el mismo campo en la cabecera porque Blender dibuja el original internamente. Si la versión de Blender no expone el dibujo Python, utiliza el control equivalente del panel Lumora. No se ejecutan nombres de operadores enviados por la IA.
- En **Armar**, selecciona un prisma rectangular macizo. Para **losa o zapata** define la clase BIM si resulta ambigua, mallas X/Y, cara superior, pasos y áreas en mm²/m. Para **muro de corte** usa IfcWall y marca **Es un muro de corte** tras comprobar su función. Revisa doble cortina, bordes, prolongación inferior y cercos. El recubrimiento del muro es 40 mm. Para muros con vanos o con armado MEF usa **Elementos finitos**.
- Los borradores de estos tres tipos enviados por el panel web también requieren **Revisar y confirmar → Aplicar al modelo** en Blender. La vista 3D usa las mismas trayectorias que la colocación. Repetir el armado reemplaza los grupos del anfitrión confirmado. Los valores sugeridos requieren revisión técnica.
- Prueba adicional con `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_guide_surfaces.py`.

### Guía IA dentro de la vista 3D

- **N → Lumora → Guía IA · paso a paso** muestra la selección actual. En **Armar** selecciona el anfitrión rectangular y pulsa **Guiar armado local** para trabajar sin conexión. Los botones azules indican el siguiente control y los iconos de información explican cada campo.
- Para utilizar el proveedor de IA, abre **Crear y modificar con IA** desde el complemento y pulsa **Conectar guía en Blender** en tu contexto de Lumora. Mantén ese panel abierto o minimizado. Ya en la barra lateral nativa elige **Armar**, **Dibujar** o **Ayuda**, escribe la petición y pulsa **Pedir a la IA**. Al consultar se envían la instrucción, los datos descriptivos de la selección y, según el modo, las herramientas disponibles o las medidas de armado. Las credenciales permanecen en Lumora.
- **Armar** completa medidas explícitas para su revisión. Ajusta barras y estribos sobre la vista temporal. **Dibujar** permite crear piezas en el cursor o mover, girar, escalar, renombrar, cambiar materiales y biselar la selección. Si faltan datos, corrige las sugerencias en la propia guía. **Ayuda** comprueba modo, selección, clase y anfitrión según el paso. Las tareas sin comprobación automática requieren una revisión manual explícita.
- Antes de cambiar el modelo, revisa cada paso y usa **Revisar y confirmar → Aplicar al modelo**. Se vuelven a validar el contexto y los datos. **Cancelar** descarta el borrador. Los cambios aplicados admiten **Ctrl+Z**. Las verificaciones geométricas no certifican la capacidad estructural.
- Despliega la API y el panel Tools correspondientes. Para probar el complemento ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_native_guide.py` desde el repositorio.

### Blender 0.153 · Armar una pieza y pedir ayuda

1. En modo Objeto selecciona una columna, viga, losa o zapata rectangular. Abre **N → Lumora → Estructuras → Armar elemento seleccionado**. Las herramientas de perfiles y uniones están en **Estructuras metálicas**.
2. En **Hormigón armado**, confirma clase y dimensiones. El eje Z local pertenece al objeto. Se evalúan las caras respecto de la vertical de la escena incluso con ejes locales permutados. Los prismas inclinados, con huecos o recortes requieren otra geometría de análisis. Corrige una clasificación ambigua en **Datos BIM · IFC y GLB**.
3. Activa **Guía paso a paso** y deja el ratón sobre un campo para leer la ayuda. Revisa el recubrimiento, las barras, los estribos y las separaciones según tus planos. Gira y acerca la vista. Azul identifica barras, naranja estribos y verde amarres y arranques. Cancelar retira el dibujo temporal. Aplicar reemplaza el armado de Lumora de la pieza y confirma la clase sugerida si la hubo.
4. Desde **Crear y modificar con IA**, lee la selección. En una columna o viga puedes editar el formulario de armado y enviar una vista previa a Blender. La confirmación se realiza en **Hormigón armado**. La ayuda web utiliza la lista de herramientas instaladas. Para otras propuestas la IA puede pedir medidas editables antes de dibujar.

Los valores iniciales sirven para modelar. Comprueba materiales, cargas, separaciones, anclajes y normativa del proyecto con el profesional responsable. La vista previa no certifica el diseño.

[Editar parámetros por lote y medir acero en kg](docs/sincronizacion-revit.md#parámetros-de-instancia-y-tipo-desde-modelos-bim)

[Parámetros personalizados y cantidades IFC en Modelos BIM](docs/sincronizacion-revit.md#parámetros-personalizados-y-cantidades-ifc)

[Respaldar familias de acopladores y restaurar los extremos por posición desde Blender](docs/sincronizacion-revit.md#barras-variables-empalmes-y-acopladores) · **[Hoja de ruta y pendientes de Revit, AutoCAD, ETABS, Tekla y Civil 3D](docs/lumora-cde.md#hoja-de-ruta-y-pendientes-por-conector)** · [Resolver cambios y eliminaciones](docs/sincronizacion-revit.md#resolver-cambios-y-eliminaciones-en-0142) · [Texturas PBR, coordenadas compartidas y norte real](docs/sincronizacion-revit.md#ubicación-compartida-y-texturas-pbr) · [Reanudar transferencias Revit ↔ Blender con 0.142](docs/sincronizacion-revit.md#reanudar-una-transferencia)

Herramientas que conectan programas de diseño y planificación con **LumoraNet**. Las paletas y los vínculos usan la interfaz web de Lumora (`/tools/<programa>/` en LumoraFrontEnd), con la misma sesión, contexto, proyecto y Archivos. Los paquetes Dynamo ofrecen nodos C# y se conectan a flujos INBOUND de Lumora mediante perfiles del entorno, sin guardar credenciales en los gráficos.

| Programa | Cómo se conecta | Carpeta | Qué hace hoy |
| --- | --- | --- | --- |
| **Power BI y automatizaciones** | Conector Power Query, puente de eventos y adaptadores | [`integrations/`](integrations/README.md) | Genera un reporte de actividad; conecta UiPath, Power Automate y n8n, y recopila HTML público configurable |
| **LumoraDynRvt** | Nodos Zero-Touch en Dynamo para Revit **2027** | [`dynamo/`](dynamo/README.md) | Lee elementos y parámetros, prepara tablas y las envía a automatizaciones de Lumora |
| **LumoraDynCivil** | Nodos Zero-Touch en Dynamo para Civil 3D **2027** | [`dynamo/`](dynamo/README.md) | Consulta alineamientos, PK, superficies y cantidades; prepara y envía datos a Lumora |
| SketchUp | Panel **dentro** del programa (`UI::HtmlDialog`, Ruby) | [`sketchup/`](sketchup/README.md) | Cuantifica componentes, áreas por material o etiqueta y volúmenes; exporta SKP o IFC (Pro) a Archivos |
| Civil 3D | Panel **dentro** del programa (paleta WebView2, .NET) | [`civil3d/`](civil3d/README.md) | Lee alineamientos, superficies y corte y relleno; exporta LandXML a Archivos |
| Navisworks | Panel **dentro** del programa (panel acoplable WebView2, .NET Framework 4.8) | [`navisworks/`](navisworks/README.md) | Agrega modelos de Lumora (IFC de Blender, RVT, DWG) al modelo federado, cuantifica por modelo y categoría y guarda el NWD en Archivos |
| Blender + Bonsai | **Vínculo** local, panel integrado con WebView2 en Windows x64 | [`blender/`](blender/README.md) | Abre LumoraNet e Interiorismo, crea IFC 4 con IfcOpenShell o Bonsai, cuantifica por clase IFC y exporta GLB; importa modelos de Lumora (IFC, GLB, FBX, OBJ) |
| Archicad | **Vínculo** local (API JSON y Tapir) | [`archicad/`](archicad/README.md) | Cuenta elementos por tipo, lee propiedades y publica IFC a Archivos |
| Primavera P6 | **Conversión** en el panel (XER), sin complemento | [`primavera/`](primavera/README.md) | Importa XER a Gestión de Proyectos y exporta cronogramas de Lumora como XER |

## Modelos en todos los paneles

Cada panel (Revit, AutoCAD, Excel, Project y estas herramientas) tiene la sección **Modelos**: lista los modelos de Archivos del contexto y los abre con el visor adecuado:

- **ThatOpen** para IFC (por ejemplo, el que creas en Blender con Bonsai);
- **glTF** (three.js) para los GLB exportados desde Blender;
- **Autodesk** para RVT, DWG, NWD, NWC, FBX, STEP e IFC, con la cuenta de Autodesk conectada en Lumora BIM.

Desde ahí el modelo se puede descargar, abrir en Lumora BIM o enviar al programa: **Agregar a Navisworks** o **Importar en Blender**. Al guardar un modelo exportado desde Blender, el panel salta a Modelos y lo muestra.

Más detalle en [docs/arquitectura.md](docs/arquitectura.md) (por qué cada programa usa esa forma) y [docs/protocolo.md](docs/protocolo.md) (mensajes entre el panel y el programa).

## Estructura

```
dynamo/               LumoraDynRvt + LumoraDynCivil: nodos 2027, transporte común, ejemplos y paquetes
integrations/         Power BI, UiPath, Power Automate, n8n y extracción HTML
link/lumora_link/      Vínculo local en Python (Blender y Archicad): HTTP en 127.0.0.1, token, CORS
blender/lumora_blender Complemento de Blender (panel N › Lumora) + ifc_builder.py
archicad/              Programa acompañante para la API JSON de Archicad
sketchup/              Extensión de SketchUp (.rbz)
civil3d/               Complemento .NET de Civil 3D (núcleo con pruebas + paleta WebView2)
navisworks/            Complemento .NET Framework de Navisworks (núcleo con pruebas + panel WebView2)
primavera/             Documentación del intercambio XER (la conversión vive en LumoraFrontEnd)
scripts/package.py     Genera los instaladores de Blender, SketchUp y Archicad
tests/                 Pruebas de Python y Ruby
```

## Desarrollo

```bash
python scripts/package.py
```

```bash
pip install ifcopenshell
```

```bash
python -m unittest discover -s tests -v
```

```bash
ruby tests/test_sketchup_bridge.rb
```

```bash
dotnet test civil3d/tests/Lumora.Civil3D.Tests
```

```bash
dotnet test navisworks/tests/Lumora.Navisworks.Tests
```

El panel web se sirve en desarrollo con `corepack pnpm --filter @lumora/lumoranet-tools dev` (LumoraFrontEnd, puerto 4305). Para que los complementos apunten a otro servidor, define `LUMORA_WEB_URL` o configura la dirección en cada programa.


## Dynamo 2027

```powershell
dotnet test dynamo/tests/Lumora.Dynamo.Tests -c Release
python scripts/package_dynamo.py --build
```

Genera `dist/LumoraDynRvt-0.1.0.zip` y `dist/LumoraDynCivil-0.1.0.zip`. Consulta [instalación, nodos, conexión y límites](dynamo/README.md). Son paquetes iniciales de lectura y envío explícito a automatizaciones; la ejecución dentro de cada anfitrión requiere la comprobación manual indicada en esa guía.

### Blender 0.55 · Bombas, transitorios, bajantes y planos

Abre **N → Lumora** en Modo Objeto. Los cálculos trabajan sobre las tuberías vinculadas mediante el flujo de plantas CAD. Para una red a presión define primero los diámetros interiores, la alimentación y las demandas de diseño. Para saneamiento define los aportes simultáneos y una descarga. Comprueba siempre los puertos abiertos y los avisos antes de usar los resultados.

* **Bomba en línea.** Selecciona un tramo recto y usa **Generar piezas MEP → Bomba en línea**. Se conserva la posición de los extremos, incluidas sus condiciones. Selecciona el nuevo IfcPump y configura **Curva de la bomba**. La curva a velocidad fija es H = H₀ − (H₀ − Hn)(Q/Qn)², con caudal nominal en L/s, alturas en m y rendimiento constante en %. Se calcula la potencia absorbida estimada a partir del caudal impuesto por la demanda. Usa K = 0 si la curva ya incluye la pérdida de la bomba. Comprueba el sentido. Una bomba en un lazo, un flujo inverso o una altura calculada no positiva impiden calcular la red.
* **Transitorio hidráulico.** Elige un tramo recto resuelto sin derivaciones intermedias. Ajusta celeridad según material y fluido, tiempo de maniobra, duración y límite de presión manométrica. El cierre reduce linealmente la velocidad de salida hasta cero con carga de entrada constante. La parada retira la altura indicada en la entrada con carga de salida constante. El método de las características usa Courant 1 y fricción de Darcy cuasiestacionaria para agua a 20 °C. El panel muestra extremos y el editor de texto de Blender guarda la serie temporal CSV. Un cambio de datos hidráulicos invalida el resumen. Son escenarios de tramo único. No se simulan la dinámica del rotor, válvulas de retención, aire, cavitación ni reflexiones en toda la red. Una depresión requiere estudiar la presión absoluta y de vapor del sitio.
* **Bajantes sanitarias.** En **Datos hidráulicos → Sanitaria por gravedad** indica el diámetro interior actual, la fracción de área de agua y el diámetro exterior mínimo. Para tramos verticales descendentes ventilados se acumula el caudal de diseño. Se estima la capacidad anular con Wyly–Eaton, Q en galones estadounidenses por minuto = 27,8 × fracción^(5/3) × diámetro interior en pulgadas^(8/3). Se propone el primer exterior de la serie orientativa de PVC en `cad_design.py` que satisface el caudal y mínimo indicados. **Dimensionar bajantes seleccionadas** muestra la propuesta y actualiza la geometría y el diámetro interior al confirmar. Solo se reconstruyen rectas intactas. Revisa ventilación, aportes simultáneos, reducciones, continuidad de diámetros, ficha del proveedor y normativa local. Los ramales con pendiente siguen usando Manning. Estas herramientas son de predimensionamiento.
* **Planos.** En **Crear o actualizar plano BIM** da un nombre, eje de corte y cota en metros. Z genera una planta, X e Y generan secciones. Reutiliza el nombre para sustituir el corte. Guarda el .blend para conservar las definiciones. Usa **SVG** para guardar una copia vectorial. Al exportar o subir el modelo actual como GLB se recalculan las intersecciones de las mallas visibles, con hasta 20 cortes y 100 000 segmentos en conjunto. En LumoraCloud guarda el GLB en BIM y ábrelo en **Modelos BIM → Planos**. Selecciona una línea o elemento, mide dos puntos y vuelve a 3D. La medida está en el plano del corte. Los planos son instantáneas de la geometría al exportar. Para refrescarlos vuelve a publicar el GLB completo. La exportación de familias omite esos planos.
* **Lumora y las familias de Revit.** La [guía del entorno común de datos](docs/lumora-cde.md) explica los campos de autoría, los identificadores estables del IFC y GLB y la hoja de ruta de la biblioteca.

* **Revit 2027.** Con ambos complementos instalados en la misma PC, pulsa **Copiar código · Revit / AutoCAD** y usa en Revit **Lumora → Enviar a Blender** o **Recibir de Blender**. Puedes intercambiar la selección o el modelo visible. Se comparten mallas evaluadas en coordenadas internas y escala métrica. El modo de malla crea o actualiza DirectShape de Lumora por identificador. A partir de 0.56 se puede elegir la reconstrucción nativa. Con la versión 0.128 y el conector actualizado, cada aplicación permite comparar la revisión en 3D y aceptar cambios por pieza o por filtro. En Revit se pueden actualizar parámetros de instancias compatibles. Al cambiar de muro una abertura recibe otro ID de Revit y conserva la clave de Lumora. En **N → Lumora** puedes desplazar puertas y ventanas en su muro, editar ejes de vigas y columnas y ver los vanos en tiempo real y reenrutar ramales con codos al mover accesorios MEP. Consulta la [guía de sincronización](docs/sincronizacion-revit.md). Cierra el vínculo cuando termines. El código es temporal y da acceso al vínculo local.

Comprueba los recorridos anteriores con `blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_pump_sheets.py`.

### Blender 0.57 · Transitorios de red y Revit nativo

1. Valida una red conectada de agua a presión con una o más alimentaciones. En **Condiciones de los extremos**, marca cada alimentación e indica su presión manométrica en bar. El caudal se reparte usando esas presiones, cotas, curvas y pérdidas. Se admite intercambio entre depósitos de carga fija, incluso sin demandas. Una alimentación puede recibir caudal de retorno. En gravedad sigue siendo necesaria una única descarga. Comprueba los diámetros interiores, rugosidad, coeficientes K, sentido de cada bomba y curva a velocidad nominal. Los extremos sin consumo deben estar cerrados. Se admiten derivaciones, accesorios en línea, tes y circuitos cerrados. No se cruzan redes desconectadas.
2. Selecciona la válvula que se cerrará, la bomba que se detendrá o la tubería cuya salida con demanda se cerrará. Abre **N → Lumora → Transitorio · red completa**. Para maniobras combinadas selecciona las bombas y válvulas de la misma red y activa **Accionar todas las bombas y válvulas seleccionadas**. Especifica los tiempos de inicio y duración de cierre y parada por separado. El resto de equipos sigue interviniendo en la propagación.
3. Indica la celeridad común del sistema en m/s, la duración total y el límite superior de presión manométrica. Usa valores del proyecto. Se calculan extremos, instantes y caudal máximo absoluto de cada pieza. Consulta el panel de la pieza o actualiza el informe de Lumora. **Editor de texto → Red …csv** contiene una serie con presión en los extremos A y B, mínimos y máximos espaciales y caudales con signo de cada tramo en L/s. Los índices identifican subtramos entre tomas. Los caudales positivos siguen el eje A → B. La tabla temporal puede estar muestreada, pero los extremos se calculan en todos los pasos. Los cambios en cualquier parte del circuito invalidan los resúmenes anteriores. El CSV queda como instantánea.
4. El modelo usa el método de las características 1D con paso común, número de Courant máximo 1 y fricción Darcy cuasiestacionaria. Se mantiene fija la carga de cada suministro. Se admiten hasta 64 circuitos independientes, contando las vías entre alimentaciones. Cada demanda funciona como un orificio calibrado con el estado inicial. El cierre reduce el área linealmente y la parada reduce la velocidad de giro según una rampa. Se aplican leyes de afinidad, curva parabólica y retención ideal. Las tes equilibran los caudales y las pérdidas locales por brazo. Se requieren tramos de tubería entre equipos y demandas fuera de sus puertos. Si el paso necesario excede el presupuesto de cálculo se pide reducir la duración o revisar los tramos cortos.
5. En **Cavitación y separación de columna** introduce la presión atmosférica local y la de saturación del agua en kPa absolutos. Los valores por defecto son 101,325 kPa al nivel del mar y 2,339 kPa a 20 °C. Ajusta la atmósfera a la altitud de la obra. El umbral en bar manométricos es la diferencia entre presión de vapor y atmosférica dividida por 100. Una depresión puede quedar por encima de ese umbral. Si el estado inicial ya alcanza la presión de vapor, corrige los datos o el diseño antes de iniciar la maniobra.
6. El modelo de cavidades discretas de vapor (DVCM) integra el balance de caudales a ambos lados de cada cavidad. Al llegar al umbral, la presión queda en saturación mientras haya volumen de vapor. El reencuentro de las columnas permite que vuelva a subir. Revisa en Blender o actualiza el informe de Lumora para ver el primer instante de separación, el volumen máximo y final en litros y los colapsos locales. El CSV asigna cada volumen compartido a un único tramo o accesorio. Los colapsos son locales por nodo de cálculo y dependen de la discretización.
7. **Alcance preliminar.** El paso y la malla afectan los picos de reencuentro. Una cavidad que supere el 10 % del volumen local dispara un aviso de resolución. Contrasta resultados con curvas reales y un modelo hidráulico validado antes de dimensionar protecciones. Se supone celeridad común y propiedades del agua a 20 °C. En el cálculo base sin protecciones no se modelan aire libre, inercia del motor, curvas de cuatro cuadrantes ni erosión o cavitación interna del impulsor. El cálculo independiente **Transitorio · tramo aislado** conserva el modelo monofásico.

Para crear elementos editables copia el código y, en Revit 2027, abre **Lumora → Recibir de Blender**. Elige selección o modelo visible. Revisa el recuento y selecciona nativos y familias con respaldo de malla, solo editables o mallas. Envía juntas las tuberías y sus codos, tes, reducciones, bombas y válvulas. Los equipos en línea de Lumora tienen dos conectores MEP. También se admiten bloques CAD con dos tomas separadas por al menos 5 mm. Verifica que el diámetro nominal coincida con las tuberías y que la aspiración esté en el extremo correcto. Las familias generadas requieren una plantilla de modelo genérico sin anfitrión. Se conservan las ediciones de los nativos ya importados. Consulta el README de LumoraRevitAPI para ver los tipos, sistemas, parámetros y límites.

Prueba con `blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_network_surge.py`.

### Blender 0.58 · Familias técnicas y protección de redes

**Crear una familia desde una especificación**

1. En Blender abre Lumora y entra a **Familias → Familias técnicas · Especificaciones e IA**. Elige **Nueva familia** para crear en el cursor 3D o **Leer selección** para documentar la malla activa en modo Objeto. Requiere el panel web actualizado. No requiere Bonsai.
2. Usa **Abrir especificación de Lumora** para partir de Presupuestos, o completa código, especialidad, clase IFC, unidad y denominación. Se permite escribir una especialidad. Si no existe una clase adecuada usa IfcBuildingElementProxy y documenta la clasificación. Los bloques exportados desde AutoCAD con atributos de fabricante permiten incorporar los valores detectados.
3. Escribe los requisitos y pulsa **Completar con IA**. Se envían al proveedor configurado las instrucciones, especialidad, clase, denominación, unidad, secciones base, propiedades técnicas y nombres de ensayos. Evita incluir datos confidenciales en el texto libre. Se excluyen campos estructurados de fabricante y registros de inspección. Revisa supuestos, valores, controles y medidas. La propuesta admite hasta 48 prismas, cilindros verticales y elipsoides con dimensiones totales y centros XYZ en metros. Puedes construir la misma propuesta manualmente. Los sólidos forman una malla editable, sin scripts generados.
4. En **Campos y fabricante IFC** añade propiedades de texto, número o sí/no con unidad. El fabricante, modelo, referencia, artículo, año y GTIN se exportan en `Pset_ManufacturerTypeInformation`. Serie, código de barras, lote y fecha de adquisición (AAAA-MM-DD) corresponden a `Pset_ManufacturerOccurrence`. En IFC4 se usan sobrescrituras de ejemplar para conservar tipos compartidos de Bonsai.
5. En **Control de calidad** define ensayos previos, durante la ejecución y de recepción, con criterios, responsables, norma y frecuencia. Guarda la especificación en Lumora si quieres reutilizarla. Se guardan secciones y campos, incluidos los datos de fabricante que mantengas en la ficha. Revisa los campos de ejemplar antes de guardar. Una ficha propia abierta desde la biblioteca se actualiza con comprobación de versión. Las demás se guardan como nuevas.
6. **Crear familia nueva en Blender** genera la malla y la selecciona. Para registrar una inspección cambia su estado y añade medición y referencia. **Aplicar ficha a selección** conserva malla, clase, modificadores y cálculos. Guarda el .blend para conservar la ficha. Las inspecciones son del ejemplar, no se firman ni se publican en Obra. Los duplicados hechos con el botón de creación omiten los identificadores de ejemplar y resultados. El GLB de modelo completo y el IFC incluyen los datos de ficha y calidad. El GLB reducido de catálogo excluye metadatos privados.
7. Los resultados hidráulicos del objeto aparecen en lectura al consultar la selección. Los parámetros técnicos y sugerencias de IA no sustituyen las entradas ni la simulación hidráulica. No hay verificación estructural en esta versión.

**Predimensionar las protecciones**

Después de **Transitorio · red completa**, selecciona un tramo a presión de esa misma red y usa **Golpe de ariete → Dimensionar protecciones**. Ajusta límites en bar manométricos, factor de reserva y coeficiente de descarga. Selecciona los equipos y sus tomas en tuberías rectas no verticales. La posición se mide desde el origen de cada tramo. Separa tomas y extremos al menos 15 cm. Comprueba manualmente ubicación, espacio y diámetros. Para ventosas el límite inferior debe ser negativo y superior al umbral de vapor.

- El tanque se estima por volumen intercambiado y ley politrópica del gas con presiones absolutas. Precarga automática del 70 % de la presión estática local manométrica. Se revisa la reserva de agua.
- El alivio descarga a la atmósfera, con apertura lineal entre tarado y límite superior. La ventosa usa aire ideal a 20 °C con flujo compresible, posible estrangulamiento sónico y expulsión restringida. Revisa el aire residual.
- La red sin y con equipos se calcula en la misma malla. Se prueban hasta cinco combinaciones crecientes de volúmenes y DN nominales. La capacidad no está garantizada por la serie. Revisa presiones, cavitación, descarga y avisos. Las derivaciones son tomas puntuales sin inercia, desnivel ni contrapresión en el cálculo. Las formas son esquemáticas. Valida maniobras, curvas de fabricante, presión nominal y evacuación con ingeniería especializada antes de construir.
- **Crear equipos y derivaciones** requiere confirmar si quedan alertas. Repite las maniobras para revisar la red protegida. El resultado anterior se marca desactualizado. Retira y vuelve a dimensionar el conjunto si cambian las tomas. En Revit 2027 importa los equipos, ramales y principales juntos como nativos y familias. Revisa uniones, conectores libres y la descarga del alivio.

### Blender 0.59 · Estructuras en Ecuador

En **Vista 3D → N → Lumora → Estructuras · NEC y ACI** se puede hacer un predimensionamiento de hormigón armado y comparar la respuesta sísmica equivalente de un edificio. Se calcula localmente con las mallas evaluadas y los datos que ingreses. No requiere Bonsai ni una cuenta de IA. Los resultados son preliminares, requieren revisión estructural y geotécnica y no autorizan construcción.

1. En **Datos BIM** clasifica cada prisma rectangular macizo como IfcBeam, IfcColumn, IfcSlab o IfcFooting. Usa una malla por pieza, Z local vertical y unidades de escena correctas. Para la viga se toma la dimensión horizontal mayor como luz y para la losa la menor, salvo cambio de dirección. Comprueba el orden de los ejes en columnas y zapatas. Indica la luz libre si difiere de la longitud geométrica.
2. En **Edificio** selecciona zona, perfil, región e importancia. Justifica por eje el sistema, R y los factores de configuración. Añade los pisos en orden ascendente, con cotas desde la base en m, D y L **totales** en kN, incluido peso propio en D. Marca bodegas. Para obtener derivas y modos, ingresa la rigidez de entrepiso en kN/m en todos los niveles del eje correspondiente. Pulsa **Calcular sismo X/Y**. Verifica requisitos locales de espectro de sitio antes de usar los resultados.
3. En **Pieza** configura material, recubrimiento y barras. Indica las cargas superficiales adicionales en kN/m² y el ancho tributario de la viga en m o el área tributaria de columna y zapata en m². La losa usa una franja de 1 m. El peso propio de la pieza se añade automáticamente. Evita duplicarlo. Elige el uso para aplicar un mínimo de L o introduce el valor manual. Si aparecen etiquetas de AutoCAD puedes revisarlas con **Tomar valores de AutoCAD**.
4. Introduce por separado los efectos locales de viento W y sismo E. En columnas se permite asignar manualmente una fracción del cortante estático de un piso y eje, suponiendo doble empotramiento. Comprueba el eje de flexión, el equilibrio del reparto y los casos de carga. Los pesos de piso y las solicitaciones de las piezas son entradas independientes. No se infiere una red de apoyos a partir de la escena.
5. Pulsa **Calcular y predimensionar** o calcula hasta 200 piezas seleccionadas con los datos de cada una. Si hay incidencias se ensayan hasta 40 secciones alternativas, recalculando el peso propio. Ninguna sustituye la malla. Revisa las hipótesis incluso si no aparecen alertas.
6. Guarda el .blend. Exporta **Memoria visual · HTML** para navegar por piso, combinación y pieza sin conexión. Despliega lo que quieras imprimir. **Datos completos · JSON** incluye entradas, casos y resultados. Si cambian los datos o la sección, vuelve a calcular los elementos desactualizados.
7. En el panel web actualizado, abre **Familias técnicas → Leer selección → Añadir controles estructurales**. Revisa y guarda la ficha. Los controles quedan pendientes. Vuelve a leer la selección tras recalcular.

Consulta [método, límites, referencias y ejemplo reproducible](docs/estructuras.md).

### Blender 0.60 · Pórtico espacial e intercambio estructural

En **Vista 3D → N → Lumora → Estructuras · NEC y ACI → Pórtico** se calcula la estructura de la escena dentro de Blender. Las herramientas independientes de **Pieza** y **Edificio** siguen disponibles.

1. Revisa las clases BIM de las vigas, columnas, losas y zapatas. Usa un prisma rectangular por malla en una retícula ortogonal común. Ajusta las cargas de las losas, los apoyos y el material. El viento se introduce en cabeza de las columnas. Para el sismo estático completa los parámetros del sitio.
2. Usa **1 · Generar y revisar**. Comprueba los apoyos naranjas, nudos amarillos, ejes turquesa y superficies tributarias azules y violetas. Confirma las bases libres y revisa los elementos excluidos.
3. Usa **2 · Calcular edificio**. Selecciona una pieza para consultar sus tramos, esfuerzos y combinaciones. Guarda el .blend y exporta la memoria interactiva. Regenera tras editar geometría o cargas.
4. Para colaborar puedes exportar **IFC4 físico y analítico** o el ZIP para ETABS, SAP2000 y OpenSees. **Comparar resultados externos** contrasta reacciones y desplazamientos de la misma revisión.

Análisis preliminar de pórticos de hormigón de primer orden. Las losas distribuyen carga. Los muros rectangulares marcados como resistentes se idealizan con barras equivalentes. Requiere revisión profesional antes de tomar decisiones de diseño. Consulta [hipótesis, ejemplo e intercambio con otros programas](docs/portico.md).

### Tekla Structures y ETABS dentro del programa

Los [complementos experimentales de Windows](structures/README.md) permiten comparar hasta 500 barras con Blender por vínculo local, aplicar filas en Blender y devolver ejes, perfiles I, materiales y cargas uniformes compatibles. En LumoraNet revisa también los factores lineales del modelo. ETABS los aplica a casos estáticos existentes y Tekla los conserva como referencia de proyecto. Guarda una copia y revisa los nudos antes de confirmar. También puedes usar **Importar barras JSON** en **Pórtico 3D**. Los perfiles I compatibles se modelan con su sección. Las demás barras quedan como ejes de referencia.

### Blender 0.98 · Optimización de cimentaciones y envío por lotes desde Revit

En **Acero espacial → Cimentación por coordenadas → Optimizar pilotes y armado**, compara propuestas locales y usa **Ver en 3D** antes de **Usar en estudio**. Para incorporar ensayos sugeridos por IA abre **Fichas y ensayos → Cimentación por coordenadas → Calcular distribución → Optimizar con IA**. El rediseño de los herrajes y pedestales se activa por separado. Revisa los [límites de la búsqueda](docs/acero-espacial.md#optimización-de-cimentaciones-en-blender-098).

Para enviar vistas grandes, actualiza también [Lumora para Revit 2027](https://github.com/felipet73/LumoraRevitAPI/pull/31). En Blender, en Modo Objeto, copia el código para Revit y elige en Revit **Enviar a Blender → Modelo visible en 3D**. Cada bloque viaja por el vínculo local y solo se adjunta la colección al confirmar toda la transferencia. Mantén la misma escena y escala. Con el complemento 0.142 y el conector actualizado, vuelve a copiar el código y usa el mismo comando en Revit para reanudar cualquiera de los dos sentidos.

### Blender 0.97 · Armado por coordenadas

En **Acero espacial → Cimentación por coordenadas**, prepara los apoyos desde la selección o abre el estudio guardado. Revisa cargas y geometría, pulsa **Calcular** y **Generar armado 3D**. Se crea otra escena con barras editables para cada pedestal, llave, perno, malla y cabeza de pilote. **Anterior** y **Siguiente** aíslan pares en conflicto. **Conjunto** recupera la vista general.

El [detalle del cálculo](docs/acero-espacial.md#armado-por-coordenadas-en-blender-097) explica los supuestos, el metrado y las verificaciones pendientes. Recalcula los estudios anteriores. El resultado es un prediseño sujeto a revisión estructural y geotécnica.

### Blender 0.96 · Cimentación por coordenadas

En el panel de acero espacial de Blender, selecciona los perfiles I y pulsa **Cimentación por coordenadas → Preparar desde selección**. Define el tamaño y el desfase de cada pedestal, las llaves, los anclajes y las posiciones de los pilotes. **Calcular** y **Vista 3D** usan las acciones del pórtico. En el panel web, **Fichas y ensayos → Cimentación por coordenadas** ofrece la edición en planta y los controles por elemento. Guarda el estudio y el archivo de Blender para continuar después.

El [estudio de prediseño](docs/acero-espacial.md#cimentación-por-coordenadas-en-blender-096) es independiente del optimizador simétrico. Requiere revisar las capacidades geotécnicas y el detallado completo antes de tomar decisiones de obra.

### Blender 0.95 · Transferencia de la llave al encepado

En **Fichas y ensayos → Todos los apoyos**, activa **Coordinar llave, cercos exteriores y horquillas con IA** y **Modelar transferencia 3D de la llave al encepado**. Puedes comparar otra resistencia del hormigón sin cambiar los materiales del proyecto ni ampliar su límite. Usa **Ver detalle 3D en Blender** para inspeccionar incluso una trayectoria descartada. La vista **Llave → cercos → encepado** enfoca el apoyo crítico. Vuelve a **Conjunto** para ver la jaula física.

El procedimiento usa las reacciones y restricciones de cada proyecto. Admite pedestales cuadrados, llave centrada, anclajes perimetrales simétricos y encepado común con retícula rectangular. Es una [simulación de prediseño](docs/acero-espacial.md#transferencia-de-la-llave-al-encepado-en-blender-095) con comprobaciones pendientes de revisión profesional.

### Blender 0.94 · Llaves, cercos, horquillas y pedestales

En **Fichas y ensayos → Todos los apoyos** recupera las ofertas del proyecto. Activa **Coordinar llave, cercos exteriores y horquillas con IA** y pulsa **Rediseñar y recalcular con IA**. Compara el peso del acero, el volumen de hormigón y los motivos de revisión de cada apoyo. La simulación opcional de hasta 3.000 mm permite inspeccionar una alternativa más ancha sin cambiar los límites guardados. Consulta el [procedimiento y las reservas del cálculo](docs/acero-espacial.md#coordinación-de-la-jaula-del-pedestal).

### Blender 0.93 · Rediseño de nudos del encepado

Con **Todos los apoyos** y la optimización del encepado, activa **Rediseñar nudos y coordinar tirantes en 3D**. La comparación incluye las dos envolventes de cada cabeza, el armado requerido, el acero de los tirantes y las interferencias. Abre **Ver detalle 3D en Blender** y examina también los desvíos respecto del eje teórico y los avisos de anclaje por apoyo. La [guía de redistribución](docs/acero-espacial.md#redistribución-nodal-del-encepado) explica las hipótesis y qué queda por revisar.

### Blender 0.92 · Trazado 3D y comparación de diámetros

En **Estructuras metálicas → Pórtico 3D → Pilotes · estudio de suelo** puedes registrar hasta tres diámetros mayores por proyecto. Con **Todos los apoyos** y la optimización del encepado activada, **Rediseñar y recalcular con IA** compara las opciones y busca recorridos de las barras con menos interferencias. Sin fichas adicionales se conservan los pilotes originales y se muestran simulaciones de sensibilidad. Consulta la [guía de trazado 3D](docs/acero-espacial.md#trazado-3d-y-comparación-de-diámetros) para revisar las restricciones, los filtros y el informe.

### Blender 0.91 · Encepado y armado inclinado

En **Fichas y ensayos → Rediseñar con IA** selecciona **Todos los apoyos** de una cimentación sobre pilotes. Con el rediseño de pedestales activo marca **Optimizar encepado, pilotes y tirantes inclinados**. Compara la planta, el espesor, la retícula y los controles de cada cabeza. En **Ver detalle 3D en Blender** activa **Tirantes inclinados** y filtra por pilote o por barras que requieren reubicación. La [guía de cálculo](docs/acero-espacial.md#redimensionamiento-del-encepado-y-tirantes-inclinados) explica el alcance de las comprobaciones. El despiece es provisional y requiere revisión estructural y geotécnica antes de cualquier uso en obra.

### Blender 0.90 · Rotura, anclaje y transferencia hasta los pilotes

Selecciona **Todos los apoyos** en el rediseño de pedestales. Cuando el cálculo elige un encepado común sobre pilotes, el panel muestra la comprobación de sus cabezas y mallas, las ramas que cruzan la superficie de rotura estimada y las longitudes de anclaje. En **Ver detalle 3D en Blender** activa **Trayectoria a pilotes**. El valor 0 muestra el conjunto. Un número de pilote aísla las barras que llegan a su cabeza. [Consulta el procedimiento y los límites de la verificación](docs/acero-espacial.md#rotura-del-pedestal-y-transferencia-a-pilotes).

### Blender 0.89 · Rediseñar pedestales y comprobar la transferencia a cimentación

En **Fichas y ensayos · Rediseñar con IA** lee los apoyos y recupera las fichas guardadas en Blender o prepara nuevas ofertas para el proyecto. Deja activado **Rediseñar pedestales y verificar bielas y tirantes 3D** y pulsa **Rediseñar y recalcular con IA**. Compara el espesor necesario, el acero adicional y los casos críticos antes de aplicar el estudio. En la vista 3D activa **Bielas y tirantes** para inspeccionar el recorrido de las fuerzas. La [guía de transferencia](docs/acero-espacial.md#refuerzo-del-pedestal-y-transferencia-3d) explica los supuestos del predimensionamiento y las verificaciones pendientes.

### Blender 0.88 · Rediseñar conexiones a partir de fichas y ensayos

En **Estructuras metálicas → Pórtico 3D → Transferencia y anclaje cíclico** activa el redimensionamiento de anclajes y la optimización de cierres. Calcula el modelo y abre **Fichas y ensayos · Rediseñar con IA**. Prepara ofertas de ambos componentes por apoyo. **Rediseñar y recalcular con IA** contrasta sus combinaciones en el pórtico, con revisión de resultados y vista 3D antes de guardar el estudio. La [guía de rediseño](docs/acero-espacial.md#rediseño-de-conexiones-comerciales) explica las restricciones de catálogo, los documentos necesarios y los controles pendientes. Los cuatro apoyos del ejemplo siguen requiriendo justificación de la transferencia y revisión profesional.

### Blender 0.87 · Comparar fabricantes de pernos y manguitos

En **Estructuras metálicas → Pórtico 3D → Transferencia y anclaje cíclico** pulsa **Fichas y ensayos · Comparar fabricantes con IA**. Lee los apoyos y prepara una primera oferta con sus documentos del proyecto. **Añadir otro fabricante** conserva los apoyos y la demanda de la obra. Tras revisar las demás fichas y ensayos, pulsa **Comparar fabricantes con IA**. Puedes elegir un producto distinto por apoyo y descargar la comparación antes de recalcular. Consulta el [alcance de las propuestas y los controles](docs/acero-espacial.md#comparación-de-fabricantes).

### Blender 0.86 · Fichas y ensayos de LumoraCloud con IA

En **Estructuras metálicas → Pórtico 3D → Transferencia y anclaje cíclico** configura el código de proyecto, calcula el modelo y abre **Fichas y ensayos · LumoraCloud + IA**. Selecciona la obra en Lumora y lee los apoyos. Puedes preparar un perno o manguito para varios apoyos, contrastar las citas del laboratorio con los requisitos de la obra y corregir el lote antes de recalcular. Consulta [cómo documentar la verificación](docs/acero-espacial.md#ensayos-desde-lumoracloud). Cada proyecto aporta sus documentos e historial de demanda. El especialista conserva la decisión de aprobación.

### Blender 0.85 · Esfuerzos y expediente de ensayos

Para [comparar esfuerzos locales](structures/README.md#esfuerzos-por-estación), selecciona las mismas barras en el modelo de origen y en Blender. Revisa los ejes, las unidades y el paso de carga. Las lecturas se guardan en la copia del modelo de Blender tras confirmarlas.

En **Transferencia y anclaje cíclico** indica el **Código de proyecto** y el manguito de estudio. Recalcula y exporta la **Plantilla de ensayos cíclicos**. Completa los [datos por apoyo y lote](docs/acero-espacial.md#ensayos-cíclicos-por-proyecto), carga el archivo y recalcula. Guarda el .blend para conservar el expediente de la escena.

### Blender 0.84 · Anclajes, bielas y tirantes 3D y cimentaciones

En **Optimizar anclajes y cierres** indica las dimensiones del manguito y el margen de acero. Compara la demanda de cierre, el rango por perno y la interacción de tracción y cortante. [Consulta cómo interpretar el resultado](docs/acero-espacial.md#optimizar-anclajes-y-cierres).

Activa **Reforzar el pie de las columnas** para [ensayar dos chapas, reubicar las cartelas y recalcular](docs/acero-espacial.md#pie-reforzado-con-chapas-laterales). La vista 19 muestra el pie. Los controles son preliminares y las verificaciones del hormigón y del anclaje siguen abiertas.

En el redimensionamiento reforzado, **Transferencia y anclaje cíclico** permite indicar reserva de desarrollo, resistencia de cierres y datos de ensayo. La [ruta de cargas](docs/acero-espacial.md#ruta-de-cargas-de-los-apoyos) conserva las excedencias del hormigón y de la unión sin reforzar. Consulta las hojas por apoyo y la revisión en LumoraNet.

En el detalle reforzado activa [Optimizar con bielas y tirantes 3D](docs/acero-espacial.md#optimizar-con-bielas-y-tirantes-3d) para comparar la placa y llave maciza con un cajón de diafragmas y collares por anclaje. Las vistas 17 y 18 aíslan el abanico crítico y el cajón. La revisión local sigue abierta.

En **Redimensionar pedestal y zapata** activa **Redimensionar anclajes y horquillas** para estudiar una [transferencia reforzada de tracción, corte y torsión](docs/acero-espacial.md#redimensionar-anclajes-y-horquillas). El detalle especial se puede inspeccionar en la vista 16 y comparar por apoyo en el PDF y LumoraNet. Requiere verificación independiente de la llave, las cabezas, las regiones nodales y el desarrollo del refuerzo. Se mantienen los avisos del hormigón sin refuerzo específico.

Para estudiar levantamiento activa **Cimentación → Comparar todas** en el redimensionamiento. Revisa los resultados por grupo y los avisos locales de los anclajes. La [guía de cimentaciones conjuntas](docs/acero-espacial.md#comparar-cimentaciones-para-levantamiento) explica los datos de suelo, la distribución de fuerzas, el armado y la inspección de pilotes en el visor y LumoraNet.

Activa **Redimensionar pedestal y zapata** con anclajes optimizados. Ingresa las presiones y fricción del estudio geotécnico y los límites geométricos. En la [guía de cimentaciones](docs/acero-espacial.md#redimensionar-pedestal-y-zapata) se explica cómo comparar alternativas, inspeccionar horquillas, parrillas y fuerzas en las bielas y tirantes. El estudio identifica pérdida de contacto y verificaciones pendientes. Requiere revisión estructural y geotécnica.

En **N → Lumora → Estructuras → Estructuras metálicas → Pórtico 3D · Uniones y cruces** selecciona perfiles I ortogonales de Lumora o inserta el ejemplo. Revisa las cargas, los arriostramientos y el pedestal. **Analizar y dimensionar** calcula las acciones simultáneas de cada apoyo y propone detalles para los extremos de las vigas compatibles. **Ver detalles y deformada** abre una escena de revisión independiente. La memoria PDF también se puede descargar desde el vínculo de Lumora.

En **Placa base y pedestal** elige si deseas comparar grupos con y sin llave, exigir un mecanismo o mantener cuatro barras en modo básico. Ajusta el máximo de anclajes, grout, recubrimiento y fy. Tras calcular, abre **Comparar grupos por apoyo**. El ejemplo simple usa llave y el arriostrado compara ambos mecanismos. Las cámaras 09 y 10 permiten inspeccionar la jaula, los anclajes y la llave si existe. Se muestran candidatos de prediseño. Quedan pendientes el desarrollo en zapata, el confinamiento y la transferencia local del cortante.

Prueba **Ejemplo con cruces X/Y**. En vigas al alma puedes asignar **Momento al alma** y justificar la rigidez de giro. Elige el eje de las cruces o ambos, limita el diámetro y ajusta la deriva objetivo. **Ajustar perfil activo** permite excluir un vano. El cálculo actualiza peso, rigidez y esfuerzos al cambiar los tubos. La unión al alma requiere calificación propia. En **Diseño por capacidad · PEAC** se muestran las cartelas, el cruce y los esfuerzos de columnas y apoyos bajo mecanismos de compresión esperada y pospandeo. El ejemplo señala cuatro bases fuera de rango y dos revisiones de calificación pendientes. Las cámaras **Cartela soldada** y **Cruce central** muestran las piezas propuestas. Consulta [hipótesis, controles y limitaciones](docs/acero-espacial.md).

Usa **Articular vigas al alma** para secundarias con arriostramiento independiente. **Ajustar perfil activo** permite cambiar esa decisión y el alabeo por barra. El ejemplo simple deja una revisión del sistema lateral en Y. **Torsión y alabeo por perfil** muestra el giro, el bimomento y las tensiones. El PDF incluye diagramas y controles de placas, pernos y filetes. Recalcula los estudios anteriores.

Consulta la [guía de análisis 3D y condiciones de precalificación](docs/acero-espacial.md). La herramienta cubre un subconjunto del diseño y requiere verificación profesional de cada conexión, anclaje y cimentación.

### Blender 0.72 · Prediseño de pórticos de acero y conexiones

En **N → Lumora → Estructuras → Estructuras metálicas → Cálculo de acero · NEC / AISC** usa **Insertar pórtico de ejemplo** o selecciona vigas y columnas I rectas de Lumora. Activa el perfil del empalme, revisa cargas y estabilidad y pulsa **Dimensionar**. Compara las secciones, abre **Ver unión en otra escena** y vuelve a la escena original para **Aplicar y recalcular**. Puedes guardar la memoria PDF desde Blender o descargarla mediante el vínculo de Lumora.

Consulta los [controles, hipótesis y límites](docs/acero-estructural.md). Es un prediseño plano y parcial. Requiere revisión del ingeniero estructural antes de preparar planos de taller o de construcción.

### Blender 0.71 · Puente de acero y armado de muros con esfuerzos MEF

En **N → Lumora → Estructuras → Estructuras metálicas → Acero estructural · Perfiles y uniones** elige **Puente · Montaje animado** para crear una escena independiente con tres cámaras. También puedes colocar una viga, una columna, una unión con pernos o una péndola en el cursor 3D. Son detalles de presentación.

Después de calcular las membranas usa **Dimensionar y previsualizar armado**. Revisa los cambios de espesor y el acero por machón, jamba y viga de acople antes de aplicarlos. Consulta el [procedimiento y sus límites](docs/expediente-estructural.md#armado-con-esfuerzos-mef).

### Blender 0.70 · Muros con vanos por elementos finitos

Tras calcular el pórtico con sismo, abre **N → Lumora → Estructuras → Hormigón armado → Elementos finitos · Muros de corte**. Usa las aberturas rectangulares de los muros o ensaya otras sin cambiar la geometría. Revisa la malla, deformadas, cortantes, compresión, acoples, uniones de piso y reacciones. Activa **Comparar con paso mitad** y guarda el archivo. El [estudio de membranas](docs/expediente-estructural.md#muros-por-elementos-finitos) acompaña la referencia bruta del pórtico y requiere revisión profesional.

### Blender 0.69 · Muros de corte y cimentaciones

En **Estructuras → Hormigón armado → Muros de corte** calcula el espesor, las dos mallas, los bordes confinados y el anclaje de muros rectangulares continuos. Para generar zapatas aisladas ingresa la presión admisible bruta del estudio geotécnico. Revisa la propuesta en el visor y los controles parciales antes de usar **Aplicar y recalcular**. Consulta el [alcance del prediseño](docs/expediente-estructural.md#dimensionar-muros-de-corte).

### Blender 0.68 · Ensayar muros de corte, columnas o vigas

Cuando queden excesos tras el redimensionamiento, abre **N → Lumora → Estructuras → Hormigón armado → Redimensionar → Proponer alternativas con IA**. En Lumora pulsa **Leer pendientes de Blender → Proponer elementos con IA**. También puedes elegir **Ensayar muros, vigas o columnas** en Blender sin consultar al proveedor.

Usa **Calcular y comparar** para ver cada opción en turquesa y contrastar deriva, demanda biaxial, apoyos, carga permanente y cantidades. Antes de incorporar elementos lee las [hipótesis y límites del prediseño](docs/expediente-estructural.md#agregar-elementos-al-pórtico). Se necesita revisión profesional del sistema sísmico, las cimentaciones y los detalles del armado.

### Blender 0.67 · Optimizar por pieza con IA

En **N → Lumora → Estructuras → Hormigón armado → Redimensionar**, pulsa **Proponer alternativas con IA** y luego **Leer pendientes de Blender**. Elige la prioridad de consumo y el máximo de consultas. **Combinar y optimizar con IA** recalcula el pórtico completo en cada ensayo y devuelve los resultados a la ronda siguiente. Puedes detener la búsqueda. Revisa los cambios de cada pieza y pulsa **Recalcular modelo completo** antes de aplicar. Consulta la [guía de optimización](docs/expediente-estructural.md#optimizar-por-pieza-con-ia) para entender qué se comprueba y qué requiere revisión profesional.

### Comparar alternativas para piezas pendientes

En **N → Lumora → Estructuras → Hormigón armado → Redimensionar**, elige **Proponer alternativas con IA** o **Comparar opciones locales**. Puedes partir del pórtico calculado o de una propuesta sin aplicar. En Lumora lee los pendientes, indica tus preferencias y solicita las alternativas. En Blender pulsa **Calcular y comparar** para contrastar hasta tres ensayos. Selecciona uno, revisa las piezas resaltadas y pulsa **Recalcular modelo completo**. Aplicar es una acción aparte.

La [guía de alternativas](docs/expediente-estructural.md#comparar-alternativas-para-piezas-pendientes) explica los datos que recibe el proveedor, el alcance del recálculo y los bloqueos. El expediente registra la comparación después de aplicar.

### Redimensionamiento iterativo y piezas pendientes

En **Hormigón armado → Redimensionar**, indica el paso, el aumento máximo acumulado y el límite de iteraciones. **Calcular propuesta** ensaya armados y secciones, recalcula el pórtico y muestra las mejoras antes de aplicarlas. Puedes interrumpir la búsqueda con **Esc**. Si quedan controles fuera de límite, las piezas pendientes aparecen en rojo y la pieza en revisión en ámbar. **Seleccionar y enfocar** muestra el anfitrión en la vista 3D.

Consulta la [guía de revisión](docs/expediente-estructural.md#redimensionar-con-revisión-previa). El resultado es preliminar. Los controles pendientes de criterio profesional siguen identificados incluso cuando todos los límites evaluados se satisfacen.


[Guía de acero, láminas y memorias](docs/expediente-estructural.md). Desde Estructuras se modelan armaduras por anfitrión y se generan expedientes preliminares en PDF o PDF con IFC4. Los perfiles JSON comparten requisitos con LumoraNet.

En **Hormigón armado → Verificar armado · NEC y ACI** se revisan las armaduras generadas, incluidos ganchos, anclajes, empalmes físicos, arranques de columnas y amarres suplementarios. Tras calcular el pórtico con sismo, activa **Solo capacidad** para revisar momentos, cortantes, jerarquía columna fuerte y viga débil y cortante de nudos por eje y sentido. Las losas y zapatas admiten mallas ortogonales automáticas. Ambas entregas incluyen un informe por marca en PDF y JSON. La revisión es parcial y exige validación profesional.
