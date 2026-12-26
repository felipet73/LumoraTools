# Blender 0.124 y Revit 2027 · sincronización local

Actualiza ambos complementos y reinicia los programas. En una copia del modelo, abre Blender en **Modo Objeto → N → Lumora → Copiar código**. En Revit elige **Lumora → Enviar a Blender** o **Recibir de Blender** y selecciona las piezas o el modelo visible en 3D. El código temporal da acceso al vínculo local. Cierra el vínculo al terminar.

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

## Qué cambia al repetir un envío

- La identidad combina el documento de Revit y el identificador de origen. Las piezas nuevas van a la colección del documento. Al cambiar la geometría de una pieza vinculada se actualiza el objeto existente. Una selección parcial deja intacto el resto de la escena.
- El modelo local usa el GUID de creación de Revit. Copias que conservan ese GUID se consideran revisiones de un mismo proyecto. Usa escenas independientes para ramas de diseño distintas. Los modelos en la nube usan el proyecto y el modelo de Autodesk.
- Se detiene el intercambio ante identidades ambiguas. Los duplicados anteriores deben revisarse manualmente. El retorno excluye las piezas vinculadas a otro documento. Los objetos locales sin documento participan en la selección o vista. Una pieza original eliminada en Revit se omite.

## Transporte común y recuperación

El contrato de Lumora Link sigue usando metros y mallas trianguladas. El cliente actualizado usa `revitReview` para comparar, `revitSync` para el envío rápido y `revitRead` al recibir. Los clientes anteriores mantienen las rutas heredadas y sus límites. Un cliente nuevo frente a un Blender antiguo solicita actualizarlo.

`connector_sync.py` separa el índice de origen y la instantánea de salida de las llamadas a Blender. En el receptor .NET, `ConnectorInbox<T>` recibe un decodificador, la clave y la función de vista previa. Otro conector puede aportar sus datos y reglas sin importar la API de Revit. AutoCAD, Tekla y ETABS conservan sus contratos actuales.

Cada fila es un elemento en JSON UTF-8 seguido de LF. Los bloques de 4 MiB pueden dividir una fila. Se comprueban transferencia, documento, secuencia, bytes, identidad y cantidad. El reintento inmediato del último bloque es idempotente. La vista previa de Revit usa un archivo temporal indexado para recuperar cada malla cuando hace falta. Antes de confirmar se puede cancelar sin aplicar. La transferencia admite 100 000 piezas y 2 GiB de JSON, con 160 MiB, 1 500 000 vértices y 2 500 000 triángulos por pieza. Reserva espacio para temporales en ambos extremos.

Si se interrumpe el vínculo, ciérralo o espera cinco minutos sin actividad y vuelve a enviar. Una transferencia nueva compara las piezas ya publicadas. El modo actual no reanuda desde un bloque arbitrario. La preparación de geometría y la aplicación en el programa pueden ocupar el hilo de la interfaz.

## Validación en Windows

1. Enviar una vista con más de 5 000 piezas dos veces y aplicar la primera revisión. Revisar que el segundo envío cree cero objetos. Guardar y reabrir el archivo de Blender.
2. Cambiar una pieza y enviar solo esa selección. Marcar el cambio, confirmar una actualización, la misma identidad y el resto intacto. Modificarla en ambos programas y comprobar el aviso de conflicto.
3. Recibir la vista en Revit. Cancelar en la vista previa, revisar que el documento siga intacto y repetir confirmando. Verificar nativos, mallas y conectores MEP.
4. Interrumpir un envío, reiniciar el vínculo y repetir. Comprobar los recuentos y tres coordenadas conocidas. Validar las revisiones con dos documentos diferentes.

Las pruebas locales se ejecutan con `python -m unittest discover -s tests -p test_connector_sync.py` y `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_batches.py`. Repite el comando de Blender con `tests/check_blender_revit_review.py` para comprobar decisiones, filtros, conflictos y cancelación.
