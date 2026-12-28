# Sólidos de AutoCAD, terreno y Revit · 0.195

## AutoCAD y Civil 3D 2027

1. Compila con `dotnet build civil3d/src/Lumora.Cad3D -c Release` o usa el ZIP de Lumora.Cad3D. El paquete independiente requiere el manifiesto de `civil3d/bundle/Lumora.Cad3D.bundle` y la DLL dentro de `Contents/Windows`. Instala la carpeta .bundle en `%APPDATA%\Autodesk\ApplicationPlugins`. Es compatible con el complemento de planos.
2. En el DWG guardado comprueba INSUNITS, carga las Xref y ejecuta **LUMORASOLIDOS**. El comando recorre el espacio modelo, incluidos bloques y referencias resueltas. Lee Solid3d con el facetador de Autodesk y transforma sus vértices al sistema mundial del DWG en metros. Se incluye el contenido de las capas ocultas. Revisa qué puedes compartir. Se omiten otros tipos de entidades. El paquete .lmcad conserva la huella del DWG, las rutas de inserción y los identificadores de dibujos referenciados. No contiene las rutas locales a los DWG.
3. Para los terrenos usa también el LandXML de Civil 3D. Abre cada archivo en **N → Lumora → Terreno y CAD 3D**. Los dos vínculos pueden proceder del mismo DWG. Contrasta el datum y al menos tres hitos. Al actualizar conserva el vínculo, aumenta la revisión y revisa los conflictos. Una referencia descargada queda pendiente. Una referencia sustituida con los mismos identificadores se marca en conflicto. Un cambio de identificadores requiere conciliación manual.
4. Guarda el .blend y recibe las mallas en Revit con el conector de Lumora. Revisa antes de confirmar. La identidad persistente sirve para actualizar DirectShape por elemento. Una coincidencia sin acuse previo exige revisión. El DWG y el LandXML siguen siendo los originales. El retorno no crea sólidos paramétricos ACIS, referencias vivas de AutoCAD ni Toposolid editable. Los volúmenes de malla son aproximados.

Los archivos Pilares-R1 y Pilares-R2 son ejemplos sintéticos generados con el serializador .NET. Contienen tres sólidos de 0,36 m³, dos instancias de la misma referencia (una reflejada) y una referencia pendiente. La prueba de Blender simula el acuse del receptor y comprueba 12 identificadores únicos y un cambio local. Queda validar el facetado de DWG y la recepción de RVT reales en Windows. Límites por archivo de 32 MB, 250.000 triángulos y 2.000 piezas.

## Sincronización de Revit con Bonsai

