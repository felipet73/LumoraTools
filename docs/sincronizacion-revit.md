# Blender 0.129 y Revit 2027 · sincronización local

Actualiza ambos complementos y reinicia los programas. En una copia del modelo, abre Blender en **Modo Objeto → N → Lumora → Copiar código**. En Revit elige **Lumora → Enviar a Blender** o **Recibir de Blender** y selecciona las piezas o el modelo visible en 3D. El código temporal da acceso al vínculo local. Cierra el vínculo al terminar.
Consulta la [guía del entorno común de datos](lumora-cde.md) para exportar los datos de familia, comparar identidades IFC y GLB y revisar las integraciones pendientes.


## Reanudar una transferencia

1. Actualiza los dos complementos y reinicia ambos programas. Antes de iniciar una transferencia grande, guarda el archivo de Blender. Usa el mismo equipo y usuario de Windows en los dos programas.
2. Si se corta el vínculo, abre el mismo RVT y el mismo archivo de Blender, con la misma escena y escala. Una escena sin guardar solo se reconoce durante su sesión de Blender. En Modo Objeto, pulsa **N → Lumora → Copiar código · Revit / AutoCAD**.
3. En Revit repite **Lumora → Enviar a Blender** o **Recibir de Blender**, según el sentido original. El cuadro muestra fecha, alcance, modalidad y MiB confirmados localmente. Elige **Reanudar desde el último lote confirmado**. No necesitas repetir la selección.
4. La copia de origen queda fija al empezar el transporte. Si quieres incluir cambios posteriores, elige **Descartar la copia** e inicia otra transferencia. **Cancelar** conserva el avance. Si se perdió una respuesta, el receptor puede haber guardado un bloque más que los indicados en el cuadro.
5. Comprueba la revisión habitual antes de aceptar. Si aparece una confirmación incierta, revisa primero el destino. Si hace falta otro envío, descarta el avance y usa el modo de comparación para proteger ediciones locales.

Se guarda una copia local por documento y sentido, en el perfil del usuario bajo `%LOCALAPPDATA%\Lumora\Transfers` en Windows. Reserva espacio para una copia por extremo, además de los modelos abiertos. Los archivos contienen datos del modelo en claro, sin código de vínculo. El cierre del vínculo invalida el código. Los avances caducan tras 24 horas de inactividad y se limpian al volver a utilizar el conector. El descarte sin conexión borra la copia de Revit y la otra caduca de forma independiente.

La recuperación cubre el transporte de una instantánea completa. La extracción inicial, la revisión de decisiones y la transacción nativa tienen ciclos independientes. Si se interrumpe la extracción inicial, hay que generarla de nuevo. Si ya se abrió la revisión, termínala antes de cerrar el programa.

La malla mantiene coordenadas internas en metros, escala de Blender, triángulos, nombre y color RGB por material, asignación por cara, nivel, propiedades del intercambio y vínculos compatibles. DirectShape admite el material por cara. En modo nativo prevalecen las restricciones de familia y tipo de Revit. El formato admite hasta 256 materiales y 64 propiedades escalares por pieza. Texturas, nodos de sombreado, asignaciones de pintura y parámetros ajenos al contrato requieren validación o ampliación. Para georreferenciación se mantiene pendiente la prueba con coordenadas compartidas y norte real.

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
3. Busca por nombre, clase, nivel o identificador y filtra por estado. Marca por pieza o usa **Aceptar filtrados**. La selección del filtro cubre todas sus páginas. **Conservar** desmarca las filas del filtro. El total incluye las decisiones de otros filtros.
4. Pulsa **Aplicar** y confirma el total. Se reemplazan los datos de las piezas marcadas con la versión de Revit. Las demás conservan Blender. El aviso distingue cuántas ediciones locales se sobrescribirían. Si una pieza marcada cambió después de comparar, cancela y vuelve a enviar.
5. Las piezas sin una base fiable, con modificadores, armaduras, UV, propiedades BIM sobrescritas o mallas compartidas quedan protegidas. La revisión pendiente es temporal. Se cierra al cancelar, deshacer, cargar otro archivo o cerrar el vínculo. El envío rápido conserva automáticamente los conflictos.

## Revisar en Revit

En **Recibir de Blender**, elige el modo de creación y revisa la tabla. Selecciona una o varias filas con Ctrl o Mayús, o filtra y aplica una decisión al conjunto visible. La columna **Elegido** identifica qué versión quedará. Las marcas de los filtros anteriores se conservan. Activa o desactiva cada geometría, arrastra para girar y usa la rueda para el zoom. Los conflictos compatibles requieren una segunda confirmación. Puedes cancelar antes de abrir la transacción.

En modo nativo se proponen cambios sobre la misma instancia. El resumen identifica los parámetros y ejes editables. Los demás datos BIM, materiales y geometría se muestran como referencia. En modo DirectShape se protegen los nativos. El cambio de un tipo compartido, la eliminación por ausencia y la reconexión automática de una red existente quedan fuera de este flujo.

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
- Se detiene el intercambio ante identidades ambiguas. Los duplicados anteriores deben revisarse manualmente. El retorno excluye las piezas vinculadas a otro documento. Los objetos locales sin documento participan en la selección o vista. Una pieza original eliminada en Revit se omite.

## Transporte común y recuperación

El contrato de Lumora Link sigue usando metros y mallas trianguladas. El cliente 0.129 usa `revitTransfer` en ambos sentidos. Los componentes comunes `connector_resume.py` y `ConnectorTransfer.cs` separan el transporte del código de cada programa. Los clientes anteriores mantienen las rutas heredadas y sus límites. Un cliente nuevo frente a un Blender antiguo solicita actualizarlo.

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
