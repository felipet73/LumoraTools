# Catálogos y ensayos por proyecto · 0.263

## Flujo de trabajo

1. Genera el pórtico y aplica [Rediseñar nudos](nudos-columnas.md) en Blender. Guarda el .blend. Confirma las dimensiones comerciales antes de fabricar.
2. En el contexto correcto de Lumora, selecciona un proyecto y conecta Blender. Abre **Ensayos de anclajes → Catálogo y ensayos de nudos**. También se puede acceder desde **Integraciones → ETABS o SAP2000 → Conectar el modelo de Blender** al inspeccionar un pórtico con dispositivos.
3. Pulsa **Leer dispositivos de Blender**. En **Preparar documentos y descargar plantillas** descarga las dos cabeceras. Completa los CSV y súbelos a Archivos del proyecto. Para PDF, abre la página en el catálogo de nudos y pulsa **Extraer con IA** o transcribe los datos manualmente.
4. Introduce el grado, fu en MPa, el protocolo y sus exigencias de ciclos, límites mínimo y máximo de carga como fracciones de Ab × fy y deslizamiento admisible en mm. Usa los requisitos del especialista del proyecto. La compresión lleva signo negativo. Los datos del fabricante no establecen la demanda.
5. Elige **Agregar catálogo** y **Agregar ensayo**. Pulsa **Verificar conexiones**. Revisa los fabricantes, grupos, referencias, lotes y causas de cada resultado. Una única opción satisfactoria se preselecciona. Si hay varias, elige una y vuelve a verificar. Puedes dejar grupos sin asignar. Solo los registros confirmados cambian el expediente. Un registro marcado FUERA se puede conservar para documentar el incumplimiento.
6. Para cambiar las dimensiones pulsa **Redimensionar y previsualizar en Blender**. Cada selección explícita fija una referencia. Para comparar alternativas deja el grupo sin asignar. Revisa las medidas anteriores, combinación, intentos descartados, holgura, anfitriones y controles pendientes. En Blender activa la superposición en el panel de redimensionamiento. Las cabezas se muestran en rosa y los acopladores en verde.
7. Pulsa **Confirmar rediseño y recalcular en Blender** desde Lumora tras revisar la geometría. Para conservar el armado elige en su lugar **Verificar conexiones** y **Confirmar y guardar expediente en Blender**. En Blender abre **Verificar armado · NEC y ACI** y elige la pieza. Desactiva **Solo alertas y pendientes** para ver también las comprobaciones satisfactorias. Guarda el .blend. **Desvincular expediente** conserva la geometría y los archivos fuente.

## Bibliotecas comerciales entre proyectos

En **Catálogo de nudos**, lee los dispositivos de Blender y abre **Bibliotecas comerciales · LumoraCloud**.

1. Elige la biblioteca desde tus archivos personales o desde el espacio de trabajo autorizado. Puedes consultar archivos de empresa o recibidos si tu perfil tiene acceso. Para crear una, pulsa **Crear biblioteca en Documentos**. Introduce los datos técnicos o toma los de una ficha PDF revisada. Completa el proveedor, la oferta y su vigencia. **Otro proveedor** reutiliza las dimensiones y el lote de una fila.
2. Guarda el archivo en Documentos de tu contexto. También puedes descargar la plantilla comercial, completar el CSV UTF-8 y subirlo. Elige un nombre nuevo para cada edición que quieras conservar. Los permisos de esa ubicación rigen la lectura. Confirma que puedes compartir los datos transcritos antes de guardarlos.
3. Al pasar a otro proyecto usa **Buscar bibliotecas CSV** y selecciona el mismo archivo. Conserva un expediente propio para cada proyecto. Los PDF originales, las reglas y los ensayos se mantienen en la obra de origen. Vincula los ensayos del proyecto actual por fabricante, referencia, lote, grado y diámetro. Si agregas la ficha de proyecto para una referencia de la biblioteca, las especificaciones deben coincidir.
4. Indica la fecha de pedido, la fecha límite en obra y la prioridad. Usa **Optimizar selección y previsualizar en Blender**. Revisa costos por referencia, cantidades por proveedor, stock, fechas, faltantes y motivos de exclusión. Una selección manual fija la referencia durante ese cálculo. Una fecha o prioridad nueva requiere volver a optimizar.
5. Confirma desde Lumora tras revisar los nudos. La versión y la huella de todos los archivos se vuelven a comprobar. Si solo cambian las ofertas, se conserva la geometría coincidente. Guarda el .blend. **Verificar conexiones** permite realizar únicamente el contraste documental y guardar un expediente sin optimización comercial.

