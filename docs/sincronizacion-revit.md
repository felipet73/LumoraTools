# Blender 0.123 y Revit 2027 · sincronización local

Actualiza ambos complementos y reinicia los programas. En una copia del modelo, abre Blender en **Modo Objeto → N → Lumora → Copiar código**. En Revit elige **Lumora → Enviar a Blender** o **Recibir de Blender** y selecciona las piezas o el modelo visible en 3D. El código temporal da acceso al vínculo local. Cierra el vínculo al terminar.

## Qué cambia al repetir un envío

- La identidad combina el documento de Revit y el identificador de origen. Las piezas nuevas van a la colección del documento. Al cambiar la geometría de una pieza vinculada se actualiza el objeto existente. Una selección parcial deja intacto el resto de la escena.
- El modelo local usa el GUID de creación de Revit. Copias que conservan ese GUID se consideran revisiones de un mismo proyecto. Usa escenas independientes para ramas de diseño distintas. Los modelos en la nube usan el proyecto y el modelo de Autodesk.
- Una pieza idéntica conserva los cambios locales. Si cambian ambos lados, se protege la versión de Blender ante diferencias de geometría, posición, color o datos BIM detectadas. Se protegen también los objetos originales de Blender y las importaciones antiguas sin referencia de comparación. El resumen de Revit incluye el número de conflictos y hasta seis identificadores. La comparación no cubre todos los atributos personalizados de Blender.
- Si hay varios objetos antiguos con la misma identidad, se detiene el intercambio. Revisa esas copias antes de continuar. El complemento no borra duplicados preexistentes.
- La devolución excluye piezas vinculadas a otro documento. Los objetos locales sin documento participan en la selección o vista. En Revit se conservan los nativos originales e importados. Una pieza original eliminada se omite. Las mallas DirectShape de Lumora admiten actualización por identidad. Si la revisión recibida está desactualizada, el conector omite la pieza. La edición paramétrica de nativos existentes y la resolución manual de conflictos quedan pendientes.

## Transporte común y recuperación

El contrato de Lumora Link sigue usando metros y mallas trianguladas. El cliente actualizado usa `revitSync` al enviar y `revitRead` al recibir. Los clientes anteriores mantienen las rutas heredadas y sus límites. Un cliente nuevo frente a un Blender antiguo solicita actualizarlo.

`connector_sync.py` separa el índice de origen y la instantánea de salida de las llamadas a Blender. En el receptor .NET, `ConnectorInbox<T>` recibe un decodificador, la clave y la función de vista previa. Otro conector puede aportar sus datos y reglas sin importar la API de Revit. AutoCAD, Tekla y ETABS conservan sus contratos actuales.

Cada fila es un elemento en JSON UTF-8 seguido de LF. Los bloques de 4 MiB pueden dividir una fila. Se comprueban transferencia, documento, secuencia, bytes, identidad y cantidad. El reintento inmediato del último bloque es idempotente. La vista previa de Revit usa un archivo temporal indexado para recuperar cada malla cuando hace falta. Antes de confirmar se puede cancelar sin aplicar. La transferencia admite 100 000 piezas y 2 GiB de JSON, con 160 MiB, 1 500 000 vértices y 2 500 000 triángulos por pieza. Reserva espacio para temporales en ambos extremos.

Si se interrumpe el vínculo, ciérralo o espera cinco minutos sin actividad y vuelve a enviar. Una transferencia nueva compara las piezas ya publicadas. El modo actual no reanuda desde un bloque arbitrario. La preparación de geometría y la aplicación en el programa pueden ocupar el hilo de la interfaz.

## Validación en Windows

1. Enviar una vista con más de 5 000 piezas dos veces. Revisar que el segundo envío cree cero objetos. Guardar y reabrir el archivo de Blender.
2. Cambiar una pieza y enviar solo esa selección. Confirmar una actualización, la misma identidad y el resto intacto. Modificarla en ambos programas y comprobar el aviso de conflicto.
3. Recibir la vista en Revit. Cancelar en la vista previa, revisar que el documento siga intacto y repetir confirmando. Verificar nativos, mallas y conectores MEP.
4. Interrumpir un envío, reiniciar el vínculo y repetir. Comprobar los recuentos y tres coordenadas conocidas. Validar las revisiones con dos documentos diferentes.

Las pruebas locales se ejecutan con `python -m unittest discover -s tests -p test_connector_sync.py` y `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_revit_batches.py`.
