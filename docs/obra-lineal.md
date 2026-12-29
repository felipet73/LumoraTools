# Civil 3D 2027 → Blender 0.215

## Primera importación

1. Instala la carpeta `Lumora.Civil3D.bundle` en `%APPDATA%\Autodesk\ApplicationPlugins` con Civil 3D cerrado. Instala en Blender la extensión 0.215 desde su ZIP. Para ver el nuevo gráfico debe estar publicada la revisión del panel de LumoraNet.
2. Guarda el DWG, comprueba sus unidades y reconstruye los corredores pendientes en Civil 3D. Ejecuta **LUMORAOBRALINEAL** o elige **Lumora Civil → Obra lineal a Blender**. Guarda el LandXML y revisa los avisos en la línea de comandos. También puedes enviar el LandXML a Archivos usando la paleta.
3. En Blender abre **N → Lumora → Terreno y CAD 3D**. Elige **Archivo local** o **Desde Archivos**. Escoge la referencia del levantamiento, los [tres hitos](hitos-y-cotas.md) o un origen manual en metros. Verifica el sistema de coordenadas y el datum vertical.
4. Pulsa **Comparar con Blender**. Elige un eje o perfil para comparar terreno y rasante en la misma progresiva. El gráfico muestra una selección de muestras de origen. Las zonas sin datos quedan sin cota. Las franjas de corte y relleno se calculan únicamente entre superficies TIN compatibles.
5. Usa el filtro por tipo. **Marcar solo visibles sin conflictos** sustituye la selección por el subconjunto filtrado. Revisa el contador total antes de pulsar **Aplicar en Blender**. Guarda el archivo .blend.
6. Selecciona el eje o el perfil importado y abre el panel Lumora. Introduce la progresiva en metros, por ejemplo `1025.5` o `1+025,50`. **Cursor a la progresiva** utiliza los vértices actuales en orden de estación. La cota y pendiente de tramo solo aparecen en los perfiles. Conserva la topología y el orden de los vértices al editar.

## Revisión del mismo dibujo

Mantén el identificador del vínculo, la escala de escena y la referencia. Aumenta el número de revisión. El sufijo -R2.xml se reconoce automáticamente. Conserva el mismo .blend para recuperar la base de comparación. Si cambia el nombre del archivo, selecciona el vínculo guardado del dibujo. No combines dos copias independientes del mismo DWG que compartan su identificador en una escena.

Cada objeto de Civil usa la huella del dibujo, su clase de intercambio y el identificador persistente de la entidad (handle). Las piezas intactas se actualizan en el mismo objeto. No se borra una pieza ausente en origen ni se repone automáticamente una eliminada en Blender. Si ambos lados cambiaron, **Revisar** muestra el conflicto y el objeto conserva su estado local. Elige los cambios independientes y coordina manualmente el conflicto. Si el modelo cambia después de la comparación, vuelve a comparar antes de aplicar.

La geometría y los datos de origen se comparan por pieza. Se conservan el ID en Blender, las propiedades del objeto y los materiales compatibles. La malla guarda la revisión, huella, marco de coordenadas y datos de Civil en `Lumora.Civil`. Las relaciones de red se transfieren como referencias. Al aplicar por partes conviene revisar las uniones con los elementos que se hayan conservado.

## Ejercicio con dos revisiones

Usa [Avenida-R1.xml](../tests/coordination/Avenida-R1.xml) y [Avenida-R2.xml](../tests/coordination/Avenida-R2.xml). Son datos sintéticos producidos por el escritor .NET. Para el ejemplo, los puntos en origen son A (785321.1, 9978123.65, 2810), B (785321.1, 9978133.65, 2810), C (785311.1, 9978123.65, 2810). En Blender son A (0, 0, 0), B (10, 0, 0), C (0, 10, 0), en metros.

R1 contiene nueve objetos. Mueve el corredor y aplica R2. El cambio de ancho del corredor queda en conflicto. Se pueden actualizar la rasante, el colector y el pozo final. En PK 1+030 la rasante cambia de 2810,60 a 2810,85 m. Otra lectura de R2 no debe crear objetos. La prueba `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_civil.py` también comprueba una baja y una edición locales, el rechazo de una vista previa caducada y la reapertura de la escena.

## Alcance y validación pendiente

- El eje horizontal queda en Z local cero. Se evalúan los perfiles de Civil con un paso objetivo de 1 m y hasta 2.000 intervalos por entidad. Se escriben como muestras de PK y cota en ProfSurf. Los ejes se exportan como segmentos. Las ecuaciones de progresiva requieren contrastar las estaciones originales.
- El lector admite además líneas y arcos circulares con centro, perfiles ProfSurf y tangentes ProfAlign con PVI de LandXML 1.2. Ante espirales o curvas verticales sin muestrear usa el exportador de Lumora. Si falta oID en archivos externos, conserva el nombre del objeto para mantener su identidad.
- Corredores y redes utilizan la extensión Feature de proyecto **Lumora.Civil.1**. El corredor incluye líneas características principales independientes por código, sin interpolar una superficie ni crear sólidos de subensamblajes. Los pozos pueden incluir cotas de fondo y tapa. Se importan tramos rectos de gravedad y presión, conexiones disponibles y accesorios puntuales. Las envolventes circulares son orientativas, con el diámetro o ancho de referencia disponible. Una cruz indica un punto, sin volumen medible. Las tuberías curvas identificadas se dejan pendientes.
- La actualización va desde Civil 3D hacia Blender. No recalcula hidráulica ni modifica el DWG. Los datos nativos Roadways y PipeNetworks de terceros requieren exportación desde el complemento. Máximos por archivo de 32 MiB, 2.000 elementos, 250.000 triángulos de terreno y 250.000 puntos lineales.
- Pendiente validar en Civil 3D instalado un DWG con líneas de base desplazadas, redes a presión y gravedad, discontinuidades y dos revisiones. Comprobar PK, cotas, diámetros y conectividad con las tablas del proyecto antes de usar los datos para obra.
