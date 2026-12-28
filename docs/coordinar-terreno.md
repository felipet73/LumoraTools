# Sólidos de AutoCAD, terreno y Revit · 0.192

## AutoCAD y Civil 3D 2027

1. Compila con `dotnet build civil3d/src/Lumora.Cad3D -c Release` o usa el ZIP de Lumora.Cad3D. El paquete independiente requiere el manifiesto de `civil3d/bundle/Lumora.Cad3D.bundle` y la DLL dentro de `Contents/Windows`. Instala la carpeta .bundle en `%APPDATA%\Autodesk\ApplicationPlugins`. Es compatible con el complemento de planos.
2. En el DWG guardado comprueba INSUNITS, carga las Xref y ejecuta **LUMORASOLIDOS**. El comando recorre el espacio modelo, incluidos bloques y referencias resueltas. Lee Solid3d con el facetador de Autodesk y transforma sus vértices al sistema mundial del DWG en metros. Se incluye el contenido de las capas ocultas. Revisa qué puedes compartir. Se omiten otros tipos de entidades. El paquete .lmcad conserva la huella del DWG, las rutas de inserción y los identificadores de dibujos referenciados. No contiene las rutas locales a los DWG.
3. Para los terrenos usa también el LandXML de Civil 3D. Abre cada archivo en **N → Lumora → Terreno y CAD 3D**. Los dos vínculos pueden proceder del mismo DWG. Contrasta el datum y al menos tres hitos. Al actualizar conserva el vínculo, aumenta la revisión y revisa los conflictos. Una referencia descargada queda pendiente. Una referencia sustituida con los mismos identificadores se marca en conflicto. Un cambio de identificadores requiere conciliación manual.
4. Guarda el .blend y recibe las mallas en Revit con el conector de Lumora. Revisa antes de confirmar. La identidad persistente sirve para actualizar DirectShape por elemento. Una coincidencia sin acuse previo exige revisión. El DWG y el LandXML siguen siendo los originales. El retorno no crea sólidos paramétricos ACIS, referencias vivas de AutoCAD ni Toposolid editable. Los volúmenes de malla son aproximados.

Los archivos Pilares-R1 y Pilares-R2 son ejemplos sintéticos generados con el serializador .NET. Contienen tres sólidos de 0,36 m³, dos instancias de la misma referencia (una reflejada) y una referencia pendiente. La prueba de Blender simula el acuse del receptor y comprueba 12 identificadores únicos y un cambio local. Queda validar el facetado de DWG y la recepción de RVT reales en Windows. Límites por archivo de 32 MB, 250.000 triángulos y 2.000 piezas.

## De Revit a un proyecto abierto de Bonsai

Instala [el emisor de Revit 2027](https://github.com/felipet73/LumoraRevitAPI/pull/33) y activa Bonsai. Abre o crea un proyecto IFC4 con contexto Model / Body. Guarda copia del .blend y del IFC. Usa una ubicación sin desplazamiento local adicional en Bonsai.

- **Primera carga.** Aplica la revisión de Revit. En modo Objeto, pulsa **N → Lumora → Vincular Revit a Bonsai**. Confirma todas las mallas de Revit o solo la selección. Si falta un proyecto el operador llama al creador de Bonsai. El indicador muestra piezas procesadas y avisos. Esc conserva lo realizado. Repetir completa lo pendiente.
- **Ya asignaste la clase.** Se conserva la entidad IFC, su clase, representación y valores. Si Bonsai la asignó al piso equivocado, activa **Usar niveles de Revit en piezas ya clasificadas**. Sin esta opción se conservan los niveles existentes. Para niveles nuevos se usa la elevación del proyecto de Revit cuando está disponible. En cargas antiguas se estima a partir de las piezas.
- **Ya tenías el .blend.** Reenvía desde Revit. Con la comparación abierta pulsa **Solo datos Revit → Bonsai**. Se leen las fichas de piezas existentes del mismo documento, sin aplicar geometría ni bajas. Puedes cancelar la revisión geométrica después. Evita reemplazar una malla editada directamente en Bonsai. La sincronización automática de su representación editada queda pendiente.
- **Verificación.** Selecciona una pieza. El panel identifica la entidad activa y su número. Busca Revit_Instancia, Revit_Tipo, Lumora_Revit, Lumora_Propiedades y Qto_Revit en las propiedades y cantidades de Bonsai. Guarda el IFC desde Bonsai y el .blend por separado. El botón Crear IFC genera una exportación independiente.

La ficha contiene los parámetros con valor legibles por la API, incluidos los compartidos y de solo lectura. Se conserva su representación de pantalla y en Blender también la información interna de unidad, identificador y valor. Puede incluir información privada. Los tipos se documentan en la ocurrencia sin alterar tipos compartidos. Los valores diferentes ya existentes se avisan y se conservan. Las medidas nativas disponibles (longitud, área, volumen, altura de muro, diámetro y longitud de armadura) se convierten a las unidades del proyecto IFC. Qto_LumoraCantidades corresponde al cálculo geométrico. Evita sumar ambas fuentes. Una pieza genérica, un parámetro inaccesible, una malla con modificadores, una clase ambigua o un vínculo ocupado requieren revisión. No se reconstruyen fórmulas de tablas ni parámetros sin valor.

La prueba `tests/check_blender_bonsai.py` usa Blender e IfcOpenShell y simula el registro de objetos de Bonsai. Sigue pendiente un ensayo en la interfaz completa de Bonsai con un proyecto real.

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