1. Instala [el complemento de Revit 2027](https://github.com/felipet73/LumoraRevitAPI/pull/33) y activa Bonsai y Lumora en Blender. Abre el IFC correspondiente si ya existe. Se admite un proyecto IFC4 o IFC4X3 con contexto Model / Body. Si aún no hay proyecto, Lumora solicita su creación a Bonsai con la configuración activa. Revisa el origen del proyecto si Bonsai usa un desplazamiento local.
2. Comprueba **N → Lumora → Vincular a Bonsai al aplicar Revit**. La opción viene activada y se guarda en la escena. Envía las piezas y aplica la revisión. Al terminar la importación comienza otro indicador de progreso para Bonsai. En un envío directo se inicia después de guardar los cambios de Blender. Las vistas previas, los grupos fallidos, las bajas y los cambios rechazados quedan fuera. Si falta Bonsai, la importación en Blender se conserva.
3. Selecciona una pieza para ver la clase y el ID activo. En Bonsai revisa el piso, **Lumora_Revit**, **Revit_Instancia**, **Revit_Tipo**, **Lumora_Propiedades** y **Qto_Revit**. Este último contiene las medidas disponibles de Revit convertidas a las unidades del IFC. **Qto_LumoraCantidades** contiene estimaciones de la malla. Evita sumar ambas fuentes.
4. Guarda el IFC desde Bonsai y guarda también el **.blend**. El primero mantiene las entidades y el segundo conserva la base para comparar por campo. Usa el mismo par de archivos en la siguiente revisión. La exportación **Crear IFC** genera una salida independiente.

### Qué cambia en una revisión

Lumora identifica la pieza por documento de Revit e identificador de elemento y comprueba el proyecto y el GlobalId del IFC. Compara cada dato con el último que escribió. Actualiza los que siguen intactos, conserva los modificados o eliminados localmente y avisa de las diferencias. Los conjuntos compartidos permanecen protegidos. Los campos de origen que desaparecen de una ficha completa se retiran solo si seguían intactos. Las fichas incompletas mantienen los datos ausentes. Un cambio de piso actualiza la relación espacial y el árbol de Bonsai si la asignación era de Lumora. Una cota diferente en un piso compartido genera un aviso.

La geometría se actualiza para cuerpos simples creados y controlados desde 0.193. Las asignaciones manuales o anteriores, los tipos compartidos y los cuerpos editados o complejos pueden requerir revisión. Revisa los conflictos en Blender antes de aceptar una sustitución de geometría. Las eliminaciones del modelo IFC requieren revisión manual. Si solo se reabre el IFC, se reservan las identidades ya vinculadas. Recupera el .blend original para continuar la sincronización completa.

### Generación paramétrica local

Usa los dos complementos 0.203. En **N → Lumora → Revisar familia y tipo en Revit** el modo automático busca primero en el proyecto, la Biblioteca y las plantillas. **Generar con IA** pide la propuesta directamente. Al recibir en **Solo nativos y familias**, comprueba la categoría, medidas, anfitrión y puertos antes de aprobar. Una referencia comercial sin coincidencia requiere elegir expresamente una alternativa.

El clasificador local compara el contorno con ejemplos sintéticos mediante cinco vecinos próximos. Propone sección rectangular, redondeada o poligonal. Para cuerpos de varias alturas analiza los cortes horizontales entre elevaciones consecutivas. Puede proponer hasta 32 tramos escalonados con contornos interiores o una transición entre dos perfiles equivalentes a distinta escala y con desplazamiento lateral. Las secciones deben pertenecer a un sólido cerrado, sin torsión y con un máximo de 512 vértices de contorno. Para las superficies con doble curvatura o torsión se analiza además la conectividad de la malla. Revit comprueba el sólido y conserva el perfil facetado de las piezas redondeadas. La propuesta se limita a las formas y categorías compatibles. Los parámetros disponibles dependen del perfil y de la plantilla instalada. No certifica un producto ni sus prestaciones.

- Para generar un muro faltante usa la relación IFC de relleno del vano y un IfcWall recto con geometría y posición. Se envía el cuerpo sin descontar vanos para que Revit aloje la pieza. No se extrapola el muro desde la puerta.
- Para equipos conserva las conexiones nativas. Si faltan puertos, define IfcDistributionPort con posición local, orientación y PredefinedType PIPE o DUCT. Indica NominalDiameter o Diameter en unidades del proyecto, o Width y Height para ductos rectangulares. Usa el centro de la cara plana de conexión. Un puerto sin tamaño comprobable queda pendiente. Evita unidades específicas por propiedad distintas de la unidad lineal del archivo.
- La inferencia se ejecuta en el equipo. El intercambio 23 envía datos geométricos, sin programas ejecutables. La generación requiere una plantilla de Revit adecuada y confirmación. Comprueba el resultado en una copia antes de usarlo en producción.

### Superficies continuas y vanos libres

1. Selecciona una pieza vinculada al RVT. En **N → Lumora → Revisar familia y tipo en Revit** selecciona **Generar con IA** y elige **Superficie**. El modo automático propone la reconstrucción continua en perfiles que el clasificador reconoce como redondeados a partir de 12 puntos. Usa **Continua** para contornos personalizados o **Mantener facetas** para conservar aristas.
2. Prepara un sólido cerrado con dos tapas planas y una sola frontera por sección. Las secciones pueden estar inclinadas entre sí. Se admiten entre 2 y 33 secciones de 6 a 64 puntos, con la misma cantidad de puntos en cada una y 512 puntos de contorno en total. Conserva la conexión entre puntos de tramos vecinos y evita tapas de área nula, cruces, subdivisiones internas o ramificaciones. La inferencia trabaja sobre la geometría evaluada, sin aplicar modificadores.
3. En **Tolerancia (mm)** indica la separación máxima aceptada en las muestras de control. El valor inicial es 10 mm. Una malla no determina de manera única la superficie original. La familia se ajusta a las muestras, sin recuperar necesariamente los nudos originales del CAD.
4. Para una puerta o ventana elige **Continua** y, opcionalmente, en **Perfil del vano** selecciona una curva o malla de un único lazo cerrado en el plano vertical del muro, con 6 a 64 puntos evaluados. Evita biseles, rellenos y contornos interiores. Al dejarlo vacío se utiliza la sección de la pieza orientada al muro. El perfil debe caber en el muro. Para un equipo MEP, coloca los puertos en el centro de las tapas planas y declara orientación y medidas.
5. Deja **Familia nativa de Revit** marcada. El receptor 0.203 prueba cotas y fórmulas de la RFA a varios tamaños antes de ofrecer la opción nativa. Revisa qué medidas son independientes, el corte y las conexiones. Tras crearla, abre una copia en Revit sin Lumora, cambia las medidas de instancia y verifica el anfitrión y los conectores. El ajuste del muro exterior y el reenrutamiento de la red son operaciones aparte.
6. La compatibilidad depende del perfil, la categoría y la plantilla. Para familias estándar prioriza contornos en planos paralelos a los planos principales, con tapas planas. Las secciones oblicuas o con torsión pueden necesitar una plantilla con creación de formas por perfiles. Si la prueba falla se indica el problema. Puedes corregir el perfil o desmarcar **Familia nativa de Revit** para pedir explícitamente la versión asistida de 0.201, que requiere Lumora activo al editar. Los archivos existentes conservan su comportamiento hasta regenerar y aceptar la nueva propuesta.

### Ángulos continuos en plantillas restrictivas

Usa ambos complementos 0.206. En **N → Lumora → Revisar familia y tipo en Revit** elige **Generar con IA → Superficie → Continua**. Activa **Familia nativa de Revit** y elige **Cuerpo de la familia → Continua · plantillas restrictivas**. Esta solicitud requiere secciones no paralelas y conserva las dimensiones nominales de los puertos. Los receptores anteriores requieren actualización.

1. Al recibir en Revit, comprueba el método ofrecido. Se intentan primero cuerpos con fórmulas nativas. Si la plantilla rechaza estos, la modalidad **Continua con Lumora** permite generar una familia convencional con un cuerpo interior suave. La familia principal mantiene la abertura o las caras de conexión. Esta modalidad se ofrece solo con la nueva opción.
2. En Propiedades de instancia cambia **LM_Inclinacion** y **LM_Giro**. Prueba 1,25° y 3,75°. Para −1,25° usa 358,75°. Cero en ambos campos recupera la forma de origen. La opción de nueve posiciones sigue disponible por separado.
3. Si la revisión indica **Continua con Lumora**, edita la instancia vinculada en el RVT con Lumora activo. Confirma la edición y espera la regeneración. El complemento calcula el nuevo cuerpo a partir del perfil original y comprueba la continuidad con los mismos extremos. Las medidas quedan fijas. La RFA aislada conserva la última geometría calculada. Para editar los ángulos sin el complemento elige **Exigir anidada adaptativa** y usa una plantilla compatible.
4. Comprueba en sección el muro, las bocas y las conexiones en tu proyecto. Si el perfil se cruza o Revit impide el ajuste, revisa el aviso y los últimos ángulos aplicados. La edición angular no desplaza los extremos de la red.

### Cuerpos anidados en Revit

Actualiza ambos complementos a 0.205. En **N → Lumora → Revisar familia y tipo en Revit** usa **Generar con IA**, **Superficie → Continua** y **Familia nativa de Revit**. En **Inclinación y giro** deja la detección activada o exige ángulos editables. Selecciona **Cuerpo de la familia** antes de enviar.

- **Automático · IA** prueba un cuerpo adaptativo anidado para ventanas, puertas e instalaciones con secciones no paralelas. También admite generación directa con controles continuos. Revisa cuál funcionó en Revit.
- **Exigir anidada adaptativa** requiere una familia interior con puntos de referencia y cinco controles vinculados al padre. Solo algunas plantillas permiten alojar familias adaptativas. Si Revit rechaza la combinación se indica en la revisión.
- **Anidada · 9 posiciones** permite optar por un cuerpo de modelo genérico convencional con medidas fijas. Se ensayan las nueve combinaciones de inclinación de −2°, 0° y 2° con giro de −4°, 0° y 4°. Usa pasos −1, 0 o 1 en Revit. El modo automático nunca elige esta opción.
- **Sin anidar** conserva la generación directa.

Usa una base de muro o de nivel compatible con la categoría, además de la base adaptativa o de modelo genérico para la pieza interior. La familia principal conserva el vano y las conexiones físicas. Si el alojamiento, las asociaciones, el corte o la conectividad no se pueden verificar se conserva la pieza original. La edición de una familia nativa aceptada no requiere cargar otra RFA a mano ni tener Lumora abierto.

### Secciones no paralelas y ángulos editables

1. Actualiza ambos complementos a 0.204. Trabaja sobre una pieza vinculada a Bonsai. Conserva dos tapas planas y secciones cerradas correspondientes, con el mismo número de vértices. Prepara una sección intermedia si las dos tapas sostienen conectores.
2. Abre **N → Lumora → Revisar familia y tipo en Revit**. Elige **Generar con IA**, **Continua** y **Familia nativa de Revit**. Con **Detectar con IA**, se revisan también las estaciones interiores aunque las tapas sean paralelas. **Exigir ángulos editables** solicita directamente la generación, incluso con búsqueda automática, y avisa si el receptor o la geometría son incompatibles. **Ángulos fijos** mantiene el flujo de cotas lineales.
3. En Revit revisa la base y las secciones que se mantienen fijas. El vano conserva su lazo en el plano del muro. Las caras con puertos conservan la posición y orientación de las bocas durante los cambios angulares. El resto del cuerpo puede cambiar de forma. La propuesta queda pendiente cuando el tipo de plantilla, el alojamiento o la conexión física impiden validar el movimiento.
4. Tras aplicar la propuesta nativa, edita **LM_Inclinacion** y **LM_Giro** en Propiedades de instancia de Revit. El cero de ambos ángulos corresponde a la forma recibida. Prueba ajustes pequeños en una copia y revisa el corte y la conectividad antes de adoptar una posición nueva. La revisión comprueba una serie de posiciones, sin garantizar ángulos arbitrarios. El cambio de diámetro, el estiramiento de una red o el desplazamiento del muro son operaciones independientes.

### Plantillas automáticas en Revit

- El clasificador local compara la inclinación de los planos y el giro relativo entre puntos correspondientes con ejemplos sintéticos. La sugerencia se envía como una categoría geométrica. El complemento Revit decide según la geometría comprobada, el anfitrión, los conectores y los archivos instalados.
- En Revit instala el contenido de familias o configura una carpeta de plantillas de confianza en Lumora. Se pueden usar bases vacías dedicadas de nivel, de muro, de instalaciones y adaptativas. El generador prepara una base RFA de trabajo desde una plantilla compatible. Conserva intactos los archivos originales. Se necesita al menos una base válida.
- En la revisión comprueba el origen de la base, el número de intentos y las medidas vinculadas. Las secciones inclinadas paralelas pueden requerir escala proporcional. Las formas espaciales dependen de que Revit admita su construcción y colocación. Un componente adaptativo libre no sirve para sustituir una puerta o perder los puertos de un equipo.
- La propuesta nativa tiene que superar las pruebas de tamaño, vano, puertos y colocación. En caso de incompatibilidad revisa el diagnóstico y conserva la pieza original. Generar y sincronizar requiere los dos complementos. Una RFA nativa aceptada se edita después en Revit sin Lumora.

### Doble curvatura y transiciones con giro

Estas indicaciones se aplican al modo **Mantener facetas**.

1. Prepara un cuerpo cerrado de una sola pieza en Bonsai. Los perfiles deben ser horizontales, tener una sola frontera por altura y dos tapas planas. Sirven, por ejemplo, un cuerpo de revolución con cintura y un adaptador rectangular con la boca superior girada. Conserva las diagonales entre secciones consecutivas al triangular.
2. Activa **Revisar familia y tipo en Revit** y elige **Generar con IA**. La IA local compara los contornos con ejemplos. La geometría determina los cambios de sección y de giro. En un equipo con puertos IFC, indica la posición y las medidas sobre caras exteriores planas.
3. En la revisión de Revit comprueba el número de tramos, el vano rectangular y los puertos. Después de aceptar, cambia por separado largo, ancho y altura. Las cotas mantienen las proporciones de cada perfil respecto al origen de inserción. El giro procede de la malla. Para cambiarlo modifica el modelo de Bonsai y envía otra revisión.

La superficie se reproduce por tramos con fusiones nativas de Revit y conserva el facetado de la malla disponible. La resolución procede de la triangulación del modelo. Se admiten hasta 32 tramos, 64 vértices por sección y 512 entre todas las secciones. Los vértices interiores de las tapas se excluyen del recuento. Las tapas puntuales o inclinadas, los pliegues que se cruzan, las ramificaciones y los huecos interiores en las transiciones requieren otra solución. Las ediciones se revisan antes de aplicarlas. Si el receptor es anterior a 0.200 se conserva el intercambio previo sin proponer estas nuevas formas.

### Ajustes al cambiar de tamaño

En las nuevas familias, edita los parámetros disponibles en las propiedades de la instancia de Revit. **LM_Altura** controla la altura total, incluso cuando hay varios tramos. En perfiles ortogonales compatibles, **LM_Largo** y **LM_Ancho** también gobiernan los límites laterales. Revisa el vano del muro después de cambiar el largo o la altura. La extensión automática del muro se limita a anfitriones creados por Lumora para esta función y que siguen siendo seguros de modificar.

En Blender activa **Escalar puertos libres** si deseas que las secciones de los puertos libres de una nueva familia respondan al cambio de las dimensiones de la cara. Desactívalo para conservar sus medidas nominales. Los puertos conectados durante la generación mantienen sus medidas. Comprueba el sistema y los empalmes en una copia del RVT. La transformación geométrica no equivale a un dimensionamiento hidráulico.

Para actualizar una familia anterior solicita **Generar con IA** de nuevo y confirma la sustitución. El protocolo anterior conserva sus límites. Consulta la [configuración de Revit y los casos de prueba](https://github.com/felipet73/LumoraRevitAPI/blob/codex/revit-propiedades-bonsai-192/docs/Blender-Bonsai.md).

### Biblioteca y plantillas

Instala los dos complementos de la entrega 0.203. En Revit abre el panel LumoraNet, inicia sesión y comprueba la empresa y el proyecto activos. La búsqueda de Interiorismo utiliza el contexto personal o de empresa de ese panel. Solo se consideran familias con RFA propias, gratuitas o ya adquiridas. No se realizan compras.

1. En una pieza de Bonsai vinculada activa **N → Lumora → Revisar familia y tipo en Revit**. Si falta el destino en el RVT, el modo automático busca primero en la biblioteca y después en plantillas. Puedes limitar los orígenes a biblioteca, plantilla o proyecto. Los tipos existentes siguen disponibles. Para precisar la búsqueda de biblioteca introduce el código o SKU exacto.
2. En Revit usa **Recibir de Blender → Solo nativos y familias**. Comprueba la procedencia en **Familia y tipo**. Una coincidencia única se propone automáticamente. Elige si hay varias, revisa y confirma las piezas. Para plantillas, prepara una base con geometría, alojamiento y conectores reales según la [guía de Revit](https://github.com/felipet73/LumoraRevitAPI/blob/codex/revit-propiedades-bonsai-192/docs/Blender-Bonsai.md).
3. Tras el acuse, revisa **Última asignación en Revit** en Blender. Guarda el RVT y el .blend y vuelve a enviar desde Revit para refrescar las relaciones. Un cambio de origen o código durante el envío sigue pendiente para la siguiente revisión.

### Familia y tipo de Revit

Actualiza ambos complementos a la entrega 0.196 y prueba primero en una copia del RVT. Al reconstruir una pieza, el nombre de tipo asignado en el IFC ayuda a elegir entre los candidatos del proyecto.

1. Para pedir otro tipo sin editar la malla, activa **N → Lumora → Revisar familia y tipo en Revit** sobre la pieza vinculada. Puedes escribir los nombres sugeridos de familia y tipo o dejarlos vacíos. Para repetir una elección ya confirmada, desactiva y vuelve a activar la opción.
2. Selecciona las piezas en modo Objeto y usa **Lumora → Recibir de Blender → Solo nativos y familias** en el RVT original. Elige el destino en **Familia y tipo** y revisa si se usará un tipo existente o se creará uno. Confirma los cambios. Las sugerencias de nombre nunca autorizan por sí solas la sustitución de una pieza.
3. Comprueba el tipo confirmado en **Última asignación en Revit**. Guarda el .blend y vuelve a enviar desde Revit para actualizar fichas y geometría. Esta indicación conserva el último acuse y puede diferir de cambios posteriores realizados directamente en el RVT.

Envía por separado los desplazamientos, los cambios de nivel y la edición de parámetros de tipo. Para las familias hospedadas y MEP se requiere una base compatible con el anfitrión o los conectores. Revisa los pendientes antes de continuar. Los clientes anteriores conservan el protocolo de reconstrucción sin solicitud de tipo.

### Reconstrucción nativa

Desde Blender 0.195, con el receptor actualizado, confirma la clase y la geometría en Bonsai. En modo Objeto selecciona las piezas y en el RVT original usa **Lumora → Recibir de Blender → Solo nativos y familias**. Revisa el destino de cada pieza y aprueba los reemplazos explícitamente. Antes de trabajar con un proyecto productivo valida el flujo sobre una copia.

- Se envía la geometría evaluada, incluidos los modificadores estáticos. Lumora conserva la pila de modificadores en Blender. Comprueba visualmente los ejes, contornos, espesores y huecos.
- Las operaciones paramétricas compatibles conservan el original. Una reconstrucción aprobada implica otro ID interno de Revit. El vínculo lógico se conserva por proyecto, documento, clave de pieza y GlobalId IFC. Revisa también las referencias en aplicaciones externas que usen el ID antiguo.
- Las relaciones IFC explícitas se contrastan con los anfitriones y conexiones de Revit. Una referencia ambigua, una malla no válida, un tipo de destino sin correspondencia o una dependencia sin transferencia segura deja la pieza pendiente. No se genera una malla de respaldo para sustituir un original vinculado.
- Guarda el .blend, el IFC y el RVT tras la confirmación. Vuelve a enviar la selección desde Revit para actualizar las relaciones y las fichas. Comprueba los valores de origen en **Revit_OrigenInstancia** y **Revit_OrigenTipo**. Son datos de consulta. Los parámetros editables siguen en **Revit_Instancia** y **Revit_Tipo**.
- Si Revit revierte el lote, corrige lo indicado y vuelve a comparar. Si confirma pero el acuse se interrumpe, actualiza desde Revit antes de repetir. El historial del .blend y la identidad del proyecto IFC son necesarios para continuar.

### Devolver ediciones de Bonsai a Revit

1. Actualiza los dos complementos. Abre el .blend con el historial de Lumora y su IFC en Bonsai. Verifica que corresponden al RVT de origen. Para probar, elige una pieza importada y vinculada automáticamente, con su ficha de Revit.
2. Confirma las ediciones en Bonsai. Usa la clase IFC de la ocurrencia, su relación con la planta y los valores de **Revit_Instancia** y **Revit_Tipo**. Incluye las unidades que usarías en Revit. Para nuevos parámetros de instancia utiliza **Lumora_Propiedades**. El cálculo de cantidades sigue en Revit. Guarda ambos archivos y vuelve al modo Objeto.
3. Selecciona las piezas en Blender. En Revit abre **Lumora → Recibir de Blender**, elige la selección y **Solo nativos y familias**. Verifica desplazamiento, nivel, clase y valores antes de aprobar. Las ediciones de tipo se aplican sobre un tipo derivado para proteger las demás instancias.
4. Al terminar guarda el RVT y el .blend con el acuse de la revisión. Repite la lectura para comprobar que no hay cambios pendientes. Vuelve a enviar desde Revit para refrescar la ficha y las cantidades. Si falta el acuse o hay conflicto, compara con el original antes de aplicar otra revisión.

Se lee la geometría que muestra Blender. Actualiza la representación en Bonsai tras cambios externos al IFC. Para cuerpos vinculados desde 0.194 se distinguen traslados y cambios de forma. Los cambios de forma requieren una operación paramétrica admitida. La versión 0.194 solo actualizaba la clasificación de exportación. En 0.195 revisa los reemplazos de categoría como se indica arriba. Las reasignaciones de nivel requieren un desfase editable y una planta inequívoca o una nueva con cota. Se mantiene la altura física salvo desplazamiento explícito.

Las referencias, campos de solo lectura, restricciones incompatibles y revisiones simultáneas de Revit requieren revisión. No se importan conjuntos de propiedades arbitrarios ni se deduce una baja al borrar un campo. Un IFC aislado carece del historial necesario. Valida primero en una copia de trabajo con las familias y unidades del proyecto.

### Importaciones anteriores y recuperación

- Con un .blend ya importado usa **Vincular Revit a Bonsai**. Permite limitar a la selección y corregir pisos con **Usar niveles de Revit en piezas ya clasificadas**. Esc detiene la vinculación y conserva el trabajo realizado. Repite el comando para terminar.
- Si faltan fichas, reenvía las piezas desde el emisor actualizado. Durante la comparación usa **Solo datos Revit → Bonsai** para completar las existentes sin sustituir mallas. Se puede cancelar después la revisión geométrica.
- **Seleccionar avisos** ubica los casos que requieren atención, por ejemplo una identidad duplicada, un dato local o una clase genérica. Los niveles sin elevación conocida se estiman con las mallas. Para crear pisos debe existir un solo edificio identificable.

La ficha contiene los parámetros con valor legibles por la API, incluidos los compartidos y de solo lectura. Blender conserva también su identificador, unidad y valor interno. Puede incluir información privada. Los valores de tipo se documentan en la ocurrencia. No se reconstruyen fórmulas de tablas ni parámetros sin valor.

Las pruebas de `tests/check_blender_bonsai.py` utilizan Blender e IfcOpenShell con un registro simulado de Bonsai. `tests/test_bonsai_sync.py` comprueba la protección de campos, las fichas incompletas y la repetición en CI. Falta validar la interfaz completa de Bonsai con un RVT real.

## Piloto LandXML y DXF de la versión 0.191

## En el proyecto

1. Envía el edificio desde Revit, aprueba la ubicación y guarda el archivo de Blender. Revisa el nivel de la planta en **Plano AutoCAD**. Si se dibujó en el sistema local del edificio, conserva el origen del plano.
2. En Civil 3D 2027 comprueba las unidades de inserción y exporta el LandXML 1.2 a Archivos. Para la estructura, prepara un DXF ASCII de caras 3DFACE. Conserva los DWG originales y comprueba las unidades antes de convertir.
3. En **N → Lumora → Terreno y CAD 3D**, abre cada archivo desde Archivos o el equipo. Mantén el identificador del dibujo y aumenta la revisión cuando cambie el contenido. Usa el mismo vínculo aunque cambie el nombre del archivo. Comprueba que la versión web incluya esta sección.
4. Para coordenadas compartidas, elige el documento Revit de destino. Se descuenta el origen compartido en metros y se invierten sus ejes una sola vez. Para coordenadas internas usa **Locales de Blender**. El origen manual solo traslada, sin giro. Verifica CRS, datum vertical, escala y al menos tres hitos no alineados. El panel advierte si falta el EPSG. No se realiza reproyección.
5. Compara la planta. El esquema muestrea las caras de entrada y muestra hasta mil contornos rectangulares de referencia de la escena. Comprueba además las cotas y los detalles en 3D. Marca las altas y modificaciones deseadas. Las ediciones locales, las piezas ausentes y las eliminadas en Blender se conservan para revisión manual. Para volver a comparar después de editar, repite la lectura. Guarda el .blend para conservar los vínculos.
6. Para corte y relleno elige primero la superficie existente y luego la de proyecto. Se usan solo triángulos visibles y se integra por separado cada lado del cambio de signo. El balance equivale al relleno menos el corte. Las cifras corresponden al archivo entrante. Usar TIN válidos sin solapes y con idéntica triangulación XY. Una discrepancia de dominio impide el cálculo y permite continuar la revisión de geometría.

## Ensayo reproducible

En la raíz de LumoraTools con Blender 4.3.2 se puede ejecutar el ensayo en una escena desechable.

```sh
blender --background --factory-startup --python-exit-code 1 -P tests/check_blender_coordination.py
python -m unittest discover -s tests -p test_site_exchange.py
```

Los [archivos de ensayo](../tests/coordination) son sintéticos. El exportador de Civil 3D produjo dos LandXML a partir de datos en milímetros. La referencia simulada de Revit usa un origen E/N/Z de 785321,1 / 9978123,65 / 2810 m y un giro de 90°. En Blender los tres puntos de control interiores son (0,0,0), (6,0,0) y (0,6,0) en metros. El ensayo usa una escala de escena de 0,01 y una tolerancia de 0,1 mm en esos hitos.

| Comprobación | Resultado esperado |
| --- | --- |
| Perímetro de 18 × 18 m menos un hueco de 6 × 6 m | 288 m² de terreno |
| Plataforma inicial a cota 2810 m | 70,2 m³ de corte y 70,2 m³ de relleno |
| Plataforma 25 cm más alta | Aumento neto del relleno de 72 m³ |
| Cuatro pilares en bloques anidados, uno reflejado | 0,36 m³ por pilar. La superficie abierta carece de volumen |
| Revisión con dos pilares movidos y una edición local | Una actualización y un conflicto preservado |
| Retorno al protocolo de Revit | Nueve piezas con ID persistente y un solo marco compartido |

## Alcance pendiente

La planta proviene de datos ya interpretados por el flujo CAD 2D. El piloto verifica el contrato de malla Revit en ambos sentidos y la ejecución en Blender. Falta ejecutar los tres programas Autodesk con dibujos reales. Las caras DXF se agrupan por ruta de identificadores de inserción y capa. Renombrar capas o regenerar identificadores requiere conciliación manual. Los volúmenes son geométricos orientativos de mallas cerradas y coherentes. Verifica solapes y autointersecciones antes de cuantificar.

En DXF quedan pendientes los sólidos ACIS nativos, las matrices de inserciones, los ejes de extrusión inclinados, las referencias externas sin incorporar, las líneas de quiebre como objetos independientes, los alineamientos editables, la comparación entre triangulaciones diferentes, la publicación de cantidades aprobadas en Mediciones y la restitución paramétrica en Revit y Civil 3D. El límite por archivo es de 32 MB, 250.000 triángulos y 2.000 grupos. Revisa por sectores los modelos grandes.

## Seguimiento desde Lumora

1. Activa Bonsai y abre el IFC4 o IFC4.3 de la obra. Abre **Lumora en Blender → Seguimiento** y comprueba el contexto. Elige una planificación con sus presupuestos vinculados o un presupuesto independiente. Se utilizan los permisos de lectura de las aplicaciones de Lumora.
2. Para asociar productos, elige el modelo IFC correspondiente. Se prioriza el GlobalId. Usa números STEP únicamente si el archivo abierto corresponde a la misma exportación. Un elemento sin coincidencia deja el rubro, los recursos y la actividad disponibles sin crear geometría.
3. Revisa el nombre y el identificador del proyecto IFC, los totales, los vínculos ausentes y las bajas antes de aplicar. El envío incorpora las tarifas y el avance al archivo. Cuida a quién entregas ese IFC. Guarda desde Bonsai y vuelve a cargar las listas de costos, planificación y recursos si estaban abiertas.

Los capítulos y rubros son IfcCostItem. Los recursos del APU conservan cantidad, unidad y precio. Mano de obra usa IfcLaborResource, materiales IfcConstructionMaterialResource, equipos y transporte IfcConstructionEquipmentResource. Otros se representan con IfcConstructionProductResource. Los rendimientos en horas se convierten a segundos en las cantidades IFC. Los valores de origen están en Lumora_Seguimiento. El presupuesto no genera compras. Las asignaciones de la planificación viajan mediante IfcRelAssignsToProcess con cantidad. Se distingue el avance de obra registrado del consumo real de bodega, que se obtiene al activar la opción de Bodega.

Las fechas calculadas, el porcentaje ejecutado y las precedencias llegan a tareas IFC. Línea base e historial se consultan en las propiedades. No se reproduce el calendario laboral de Lumora al recalcular en Bonsai. El envío es unidireccional y requiere confirmación. Se conserva la identidad por ámbito y documento. Si hay cambios locales en datos sincronizados, una versión anterior o referencias externas que impedirían una baja segura, resuelve la diferencia antes de volver a importar. Conserva el IFC original antes de ensayar revisiones.

## Medidas nativas en familias anidadas

En la generación de familias con superficie continua, elige **Cuerpo de la familia → Medidas nativas · sin Lumora**. Requiere el receptor 0.207. Largo X, ancho Y y altura Z se controlan desde la familia principal. Las secciones inclinadas pueden solicitar también los ángulos. Un círculo puede exigir diámetros vinculados. Activa el escalado de bocas si lo permite la instalación. Comprueba el vano y las conexiones del ejemplar. Una plantilla incompatible deja la reconstrucción pendiente. El modo de nueve posiciones y la reconstrucción asistida se siguen eligiendo por separado.

## Consumo real de Bodega

Con la versión 0.208 de Blender y el panel web actualizado, abre el IFC de la obra en Bonsai. En **Lumora en Blender → Seguimiento**, consulta un cronograma del proyecto con sus presupuestos vinculados. Elige el modelo, habilita **Consumo real de Bodega** y revisa el destino. El detalle financiero requiere el permiso de administración del contexto que exige Trazabilidad de obra. Un presupuesto independiente conserva la opción de importar solo la planificación económica.

El corte incluye los usos confirmados hasta esa fecha, inclusive. Vacío incluye todos los usos. Las columnas de presupuesto y asignación muestran el alcance completo del rubro o tarea. El costo real procede de los usos por lote. Las órdenes, ingresos y egresos sin uso registrado no se cuentan como ejecución. El avance físico tampoco equivale al consumo. Las devoluciones de existencias sin usar no descuentan consumos confirmados.

- Se propone un material por código y unidad compatibles y una actividad o elemento cuando el destino es único. Revisa la propuesta antes de guardar. Si varios destinos son posibles, asigna el uso o distribúyelo en partes. Deben sumar la cantidad original. El costo se reparte con ajuste de centavos al final. La cantidad pendiente permanece en el rubro.
- Los prorrateos del presupuesto y del plan se identifican como tales. Usan las mediciones conciliadas, participaciones y factores del APU. No se divide el consumo efectivo por porcentajes de avance ni en partes iguales. Una celda sin dato no representa un cero medido. Los registros del rubro, de cada tarea y de cada producto son vistas del mismo consumo. No sumes vistas entre sí.
- Al confirmar, guarda el IFC. Inspecciona las propiedades **Lumora_Bodega** del cronograma, rubro, recurso, tarea o producto. Los conjuntos contienen cantidades, diferencias, costo y respaldos. **Movimientos** contiene identificadores de uso, egresos, facturas, lotes y asientos disponibles. Las asignaciones manuales se conservan en ese IFC para el cronograma y uso de origen. No se modifican el kardex, la contabilidad ni la geometría.
- La opción es voluntaria porque el IFC incluirá información financiera. Si se omite, una lectura guardada con anterioridad permanece como estaba. Consulta el corte y vuelve a sincronizar Bodega antes de utilizarla. El IFC conserva su propia copia de los datos exportados. Revisa los destinatarios.

## Habitaciones y departamentos

Desde 0.209 puedes gestionar el cuadro de habitaciones de un IFC4 o IFC4.3 con Bonsai, Modelos BIM y Revit. Para agrupar Sala 101, Cocina 102 y Dormitorio 103, usa el mismo código de departamento, por ejemplo Torre A · D-101. Evita repetir el código entre torres si son departamentos diferentes.

1. En **N → Lumora → Habitaciones y departamentos**, selecciona una o varias habitaciones IFC y pulsa **Editar o agrupar selección**. Con una sola puedes editar el número y el nombre. Dejar vacío el departamento retira a los espacios de la agrupación de Lumora. Se conservan las demás zonas, como la de climatización.
2. Para un espacio nuevo, coloca el cursor en el centro del piso e indica el nombre exacto del nivel, medidas y departamento. El volumen es rectangular, con ejes del archivo. Revisa el origen local en metros antes de crear, especialmente si Bonsai usa un desplazamiento de georreferenciación. Guarda y recarga el IFC para cargar los espacios nuevos. Un cuadro sin dimensiones crea un espacio lógico sin volumen. La herramienta conserva la forma, posición y nivel de las habitaciones existentes.
3. En **Modelos BIM → Elementos → Habitaciones y departamentos**, lee los espacios visibles del IFC o abre un cuadro. Puedes editar, filtrar, agrupar, guardar en LumoraCloud y descargar el cuadro para Revit. El vínculo de Blender permite **Leer Bonsai**, revisar y confirmar. En la web, guardar el cuadro genera un documento independiente. Para actualizar el IFC confirma los cambios en Bonsai y guarda la nueva revisión.
4. En **Revit → Lumora → Habitaciones y departamentos**, importa el cuadro o selecciona habitaciones nativas para agruparlas o exportarlas. Usa **Lumora_Departamento** en una tabla de habitaciones. Para altas se requieren un nivel y un punto interior en coordenadas internas compatibles. Comprueba que las paredes delimiten el recinto. [Autodesk explica por qué la vinculación IFC puede producir modelos genéricos](https://www.autodesk.com/es/support/technical/article/caas/sfdcarticles/sfdcarticles/ESP/Rooms-and-space-are-imported-as-Generic-Models-linking-IFC-to-Revit.html). El flujo se limita a habitaciones arquitectónicas. Los espacios de cálculo MEP son independientes.

El formato **lumora.rooms/1** contiene rooms con id (GlobalId), number, name, level, unit (departamento), point opcional (X, Y, Z) y size opcional (ancho, fondo y altura). Unidades en metros y números únicos por nivel. Solo las filas presentes se crean o actualizan. Un IfcSpace conserva su relación de agregación al nivel. Se usa [IfcZone](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcZone.htm) con ObjectType Lumora.Department e IfcRelAssignsToGroup para cada departamento. Los conjuntos de terceros no se convierten automáticamente. El cuadro se asocia por GlobalId, nunca solo por el nombre.

## Desviaciones de recursos en el modelo

- Abre el IFC sincronizado con Bodega y pulsa **N → Lumora → Desviaciones IFC · Bodega**. También puedes colorear desde Seguimiento tras aplicar con 0.209. Si hay varios cronogramas, elige uno. Para cambiar el corte, actualiza la lectura de Bodega. Presupuesto y planificación corresponden a cantidades completas. El uso es acumulado al corte y un consumo inferior por sí solo no demuestra ahorro o retraso.
- Elige ejecutado menos plan, ejecutado menos presupuesto o plan menos presupuesto. La tolerancia porcentual parte de 0 y se aplica al valor absoluto de la segunda cantidad. Base cero da diferencia en unidades sin porcentaje. Un dato ausente se conserva como desconocido.
- El rojo indica exceso, el azul menor cantidad, el verde cumplimiento dentro de tolerancia, el naranja desviaciones opuestas en recursos diferentes y el gris datos pendientes. Gris claro identifica elementos fuera del filtro. Si hay una desviación conocida se muestra aunque falte otro dato. Si todo lo comparable está en tolerancia pero faltan datos, la pieza queda en gris. La leyenda permite seleccionar las piezas de cada grupo que sean visibles y seleccionables.
- Selecciona una pieza y expande el recurso. Revisa monto y tarifa, diferencia, fecha, actividad, lote, egreso, factura y asiento disponibles. Los costos de presupuesto y plan son las cantidades por la tarifa del recurso, redondeados a centavos. El real proviene de Bodega. Los IFC de 0.208 permiten comparar cantidades y costos reales. Vuelve a sincronizar en 0.209 para obtener también las tarifas y nombres de actividad.
- Filtra por material, unidad, rubro o departamento. El total filtrado suma únicamente los costos de usos asignados a productos IFC del filtro, incluso los no cargados. No incluye las partes pendientes en el rubro. El filtro por departamento utiliza los usos asignados directamente a sus espacios. No atribuye automáticamente a los espacios los consumos de muros o losas compartidos.
- **Restaurar** repone la visualización y colores anteriores. La vista usa sombreado sólido y colores temporales de objetos. Al guardar el .blend, cambiar de archivo, deshacer o sincronizar, se cierra. El mapa no edita los materiales, el IFC ni Bodega.

## Acabados y costos compartidos

En Blender 0.210 abre **N → Lumora → Habitaciones y departamentos → Cuantificar y repartir**. Revisa las superficies, la cantidad de registros pendientes y el costo conocido por departamento. Guarda el IFC al confirmar. Usa **Mediciones y reparto CSV** para auditar los cálculos. Al exportar el cuadro JSON, marca la opción de incluir mediciones y costos únicamente para destinatarios autorizados.

- Se mide una vez por GlobalId de habitación. Se priorizan las cantidades netas de área y perímetro del espacio IFC. En su ausencia se utiliza la geometría de IfcOpenShell para la huella, superficies superiores, caras laterales verticales y perímetro. Las ventanas y puertas con dimensiones y límite de espacio explícito se descuentan de las superficies brutas de pared. Solo las puertas reducen el rodapié. Un mismo vano se descuenta una vez en cada habitación. Comprueba acabados parciales, huecos ya modelados, caras inclinadas, espacios abiertos y unidades no SI. Una referencia sin medición permanece pendiente.
- Para hallar elementos se leen los límites, la contención y las referencias espaciales IFC. En ausencia de relaciones selecciona **un** muro, losa o componente MEP y todos los espacios beneficiarios. En **Repartir selección** confirma la cantidad y el costo completos. Las cantidades de origen provienen de NetSideArea, NetArea o Length según la clase. Si faltan se cuenta una unidad. El costo inicial puede proceder de Lumora_Costos.CostoTotalUSD o Lumora_Instancia.Lumora_CostoTotalUSD. Un dato sin precio se señala como pendiente. El reparto guardado se mantiene en las consultas posteriores y se puede sustituir por GlobalId. Revisa los destinos y valores tras cambios físicos del elemento.
- Por área se suman los pisos de las habitaciones vinculadas de cada departamento. Por partes iguales cada departamento participa una sola vez. Si falta un área necesaria, todo el elemento queda sin asignar. Un espacio sin departamento conserva su participación pendiente. La cantidad en milésimas y el costo en centavos se reparten por restos mayores, desempatando por el menor GlobalId de habitación. No se suman unidades diferentes ni se vuelve a cargar el costo en cada espacio.
- Lumora_Acabados corresponde al espacio y Lumora_Reparto al proyecto. El cuadro lumora.rooms/1 admite takeoff con finishes y shared. Las allocations se recalculan desde las fuentes. Volver a aplicar reemplaza cada fuente recibida, sin borrar fuentes omitidas. No sumes entre sí el costo de origen y sus participaciones, ni las mediciones de las dos caras con la cantidad constructiva de un muro. El análisis es independiente de los movimientos contables de Bodega y no crea rubros ni asientos.
- Las correcciones por campo de Modelos BIM viajan en `overrides`. Al medir de nuevo se mantienen solo esas correcciones. Para volver al cálculo automático, quita las correcciones de esa habitación, confirma el cuadro y vuelve a cuantificar. En superficies que no se pueden medir se usa el dato disponible en el cuadro. Las partidas ya registradas se conservan por GlobalId, revisa cantidades, destinos y costos al cambiar la geometría o el alcance.

## Comparación de costos por departamento

En Modelos BIM abre el IFC de LumoraCloud y el cuadro de habitaciones. En Presupuestos vincula cada acabado y elemento compartido al rubro de su unidad. Guarda las mediciones y elige el cronograma del proyecto para leer Bodega. Descarga la comparación JSON y ábrela en **Habitaciones y departamentos → Costos de Presupuestos · JSON**. El informe corresponde a la versión y al corte indicados y se consulta sin editar el IFC.

Se compara el importe del rubro con la suma del uso confirmado de materiales y otros costos documentados. Mientras falte una fuente el total real queda pendiente. Los costos son privados. La distribución por cantidades medidas es una estimación si no hay registro directo por habitación. No agregues a estas cuotas el precio del objeto IFC ni el egreso de bodega.

## Comparar el costo ejecutado por habitación · 0.212

En Lumora descarga la comparación desde Habitaciones del modelo IFC. En Blender abre **Habitaciones y departamentos → Costos de Presupuestos · JSON**. Puedes buscar por texto en cada agrupación. El detalle reúne cada habitación y rubro dentro de su departamento. Para revisar nuevos movimientos genera otro corte en Lumora.

El total ejecutado suma el consumo confirmado de Bodega y el subtotal de los demás costos una sola vez. Mano de obra, equipos y gastos explican ese subtotal. Pueden incluir créditos. Cuando falta conciliación el total queda pendiente, aunque ya haya movimientos visibles. Las cuotas por habitación deben reconciliar con la fila de origen. Las comparaciones anteriores se pueden leer sin inventar un desglose. El complemento no escribe nóminas, asientos ni precios en el IFC.

## Partes diarios en la comparación · 0.213

Actualiza la consulta de costos de Habitaciones en Lumora y abre el JSON en **Costos de Presupuestos**. Los tiempos se muestran como horas y minutos. Cada cuota por habitación reconcilia con su medición. La vista de rubro lo desglosa por departamento. Las horas sirven para distribuir los costos de origen y se mantienen visibles aunque la nómina o la depreciación aún estén pendientes. El archivo compartido solo incluye tiempos agrupados. Los datos personales y los intervalos individuales se consultan con permisos en Lumora.