El CSV de biblioteca contiene las columnas del catálogo seguidas de las siguientes, separadas por punto y coma.

| Columnas | Interpretación |
| --- | --- |
| proveedor, oferta | Identificación del vendedor y de su cotización. Una fila por vendedor y producto con el mismo lote y diámetro, incluso si se cargan varias bibliotecas. |
| precioUSD | Precio unitario final entregado en obra, en USD positivos con hasta dos decimales. Revisa que transporte e impuestos correspondan al destino actual. |
| disponibles, plazoDias | Existencias declaradas en unidades enteras y plazo de entrega en días calendario desde el pedido. |
| desde, hasta | Vigencia de la cotización, ambas fechas incluidas en formato AAAA-MM-DD. |

### Criterio de selección

El motor filtra primero los productos por la evidencia del proyecto y aplica el control geométrico a las combinaciones propuestas. Un ensayo con caducidad debe seguir vigente en la fecha requerida. Se suman las piezas de cada tipo y diámetro de barra. Solo se agrupan existencias de proveedores de la misma referencia y lote. Cada unidad de la oferta se cuenta una vez dentro de la propuesta. La fecha de pedido debe ser hoy o posterior. Solo se consideran ofertas vigentes al pedir y entregables hasta la fecha límite.

Con prioridad de costo se minimiza el total en centavos y después la espera media por unidad. Con prioridad de rapidez se invierte ese orden. La espera se calcula sumando las unidades de cada entrega multiplicadas por sus días y dividiendo por todas las unidades solicitadas. También se informa la última llegada. En empate se prefiere mayor disponibilidad en plazo y después menor cambio dimensional. Se comparan hasta 12 combinaciones geométricas distintas en el orden elegido. Si una falla, se prueba la siguiente. Si se agota la búsqueda no se aprueba un reparto incompleto.

El cálculo supone precio lineal por unidad, sin mínimos, descuentos de volumen ni fletes fijos. Los archivos aportan una instantánea de la oferta. El usuario debe confirmar vigencia y stock con el proveedor antes de contratar. No se reserva inventario entre proyectos ni se generan órdenes de pedido. El .blend guarda las cotizaciones, incluso ofertas descartadas, junto con la selección y sus fuentes. Revisa la confidencialidad al compartirlo. La exportación IFC mantiene las propiedades técnicas y omite los precios.

## De Blender a Bodega, MRP y Compras

