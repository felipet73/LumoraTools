# Coordinar el edificio y el terreno en Blender 0.214

Utiliza este flujo cuando el DWG, la superficie y las barras tienen orígenes o giros distintos. Define una referencia por sistema de coordenadas antes de colocar las piezas. Guarda el archivo de Blender para reutilizarla.

## Implantación por tres hitos

1. En modo Objeto abre **N → Lumora → Coordinación 3D · Hitos y cotas**. Para el terreno o los sólidos elige **AutoCAD / Civil 3D** y da un nombre reconocible a la referencia.
2. Elige tres puntos estables y distantes que formen un triángulo en planta. Escribe X Y Z en metros separados por espacios, en el mismo orden en ambos sistemas. Los botones de cursor capturan la posición del cursor 3D en el lado de Blender. Sustituye los valores locales de ejemplo si el proyecto usa otros ejes.
3. Registra el EPSG horizontal de origen y la referencia vertical. Comprueba el giro desde Blender hacia el origen y los tres errores en milímetros. Confirma con **Guardar referencia**. Si el error supera la tolerancia, revisa unidades, orden y cota. No amplíes la tolerancia para esconder un cambio de escala.
4. En **Terreno y CAD 3D** pulsa **Actualizar referencias** y elige los hitos al abrir el LandXML o el archivo de **LUMORASOLIDOS**. Si el DWG ya usa los ejes locales de Blender elige el sistema local para ese archivo. Revisa la primera colocación antes de aceptar. En la siguiente revisión conserva el vínculo y la referencia.
5. Para las barras repite el registro con **Tekla** y **ETABS**, cada uno con sus propias coordenadas de origen, los mismos puntos en Blender y el nombre exacto del modelo. **Leer modelo del vínculo** toma el nombre de la comparación abierta. Después de guardar, actualiza la comparación en el programa de origen antes de aplicar. La referencia de cada modelo se identifica por aplicación y nombre dentro de la escena. Usa nombres distintos si hay dos modelos de la misma aplicación.
6. Mantén una vía por modelo, vínculo directo o JSON. En el intercambio coordinado por archivo se admiten hasta 500 barras por lote. La primera lectura incorpora las nuevas. Para incorporar revisiones marca **Actualizar barras coordinadas sin cambios locales**. Los conflictos quedan pendientes y las ausencias en un lote no borran piezas. Los JSON sin referencia mantienen la inserción independiente anterior.

Los vínculos existentes mantienen la posición original. Para probar otra implantación de un modelo ya colocado usa otra escena. El ajuste aplica traslación y giro horizontal, conserva las dimensiones y requiere verticales paralelas. No convierte proyecciones, geoides ni unidades mal declaradas. Evita modificar la escala de la escena tras la importación. Al devolver un eje se recupera su sistema original. La comparación de resultados de barras requiere orientación y ejes compatibles. Valida por separado cargas, combinaciones y apoyos.

## Control de cotas

Activa la superficie triangulada (TIN) importada de Civil 3D. Déjala sin editar. En **Comprobar cotas** se revisan las piezas visibles de la capa de vista. Para un subconjunto activa **Solo piezas seleccionadas**, selecciona las piezas y añade el TIN en último lugar. El control completo selecciona las piezas con avisos junto a la superficie activa.

Se muestrean los vértices más bajos de cada sólido CAD, el extremo inferior de las barras verticales y los dos extremos de las demás barras coordinadas. El desvío es la cota de la pieza menos la del TIN, en milímetros, menos el desnivel objetivo. Se distingue entre exceso de tolerancia, falta de cobertura, alturas ambiguas y geometría no evaluable. El control es puntual y no comprueba interferencias de todo el volumen ni capacidad estructural.

**Exportar control CSV** repite el cálculo y registra los puntos en el sistema del terreno, las piezas, la ruta de Xref cuando existe, el objetivo, la tolerancia y la revisión y huella de la superficie. Abre el CSV con UTF-8, separador de punto y coma, decimales con punto e identificadores como texto. Para más de 50 000 muestras divide la selección.

## Caso de prueba

Con los archivos de [coordinación](../tests/coordination) usa la referencia del ejemplo para Terreno-R1.xml y Tekla, EPSG 32717. Pilares-R1.lmcad y ETABS usan los ejes de Blender. Los datos son sintéticos.

| Hito | Origen en metros | Blender en metros |
| --- | --- | --- |
| A | 785321.1 9978123.65 2810 | 0 0 0 |
| B | 785321.1 9978133.65 2810 | 10 0 0 |
| C | 785311.1 9978123.65 2810 | 0 10 0 |

Ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_controls.py` desde la raíz. La prueba compara dos barras con orígenes diferentes, devuelve una edición, simula una revisión en conflicto y sube una columna 20 mm. Sobre la plataforma TIN/B2 aparecen 14 controles y cuatro piezas por revisar, incluidas tres que tienen puntos sin cobertura. También verifica la reapertura del archivo y las revisiones por JSON.
