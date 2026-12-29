# Secciones transversales y movimiento de tierras · 0.216

## Preparar el corredor

1. Actualiza [Civil 3D 2027 y Blender](obra-lineal.md) a 0.216. El panel de secciones requiere también la actualización de LumoraNet.
2. Reconstruye el corredor en Civil 3D. Verifica las regiones, la frecuencia de los ensamblajes y los enlaces **Top** (superficie superior) y **Datum** (explanación). Incluye el terreno natural TIN y las redes. Guarda el dibujo y ejecuta **LUMORAOBRALINEAL**.
3. Abre el XML desde **N → Lumora → Terreno y CAD 3D** en Blender. Conserva el vínculo del DWG, las unidades, los hitos y el datum vertical. Compara la revisión antes de aplicar. En **Secciones transversales**, selecciona el corredor y el terreno, pulsa **Calcular corredor** y usa las flechas para cambiar de PK. La gráfica conserva la escala y muestra las cotas originales. El control del panel considera el archivo entrante completo junto con la escena, aunque desmarques piezas.
4. Aplica los cambios elegidos. En modo Objeto activa el corredor, selecciona **Terreno natural** y pulsa **Medir y seleccionar cruces** en el panel nativo Lumora. Admite también un terreno vinculado de otra importación, en el mismo sistema de coordenadas y datum. Usa **Tramos y cruces CSV** para recalcular y guardar el detalle con las huellas y revisiones del corredor y del terreno.

## Interpretación

- Cada corredor conserva sus líneas y un único objeto por identificador del dibujo. La malla une secciones sucesivas de la misma región. Las caras de cierre solo aparecen en el exterior de cada tramo continuo. Si se pierde la geometría de un sólido previo al exportar se marca un conflicto. Una edición local se conserva. Repite el control después de editar. Cuando el sólido local difiere de la fuente se revisan las interferencias de la malla actual y quedan pendientes las cantidades. Un terreno editado requiere revisar el vínculo.
- El sólido mide el espacio entre Top y Datum. Corte y relleno comparan **Datum contra el terreno natural**, dentro de su huella horizontal. Se recortan los triángulos de ambas superficies en planta y se integra la diferencia de cotas por separado a cada lado de cero. Los tramos sin terreno, con huecos, doble cobertura, solapes o geometría insuficiente quedan señalados. Un guion o celda vacía indica cantidad pendiente. Revisa los contadores de tramos válidos antes de usar la suma. El CSV es una fotografía del cálculo vigente. Sustituye la medición anterior del mismo corredor cuando incorpores una revisión.
- Los cruces se comprueban en 3D entre corredor y redes, corredor y cimentaciones, y redes y cimentaciones. Se analizan los objetos de la escena, incluidas mallas IFC de zapatas, pilotes y losas de cimentación identificadas como BASESLAB. Se comprueba el contacto de caras y la inclusión dentro de mallas cerradas. Blender selecciona los objetos visibles en la capa activa. El panel web muestra hasta 100 pares. El CSV conserva el detalle completo. Los marcadores sin envolvente quedan pendientes.

## Límites de uso

La extensión Lumora.Civil.1 de LandXML transporta los puntos evaluados en Civil 3D. Cada sección lleva región, progresiva y coordenadas por desfase transversal. No se reconstruye el ensamblaje paramétrico de Civil ni se escriben cambios en el DWG. Las líneas de versiones anteriores siguen siendo legibles. Para obtener secciones hay que volver a exportar.

Se admiten enlaces continuos, monótonos en desfase y con extremos correspondientes en planta. Se aceptan distintos quiebres, anchos variables entre progresivas y espesores que terminan en cero en un borde. Códigos personalizados, caras verticales, discontinuidades interiores y regiones de una sola sección requieren revisión. El modelo interpola linealmente entre estaciones exportadas. Aumenta la frecuencia de muestreo en curvas y transiciones.

Verifica con el proyecto las envolventes de las redes. Los tubos rectos usan prismas de 16 lados y la dimensión disponible, que puede ser interior. Los cruces sirven para coordinación geométrica. Quedan fuera las holguras normativas, zanjas, esponjamiento, compactación, clasificación de materiales y taludes fuera de Datum. Contrasta los resultados con las superficies y tablas de Civil 3D antes de certificar metrados.

## Caso reproducible

En tests/coordination usa Corredor-R1.xml y Corredor-R2.xml. Los hitos en metros son A (785321.1, 9978123.65, 2810), B (785321.1, 9978133.65, 2810) y C (785311.1, 9978123.65, 2810). La prueba de Blender añade dos zapatas y un pilote de control que no están en el XML.

| Revisión | Ancho | Sólido | Corte | Relleno |
|---|---:|---:|---:|---:|
| R1 | 6 m | 48 m³ | 30 m³ | 30 m³ |
| R2 | 8 m | 64 m³ | 40 m³ | 40 m³ |

La explanación pasa de −1 m a +1 m en 20 m, con terreno horizontal y 40 cm de espesor. El balance neto es cero y hay movimiento de tierras en ambos tramos. Solo cambia el corredor en R2. El XML solo produce un cruce. Con las tres cimentaciones de prueba se esperan cuatro pares. Las pruebas utilizan ensamblajes sintéticos, pendientes de contraste con un DWG de obra en Civil 3D 2027.

```sh
dotnet test civil3d/tests/Lumora.Civil3D.Tests -c Release
python -m unittest discover -s tests -p test_road_geometry.py
blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_road.py
```