1. Confirma la optimización comercial con el complemento 0.263 o posterior y guarda el archivo. Para una selección anterior, vuelve a optimizar y confirmar. Pulsa **Leer dispositivos de Blender** y abre **Aprovisionamiento de nudos**. Solo se exporta la selección aplicada con revisión vigente y cantidades conciliadas. Las alternativas, precios privados y PDF quedan fuera de la solicitud.
2. Elige una bodega del proyecto y vincula cada referencia a un material de inventario en unidades. Usa un código exclusivo por producto y lote certificado. Comprueba el fabricante, el grado y las dimensiones. Las existencias sin ese lote o reservadas no cubren la demanda. Los planes de compra pendientes se identifican por código de material. Revisa las demás necesidades del mismo código para evitar volver a importar una cantidad ya prevista en el presupuesto.
3. Consulta los saldos y confirma la planificación. MRP recibe la cantidad bruta de cada línea y descuenta lo entregado, las reservas y el suministro pendiente en su cálculo habitual. La fecha requerida procede de la optimización. Las revisiones del mismo modelo actualizan su demanda. Guardar como o copiar la escena conserva la identidad del modelo dentro del proyecto. Usa otra escena independiente para otra estructura.
4. Para un faltante, Compras puede elegir proveedores habilitados en la ficha del material y una fecha de cierre. Revisa los destinatarios y confirma el envío. Se crea una solicitud de cotización en Proveedores, con invitaciones en Lumora, actividades y correos. Actualiza la consulta para comparar las respuestas. La solicitud no autoriza compras, movimientos ni reservas. El pedido requiere el flujo de aprobación de MRP y Compras.
5. Para cambiar la especificación, la bodega o las cantidades revisa antes las solicitudes vigentes y los despachos. Los pedidos emitidos permanecen en Compras. Revisa sus saldos si disminuye la demanda. Desvincular en Blender no elimina documentos de Lumora.

## Lectura de fichas y ensayos

Se usa el proveedor de visión configurado en el contexto de Lumora. Del archivo se envía únicamente la página elegida como PDF de una imagen. Revisa las políticas de tu contexto antes de enviar información. Comprueba la transcripción, los signos de cargas, el grado y la identificación de cada fila frente al original. Corrige los campos y pulsa **Revisé la fila · adjuntar** o descarta esa fila. Vuelve a abrir el documento para agregar otra página. Se admiten hasta ocho filas por respuesta. Para tablas largas o respuestas incompletas utiliza CSV o transcripción manual.

Las magnitudes se convierten a mm, mm², MPa y kN. Los valores ambiguos o sin unidades se dejan para revisión. Una fecha de caducidad detectada requiere un valor revisado. La IA puede omitir datos o transcribir una columna equivocada. El especialista debe revisar cada valor del expediente y los requisitos de cálculo del proyecto. Se guardan proveedor y modelo de IA, fragmentos transcritos, valores interpretados y valores revisados junto a la versión, huella y página. Una cita de IA es una transcripción sin autenticar.

## Rediseño físico del armado

El cálculo parte de nudos detallados con dispositivos en vigas y columnas de hormigón armado de Lumora. Busca una referencia por tipo de dispositivo y diámetro de barra para el conjunto de líneas detalladas. Solo entran productos con controles documentales satisfactorios en las dimensiones propuestas. Sin biblioteca comercial se ordenan las combinaciones por la suma de cambios absolutos de diámetro exterior y espesor o longitud en mm, ponderada por la cantidad de piezas. Se prueban hasta 12 y se propone la primera compatible. Este orden reduce cambios dimensionales, sin optimizar precio ni certificar disponibilidad.

El cálculo conserva el stock de cada línea, usa la mayor holgura de cruce entre la configurada y las existentes, y vuelve a trazar conexiones, capas, anclajes, remates y cortes. Se descartan alternativas con líneas omitidas, pérdida o traslado de dispositivos entre anfitriones, interferencias de nudo, nuevos fallos o pérdida de cobertura de cálculo. Se comprueba la revisión antes de guardar y se contrasta la firma del recálculo con la vista previa. Si difiere, se revierten las sustituciones. Una búsqueda sin solución conserva el modelo y permite revisar los datos o elegir otro producto. La inspección y la aprobación del especialista siguen pendientes.

## Datos y trazabilidad

Los CSV deben tener codificación UTF-8 y separador de punto y coma. Se admite coma o punto decimal sin separador de millares. Respeta los nombres y el orden de las columnas. Se aceptan hasta 12 adjuntos (cada fila de PDF o archivo CSV cuenta como uno), 256 KiB por CSV, 20 MiB por PDF y 200 filas de cada clase en un expediente de hasta 512 KiB de datos normalizados.

