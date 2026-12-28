# Terreno y CAD 3D · 0.191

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

Quedan pendientes los sólidos ACIS nativos, las matrices de inserciones, los ejes de extrusión inclinados, las referencias externas sin incorporar, las líneas de quiebre como objetos independientes, los alineamientos editables, la comparación entre triangulaciones diferentes, la publicación de cantidades aprobadas en Mediciones y la restitución paramétrica en Revit y Civil 3D. El límite por archivo es de 32 MB, 250.000 triángulos y 2.000 grupos. Revisa por sectores los modelos grandes.
