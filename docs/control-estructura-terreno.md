# Revisar ETABS y Tekla sobre el terreno de Civil 3D

En Lumora para Blender 0.251, este control permite localizar una diferencia entre el modelo analítico y las piezas de taller antes de actualizar el modelo. Las referencias proceden de la escena abierta. El cálculo funciona en el vínculo local y la selección solo cambia la vista de Blender.

## Preparar los modelos

1. Importa la superficie triangulada de Civil 3D y, si necesitas abscisas, el eje horizontal con sus progresivas. Usa **Terreno y CAD 3D** en el panel de Lumora para Blender y revisa el origen, la referencia vertical y la revisión de cada archivo.
2. Registra [los tres hitos](hitos-y-cotas.md) para ETABS y Tekla antes de vincular las barras. Comprueba que las referencias coinciden en la escena. Un vínculo antiguo colocado mediante el cursor conserva su origen y aparece con aviso si carece de hitos.
3. Actualiza [los complementos de escritorio](../structures/README.md) para incorporar la planta de ETABS y el número de fase de Tekla cuando el programa los proporciona. Ambas referencias son de lectura. Vuelve a comparar la selección en el vínculo o importa el JSON coordinado y revisa los cambios antes de aplicarlos. Se mantiene la identidad por origen, modelo e ID cuando cambia la fase. Los paquetes anteriores se pueden leer sin este dato.
4. Deja visibles las barras de ambos modelos en la misma capa de vista. Para revisar varios pisos, empieza por un lote con un desnivel objetivo común. En una misma sesión puedes comparar hasta 1.000 barras visibles por modelo. En el vínculo de escritorio cada envío admite hasta 500.

## Contrastar y localizar

En **Terreno y CAD 3D → Coordinar estructura y terreno → Leer escena de Blender** elige el TIN, un modelo de ETABS y otro de Tekla. Para obtener la abscisa elige también **Eje para abscisas**. Las etiquetas de modelos incluyen un fragmento del identificador del vínculo para distinguir nombres repetidos.

- El radio de búsqueda limita la distancia 3D máxima en ambos extremos de una posible pareja. La tolerancia de ejes indica cuándo advertir un desplazamiento dentro de ese radio. Con los valores iniciales de 100 y 5 mm respectivamente, una diferencia de 20 mm en una pareja única se identifica y se señala.
- La tolerancia de cota se aplica al resultado de restar a la elevación de cada punto la cota interpolada del TIN y el desnivel objetivo. Un resultado positivo sitúa el punto por encima del objetivo. Se revisa el pie de las barras verticales y los dos extremos de las demás. Para una viga elevada ajusta el desnivel o revisa el grupo por separado.
- Los valores iniciales son editables. Define las tolerancias de implantación del proyecto con su responsable. Las distancias se calculan en el marco de Blender y las coordenadas del CSV se devuelven en metros al marco del terreno.

Pulsa **Comparar barras y cotas**. Filtra por planta, fase y aviso o busca por ID, nombre, perfil o material. **Ubicar en 3D** selecciona una fila y **Seleccionar en Blender** incluye todas las filas del filtro, incluso las de otras páginas. Al seleccionar se repite la comparación. Si cambió el resultado, actualiza el control antes de seleccionar. Revisa cualquier edición en la aplicación de origen y vuelve a sincronizar por el vínculo existente.

**CSV filtrado** conserva la instantánea de la comparación con una línea por barra y la misma fila de control para ambos lados de una pareja. Incluye los identificadores de los modelos y objetos, revisiones y huellas del TIN y del eje, EPSG, datum disponible, tolerancias, avisos y puntos de control. Una columna vertical orientada hacia abajo lleva sus datos en Fin. Para mantener los identificadores en una hoja de cálculo, importa en UTF-8 con separador de punto y coma y columnas de identificación como texto. El CSV es evidencia de coordinación. Sumar los dos modelos duplicaría las cantidades físicas.

## Alcance y validaciones pendientes

Solo se propone una pareja si la coincidencia es única en ambos sentidos. Las barras invertidas, las diferencias de material, perfil, orientación o dimensiones I, los ID repetidos y las coincidencias múltiples quedan identificados. Una barra sin pareja visible puede tener su contraparte oculta o fuera del radio. Una coincidencia geométrica no acredita equivalencia de cargas, conexiones o resultados. El control de puntos tampoco verifica el volumen completo ni la resistencia de la cimentación.

El PK se interpola sobre la polilínea importada en planta. La distancia lateral es positiva a la derecha según el sentido creciente del eje. En un cruce con varias progresivas posibles o fuera de los extremos se deja el PK sin determinar. Contrasta las curvas con el alineamiento nativo de Civil 3D antes de usar esta referencia en obra.

Prueba reproducible con datos sintéticos en Blender mediante `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_controls.py`. Incluye el TIN B2, la avenida desde 1+000, barras con ejes de origen girados, cambios de fase, una edición local de 20 mm, ambigüedades y reapertura del archivo.

Queda contrastar un proyecto en Civil 3D, ETABS y Tekla con los programas instalados. El siguiente control estructural es comparar reacciones y esfuerzos por combinación con ETABS y OpenSees. Para taller queda validar piezas divididas, placas, pernos, soldaduras y armaduras por fase y sus cantidades.