| Campos | Contenido |
| --- | --- |
| tipo, fabricante, referencia, lote, grado, barraMM | Identidad común a ficha y ensayo. El tipo es cabeza o acoplador. No se mezclan lotes ni diámetros. |
| exteriorMM, largoMM | Diámetro exterior y espesor de cabeza o largo de manguito, en mm. |
| fyMPa, fuMPa, resistenciaKN | Fluencia y resistencia última especificadas de la barra en MPa y resistencia última declarada del conjunto en kN. |
| areaNetaMM2, calificacion | Área neta de apoyo de la cabeza en mm² y declaración ASTM A970. En un acoplador se deja el área vacía y se indica TIPO 2. |
| informe, laboratorio, fecha, validoHasta | Identificación, laboratorio y fechas AAAA-MM-DD. La caducidad se deja vacía si el ensayo no declara una. |
| protocolo, ciclos, minKN, maxKN | Protocolo exacto, ciclos completos y extremos de carga en kN. Cada ensayo debe cubrir el intervalo exigido. |
| residualKN, deslizamientoMM, resultado | Resistencia residual tras ciclos, deslizamiento medido y dictamen APTO o NO APTO. |

La selección se agrupa por tipo, diámetro de barra, diámetro exterior y espesor o largo. Si hay varios lotes instalados en piezas idénticas, se requiere una revisión separada. Los archivos del proyecto se consultan con la sesión y permisos del usuario. La aplicación vuelve a leer el catálogo y el contenido, y comprueba identidad, versión y huella SHA-256 antes de confirmar. La propuesta queda vinculada a la escena, armado, criterios, expediente y selección revisados. Si cambia la geometría o el armado, el cálculo deja pendientes las verificaciones documentales hasta repetir el contraste.

El .blend guarda los datos normalizados, criterios y referencias, incluidos los registros comparados. Quien recibe el modelo puede leer esos datos. La instantánea IFC4 del pórtico incluye en Lumora_Dispositivo la referencia, fabricante, lote, grado, resultado documental y trazas de las fuentes seleccionadas. Comprueba permisos antes de compartir ambos formatos. Los documentos originales y las credenciales permanecen fuera del modelo. Blender trabaja con la versión guardada mientras está desconectado. Para detectar una actualización, retirada o pérdida de acceso, vuelve a leer y verificar en LumoraCloud.

## Alcance técnico

Se mantienen los controles geométricos, de confinamiento y capacidad del pórtico. Se usa el marco de referencia de la versión de cálculo del complemento, NEC-SE-HM 2015 y ACI 318S-14, secciones 18.2.7, 18.8, 25.4.4 y 25.5.7. El especialista debe confirmar edición aplicable, cláusulas del proyecto y equivalencia de protocolos.

- Para el acoplador tipo 2 se contrasta la resistencia declarada con Ab × máx(1,25 fy, fu) / 1000 en kN, con Ab en mm² y fy igual a 420 MPa. Se comprueba también fu del modelo. Se adopta ese umbral como filtro conservador adicional para la resistencia residual ensayada y las cabezas. Esta última extensión es una hipótesis de revisión de Lumora.
- En cabezas se comprueba el área neta declarada de al menos 4 Ab, limitada por la envolvente física menos la barra. Se mantienen los controles de desarrollo, recubrimiento, núcleo y cruces del rediseño.
- El control documental exige evidencia coincidente y contrasta todos los ensayos del producto y lote. No suma ciclos de ensayos independientes. Los datos incompletos, vencidos o sin evidencia permanecen en revisión. Un dato adverso permanece visible incluso si otro ensayo es favorable.
- Una declaración del proveedor o un CSV transcrito no autentican un certificado. Quedan por validar las firmas, el laboratorio y el informe original, la historia completa de los ciclos, anclaje sísmico, montaje, roscas, confinamiento y transferencia al hormigón. Se mantiene un aviso de inspección por línea con dispositivos respaldados.

## Reproducción

Las pruebas `tests/test_joint_catalog.py` y `tests/check_blender_joint_catalog.py` utilizan un fabricante ficticio y un protocolo sintético. En el caso de tres plantas se contrastan 120 cabezas de viga, 48 remates superiores y 48 acopladores. Los 52 avisos de producto por grupos pasan a control documental y se añaden cuatro de inspección. Los 23 avisos de losas, zapatas y arranques se conservan. El resultado es un ejemplo de software, sin autorización para construir.


En `tests/test_joint_design.py` se comprueba también el descarte de un manguito que invade el recubrimiento. En `tests/check_blender_joint_design.py` el ejemplo sintético pasa de cabezas Ø32 × 12 y Ø45 × 15 a Ø32 × 13 y Ø45 × 16 mm, y de acopladores Ø38 × 80 a Ø38 × 90 mm. Se mantienen 216 dispositivos, 27 revisiones y cero controles fuera de límite en el caso de prueba.

En `tests/test_joint_market.py` los 216 dispositivos cuestan USD 652,50 con plazo de ocho días y prioridad de costo. Se asignan 90 unidades al proveedor A y 126 a B. La prioridad de rapidez asigna las 216 a B por USD 756,00. La oferta C tarda nueve días y se excluye. Son datos ficticios.

## Costo puesto en obra en Blender 0.265

En el panel de nudos de Lumora en Blender, sincroniza la demanda y solicita ofertas desde MRP. Vuelve a consultar el saldo cuando respondan los proveedores. Blender revisa el armado y los ensayos hasta la fecha de necesidad. Compara las respuestas de la última ronda del mismo modelo, revisión, fabricante, referencia, dimensiones, grado y lote. Para cambiar de producto se debe volver a validar el diseño y sincronizar la demanda.

En Compras, cada proveedor declara su precio unitario antes de IVA y descuentos, IVA aplicable, flete final con sus impuestos, cantidad disponible, mínimo por referencia y mínimo monetario del pedido. El mínimo monetario se evalúa sobre la mercancía después de descuentos y antes de IVA y transporte. Puede indicar hasta diez escalas crecientes de unidades y descuento porcentual. Se usa el porcentaje de la última escala alcanzada sobre toda la línea. Las respuestas anteriores sin condiciones completas requieren nueva confirmación.

En Blender elige la fecha prevista de emisión y prioriza menor costo o menor plazo. Se busca cubrir la mayor cantidad de unidades de líneas completas, sin sobrecomprar. La programación dinámica compara los repartos por costo puesto en obra y días ponderados por unidad, invirtiendo el orden para la prioridad de rapidez. Ante muchas combinaciones o lotes muy grandes puede acotarse la búsqueda. El panel lo indica y el resultado debe revisarse porque podría existir un reparto mejor.

Cada proveedor y día de entrega forman un pedido. Si el proveedor cotiza varias referencias para el mismo día se utiliza el mayor flete y el mayor mínimo monetario declarados entre las líneas elegidas. El flete se imputa una vez a la primera línea con dicha tarifa. Comprueba esta condición con el proveedor. Los importes se calculan en centavos de la moneda de Compras, redondeando el descuento y después el IVA por línea. El IVA se calcula sobre el importe descontado. No se agrega otro impuesto al flete final. Confirma la tarifa aplicable en la obra con el responsable tributario.

Comprueba el desglose antes de preparar borradores. Solo se incluyen referencias con cobertura completa. La acción cierra sus rondas y genera planes y órdenes en borrador por proveedor y fecha de entrega. Las referencias incompletas conservan el faltante. Compras revisa y aprueba cada pedido en Lumora. Actualiza la comparación si cambian la obra, las ofertas o el saldo. Los datos comerciales de esta consulta no se escriben en el archivo de Blender.

Ejemplo ficticio de 60 unidades. A ofrece 40 a USD 2,50, con descuento del 10 % desde 40 y flete de USD 7,50. B cubre 20 a USD 3,50, con descuento del 5 % desde 20 y flete de USD 5. Con un IVA de ejemplo del 15 %, la mercancía suma USD 170, el descuento USD 13,50, el IVA USD 23,48 y los fletes USD 12,50. El total puesto en obra es USD 192,48.

## Entregas por actividad en Blender 0.266

1. En **Aprovisionamiento de nudos**, consulta la bodega del proyecto y vincula cada código y lote. Asigna unidades a una o varias actividades del cronograma vigente. El total asignado debe coincidir con el del modelo. Sin vínculo se conserva la fecha única. La fecha límite del diseño sigue protegiendo la vigencia de los ensayos.
2. Revisa las necesidades al primer día laborable de cada semana. MRP usa las fechas del cronograma, su calendario y los avances. Para evitar descontar dos veces lo ejecutado se toma el mayor entre las piezas ya despachadas y las ejecutadas. Las reservas y los pedidos en tránsito se concilian por fecha. Un pedido existente por adelantar requiere confirmación de Compras.
3. Consulta las ofertas. El proveedor debe admitir expresamente entregas programadas para que se pueda fraccionar su disponibilidad total. El plazo declarado indica cuándo puede empezar a entregar. Los mínimos, descuentos y fletes aplican por entrega. Una oferta con fecha única conserva la fecha de emisión más el plazo.
4. Ajusta el anticipo máximo en días calendario. El valor inicial es siete días. Cero exige recibir en la fecha de necesidad. El optimizador comprueba que la cantidad acumulada esté disponible a tiempo y limita las entregas anticipadas. Evalúa las fechas de necesidad y las llegadas fijas por proveedor. Muestra una advertencia si acota la búsqueda. Desde 0.267 se puede incorporar la capacidad y tarifa de una ubicación de Bodega al cálculo.
5. Cada combinación de proveedor y fecha se consolida en un borrador. Revisa las líneas sin cobertura y confirma los plazos con los proveedores. Las propuestas se recalculan con las fechas vigentes antes de crear pedidos. Los cambios posteriores requieren revisión de las órdenes existentes.

Ejemplo sintético con 20 y 40 unidades separadas por seis días, a USD 2,50 por unidad y USD 5 de flete. Sin anticipo son USD 160. Con seis días de margen, una entrega de 60 activa el descuento del 10 % y el total baja a USD 140. El ejemplo utiliza IVA cero.

## Capacidad y costo de almacenamiento en Blender 0.267

En **Almacenes → Ubicaciones**, define la capacidad en unidades y la tarifa diaria por unidad en la moneda del proyecto. La capacidad cero conserva la convención de ubicación sin límite propio. Una tarifa vacía se advierte como desconocida y se calcula con cero. Introduce cero para indicar almacenamiento gratuito.

En **Aprovisionamiento de nudos**, selecciona la bodega y la ubicación que recibirá las cabezas y acopladores. MRP consulta existencias físicas, incluidas las reservadas, y las entradas aún pendientes de pedidos de nudos con ubicación asignada. Aplica el límite de la ubicación y de sus contenedores superiores. El stock registrado ocupa espacio hasta su egreso efectivo. Una ubicación sin límite propio puede estar restringida por su ubicación superior. Sin ubicaciones configuradas se mantiene el cálculo comercial y el panel avisa de la falta de datos.

El optimizador comparte el espacio entre todos los lotes de la propuesta. Las entregas para uso inmediato pasan a obra el mismo día. Un ingreso anticipado ocupa espacio desde la fecha de recepción hasta el día anterior a la necesidad, incluidos fines de semana. Se asignan las piezas primero a las necesidades más próximas. Se multiplica la tarifa de hasta cuatro decimales por los días acumulados de cada unidad, con redondeo a centavos por línea de entrega. El importe de Compras incluye solo los conceptos del proveedor. La comparación económica suma el almacenamiento interno.

Por ejemplo, 40 dispositivos recibidos con cuatro días de anticipación ocupan 160 unidades-día. Con USD 0,01 por unidad y día, almacenar cuesta USD 1,60. Ahorrar un flete de USD 5 deja un ahorro de USD 3,40 si hay 40 plazas libres. Con 39 plazas y dos entregas posibles se conserva el reparto semanal. Si el proveedor solo ofrece una fecha incompatible, la referencia queda pendiente.

### Reservas y costo real en Lumora

La propuesta de Blender sigue siendo una previsión. Al aprobar la orden en Compras, MRP confirma las plazas disponibles en la ubicación elegida y sus contenedores superiores. La reserva se identifica por la línea del plan y el pedido. Las entradas del mismo día de uso no requieren plaza nocturna. Si faltan plazas se indica cuántas quedan por cubrir. Revisa con Compras el destino y la fecha antes de recibir. Si falta una ubicación activa, revisa el aviso de aprobación.

En **MRP** y **Bodega**, selecciona la bodega del proyecto y abre **Espacio para cabezas y acopladores**. Consulta cada pedido y despliega las plazas para ver la fecha de uso. El ingreso físico, incluido el que se completa después de la recepción del proveedor, sustituye la reserva de las piezas recibidas por ocupación real. Se atienden primero las fechas de uso más próximas. Un egreso libera espacio sin reabrir el pedido. Cerrar o cancelar libera las plazas pendientes. MRP conserva el lote comercial del fabricante y Bodega mantiene el identificador FIFO de cada ingreso.

El costo real usa la tarifa interna al ingresar y las existencias al cierre diario en Ecuador. Una salida el día de ingreso cuesta cero. Una devolución interrumpe el costo de esas piezas hasta su reposición. El sistema calcula al mover el lote y revisa los cierres cada 15 minutos. Acumula las unidades-día por lote, redondea el total a centavos y registra solo la diferencia, incluso si hay un egreso retroactivo. El precio del proveedor y el valor de la factura se mantienen separados de este costo.

En **Configuración de inventario**, asigna el libro, la cuenta de costo de almacenamiento y una contrapartida distinta. Con tarifa vacía, completa la tarifa en **Ubicaciones**. Con cuentas pendientes, usa **Preparar asientos pendientes** en Bodega. El responsable puede desplegar los cargos por lote y revisar los borradores en **Contabilidad** antes de contabilizarlos. Define la contrapartida con el contador para evitar duplicar gastos internos ya reconocidos.

Aplica a pedidos de nudos con destino configurado. No se reconstruyen ingresos históricos sin ubicación ni se imputan costos por traslados entre ubicaciones. Verifica que la capacidad se exprese en unidades comparables.

### Reprogramación por avance real

En Blender asigna las unidades a actividades de Planificación y elige la ubicación de Bodega antes de preparar el pedido. Para permitir cambios automáticos de fecha, usa cotizaciones que admitan entregas programadas.

MRP revisa cada cinco minutos los pedidos aprobados con reservas de espacio. Desde MRP o Bodega, **Recalcular entregas** permite actualizar la misma bodega de inmediato. Se usa el último avance registrado hasta hoy, el calendario laboral vigente y los egresos. El material ya entregado que corresponde al avance se descuenta una sola vez. Las existencias libres del lote certificado se asignan a las necesidades más próximas.

- **Aprobado y pendiente de emisión.** Si la oferta permite ajustar la entrega y el plazo lo permite, MRP mueve la fecha del pedido consolidado hasta la primera necesidad sin cubrir. Conserva el proveedor, los artículos, las cantidades y el flete. Si una línea necesita material antes, condiciona la entrega completa.
- **Emitido o recibido parcialmente.** MRP revisa el saldo y conserva la fecha comprometida mientras se negocia. Si detecta una nueva fecha viable, solicita el cambio en Lumora al contacto verificado de la cotización adjudicada. Una entrega consolidada genera una sola solicitud para todas las líneas con saldo.
- **Incidencias.** Revisa las unidades sin cupo, las que se necesitan antes de la entrega y los excedentes. Los excedentes conservan espacio preventivo hasta el horizonte de la obra y quedan para decisión de Compras. MRP no anula cantidades automáticamente. Ante una recepción pendiente de ingreso o una actividad que ya no se encuentra, conserva la reserva previa y avisa.

La comparación del costo de almacenamiento pendiente usa la tarifa actual de la ubicación y el mismo calendario para ambas fechas. Es una estimación de permanencia. Los costos reales se siguen calculando con los movimientos físicos. En la ficha del pedido se conserva la fecha cotizada y en MRP se pueden consultar los últimos diez cambios por línea. El historial completo queda registrado en Lumora.

### Acordar la nueva fecha con el proveedor

1. El proveedor recibe una actividad privada y abre **Proveedores** desde su perfil personal. En **Cambios de entrega** ve el comprador, pedido, lotes, cantidades pendientes, fecha vigente y fecha solicitada. Puede confirmar esta última o proponer una fecha diferente con una observación. El contacto verificado recibe también un correo con un enlace a la solicitud.
2. Si confirma la solicitud, Lumora actualiza el pedido y las plazas de Bodega en una misma operación. Las unidades para consumo el día de llegada no requieren almacenamiento. Si faltan plazas se muestra el déficit.
3. Si propone otra fecha, la reserva sigue con la fecha vigente. En **MRP → Espacio para cabezas y acopladores → Entregas según el avance de obra**, una persona con permisos de planificación y aprobación de Compras revisa la necesidad de obra antes de aceptar o rechazar. El proveedor puede consultar la decisión en la misma solicitud.
4. Si el contacto ya no es válido, Compras puede registrar un acuerdo externo con su referencia. Cambiar el correo del proveedor no transfiere una invitación a otra cuenta.

Cada respuesta se valida de nuevo con el saldo, la orden y el avance de obra. Una propuesta sustituida queda en el historial. Repetir el cálculo sin cambios no genera otra solicitud. Ni el acuerdo ni el rechazo generan ingresos, facturas o asientos de almacenamiento.

### Correos y plazos de respuesta

MRP solicita una respuesta en un máximo de **48 horas**. El plazo se acorta cuando se aproxima la entrega vigente o cuando el proveedor ya debe preparar el despacho para la fecha propuesta. MRP toma el día más próximo y usa como referencia las 17:00 de Ecuador continental. Si queda poco tiempo, concede hasta dos horas para responder dentro de ese día. Ambas partes ven la fecha y hora límite en Lumora.

El proveedor recibe un correo inicial y hasta dos recordatorios, **24 y 4 horas antes** del vencimiento. MRP omite las ventanas que empiezan a menos de dos horas de la solicitud. Al confirmar, proponer otra fecha, sustituir la solicitud o cerrar el pedido, se detienen los avisos pendientes. Si el servicio de correo se interrumpe, al volver procesa solo el aviso vigente.

Cuando vence una solicitud pendiente, Compras recibe una actividad privada con acceso al pedido en MRP. La sección **Espacio para cabezas y acopladores** identifica los pedidos sin respuesta y permite consultar el estado del correo. La aceptación del mensaje por el servidor de correo no acredita que el proveedor lo haya leído. Mientras la propuesta siga vigente, el proveedor puede responder fuera de plazo. La reserva de Bodega sigue con la fecha comprometida hasta que exista un acuerdo.

Para desplegar, aplicar la migración `1790024400273` y actualizar la API, el servicio de correo y la interfaz. El servicio usa la configuración SMTP y la URL pública del portal de cotizaciones con `EMAIL_DELIVERY_ENABLED=true`. Las solicitudes que sigan pendientes al actualizar recibirán su primer correo al recalcularse en MRP. Los avisos internos funcionan incluso si el envío de correo está desactivado.
